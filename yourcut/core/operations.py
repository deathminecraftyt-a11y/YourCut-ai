"""Lots atomiques typés et undo/redo branchant (YourCut, tâche 23 / t14-a).

Périmètre : le noyau en mémoire. Un lot approuvé est appliqué entièrement
ou pas du tout, et forme exactement un pas d'undo. Le journal durable,
l'approbation liée au plan et l'idempotence MCP (t14-a §4-§8) vivent dans
des modules séparés ; ce module fournit la sémantique qu'ils journaliseront.

Garanties :
- Catalogue fermé (liste blanche) : seules les opérations documentaires
  typées de ``CATALOG`` existent. Export, publication, shell, script libre,
  suppression de média source et purge d'historique (``history.clear``…)
  sont refusés avant toute mutation, où qu'ils soient dans le lot.
- Atomicité : validation complète du lot d'abord, application sur une copie
  de travail, validation de l'état final, puis commit d'un seul nœud.
  Sur échec sémantique ou panic simulé (exception inattendue d'un handler),
  le snapshot pré-lot est restauré : état, head, révision et graphe sont
  identiques à avant le lot.
- Undo/redo branchant : l'historique est un graphe d'états. Undo déplace
  ``head`` sans rien effacer ; une nouvelle édition après undo crée une
  branche sœur, l'ancien futur reste atteignable (``goto``/``redo`` ciblé).
  Un redo ambigu (plusieurs enfants, aucune branche désignée) est refusé
  plutôt que deviné (t14-a §7.1).
- ``state_id`` jamais réutilisé, ``revision`` monotone à chaque transition.

L'état documentaire est un dict JSON-sérialisable :
``{"clips": {...}, "captions": {...}, "effects": {...}}``, plus les
sections optionnelles ``transitions`` et ``texts`` (titres à l'écran)
créées paresseusement par leurs opérations : un état journalisé avant
ces kinds n'en porte pas (absence = section vide, forme legacy
inchangée, aucun hash d'état existant ne bouge). Les keyframes vivent
dans ``effects[eid]["keyframes"]`` (clé naturelle
``"<property>@<at_ms>"``, upsert), donc cascade gratuite avec
``effect.remove``/``clip.remove`` ; ``clip.remove`` cascade aussi les
transitions touchant le clip. Une transition exige deux clips de la
même piste exactement adjacents (invariant d'état final : un
``clip.split``/``move``/``trim`` qui casse l'adjacence fait échouer le
lot entier, sauf retrait/repose de la transition dans le même lot).
Chaque clip porte ``source_in_ms`` (point d'entrée dans le média
source, tâche 8b) : ``clip.add``/``clip.trim`` l'acceptent en
paramètre optionnel et ``clip.split`` calcule celui du segment droit
(``source_in`` du parent + décalage timeline de la coupe), sinon le
rendu rejoue le début du plan. Les états journalisés avant ce champ
n'en portent pas : absence = 0, jamais une valeur inventée.
Chaque clip porte aussi ``speed`` rationnelle exacte
``{"num": …, "den": …}`` (``clip.set_speed``, bornes [1/8, 8] du
rendu) : la durée timeline ne change pas, le span source consommé
vaut ``duration_ms × speed`` (sémantique du moteur de rendu local).
``clip.split`` hérite de la vitesse et avance ``source_in_ms`` de
``décalage × speed`` — refusé si ce produit n'est pas un nombre
entier de millisecondes, jamais arrondi. Absence de ``speed`` dans
un état journalisé avant ce champ = 1/1.
Un clip peut porter ``source_duration_ms`` (durée du média source,
posée par ``clip.add``/``clip.trim`` depuis le probe de l'asset) :
quand elle est présente, l'invariant d'état final exige
``source_in_ms + duration_ms × speed <= source_duration_ms``
(arithmétique rationnelle exacte) — allonger, avancer le point
d'entrée ou accélérer au-delà du média est refusé, jamais tronqué
en silence. Absence du champ (états journalisés avant, média non
probé) = borne inconnue, aucun plafond inventé ; le champ n'est
écrit que s'il est fourni, donc aucun hash d'état existant ne bouge.
Les copies profondes à chaque frontière (entrée, sortie, snapshot)
empêchent toute mutation externe de contaminer l'historique.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from fractions import Fraction
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping, Optional, Sequence

from yourcut.core.shape_animation import (
    EASINGS as _SHAPE_EASINGS, parse_path as _parse_shape_path,
    validate_fill as _validate_shape_fill)
from yourcut.core import wave32 as _wave32

__all__ = [
    "CATALOG", "MAX_OPERATIONS", "TRANSITION_KINDS", "EFFECT_KINDS",
    "EFFECT_PARAM_SPECS", "EFFECT_PRESETS", "EFFECT_PARAM_ALIASES",
    "resolve_effect_params",
    "validate_effect_params", "KEYFRAME_VALUE_BOUNDS",
    "KEYFRAME_RENDERED_PROPERTIES", "KEYFRAME_PROPERTIES",
    "KEYFRAME_COLOR_PROPERTY", "normalize_keyframe_color",
    "KEYFRAME_MASK_PROPERTY", "parse_mask_value",
    "mask_value_to_milli", "mask_value_from_milli", "TEXT_TEMPLATES",
    "CAPTION_FONT_FAMILIES", "CAPTION_COLORS", "CAPTION_BACKGROUNDS",
    "CAPTION_POSITIONS", "CAPTION_STYLE_PRESETS",
    "CAPTION_STYLE_FIELDS",
    "Operation", "BatchResult", "StateInfo",
    "AtomicHistory", "OperationsError", "OperationNotAllowed",
    "OperationLimitExceeded",
    "OperationValidationError", "BatchFailed", "BatchPanic",
    "RevisionConflict", "UndoUnavailable", "RedoUnavailable",
    "RedoAmbiguous", "StateNotFound",
]

MAX_OPERATIONS = 1000          # t14-a §12
_MAX_LABEL = 200
_MAX_TEXT = 500
_MAX_MS = 24 * 3600 * 1000     # positions/durées bornées à 24 h
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
# Lot timeline (2026-12-27) : marqueurs colorés/types fermés.
MARKER_COLORS = frozenset({"red", "orange", "yellow", "green",
                           "blue", "violet", "white"})
MARKER_KINDS = frozenset({"note", "chapter", "sync"})
# Effets créables par une IA en plan approuvé (effect.add) et rendus
# par le moteur local (jobs_render) : source fermée unique. Sans les
# kinds Short (shake/punch_zoom/whip/flash/rotation/velocity_curve/
# reframe_fill), le rendu les savait faire mais aucun plan ne pouvait
# les poser (montage complet IA bloqué, constaté 2026-12-22).
# ``text_center`` reste hors opération : son texte n'est pas modélisé
# par effect.add (intensity seule), le poser serait un no-op silencieux ;
# les titres passent par text.set. Paramètres fins typés ci-dessous
# (P0-4, 2026-12-22) : validés par kind, refusés hors kind, presets
# recette Nlox résolus en paramètres explicites dans l'état.
EFFECT_KINDS = frozenset({
    "fade_in", "fade_out", "blur", "zoom", "color",
    "shake", "punch_zoom", "rotation", "velocity_curve",
    "flash", "whip", "reframe_fill",
    # Tracking sujet/recentrage (P2-10) : seed posable typé
    # (seed_x/y/w/h, lot B 2026-12-23) ; sans seed, le rendu
    # refuse honnêtement (pas de modèle visage dans l'environnement).
    "subject_track",
    # Lot B EffectCraft P0 (2026-12-23) : les 9 entrées autrefois
    # annoncées au catalogue mais refusées à la pose sont désormais
    # posables et rendues localement (jobs_render vidéo/audio).
    "brightness_contrast", "saturation", "crop", "scale_position",
    "opacity", "chroma_key", "audio_gain", "audio_fade",
    "loudness_normalize",
    # Vague 12 (2026-12-23) : flip/netteté/vignettage, candidates
    # matrice 211/212/244/250 non prouvées vague 11 faute de kind.
    "flip_horizontal", "flip_vertical", "sharpen", "vignette",
    # 339 « Animation de formes » (option B, G-339 B décidée
    # par Nlox le 2026-12-24 à 01:48 CET) : kind de l'outil
    # existant effect_add/effect_update,
    # aucun nouvel outil (delta dispatch 0, total 206 inchangé).
    # Paths bornés M/L/Z validés par core.shape_animation, morph
    # rastérisé Pillow en overlay au rendu local.
    "shape_morph",
    # 686 stabilisation avancée (lot wave44) : kind de l'outil
    # existant effect_add/effect_update, aucun nouvel outil ;
    # moteur séparé ffmpeg vidstab (GPL, processus séparé, deux
    # passes detect/transform au rendu local). Sans vidstab dans
    # le ffmpeg local, le rendu refuse typé, jamais un faux rendu.
    "stabilize_advanced",
    # Lot wave09 compositing (2026-12-27) : détourage personne/
    # objet par clé chroma -> alpha (319/320, fond uniforme, pas
    # de modèle SAM), élément 3D procédural incrusté (333),
    # suivi caméra par template + marqueur épinglé (334,
    # translation mesurée, pas de solve 3D), opacité de groupe
    # de précomposition (322/323, clips precomp_id aplatis),
    # mode de fusion de calque (329). Le compositing
    # multicouche/par calques (321/328) = clips V2/V3… rendus
    # en overlay par jobs_render, aucun kind dédié.
    "matte_person", "matte_object", "element_3d",
    "camera_track", "precompose", "layer_blend",
    # Lot wave2 x04 (2026-12-27) : optique 224/225/226/227 et
    # repositionnement sujet 232, kinds de l'outil existant
    # effect_add/effect_update, aucun nouvel outil ; rendus par
    # jobs_render/effect_render.optics_filters (geq décalage par
    # ligne, lenscorrection radiale, crop centré sur boîte seed).
    # 226 profils génériques intégrés, pas de base constructeur ;
    # 232 boîte sujet fournie, aucune détection automatique.
    "rolling_shutter_repair", "lens_distortion_correct",
    "lens_profile_correct", "lens_defisheye",
    "subject_reposition",
    # Lot wave2 z12 (2026-12-27) : 243 flou de profondeur par
    # carte locale ingérée (asset image du bundle, depth_asset_id
    # requis, confinement + SHA au rendu, flou variable par
    # maskedmerge de niveaux gblur) ; 224 estimation auto
    # d'inclinaison et 232 détection sujet simple locale en
    # paramètres booléens des kinds existants. Aucun nouvel outil.
    "depth_blur"})
_EFFECT_KINDS = EFFECT_KINDS
# Paramètres fins par kind : champ -> (min, max) numérique, ou enum.
# decay = taux exp(-decay*t), t en secondes (8,5 ≈ 10 % restant après
# 8 frames à 30 fps). peak_pct = % de zoom en plus au cut (6,5 = +6,5 %).
# x/y keyframes = fraction de la largeur/hauteur du canvas.
EFFECT_PARAM_SPECS: Mapping[str, Mapping[str, Any]] = MappingProxyType({
    "shake": MappingProxyType({
        "amplitude_px": (0.5, 120.0), "frequency_hz": (1.0, 30.0),
        "decay": (0.0, 30.0), "seed": (0, 999999)}),
    "punch_zoom": MappingProxyType({
        "peak_pct": (0.5, 150.0), "decay": (0.5, 30.0)}),
    "velocity_curve": MappingProxyType({
        "speed_from": (0.125, 4.0), "speed_to": (0.125, 4.0),
        "speed_mid": (0.125, 4.0),
        "curve": frozenset({"linear", "u", "ease_in", "ease_out",
                            "ease_in_out"})}),
    "reframe_fill": MappingProxyType({
        "reframe_mode": frozenset({"fill", "blur_fill"}),
        # Fond du blur_fill (vague2 agent-09) : "cover" = fond zoomé
        # historique (défaut, rendus existants inchangés) ; "mirror" =
        # reflet vertical du module yourcut.reframe, raccord continu
        # aux coutures, enfin posable par plan MCP/CLI.
        "bg_style": frozenset({"cover", "mirror"}),
        "blur_sigma": (1.0, 100.0), "focal_x": (0.0, 1.0),
        "focal_y": (0.0, 1.0)}),
    # Couleur timeline étendue (vague2 agent-09) : yourcut.color_update
    # ne portait que intensity (saturation/contraste couplés, aucune
    # désaturation ni balance). Noms/bornes partagés avec
    # brightness_contrast/saturation quand ils existent déjà ;
    # temperature (+1 chaud / -1 froid) et tint (+1 magenta /
    # -1 vert) en unité signée, gamma neutre 1. Sans paramètre fin,
    # le défaut legacy intensity est inchangé (resolve ci-dessous).
    "color": MappingProxyType({
        "brightness": (-1.0, 1.0), "contrast": (-1.0, 1.0),
        "saturation_amount": (0.0, 3.0),
        "temperature": (-1.0, 1.0), "tint": (-1.0, 1.0),
        "gamma": (0.1, 3.0),
        # Vague 15 : vibrance (saturation sélective des tons peu
        # saturés, filtre ffmpeg vibrance) et tons foncés/moyens/
        # clairs (courbe de luminance par zone, filtre curves),
        # unités signées -1..1, neutre 0. Effet color timeline
        # locale, pas Lumetri (verdict Nlox inchangé).
        "vibrance": (-1.0, 1.0), "shadows": (-1.0, 1.0),
        "midtones": (-1.0, 1.0), "highlights": (-1.0, 1.0),
        # Vague 18 : roues chromatiques (lift/gamma/gain par canal
        # RGB, filtre colorbalance rs/gs/bs rm/gm/bm rh/gh/bh) et
        # correction secondaire sélective (famille de couleur en
        # enum fermé + CMYK -1..1, filtre selectivecolor, jamais de
        # fichier .asv/psfile libre). Neutre 0, bornés -1..1.
        "wheel_shadows_red": (-1.0, 1.0),
        "wheel_shadows_green": (-1.0, 1.0),
        "wheel_shadows_blue": (-1.0, 1.0),
        "wheel_midtones_red": (-1.0, 1.0),
        "wheel_midtones_green": (-1.0, 1.0),
        "wheel_midtones_blue": (-1.0, 1.0),
        "wheel_highlights_red": (-1.0, 1.0),
        "wheel_highlights_green": (-1.0, 1.0),
        "wheel_highlights_blue": (-1.0, 1.0),
        "selective_range": frozenset({
            "reds", "yellows", "greens", "cyans", "blues",
            "magentas", "whites", "neutrals", "blacks"}),
        "selective_cyan": (-1.0, 1.0),
        "selective_magenta": (-1.0, 1.0),
        "selective_yellow": (-1.0, 1.0),
        "selective_black": (-1.0, 1.0),
        # Vague 19 : sélection par couleur HSL (famille en enum
        # fermé + décalages teinte/saturation/intensité -1..1
        # appliqués dans la sélection seule, filtre huesaturation),
        # isolation d'une couleur (les autres familles désaturées),
        # sélection par plage de luminance (luma_min/max 0..1,
        # décalage de luminance -1..1 dans la plage seule, geq
        # borné construit par le moteur, jamais d'expression libre).
        "hsl_range": frozenset({
            "reds", "yellows", "greens", "cyans", "blues",
            "magentas"}),
        "hsl_hue_shift": (-1.0, 1.0),
        "hsl_saturation_shift": (-1.0, 1.0),
        "hsl_intensity_shift": (-1.0, 1.0),
        "isolate_range": frozenset({
            "reds", "yellows", "greens", "cyans", "blues",
            "magentas"}),
        "luma_min": (0.0, 1.0), "luma_max": (0.0, 1.0),
        "luma_shift": (-1.0, 1.0),
        # Vague 20 : correction de peau (masque tons chair
        # heuristique Cb/Cr construit par le moteur, geq borné ;
        # skin_strength 0..1, skin_warmth -1 froid..+1 chaud) et
        # réduction du bruit chromatique (chroma_denoise 0..1,
        # filtre chromanr, luma intacte). Neutre 0.
        "skin_strength": (0.0, 1.0), "skin_warmth": (-1.0, 1.0),
        "chroma_denoise": (0.0, 1.0),
        # Vague 22 : réduction du bruit temporel
        # (temporal_denoise 0..1, moyenne temporelle tmix 2..5)
        # et netteté sélective (selective_sharpen 0..1 limité à la
        # famille sharpen_range en enum fermé, masque Cb/Cr geq
        # construit par le moteur, jamais d'expression libre).
        "temporal_denoise": (0.0, 1.0),
        "selective_sharpen": (0.0, 1.0),
        "sharpen_range": frozenset({
            "reds", "yellows", "greens", "cyans", "blues",
            "magentas"}),
        # Vague 23 : tone mapping (tone_map en enum fermé
        # reinhard/hable/mobius + tone_map_strength 0..1, filtre
        # ffmpeg tonemap en linéaire float, compression des hautes
        # lumières ; pas un pipeline HDR complet, limite déclarée)
        # et masque colorimétrique (color_mask_mode enum fermé
        # off/white_black/color_gray + color_mask_range famille,
        # masque Cb/Cr geq construit par le moteur, jamais
        # d'expression libre). Neutres : strength 0, mode off.
        "tone_map": frozenset({"reinhard", "hable", "mobius"}),
        "tone_map_strength": (0.0, 1.0),
        "color_mask_mode": frozenset({
            "off", "white_black", "color_gray"}),
        "color_mask_range": frozenset({
            "reds", "yellows", "greens", "cyans", "blues",
            "magentas"}),
        # Vague 24 : gestion colorimétrique avancée
        # (color_space_convert enum fermé, filtre ffmpeg
        # colorspace primaires+matrice), livraison HDR
        # (hdr_delivery off/pq/hlg, zscale vers BT.2020
        # PQ ST2084 / HLG ARIB STD-B67) et livraison SDR
        # (sdr_delivery off/from_pq/from_hlg, zscale inverse +
        # tonemap hable vers BT.709). Enums fermés, jamais de
        # primaires/transferts libres ; hdr+sdr simultanés refusés.
        # Neutres : off partout.
        "color_space_convert": frozenset({
            "off", "bt601_to_bt709", "bt709_to_bt2020",
            "bt2020_to_bt709"}),
        "hdr_delivery": frozenset({"off", "pq", "hlg"}),
        "sdr_delivery": frozenset({
            "off", "from_pq", "from_hlg"}),
        # Vague 25 : simulation pellicule (film_look enum fermé
        # off/warm_stock/cool_stock/noir_stock, courbes+eq construits
        # par le moteur, simulation déclarée pas une émulation de
        # stock certifiée), grain personnalisable
        # (film_grain_strength 0..1 + film_grain_mode mono/color,
        # filtre noise), scintillement (film_flicker_strength 0..1,
        # eq brightness sinusoïdal construit par le moteur) et
        # fuite de lumière (light_leak_strength 0..1 +
        # light_leak_side left/right/top, gradient chaud geq borné).
        # Neutres : off/0 partout.
        "film_look": frozenset({
            "off", "warm_stock", "cool_stock", "noir_stock"}),
        "film_grain_strength": (0.0, 1.0),
        "film_grain_mode": frozenset({"mono", "color"}),
        "film_flicker_strength": (0.0, 1.0),
        "light_leak_strength": (0.0, 1.0),
        "light_leak_side": frozenset({"left", "right", "top"}),
        # Vague 28 : halation (halo chaud autour des hautes
        # lumières, geq à échantillonnage voisin construit par le
        # moteur) et bloom cinématographique (halo neutre),
        # forces 0..1, neutre 0.
        "halation_strength": (0.0, 1.0),
        "bloom_strength": (0.0, 1.0),
        # Lot A (2026-12-27) : vignettage dédié dans
        # color_update (matrice 250), vignette_strength 0..1
        # pilote l'angle du filtre vignette FFmpeg, neutre 0.
        "vignette_strength": (0.0, 1.0),
        # Vague 29 : effets EffectCraft bornés dans color_update :
        # distorsion optique distortion_strength -1..1
        # (lenscorrection k1 construit par le moteur, centre fixe),
        # aberration chromatique chromatic_aberration_strength
        # 0..1 (rgbashift symétrique 1..12 px), glow
        # effect_glow_strength 0..1 (halo geq seuil 80, distinct
        # du bloom seuil 150) et pixelisation pixelate_strength
        # 0..1 (échantillonnage geq par bloc 4..24 px, dimensions
        # exactes). Neutre 0 partout, aucune expression libre.
        "distortion_strength": (-1.0, 1.0),
        "chromatic_aberration_strength": (0.0, 1.0),
        "effect_glow_strength": (0.0, 1.0),
        "pixelate_strength": (0.0, 1.0),
        # Vague 30 : mosaïque mosaic_strength 0..1 (tuiles geq
        # 6..24 px + joints sombres, distincte de la
        # pixelisation), flou directionnel
        # directional_blur_strength 0..1 + angle 0..90 deg
        # (avgblur anisotrope construit par le moteur), flou
        # radial radial_blur_strength 0..1 (échantillonnage geq
        # le long du rayon, centre fixe), réduction du bruit
        # vidéo video_denoise_strength 0..1 (hqdn3d spatial+
        # temporel borné) et bruit numérique
        # digital_noise_strength 0..1 (noise RGB temporel,
        # distinct du grain pellicule mono t+u). Neutre 0.
        "mosaic_strength": (0.0, 1.0),
        "directional_blur_strength": (0.0, 1.0),
        "directional_blur_angle_deg": (0.0, 90.0),
        "radial_blur_strength": (0.0, 1.0),
        "video_denoise_strength": (0.0, 1.0),
        "digital_noise_strength": (0.0, 1.0),
        # Vague 31 : flou de mouvement motion_blur_strength
        # 0..1 (tblend moyenne images successives), lens flare
        # lens_flare_strength 0..1 (halos geq chauds axe fixe),
        # glitch glitch_strength 0..1 (tranches geq décalées +
        # rgbashift), VHS vhs_strength 0..1 (rgbashift + noise
        # + lignes de balayage geq), écho visuel
        # visual_echo_strength 0..1 (lagfun traînée). Neutre 0.
        "motion_blur_strength": (0.0, 1.0),
        "lens_flare_strength": (0.0, 1.0),
        "glitch_strength": (0.0, 1.0),
        "vhs_strength": (0.0, 1.0),
        "visual_echo_strength": (0.0, 1.0),
        # Vague 33 : effets de lumière light_effects_strength
        # 0..1 (rayons geq verticaux chauds depuis le haut,
        # distincts des halos lens flare 253), particules
        # particles_strength 0..1 (poussière flottante geq
        # lente), étincelles sparks_strength 0..1 (points
        # orangés geq montants rapides), pluie rain_strength
        # 0..1 (stries diagonales geq segmentées tombantes),
        # neige snow_strength 0..1 (flocons blancs geq
        # tombants larges). Neutre 0.
        "light_effects_strength": (0.0, 1.0),
        "particles_strength": (0.0, 1.0),
        "sparks_strength": (0.0, 1.0),
        "rain_strength": (0.0, 1.0),
        "snow_strength": (0.0, 1.0),
        # Vague 34 : fumée smoke_strength 0..1 (volutes grises
        # geq lentes montantes), feu fire_strength 0..1
        # (flammes geq orangées bas d'image vacillantes),
        # brouillard fog_strength 0..1 (voile pâle geq plus
        # dense en bas), éclairs lightning_strength 0..1
        # (bolt geq dentelé clignotant), ondulations
        # ripples_strength 0..1 (déplacement radial geq
        # sinusoïdal), déformation liquide liquid_strength
        # 0..1 (déplacement geq bi-axial turbulent). Motifs
        # déterministes bornés, aucune simulation physique
        # prétendue. Neutre 0.
        "smoke_strength": (0.0, 1.0),
        "fire_strength": (0.0, 1.0),
        "fog_strength": (0.0, 1.0),
        "lightning_strength": (0.0, 1.0),
        "ripples_strength": (0.0, 1.0),
        "liquid_strength": (0.0, 1.0),
        # Vague 35 : rétro retro_strength, déformation de
        # visage face_warp_strength (renflement central geq,
        # aucune détection de visage prétendue), réflexion
        # mirror_reflection_strength (miroir bas geq),
        # profondeur depth_strength (flou geq hors bande
        # centrale), caméra camera_strength (panoramique/
        # tremblement geq déterministe), mouvement
        # motion_effect_strength (traînées horizontales geq).
        # Tous 0..1, motifs déterministes bornés. Neutre 0.
        "retro_strength": (0.0, 1.0),
        "face_warp_strength": (0.0, 1.0),
        "mirror_reflection_strength": (0.0, 1.0),
        "depth_strength": (0.0, 1.0),
        "camera_strength": (0.0, 1.0),
        "motion_effect_strength": (0.0, 1.0),
        # Vague 36 : masques de visibilité centrés, extérieur
        # noir au rendu geq. mask_circle_radius 0..1 (0 = off,
        # rayon = valeur x min(W,H)/2), mask_ellipse_rx/ry
        # 0..1 (demi-axes en fraction de W/H, vont ensemble,
        # 0/0 = off). Aucun feather/mode prétendu.
        "mask_circle_radius": (0.0, 1.0),
        "mask_ellipse_rx": (0.0, 1.0),
        "mask_ellipse_ry": (0.0, 1.0),
        # Vague 37 : masques polygonaux (rayon 0..1, côtés
        # 0..1 -> 3..12), Bézier approché (courbe fermée lisse
        # déclarée, aucune poignée prétendue), animé (rayon
        # pulsant), multiples (deux cercles union), contours
        # progressifs (feather sur cercle), inversion.
        "mask_polygon_radius": (0.0, 1.0),
        "mask_polygon_sides": (0.0, 1.0),
        "mask_bezier_strength": (0.0, 1.0),
        "mask_animated_strength": (0.0, 1.0),
        "mask_multi_radius": (0.0, 1.0),
        "mask_feather_strength": (0.0, 1.0),
        "mask_invert_strength": (0.0, 1.0),
        # Vague 38 : pack d'effets pro (bundle déclaré), masque
        # main levée (contour irrégulier déclaré), suivi de
        # masque (centre en trajectoire), rotoscopie manuelle
        # (rayon par paliers keyframés), luma key (seuil
        # luminance), canal alpha (vue alpha en niveaux).
        "effect_pack_strength": (0.0, 1.0),
        "mask_freehand_strength": (0.0, 1.0),
        "mask_track_strength": (0.0, 1.0),
        "mask_roto_strength": (0.0, 1.0),
        "luma_key_strength": (0.0, 1.0),
        "alpha_channel_strength": (0.0, 1.0),
        # Vague 39 : compositing multicouche/par calques,
        # précomposition, compositions imbriquées, fusion
        # de vidéos, animation d'images (simulations geq
        # déclarées, pas de vrai graphe de calques prétendu).
        "composite_multilayer_strength": (0.0, 1.0),
        "precompose_strength": (0.0, 1.0),
        "nested_composition_strength": (0.0, 1.0),
        "layer_composite_strength": (0.0, 1.0),
        "video_merge_strength": (0.0, 1.0),
        "image_animation_strength": (0.0, 1.0),
        # Lot wave32 : grading par nœuds (450), pipeline ACES
        # (460, approché geq, pas un OCIO certifié), espace
        # personnalisé (462). Lot 12 (479) : correction suivie
        # (power-window interpolée, rendu geq borné).
        "color_nodes": "color_nodes",
        "aces_pipeline": frozenset({"off", "aces_filmic", "aces_cg"}),
        "aces_strength": (0.0, 1.0),
        "custom_space": "custom_space",
        "track_correction_strength": (0.0, 1.0),
        "track_correction_radius": (0.01, 1.0),
        "track_correction_x_start": (0.0, 1.0),
        "track_correction_y_start": (0.0, 1.0),
        "track_correction_x_end": (0.0, 1.0),
        "track_correction_y_end": (0.0, 1.0),
        "track_correction_start_ms": (0, 86400000),
        "track_correction_end_ms": (0, 86400000),
        # Lot Caméra 680-690 (2026-12-27) : panoramique 680 et
        # tilt 681 signés -1..1 (déplacement geq temporel borné,
        # échantillonnage clampé aux bords, déclaré), dolly zoom
        # 682 0..1 (approximation 2D déclarée : centre fixe,
        # périphérie zoomée, pas de profondeur réelle), hyperlapse
        # 685 0..1 (framestep + compression temporelle, durée
        # raccourcie), déflou de mouvement 687 0..1 (unsharp
        # anisotrope, pas de déconvolution), simulation objectif
        # 690 force 0..1 + profil fermé (distorsion+vignette+
        # aberration composées par le moteur). Neutre 0.
        "camera_pan_strength": (-1.0, 1.0),
        "camera_tilt_strength": (-1.0, 1.0),
        "dolly_zoom_strength": (0.0, 1.0),
        "hyperlapse_strength": (0.0, 1.0),
        "motion_deblur_strength": (0.0, 1.0),
        "lens_simulation_strength": (0.0, 1.0),
        "camera_lens_profile": frozenset({
            "wide_24", "standard_50", "tele_135",
            "anamorphic"})}),
    # Lot B (2026-12-23) : noms préfixés quand le nom nu collisionne
    # avec les keyframes bundle (scale/x/y/opacity/amount) — un
    # paramètre statique et des keyframes doivent coexister.
    "blur": MappingProxyType({"radius": (0.0, 50.0)}),
    "rotation": MappingProxyType({
        "angle_deg": (-15.0, 15.0), "decay": (0.0, 30.0)}),
    "subject_track": MappingProxyType({
        "seed_x": (0.0, 1.0), "seed_y": (0.0, 1.0),
        "seed_w": (0.01, 1.0), "seed_h": (0.01, 1.0)}),
    "brightness_contrast": MappingProxyType({
        "brightness": (-1.0, 1.0), "contrast": (-1.0, 1.0)}),
    "saturation": MappingProxyType({
        "saturation_amount": (0.0, 3.0)}),
    "crop": MappingProxyType({
        "crop_left": (0.0, 0.9), "crop_top": (0.0, 0.9),
        "crop_right": (0.0, 0.9), "crop_bottom": (0.0, 0.9)}),
    # Lot wave07 (2026-12-27) : transformation complète sur le kind
    # existant scale_position (aucun nouvel outil MCP) — 209 ancrage
    # anchor_x/y (point d'alignement de l'image mise à l'échelle,
    # 0=gauche/haut, 1=droite/bas, défaut centre), 210 pivot
    # pivot_x/y + transform_rotation_deg (rotation affine autour du
    # pivot, geq), 213 déformation warp_mode/warp_strength (geq),
    # 214 perspective_h/v (homographie filtre perspective), 215
    # correction perspective_correct_h/v (homographie inverse
    # manuelle, aucune détection auto prétendue), 217 rotation 3D
    # rotate_3d_x/y_deg (plan projeté, homographie calculée), 219
    # fusion blend_mode/blend_opacity (calque supérieur = copie
    # miroir horizontale, pas de compositing multi-pistes local),
    # 220 PIP pip_scale (0=off)/pip_corner/pip_margin (incrustation
    # du même clip, geq), 221 écran partagé split_mode/split_ratio
    # (même clip des deux côtés, geq). Neutres = rendu inchangé.
    "scale_position": MappingProxyType({
        "scale_factor": (0.05, 4.0), "pos_x": (-1.0, 1.0),
        "pos_y": (-1.0, 1.0),
        "anchor_x": (0.0, 1.0), "anchor_y": (0.0, 1.0),
        "pivot_x": (0.0, 1.0), "pivot_y": (0.0, 1.0),
        "transform_rotation_deg": (-180.0, 180.0),
        "warp_mode": frozenset(
            {"off", "twirl", "wave", "lens", "bulge"}),
        "warp_strength": (0.0, 1.0),
        "perspective_h": (-1.0, 1.0),
        "perspective_v": (-1.0, 1.0),
        "perspective_correct_h": (-1.0, 1.0),
        "perspective_correct_v": (-1.0, 1.0),
        "rotate_3d_x_deg": (-60.0, 60.0),
        "rotate_3d_y_deg": (-60.0, 60.0),
        "blend_mode": frozenset({
            "off", "multiply", "screen", "overlay", "softlight",
            "darken", "lighten", "difference", "exclusion",
            "add", "subtract"}),
        "blend_opacity": (0.0, 1.0),
        "pip_scale": (0.0, 0.9),
        "pip_corner": frozenset({
            "top_left", "top_right", "bottom_left",
            "bottom_right"}),
        "pip_margin": (0.0, 0.25),
        "split_mode": frozenset({"off", "vertical", "horizontal"}),
        "split_ratio": (0.1, 0.9)}),
    "opacity": MappingProxyType({"opacity_amount": (0.0, 1.0)}),
    "chroma_key": MappingProxyType({
        "similarity": (0.01, 1.0), "blend": (0.0, 1.0),
        "chroma_color": frozenset({"green", "blue", "magenta"})}),
    "audio_gain": MappingProxyType({"gain_db": (-60.0, 12.0)}),
    "audio_fade": MappingProxyType({
        "fade_in_ms": (0, 60000), "fade_out_ms": (0, 60000)}),
    "loudness_normalize": MappingProxyType({
        "target_lufs": (-40.0, -6.0)}),
    # Vague 12 : sharpen_amount = force unsharp luma (0 = aucun,
    # 1 = netteté franche) ; vignette_strength 0..1 pilote l'angle
    # du filtre vignette FFmpeg. flip_* binaires : aucun paramètre,
    # posé = retourné (intensity ignorée, dit au catalogue).
    "sharpen": MappingProxyType({"sharpen_amount": (0.0, 2.0)}),
    "vignette": MappingProxyType({"vignette_strength": (0.0, 1.0)}),
    # 339 : champs texte bornés (marqueurs "shape_path"/"shape_fill"
    # validés par core.shape_animation dans validate_effect_params,
    # jamais d'expression libre) + easing fermé + opacité.
    "shape_morph": MappingProxyType({
        "shape_path_from": "shape_path",
        "shape_path_to": "shape_path",
        "shape_fill": "shape_fill",
        "shape_easing": frozenset(_SHAPE_EASINGS),
        "shape_opacity": (0.0, 1.0)}),
    # 686 (lot wave44) : paramètres vidstab bornés.
    # smoothing = fenêtre de lissage (frames), shakiness/accuracy
    # = passe detect, zoom_pct = zoom statique transform,
    # crop_mode = bords révélés (black) ou gardés (keep).
    "stabilize_advanced": MappingProxyType({
        "stabilize_smoothing": (0.0, 100.0),
        "stabilize_shakiness": (1.0, 10.0),
        "stabilize_accuracy": (1.0, 15.0),
        "stabilize_zoom_pct": (-10.0, 20.0),
        "stabilize_crop_mode": frozenset({"black", "keep"})}),
    # Lot wave09 : détourage (319/320) clé chroma -> alpha ;
    # élément 3D procédural (333) ; suivi caméra seed template
    # (334) ; opacité de groupe précomp (322/323) ; fusion de
    # calque (329, modes FFmpeg blend branchés au rendu).
    "matte_person": MappingProxyType({
        "matte_color": frozenset({"green", "blue", "magenta"}),
        "matte_similarity": (0.01, 1.0),
        "matte_blend": (0.0, 1.0),
        "matte_feather": (0.0, 1.0)}),
    "matte_object": MappingProxyType({
        "matte_color": frozenset({"green", "blue", "magenta"}),
        "matte_similarity": (0.01, 1.0),
        "matte_blend": (0.0, 1.0),
        "matte_feather": (0.0, 1.0)}),
    "element_3d": MappingProxyType({
        "element_shape": frozenset({"cube", "pyramid"}),
        "element_size": (0.05, 1.0),
        "element_color": "shape_fill",
        "element_turns": (0.0, 4.0),
        "element_x": (0.0, 1.0), "element_y": (0.0, 1.0)}),
    "camera_track": MappingProxyType({
        "seed_x": (0.0, 1.0), "seed_y": (0.0, 1.0),
        "seed_w": (0.01, 1.0), "seed_h": (0.01, 1.0)}),
    "precompose": MappingProxyType({
        "group_opacity": (0.0, 1.0)}),
    "layer_blend": MappingProxyType({
        "blend_mode": frozenset(
            {"normal", "screen", "multiply", "overlay",
             "addition"}),
        "blend_opacity": (0.0, 1.0)}),
    # Lot wave2 x04 : rs_skew_px = inclinaison totale mesurée de
    # haut en bas (px, signée) ; lens_k1/k2 coefficients radiaux
    # lenscorrection, centre lens_cx/cy en fraction ; profils
    # génériques fermés (coefficients dans effect_render) ;
    # fisheye_strength 0..1 -> k1 inverse 0..0,6 ; reposition
    # seed = boîte sujet fournie + zoom du crop recentré.
    "rolling_shutter_repair": MappingProxyType({
        "rs_skew_px": (-64.0, 64.0),
        # z12 224 : estimation locale de l'inclinaison sur une
        # frame (projection des gradients verticaux), exclusive
        # avec rs_skew_px explicite.
        "rs_estimate_auto": "bool"}),
    "lens_distortion_correct": MappingProxyType({
        "lens_k1": (-0.5, 0.5), "lens_k2": (-0.5, 0.5),
        "lens_cx": (0.0, 1.0), "lens_cy": (0.0, 1.0)}),
    "lens_profile_correct": MappingProxyType({
        "lens_profile": frozenset(
            {"wide_action", "smartphone_wide",
             "standard_zoom_wide", "tele_mild"}),
        "lens_profile_strength": (0.0, 1.0)}),
    "lens_defisheye": MappingProxyType({
        "fisheye_strength": (0.0, 1.0)}),
    "subject_reposition": MappingProxyType({
        "seed_x": (0.0, 1.0), "seed_y": (0.0, 1.0),
        "seed_w": (0.01, 1.0), "seed_h": (0.01, 1.0),
        "reposition_zoom": (1.0, 3.0),
        # z12 232 : détection simple locale (plus grande
        # composante contrastée sur fond quasi uniforme, aucun
        # modèle IA), exclusive avec une boîte seed fournie.
        "subject_detect_auto": "bool"}),
    # z12 243 : depth_asset_id = asset image du bundle portant la
    # carte de profondeur (gris 0..1, requis, jamais deviné) ;
    # depth_focus = profondeur nette, depth_range = écart où le
    # flou devient maximal, depth_max_sigma = sigma gblur max.
    "depth_blur": MappingProxyType({
        "depth_asset_id": "asset_id",
        "depth_focus": (0.0, 1.0),
        "depth_range": (0.05, 1.0),
        "depth_max_sigma": (0.5, 30.0)}),
})
# Champs entiers (pas de flottant silencieux dans l'état approuvé).
_EFFECT_INT_FIELDS = frozenset({"seed", "fade_in_ms", "fade_out_ms"})
# Anciens noms du catalogue d'avant le lot B (jamais posables, mais
# un bundle peut les porter) : traduits en noms canoniques au lieu
# d'être ignorés en silence au rendu/à l'écriture.
EFFECT_PARAM_ALIASES: Mapping[str, Mapping[str, str]] = MappingProxyType({
    "crop": MappingProxyType({
        "left": "crop_left", "top": "crop_top",
        "right": "crop_right", "bottom": "crop_bottom"}),
    "scale_position": MappingProxyType({
        "scale": "scale_factor", "x": "pos_x", "y": "pos_y"}),
    "opacity": MappingProxyType({"amount": "opacity_amount"}),
    "saturation": MappingProxyType({"amount": "saturation_amount"}),
    "audio_fade": MappingProxyType({
        "in_ticks": "fade_in_ms", "out_ticks": "fade_out_ms"}),
})
_TICKS_PER_MS = 254_016_000
# Presets recette Nlox (edit Gojo v2 validée) : shake moyen seulement
# drop/downbeats, petit sur accents forts, aucun ailleurs (choix de
# l'IA qui pose, jamais automatique) ; punch +6,5 %.
EFFECT_PRESETS: Mapping[str, tuple[str, Mapping[str, Any]]] = \
    MappingProxyType({
        "nlox_shake_medium": ("shake", MappingProxyType({
            "amplitude_px": 10.0, "frequency_hz": 14.0,
            "decay": 8.5, "seed": 0})),
        "nlox_shake_small": ("shake", MappingProxyType({
            "amplitude_px": 5.0, "frequency_hz": 14.0,
            "decay": 10.0, "seed": 0})),
        "nlox_punch_drop": ("punch_zoom", MappingProxyType({
            "peak_pct": 6.5, "decay": 8.5})),
        "nlox_punch_small": ("punch_zoom", MappingProxyType({
            "peak_pct": 4.0, "decay": 10.0})),
        "nlox_velocity_u": ("velocity_curve", MappingProxyType({
            "speed_from": 1.6, "speed_mid": 0.45, "speed_to": 1.6,
            "curve": "u"})),
        "nlox_reframe_blur": ("reframe_fill", MappingProxyType({
            "reframe_mode": "blur_fill", "blur_sigma": 24.0,
            "focal_x": 0.5, "focal_y": 0.5})),
    })
_EFFECT_PARAM_FIELDS = frozenset(
    f for spec in EFFECT_PARAM_SPECS.values() for f in spec)


def validate_effect_params(kind: Any, params: Any) -> dict[str, Any]:
    """Valide/normalise les paramètres fins d'un kind (preset inclus).

    Retourne le dict explicite (preset résolu, champs fournis par
    dessus) ; lève ValueError avec message clair sinon. Aucun clamp
    silencieux : hors bornes ou hors kind = refus.
    """
    if kind not in EFFECT_KINDS:
        raise ValueError(f"effet inconnu: {kind!r}")
    if params is None:
        params = {}
    if not isinstance(params, Mapping):
        raise ValueError("params d'effet: objet requis")
    params = dict(params)
    for alias, canonical in EFFECT_PARAM_ALIASES.get(kind, {}).items():
        if alias in params and not isinstance(params[alias], dict):
            if canonical in params:
                raise ValueError(
                    f"{alias} et {canonical} fournis ensemble pour "
                    f"{kind} : ambigu, refus")
            value = params.pop(alias)
            if alias.endswith("_ticks"):
                if isinstance(value, bool) \
                        or not isinstance(value, (int, float)) \
                        or not math.isfinite(value) or value < 0:
                    raise ValueError(f"{alias} invalide: {value!r}")
                value = int(round(value / _TICKS_PER_MS))
            params[canonical] = value
    resolved: dict[str, Any] = {}
    preset = params.pop("preset", None)
    if preset is not None:
        if preset not in EFFECT_PRESETS:
            raise ValueError(
                f"preset inconnu: {preset!r}, autorisés: "
                f"{sorted(EFFECT_PRESETS)}")
        preset_kind, preset_params = EFFECT_PRESETS[preset]
        if preset_kind != kind:
            raise ValueError(
                f"preset {preset} pour {preset_kind}, pas {kind}")
        resolved.update(preset_params)
        resolved["preset"] = preset
    spec = EFFECT_PARAM_SPECS.get(kind, {})
    for name, value in params.items():
        if name not in spec:
            raise ValueError(
                f"paramètre {name!r} non valide pour {kind} "
                f"(autorisés: {sorted(spec) or 'aucun'})")
        bound = spec[name]
        if bound == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{name} booléen requis")
            resolved[name] = value
        elif bound == "asset_id":
            if not isinstance(value, str) \
                    or not _ID_RE.match(value):
                raise ValueError(
                    f"{name} identifiant d'asset du bundle requis "
                    "(jamais un chemin libre)")
            resolved[name] = value
        elif bound == "shape_path":
            _parse_shape_path(value)  # ValueError si hors grammaire
            resolved[name] = value
        elif bound == "shape_fill":
            resolved[name] = _validate_shape_fill(value)
        elif bound == "color_nodes":
            _wave32.parse_color_nodes(value)
            resolved[name] = value
        elif bound == "custom_space":
            _wave32.parse_custom_space(value)
            resolved[name] = value
        elif isinstance(bound, frozenset):
            if value not in bound:
                raise ValueError(
                    f"{name}={value!r} hors {sorted(bound)}")
            resolved[name] = value
        elif name in _EFFECT_INT_FIELDS:
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not bound[0] <= value <= bound[1]:
                raise ValueError(
                    f"{name} entier requis dans "
                    f"[{bound[0]}, {bound[1]}]")
            resolved[name] = value
        else:
            if isinstance(value, bool) \
                    or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) \
                    or not bound[0] <= value <= bound[1]:
                raise ValueError(
                    f"{name}={value!r} hors bornes "
                    f"[{bound[0]}, {bound[1]}] pour {kind}")
            resolved[name] = float(value)
    if kind == "shape_morph" and not (
            {"shape_path_from", "shape_path_to"} <= set(resolved)):
        raise ValueError(
            "shape_morph : shape_path_from et shape_path_to requis "
            "(paths bornés M/L/Z), refus plutôt que forme devinée")
    if kind == "velocity_curve" and "speed_mid" in resolved \
            and resolved.get("curve", "linear") != "u":
        raise ValueError(
            "speed_mid exige curve='u' (graph U), sinon refus plutôt "
            "que paramètre ignoré")
    if kind == "reframe_fill" and "blur_sigma" in resolved \
            and resolved.get("reframe_mode", "fill") != "blur_fill":
        raise ValueError(
            "blur_sigma exige reframe_mode='blur_fill', sinon refus "
            "plutôt que paramètre ignoré")
    if kind == "reframe_fill" and "bg_style" in resolved \
            and resolved.get("reframe_mode", "fill") != "blur_fill":
        raise ValueError(
            "bg_style exige reframe_mode='blur_fill', sinon refus "
            "plutôt que paramètre ignoré")
    if kind == "crop":
        if resolved.get("crop_left", 0.0) \
                + resolved.get("crop_right", 0.0) >= 1.0:
            raise ValueError(
                "crop_left + crop_right >= 1 : image vide, refus")
        if resolved.get("crop_top", 0.0) \
                + resolved.get("crop_bottom", 0.0) >= 1.0:
            raise ValueError(
                "crop_top + crop_bottom >= 1 : image vide, refus")
    if kind == "color" and resolved.get("luma_min", 0.0) \
            > resolved.get("luma_max", 1.0):
        raise ValueError(
            "luma_min > luma_max : plage de luminance vide, refus")
    if kind == "color" and resolved.get("hdr_delivery", "off") \
            != "off" and resolved.get("sdr_delivery", "off") != "off":
        raise ValueError(
            "hdr_delivery et sdr_delivery simultanés : livraison "
            "contradictoire, refus")
    if kind in ("subject_track", "camera_track"):
        seed = {"seed_x", "seed_y", "seed_w", "seed_h"} & set(resolved)
        if seed and len(seed) != 4:
            raise ValueError(
                f"{kind} : seed_x/y/w/h vont ensemble "
                f"(reçus: {sorted(seed)}), refus plutôt que seed "
                "partiel deviné")
        if len(seed) == 4 and (
                resolved["seed_x"] + resolved["seed_w"] > 1.0
                or resolved["seed_y"] + resolved["seed_h"] > 1.0):
            raise ValueError(
                f"{kind} : seed hors cadre "
                "(x+w et y+h doivent rester <= 1)")
    if kind == "depth_blur" and "depth_asset_id" not in resolved:
        raise ValueError(
            "depth_blur : depth_asset_id requis (asset image du "
            "bundle portant la carte de profondeur), refus plutôt "
            "qu'une profondeur devinée")
    if kind == "rolling_shutter_repair" \
            and resolved.get("rs_estimate_auto") \
            and "rs_skew_px" in resolved:
        raise ValueError(
            "rolling_shutter_repair : rs_estimate_auto et "
            "rs_skew_px explicite sont exclusifs, refus ambigu")
    if kind == "subject_reposition" \
            and resolved.get("subject_detect_auto") and (
                {"seed_x", "seed_y", "seed_w", "seed_h"}
                & set(resolved)):
        raise ValueError(
            "subject_reposition : subject_detect_auto et boîte "
            "seed fournie sont exclusifs, refus ambigu")
    return resolved


def resolve_effect_params(kind: str, intensity: float,
                          params: Mapping[str, Any] | None = None,
                          ) -> dict[str, Any]:
    """Paramètres effectifs rendus : explicites > preset > intensity.

    Défauts legacy inchangés sans paramètre (shake 8+28×intensity,
    punch +45×intensity %, velocity 1,5→0,5 linéaire, reframe fill).
    """
    resolved = validate_effect_params(kind, params or {})
    if kind == "shape_morph":
        resolved.setdefault("shape_fill", "#FFFFFF")
        resolved.setdefault("shape_easing", "ease_in_out")
        resolved.setdefault("shape_opacity", 1.0)
    elif kind == "shake":
        resolved.setdefault("amplitude_px", 8.0 + 28.0 * intensity)
        resolved.setdefault("frequency_hz", 14.0)
        resolved.setdefault("decay", 5.0)
        resolved.setdefault("seed", 0)
    elif kind == "punch_zoom":
        resolved.setdefault("peak_pct", 45.0 * intensity)
        resolved.setdefault("decay", 7.0)
    elif kind == "velocity_curve":
        resolved.setdefault("speed_from", 1.5)
        resolved.setdefault("speed_to", 0.5)
        resolved.setdefault("curve", "linear")
        if resolved["curve"] == "u":
            resolved.setdefault(
                "speed_mid",
                max(0.125, min(resolved["speed_from"],
                               resolved["speed_to"]) * 0.6))
    elif kind == "reframe_fill":
        resolved.setdefault("reframe_mode", "fill")
        resolved.setdefault("bg_style", "cover")
        resolved.setdefault("blur_sigma", 24.0)
        resolved.setdefault("focal_x", 0.5)
        resolved.setdefault("focal_y", 0.5)
    elif kind == "color":
        # Un paramètre fin explicite rend les autres neutres (pas de
        # surprise) ; sans aucun, défaut legacy intensity inchangé :
        # saturation 1+intensity, contraste 1+0,2*intensity (eq
        # contrast = 1+contrast, d'où 0,2*intensity ci-dessous).
        explicit = bool({"brightness", "contrast",
                         "saturation_amount", "temperature", "tint",
                         "gamma", "vibrance", "shadows", "midtones",
                         "highlights", "wheel_shadows_red",
                         "wheel_shadows_green", "wheel_shadows_blue",
                         "wheel_midtones_red", "wheel_midtones_green",
                         "wheel_midtones_blue",
                         "wheel_highlights_red",
                         "wheel_highlights_green",
                         "wheel_highlights_blue", "selective_range",
                         "selective_cyan", "selective_magenta",
                         "selective_yellow", "selective_black",
                         "hsl_range", "hsl_hue_shift",
                         "hsl_saturation_shift",
                         "hsl_intensity_shift", "isolate_range",
                         "luma_min", "luma_max", "luma_shift",
                         "skin_strength", "skin_warmth",
                         "chroma_denoise", "temporal_denoise",
                         "selective_sharpen", "sharpen_range",
                         "tone_map", "tone_map_strength",
                         "color_mask_mode", "color_mask_range",
                         "color_space_convert", "hdr_delivery",
                         "sdr_delivery", "film_look",
                         "film_grain_strength", "film_grain_mode",
                         "film_flicker_strength",
                         "light_leak_strength", "light_leak_side",
                         "halation_strength", "bloom_strength",
                         "vignette_strength",
                         "distortion_strength",
                         "chromatic_aberration_strength",
                         "effect_glow_strength",
                         "pixelate_strength", "mosaic_strength",
                         "directional_blur_strength",
                         "directional_blur_angle_deg",
                         "radial_blur_strength",
                         "video_denoise_strength",
                         "digital_noise_strength",
                         "motion_blur_strength",
                         "lens_flare_strength", "glitch_strength",
                         "vhs_strength", "visual_echo_strength",
                         "light_effects_strength",
                         "particles_strength", "sparks_strength",
                         "rain_strength", "snow_strength",
                         "smoke_strength", "fire_strength",
                         "fog_strength", "lightning_strength",
                         "ripples_strength", "liquid_strength",
                         "retro_strength", "face_warp_strength",
                         "mirror_reflection_strength",
                         "depth_strength", "camera_strength",
                         "motion_effect_strength",
                         "mask_circle_radius", "mask_ellipse_rx",
                         "mask_ellipse_ry", "mask_polygon_radius",
                         "mask_polygon_sides",
                         "mask_bezier_strength",
                         "mask_animated_strength",
                         "mask_multi_radius",
                         "mask_feather_strength",
                         "mask_invert_strength",
                         "effect_pack_strength", "mask_freehand_strength", "mask_track_strength",
                         "mask_roto_strength", "luma_key_strength", "alpha_channel_strength",
                         "composite_multilayer_strength", "precompose_strength", "nested_composition_strength", "layer_composite_strength", "video_merge_strength", "image_animation_strength",
                         "color_nodes", "aces_pipeline",
                         "aces_strength", "custom_space",
                         "track_correction_strength",
                         "camera_pan_strength",
                         "camera_tilt_strength",
                         "dolly_zoom_strength",
                         "hyperlapse_strength",
                         "motion_deblur_strength",
                         "lens_simulation_strength",
                         "camera_lens_profile"}
                        & set(resolved))
        resolved.setdefault("brightness", 0.0)
        resolved.setdefault(
            "contrast", 0.0 if explicit else 0.2 * intensity)
        resolved.setdefault(
            "saturation_amount",
            1.0 if explicit else 1.0 + intensity)
        resolved.setdefault("temperature", 0.0)
        resolved.setdefault("tint", 0.0)
        resolved.setdefault("gamma", 1.0)
        for _tone in ("vibrance", "shadows", "midtones", "highlights"):
            resolved.setdefault(_tone, 0.0)
        for _wheel in ("wheel_shadows_red", "wheel_shadows_green",
                       "wheel_shadows_blue", "wheel_midtones_red",
                       "wheel_midtones_green", "wheel_midtones_blue",
                       "wheel_highlights_red", "wheel_highlights_green",
                       "wheel_highlights_blue", "selective_cyan",
                       "selective_magenta", "selective_yellow",
                       "selective_black"):
            resolved.setdefault(_wheel, 0.0)
        resolved.setdefault("selective_range", "reds")
        for _hsl in ("hsl_hue_shift", "hsl_saturation_shift",
                     "hsl_intensity_shift", "luma_shift"):
            resolved.setdefault(_hsl, 0.0)
        resolved.setdefault("hsl_range", "reds")
        resolved.setdefault("luma_min", 0.0)
        resolved.setdefault("luma_max", 1.0)
        for _skin in ("skin_strength", "skin_warmth",
                      "chroma_denoise", "temporal_denoise",
                      "selective_sharpen", "tone_map_strength"):
            resolved.setdefault(_skin, 0.0)
        resolved.setdefault("sharpen_range", "reds")
        resolved.setdefault("tone_map", "reinhard")
        resolved.setdefault("color_mask_mode", "off")
        resolved.setdefault("color_mask_range", "reds")
        resolved.setdefault("color_space_convert", "off")
        resolved.setdefault("hdr_delivery", "off")
        resolved.setdefault("sdr_delivery", "off")
        resolved.setdefault("film_look", "off")
        resolved.setdefault("film_grain_strength", 0.0)
        resolved.setdefault("film_grain_mode", "mono")
        resolved.setdefault("film_flicker_strength", 0.0)
        resolved.setdefault("light_leak_strength", 0.0)
        resolved.setdefault("light_leak_side", "left")
        resolved.setdefault("halation_strength", 0.0)
        resolved.setdefault("bloom_strength", 0.0)
        resolved.setdefault("vignette_strength", 0.0)
        resolved.setdefault("distortion_strength", 0.0)
        resolved.setdefault("chromatic_aberration_strength", 0.0)
        resolved.setdefault("effect_glow_strength", 0.0)
        resolved.setdefault("pixelate_strength", 0.0)
        resolved.setdefault("mosaic_strength", 0.0)
        resolved.setdefault("directional_blur_strength", 0.0)
        resolved.setdefault("directional_blur_angle_deg", 0.0)
        resolved.setdefault("radial_blur_strength", 0.0)
        resolved.setdefault("video_denoise_strength", 0.0)
        resolved.setdefault("digital_noise_strength", 0.0)
        resolved.setdefault("motion_blur_strength", 0.0)
        resolved.setdefault("lens_flare_strength", 0.0)
        resolved.setdefault("glitch_strength", 0.0)
        resolved.setdefault("vhs_strength", 0.0)
        resolved.setdefault("visual_echo_strength", 0.0)
        resolved.setdefault("light_effects_strength", 0.0)
        resolved.setdefault("particles_strength", 0.0)
        resolved.setdefault("sparks_strength", 0.0)
        resolved.setdefault("rain_strength", 0.0)
        resolved.setdefault("snow_strength", 0.0)
        resolved.setdefault("smoke_strength", 0.0)
        resolved.setdefault("fire_strength", 0.0)
        resolved.setdefault("fog_strength", 0.0)
        resolved.setdefault("lightning_strength", 0.0)
        resolved.setdefault("ripples_strength", 0.0)
        resolved.setdefault("liquid_strength", 0.0)
        resolved.setdefault("retro_strength", 0.0)
        resolved.setdefault("face_warp_strength", 0.0)
        resolved.setdefault("mirror_reflection_strength", 0.0)
        resolved.setdefault("depth_strength", 0.0)
        resolved.setdefault("camera_strength", 0.0)
        resolved.setdefault("motion_effect_strength", 0.0)
        resolved.setdefault("mask_circle_radius", 0.0)
        resolved.setdefault("mask_ellipse_rx", 0.0)
        resolved.setdefault("mask_ellipse_ry", 0.0)
        resolved.setdefault("mask_polygon_radius", 0.0)
        resolved.setdefault("mask_polygon_sides", 0.0)
        resolved.setdefault("mask_bezier_strength", 0.0)
        resolved.setdefault("mask_animated_strength", 0.0)
        resolved.setdefault("mask_multi_radius", 0.0)
        resolved.setdefault("mask_feather_strength", 0.0)
        resolved.setdefault("mask_invert_strength", 0.0)
        resolved.setdefault("effect_pack_strength", 0.0)
        resolved.setdefault("mask_freehand_strength", 0.0)
        resolved.setdefault("mask_track_strength", 0.0)
        resolved.setdefault("mask_roto_strength", 0.0)
        resolved.setdefault("luma_key_strength", 0.0)
        resolved.setdefault("alpha_channel_strength", 0.0)
        resolved.setdefault("composite_multilayer_strength", 0.0)
        resolved.setdefault("precompose_strength", 0.0)
        resolved.setdefault("nested_composition_strength", 0.0)
        resolved.setdefault("layer_composite_strength", 0.0)
        resolved.setdefault("video_merge_strength", 0.0)
        resolved.setdefault("image_animation_strength", 0.0)
        resolved.setdefault("aces_pipeline", "off")
        resolved.setdefault("aces_strength", 1.0)
        resolved.setdefault("track_correction_strength", 0.0)
        resolved.setdefault("track_correction_radius", 0.25)
        resolved.setdefault("track_correction_x_start", 0.5)
        resolved.setdefault("track_correction_y_start", 0.5)
        resolved.setdefault("track_correction_x_end", 0.5)
        resolved.setdefault("track_correction_y_end", 0.5)
        resolved.setdefault("track_correction_start_ms", 0)
        resolved.setdefault("track_correction_end_ms", 1000)
        resolved.setdefault("camera_pan_strength", 0.0)
        resolved.setdefault("camera_tilt_strength", 0.0)
        resolved.setdefault("dolly_zoom_strength", 0.0)
        resolved.setdefault("hyperlapse_strength", 0.0)
        resolved.setdefault("motion_deblur_strength", 0.0)
        resolved.setdefault("lens_simulation_strength", 0.0)
        resolved.setdefault("camera_lens_profile", "standard_50")
    elif kind == "blur":
        resolved.setdefault("radius", 20.0 * intensity)
    elif kind == "rotation":
        resolved.setdefault(
            "angle_deg", 6.0 if intensity >= 0.5 else -6.0)
        resolved.setdefault("decay", 4.0)
    elif kind == "brightness_contrast":
        # intensity 0,5 = neutre ; 0 = sombre/plat, 1 = clair/contrasté.
        # Un champ explicite rend l'autre neutre (pas de surprise).
        explicit = bool({"brightness", "contrast"} & set(resolved))
        resolved.setdefault(
            "brightness",
            0.0 if explicit else 0.6 * (intensity - 0.5))
        resolved.setdefault(
            "contrast",
            0.0 if explicit else 0.8 * (intensity - 0.5))
    elif kind == "saturation":
        # intensity 0,5 = saturation 1 (neutre), 0 = niveaux de gris.
        resolved.setdefault("saturation_amount", 2.0 * intensity)
    elif kind == "crop":
        # Un bord explicite rend les autres bords nuls.
        explicit = any(k.startswith("crop_") for k in resolved)
        side = 0.0 if explicit else 0.25 * intensity
        for field_name in ("crop_left", "crop_top", "crop_right",
                           "crop_bottom"):
            resolved.setdefault(field_name, side)
    elif kind == "scale_position":
        # intensity 0,5 = échelle 1 centrée ; position ou paramètre
        # de transformation explicite seul = échelle 1 (pas de zoom
        # surprise, lot wave07).
        _transform_keys = {
            "pos_x", "pos_y", "anchor_x", "anchor_y", "pivot_x",
            "pivot_y", "transform_rotation_deg", "warp_mode",
            "warp_strength", "perspective_h", "perspective_v",
            "perspective_correct_h", "perspective_correct_v",
            "rotate_3d_x_deg", "rotate_3d_y_deg", "blend_mode",
            "blend_opacity", "pip_scale", "pip_corner",
            "pip_margin", "split_mode", "split_ratio"}
        resolved.setdefault(
            "scale_factor",
            1.0 if _transform_keys & set(resolved)
            else 0.5 + intensity)
        resolved.setdefault("pos_x", 0.0)
        resolved.setdefault("pos_y", 0.0)
        # Neutres wave07 : ancrage/pivot centrés, aucune déformation.
        for _k, _v in (
                ("anchor_x", 0.5), ("anchor_y", 0.5),
                ("pivot_x", 0.5), ("pivot_y", 0.5),
                ("transform_rotation_deg", 0.0),
                ("warp_mode", "off"), ("warp_strength", 0.0),
                ("perspective_h", 0.0), ("perspective_v", 0.0),
                ("perspective_correct_h", 0.0),
                ("perspective_correct_v", 0.0),
                ("rotate_3d_x_deg", 0.0),
                ("rotate_3d_y_deg", 0.0),
                ("blend_mode", "off"), ("blend_opacity", 1.0),
                ("pip_scale", 0.0), ("pip_corner", "bottom_right"),
                ("pip_margin", 0.03), ("split_mode", "off"),
                ("split_ratio", 0.5)):
            resolved.setdefault(_k, _v)
    elif kind == "opacity":
        resolved.setdefault("opacity_amount", intensity)
    elif kind == "chroma_key":
        resolved.setdefault("similarity", 0.1 + 0.4 * intensity)
        resolved.setdefault("blend", 0.1)
        resolved.setdefault("chroma_color", "green")
    elif kind == "audio_gain":
        # intensity 0,5 = 0 dB ; plage ±12 dB.
        resolved.setdefault("gain_db", 24.0 * (intensity - 0.5))
    elif kind == "audio_fade":
        # Un côté explicite rend l'autre nul.
        explicit = bool({"fade_in_ms", "fade_out_ms"} & set(resolved))
        fade_ms = 0 if explicit else int(round(1000.0 * intensity))
        resolved.setdefault("fade_in_ms", fade_ms)
        resolved.setdefault("fade_out_ms", fade_ms)
    elif kind == "loudness_normalize":
        # intensity 0,5 = -14 LUFS (défaut catalogue historique).
        resolved.setdefault("target_lufs", -20.0 + 12.0 * intensity)
    elif kind == "sharpen":
        # intensity 0,5 = amount 1 (unsharp luma franc).
        resolved.setdefault("sharpen_amount", 2.0 * intensity)
    elif kind == "vignette":
        resolved.setdefault("vignette_strength", intensity)
    elif kind == "stabilize_advanced":
        # intensity 0,5 = smoothing 10 (défaut vidstab).
        resolved.setdefault(
            "stabilize_smoothing", 20.0 * intensity)
        resolved.setdefault("stabilize_shakiness", 5.0)
        resolved.setdefault("stabilize_accuracy", 15.0)
        resolved.setdefault("stabilize_zoom_pct", 0.0)
        resolved.setdefault("stabilize_crop_mode", "black")
    elif kind in ("matte_person", "matte_object"):
        # Personne : similarité douce (cheveux/peaux), despill
        # fort au rendu. Objet : similarité serrée (bords nets).
        resolved.setdefault("matte_color", "green")
        resolved.setdefault(
            "matte_similarity",
            0.1 + 0.3 * intensity if kind == "matte_person"
            else 0.05 + 0.2 * intensity)
        resolved.setdefault("matte_blend", 0.1)
        resolved.setdefault("matte_feather", 0.0)
    elif kind == "element_3d":
        resolved.setdefault("element_shape", "cube")
        resolved.setdefault("element_size", 0.2 + 0.4 * intensity)
        resolved.setdefault("element_color", "#7C4DFF")
        resolved.setdefault("element_turns", 0.5)
        resolved.setdefault("element_x", 0.5)
        resolved.setdefault("element_y", 0.5)
    elif kind == "precompose":
        resolved.setdefault("group_opacity", intensity)
    elif kind == "layer_blend":
        resolved.setdefault("blend_mode", "screen")
        resolved.setdefault("blend_opacity", intensity)
    elif kind == "rolling_shutter_repair":
        # intensity 0,5 = inclinaison 24 px redressée ; en mode
        # estimation auto (z12), la passe rendu remplace ce 0 par
        # l'inclinaison mesurée (refus si non mesurable).
        resolved.setdefault("rs_estimate_auto", False)
        resolved.setdefault(
            "rs_skew_px",
            0.0 if resolved["rs_estimate_auto"]
            else 48.0 * intensity)
    elif kind == "lens_distortion_correct":
        # intensity 0,5 = k1 +0,15 (barillet modéré corrigé).
        resolved.setdefault("lens_k1", 0.3 * intensity)
        resolved.setdefault("lens_k2", 0.0)
        resolved.setdefault("lens_cx", 0.5)
        resolved.setdefault("lens_cy", 0.5)
    elif kind == "lens_profile_correct":
        resolved.setdefault("lens_profile", "smartphone_wide")
        resolved.setdefault("lens_profile_strength", 1.0)
    elif kind == "lens_defisheye":
        resolved.setdefault("fisheye_strength", intensity)
    elif kind == "subject_reposition":
        # Boîte sujet par défaut : centre du cadre, quart de
        # largeur ; zoom 1,5 recentre sans trop rogner. En mode
        # détection auto (z12), aucune boîte par défaut : la passe
        # rendu pose la boîte détectée (refus si rien de fiable).
        resolved.setdefault("subject_detect_auto", False)
        if not resolved["subject_detect_auto"]:
            resolved.setdefault("seed_x", 0.375)
            resolved.setdefault("seed_y", 0.375)
            resolved.setdefault("seed_w", 0.25)
            resolved.setdefault("seed_h", 0.25)
        resolved.setdefault("reposition_zoom", 1.5)
    elif kind == "depth_blur":
        # focus milieu, flou maximal à écart 0,5, sigma max
        # 16 x intensity (0,75 -> 12) sauf explicite.
        resolved.setdefault("depth_focus", 0.5)
        resolved.setdefault("depth_range", 0.5)
        resolved.setdefault("depth_max_sigma",
                            max(0.5, 16.0 * intensity))
    return resolved
# Alignés sur DEFAULT_TRANSITION_CATALOG (read_tools) / schéma MCP
# yourcut.transition_set : source fermée unique côté core.
TRANSITION_KINDS = frozenset({
    "cut", "crossfade", "fade_to_black", "fade_to_white", "dip_to_color",
    "wipe", "slide", "zoom"})
_DIRECTIONS = frozenset({"left", "right", "up", "down"})
_DIRECTIONAL_KINDS = frozenset({"wipe", "slide"})
# Couleur dip_to_color (décision Nlox D4b 2026-12-23) : hexadécimal
# strict #RRGGBB, normalisé en majuscules ; requise ssi dip_to_color,
# interdite sinon (même discipline que direction). Aucune couleur par
# défaut inventée : un bundle legacy sans couleur reste refusé au rendu.
TRANSITION_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Couleur dip_to_color (décision Nlox D4b 2026-12-23) : hexadécimal
# strict #RRGGBB, normalisé en majuscules ; requise ssi dip_to_color,
# interdite sinon (même discipline que direction). Aucune couleur par
# défaut inventée : un bundle legacy sans couleur reste refusé au rendu.
TRANSITION_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Propriétés keyframables et bornes de ``value`` (design intégration A
# §2.2) ; précision 3 décimales max (encodage milli côté plan).
KEYFRAME_VALUE_BOUNDS: Mapping[str, tuple[float, float]] = MappingProxyType({
    "opacity": (0.0, 1.0), "intensity": (0.0, 1.0), "scale": (0.01, 10.0),
    "x": (-2.0, 2.0), "y": (-2.0, 2.0), "rotation": (-360.0, 360.0),
    "gain_db": (-60.0, 12.0)})
_INTERPOLATIONS = frozenset({"linear", "hold", "bezier",
                             "ease_in", "ease_out", "ease_in_out"})
# Candidate 357 (vague 40) : masque circulaire animé, propriété
# ``mask`` de keyframe.set à valeur objet bornée (hors
# KEYFRAME_VALUE_BOUNDS, qui reste numérique). cx/cy = centre en
# fraction du canvas, radius/feather/expansion en fraction de
# min(W, H) ; mode constant sur la piste (un changement sauterait) ;
# champs inconnus refusés, en particulier ``path`` : le path
# arbitraire EffectCraft n'est pas branché ici et ne doit pas être
# ignoré en silence. Précision 3 décimales (encodage milli du plan).
KEYFRAME_MASK_PROPERTY = "mask"
_MASK_FIELDS = ("cx", "cy", "radius", "feather", "opacity", "expansion")
_MASK_BOUNDS = {
    "cx": (0.0, 1.0), "cy": (0.0, 1.0), "radius": (0.0, 0.75),
    "feather": (0.0, 0.5), "opacity": (0.0, 1.0),
    "expansion": (-0.25, 0.25)}
_MASK_DEFAULTS = {"feather": 0.0, "opacity": 1.0, "expansion": 0.0,
                  "mode": "add"}
_MASK_MODES = frozenset({"add", "subtract"})
_MASK_MAX_POINTS = 64


def parse_mask_value(value: Any) -> dict:
    """Valide/normalise une valeur masque, ou lève ``ValueError``.

    Forme normalisée : les 6 champs numériques (float, 3 décimales
    max) + ``mode``. Défauts feather=0, opacity=1, expansion=0,
    mode=add ; cx/cy/radius requis ; radius+expansion > 0,01
    (pas de masque dégénéré).
    """
    if not isinstance(value, Mapping):
        raise ValueError("valeur masque : objet requis")
    unknown = set(value) - set(_MASK_FIELDS) - {"mode"}
    if unknown:
        raise ValueError(
            f"valeur masque : champs inconnus {sorted(unknown)} "
            "(path arbitraire non branché, refusé pas ignoré)")
    out: dict = {}
    for field in _MASK_FIELDS:
        if field not in value:
            if field in _MASK_DEFAULTS:
                out[field] = _MASK_DEFAULTS[field]
                continue
            raise ValueError(f"valeur masque : {field} requis")
        raw = value[field]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) \
                or not math.isfinite(raw):
            raise ValueError(
                f"valeur masque : {field} nombre fini requis")
        raw = float(raw)
        if abs(raw * 1000 - round(raw * 1000)) > 1e-9:
            raise ValueError(
                f"valeur masque : {field} précision > 3 décimales "
                "interdite")
        lo, hi = _MASK_BOUNDS[field]
        ok = lo < raw <= hi if field == "radius" else lo <= raw <= hi
        if not ok:
            raise ValueError(
                f"valeur masque : {field}={raw} hors bornes "
                f"[{lo}, {hi}]")
        out[field] = round(raw, 3)
    if out["radius"] + out["expansion"] <= 0.01:
        raise ValueError(
            "valeur masque : radius+expansion <= 0.01 "
            "(masque dégénéré refusé)")
    mode = value.get("mode", _MASK_DEFAULTS["mode"])
    if mode not in _MASK_MODES:
        raise ValueError(f"valeur masque : mode {mode!r} inconnu")
    out["mode"] = mode
    return out


def mask_value_to_milli(value: Any) -> dict:
    """Valeur masque normalisée -> forme plan/bundle sans flottant."""
    parsed = parse_mask_value(value)
    encoded = {field: round(parsed[field] * 1000)
               for field in _MASK_FIELDS}
    encoded["mode"] = parsed["mode"]
    return encoded


def mask_value_from_milli(encoded: Any) -> dict:
    """Inverse de ``mask_value_to_milli`` ; forme illisible refusée."""
    if not isinstance(encoded, Mapping) \
            or set(encoded) != set(_MASK_FIELDS) | {"mode"}:
        raise ValueError("masque milli : champs exacts requis")
    value: dict = {}
    for field in _MASK_FIELDS:
        raw = encoded[field]
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"masque milli : {field} entier requis")
        value[field] = raw / 1000
    value["mode"] = encoded["mode"]
    return parse_mask_value(value)
# Propriétés réellement rendues localement (keyframe_render) ; les
# autres (intensity/gain_db) sont refusées dès keyframe.set (P0-5),
# pas découvertes au rendu. keyframe.remove reste permis (nettoyage
# d'un état legacy).
KEYFRAME_RENDERED_PROPERTIES = frozenset(
    {"opacity", "scale", "x", "y", "rotation", "color",
     KEYFRAME_MASK_PROPERTY})
# Candidate 356 (vague 40) : animation de couleur = teinte
# multiplicative animée (gains RGB interpolés, rendu local
# colorchannelmixer). Valeur "#RRGGBB" strict ou [R,G,B] entiers
# 0..255, normalisée "#RRGGBB" majuscules ; pas d'alpha, pas de
# nom, pas de hex court. Hors KEYFRAME_VALUE_BOUNDS (non numérique).
# Candidate 357 : masque circulaire, même exclusion (valeur objet).
KEYFRAME_COLOR_PROPERTY = "color"
KEYFRAME_PROPERTIES = frozenset(KEYFRAME_VALUE_BOUNDS) | {
    "color", KEYFRAME_MASK_PROPERTY}
_KEYFRAME_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def normalize_keyframe_color(value):
    """Couleur keyframe -> "#RRGGBB" majuscules, ou None si invalide."""
    if isinstance(value, str) and _KEYFRAME_COLOR_RE.match(value):
        return value.upper()
    if isinstance(value, (list, tuple)) and len(value) == 3 and all(
            isinstance(c, int) and not isinstance(c, bool)
            and 0 <= c <= 255 for c in value):
        return "#%02X%02X%02X" % tuple(value)
    return None
_TEXT_POSITIONS = frozenset({"center", "lower_third", "top"})
# Templates titres/lower-third validés (yourcut/templates/index.json) ;
# ni police, ni couleur, ni taille libres.
TEXT_TEMPLATES = frozenset({
    "title-royal-center", "title-royal-chapter", "lower-third-royal-glass",
    "lower-third-royal-pill", "outro-royal-cta", "outro-royal-credits"})
# Style sous-titres (vague 12, candidates matrice 580-582) : enums
# fermés seulement, aucune police/couleur libre (pas d'injection ASS).
# font_family = famille générique résolue en police réelle par le
# rendu/export ASS (jobs_render) ; couleurs nommées fermées ;
# background_color "none" = contour seul, sinon fond plein ASS.
CAPTION_FONT_FAMILIES = frozenset({"sans", "serif", "mono"})
CAPTION_COLORS = frozenset({
    "white", "black", "yellow", "cyan", "green", "red", "blue",
    "magenta"})
CAPTION_BACKGROUNDS = frozenset({"none", "black", "white"})
CAPTION_POSITIONS = frozenset({"bottom", "center", "top"})
# Presets fermés (L9) : mêmes noms que engines/captions STYLES ;
# le preset pose les défauts ASS, tout champ explicite écrase.
CAPTION_STYLE_PRESETS = frozenset({"shorts-quantum", "broadcast"})
CAPTION_STYLE_FIELDS = frozenset({
    "font_family", "font_size_px", "text_color", "background_color",
    "position", "max_lines", "rewrap", "style_preset",
    # Lot wave32 : langue (572), animation (577), dynamique mot
    # à mot (576), karaoké (579), compteurs de détection
    # orthographe/langue (425/586) portés dans le style bundle.
    "language", "caption_animation", "caption_dynamic",
    "caption_karaoke", "spell_issue_count",
    "linguistic_issue_count", "translation_unknown_count"})
CAPTION_ANIMATIONS = frozenset({"none", "fade", "pop", "rise"})
TEXT_LANGUAGES = frozenset({"fr", "en"})


# ---------------------------------------------------------------- erreurs
class OperationsError(Exception):
    """Erreur typée : ``code`` stable, jamais de chemin ni de stack exposés."""
    code = "operations_error"

    def __init__(self, message: str, **details: Any):
        super().__init__(message)
        self.message = message
        self.details = details


class OperationNotAllowed(OperationsError):
    code = "operation_not_allowed"


class OperationValidationError(OperationsError):
    code = "operation_validation_failed"


class OperationLimitExceeded(OperationValidationError):
    code = "operation_limit_exceeded"


class BatchFailed(OperationsError):
    """Échec sémantique pendant l'application ; lot intégralement annulé."""
    code = "batch_failed"


class BatchPanic(BatchFailed):
    """Exception inattendue d'un handler (panic simulé) ; rollback effectué."""
    code = "batch_panic"


class RevisionConflict(OperationsError):
    code = "revision_conflict"


class UndoUnavailable(OperationsError):
    code = "undo_unavailable"


class RedoUnavailable(OperationsError):
    code = "redo_unavailable"


class RedoAmbiguous(OperationsError):
    code = "redo_ambiguous"


class StateNotFound(OperationsError):
    code = "state_not_found"


# ------------------------------------------------------- catalogue typé
# Schéma par opération : champ -> type logique. Aucun champ libre, aucun
# chemin, aucun callable : les références sont des ids, jamais des chemins.
# Types : "id", "ms" (int >= 0), "duration_ms" (int > 0), "gain_db",
# "intensity" (0..1), "effect_kind", "text",
# "speed_part" (int 1..1000, numérateur/dénominateur de la vitesse
# rationnelle ; le ratio est borné [1/8, 8] et réduit par le pgcd).
# Lot wave2-x02 : pistes spéciales (122-125) et séquences (129-134).
SPECIAL_TRACK_KINDS = frozenset(
    {"effect", "adjustment", "mask", "composition"})
ADJUSTMENT_EFFECT_KINDS = frozenset({
    "brightness_contrast", "saturation", "color", "vignette"})
MASK_TRACK_SHAPES = frozenset({"circle"})

CATALOG: Mapping[str, Mapping[str, Any]] = MappingProxyType({
    "clip.add": {"required": {"clip_id": "id", "track_id": "id",
                              "asset_id": "id", "start_ms": "ms",
                              "duration_ms": "duration_ms"},
                 "optional": {"source_in_ms": "ms",
                              "source_duration_ms": "duration_ms",
                              "speed_num": "speed_part",
                              "speed_den": "speed_part",
                              # Placement explicite son-seul (P1-7) :
                              # verrou piste audio A1/A2… à l'état final.
                              "audio_only": "bool",
                              # Lot wave32 (599) : plan de coupe
                              # posé sur piste supérieure,
                              # cutaway_of = clip principal
                              # recouvert (audio conservé).
                              "clip_role": "clip_role",
                              "cutaway_of": "id",
                              # Lot wave09 précomposition (322/323) :
                              # groupe aplati avant compositing ;
                              # parent = groupe englobant (imbriqué).
                              "precomp_id": "id",
                              "precomp_parent_id": "id"}},
    # Vitesse constante rationnelle exacte ; durée timeline inchangée,
    # span source = duration_ms × speed (moteur de rendu local).
    "clip.set_speed": {"required": {"clip_id": "id",
                                    "speed_num": "speed_part",
                                    "speed_den": "speed_part"},
                       "optional": {}},
    "clip.split": {"required": {"clip_id": "id", "new_clip_id": "id",
                                "at_ms": "ms"}, "optional": {}},
    # clip.trim : start_ms/duration_ms déplacent les bords timeline
    # sans toucher la source (repositionnement) ; un trim de tête qui
    # doit avancer dans le média passe source_in_ms explicitement.
    # source_duration_ms (re)pose la borne média du clip, depuis le
    # probe de l'asset : l'allongement au-delà est alors refusé.
    "clip.trim": {"required": {"clip_id": "id"},
                  "optional": {"start_ms": "ms",
                               "duration_ms": "duration_ms",
                               "source_in_ms": "ms",
                               "source_duration_ms": "duration_ms"}},
    "clip.move": {"required": {"clip_id": "id", "track_id": "id",
                               "start_ms": "ms"}, "optional": {}},
    # Retire le clip du document (et ses effets) ; ne touche aucun média.
    "clip.remove": {"required": {"clip_id": "id"}, "optional": {}},
    # Lot wave32 : correction de tonalité (519, cents ou
    # fréquences détectée->cible x force) et synchronisation
    # musique (538, BPM source -> cible) portées par le clip,
    # rendues dans la chaîne audio (asetrate/atempo).
    "audio.set_gain": {"required": {"clip_id": "id", "gain_db": "gain_db"},
                       "optional": {
                           "pitch_cents": "pitch_cents",
                           "pitch_detected_hz": "hz",
                           "pitch_target_hz": "hz",
                           "pitch_strength": "intensity",
                           "music_bpm": "bpm",
                           "music_target_bpm": "bpm",
                           "music_offset_ms": "ms"}},
    # Style optionnel fermé (vague 12) : porté dans l'état, le
    # bundle, le burn-in ASS et l'export ASS ; absent = défauts
    # historiques inchangés.
    "caption.set": {"required": {"caption_id": "id", "start_ms": "ms",
                                 "end_ms": "ms", "text": "text"},
                    "optional": {"font_family": "caption_font",
                                 "font_size_px": "caption_font_size_px",
                                 "style_preset": "caption_style_preset",
                                 "text_color": "caption_color",
                                 "background_color":
                                     "caption_background",
                                 "position": "caption_position",
                                 "max_lines": "caption_max_lines",
                                 "rewrap": "bool",
                                 # Lot wave32 : traduction locale
                                 # dictionnaire (572, jamais
                                 # cloud), orthographe (425),
                                 # erreurs linguistiques (586),
                                 # dynamique/animé/karaoké
                                 # (576/577/579) rendus en ASS.
                                 "language": "text_language",
                                 "translate_from": "text_language",
                                 "translate_to": "text_language",
                                 "spellcheck_mode": "check_mode",
                                 "linguistic_mode": "check_mode",
                                 "caption_animation":
                                     "caption_animation",
                                 "caption_dynamic": "bool",
                                 "caption_karaoke": "bool"}},
    "caption.remove": {"required": {"caption_id": "id"}, "optional": {}},
    "effect.add": {"required": {"effect_id": "id", "clip_id": "id",
                                "effect_kind": "effect_kind",
                                "intensity": "intensity"},
                   "optional": {"preset": "effect_preset",
                                "amplitude_px": "amplitude_px",
                                "frequency_hz": "frequency_hz",
                                "decay": "decay", "seed": "seed",
                                "peak_pct": "peak_pct",
                                "speed_from": "speed_factor",
                                "speed_to": "speed_factor",
                                "speed_mid": "speed_factor",
                                "curve": "velocity_curve_kind",
                                "reframe_mode": "reframe_mode",
                                "bg_style": "bg_style",
                                "temperature": "signed_unit",
                                "tint": "signed_unit",
                                "gamma": "gamma",
                                "blur_sigma": "blur_sigma",
                                "focal_x": "focal", "focal_y": "focal",
                                # Lot B : paramètres fins des
                                # 9 effets rendus + blur/rotation/
                                # subject_track (bornes fines par
                                # kind dans EFFECT_PARAM_SPECS).
                                "radius": "blur_radius",
                                "angle_deg": "angle_deg",
                                "seed_x": "focal", "seed_y": "focal",
                                "seed_w": "focal", "seed_h": "focal",
                                "brightness": "signed_unit",
                                "contrast": "signed_unit",
                                "saturation_amount": "saturation_amount",
                                "crop_left": "focal",
                                "crop_top": "focal",
                                "crop_right": "focal",
                                "crop_bottom": "focal",
                                "scale_factor": "scale_factor",
                                "pos_x": "signed_unit",
                                "pos_y": "signed_unit",
                                # Lot wave07 : transformation
                                # 209/210/213/214/215/217/219/220/221.
                                "anchor_x": "focal",
                                "anchor_y": "focal",
                                "pivot_x": "focal",
                                "pivot_y": "focal",
                                "transform_rotation_deg":
                                    "transform_angle_deg",
                                "warp_mode": "warp_mode",
                                "warp_strength": "intensity",
                                "perspective_h": "signed_unit",
                                "perspective_v": "signed_unit",
                                "perspective_correct_h":
                                    "signed_unit",
                                "perspective_correct_v":
                                    "signed_unit",
                                "rotate_3d_x_deg":
                                    "transform_angle_deg",
                                "rotate_3d_y_deg":
                                    "transform_angle_deg",
                                "blend_mode": "blend_mode",
                                "blend_opacity": "intensity",
                                "pip_scale": "focal",
                                "pip_corner": "pip_corner",
                                "pip_margin": "focal",
                                "split_mode": "split_mode",
                                "split_ratio": "focal",
                                # 686 lot wave44 stabilisation.
                                "stabilize_smoothing":
                                    "stabilize_smoothing",
                                "stabilize_shakiness":
                                    "stabilize_shakiness",
                                "stabilize_accuracy":
                                    "stabilize_accuracy",
                                "stabilize_zoom_pct":
                                    "stabilize_zoom_pct",
                                "stabilize_crop_mode":
                                    "stabilize_crop_mode",
                                "opacity_amount": "intensity",
                                "similarity": "intensity",
                                "blend": "intensity",
                                "chroma_color": "chroma_color",
                                "gain_db": "gain_db",
                                "fade_in_ms": "ms",
                                "fade_out_ms": "ms",
                                "target_lufs": "target_lufs",
                                # Vague 12 : netteté/vignettage.
                                "sharpen_amount": "sharpen_amount",
                                "vignette_strength": "intensity",
                                # Vague 15 : vibrance + tons.
                                "vibrance": "signed_unit",
                                "shadows": "signed_unit",
                                "midtones": "signed_unit",
                                "highlights": "signed_unit",
                                "wheel_shadows_red": "signed_unit",
                                "wheel_shadows_green": "signed_unit",
                                "wheel_shadows_blue": "signed_unit",
                                "wheel_midtones_red": "signed_unit",
                                "wheel_midtones_green": "signed_unit",
                                "wheel_midtones_blue": "signed_unit",
                                "wheel_highlights_red": "signed_unit",
                                "wheel_highlights_green": "signed_unit",
                                "wheel_highlights_blue": "signed_unit",
                                "selective_range": "selective_range",
                                "selective_cyan": "signed_unit",
                                "selective_magenta": "signed_unit",
                                "selective_yellow": "signed_unit",
                                "selective_black": "signed_unit",
                                "hsl_range": "hsl_range",
                                "hsl_hue_shift": "signed_unit",
                                "hsl_saturation_shift": "signed_unit",
                                "hsl_intensity_shift": "signed_unit",
                                "isolate_range": "hsl_range",
                                "luma_min": "focal",
                                "luma_max": "focal",
                                "luma_shift": "signed_unit",
                                "skin_strength": "intensity",
                                "skin_warmth": "signed_unit",
                                "chroma_denoise": "intensity",
                                "temporal_denoise": "intensity",
                                "selective_sharpen": "intensity",
                                "sharpen_range": "hsl_range",
                                "tone_map": "tone_map",
                                "tone_map_strength": "intensity",
                                "color_mask_mode": "color_mask_mode",
                                "color_mask_range": "hsl_range",
                                "color_space_convert":
                                    "color_space_convert",
                                "hdr_delivery": "hdr_delivery",
                                "sdr_delivery": "sdr_delivery",
                                "film_look": "film_look",
                                "film_grain_strength": "intensity",
                                "film_grain_mode": "film_grain_mode",
                                "film_flicker_strength": "intensity",
                                "light_leak_strength": "intensity",
                                "light_leak_side":
                                    "light_leak_side",
                                "halation_strength": "intensity",
                                "bloom_strength": "intensity",
                                "distortion_strength":
                                    "signed_unit",
                                "chromatic_aberration_strength":
                                    "intensity",
                                "effect_glow_strength": "intensity",
                                "pixelate_strength": "intensity",
                                "mosaic_strength": "intensity",
                                "directional_blur_strength":
                                    "intensity",
                                "directional_blur_angle_deg":
                                    "directional_angle_deg",
                                "radial_blur_strength": "intensity",
                                "video_denoise_strength":
                                    "intensity",
                                "digital_noise_strength":
                                    "intensity",
                                "motion_blur_strength":
                                    "intensity",
                                "lens_flare_strength":
                                    "intensity",
                                "glitch_strength": "intensity",
                                "vhs_strength": "intensity",
                                "visual_echo_strength":
                                    "intensity",
                                "light_effects_strength":
                                    "intensity",
                                "particles_strength": "intensity",
                                "sparks_strength": "intensity",
                                "rain_strength": "intensity",
                                "snow_strength": "intensity",
                                "smoke_strength": "intensity",
                                "fire_strength": "intensity",
                                "fog_strength": "intensity",
                                "lightning_strength":
                                    "intensity",
                                "ripples_strength": "intensity",
                                "liquid_strength":
                                    "intensity",
                                "retro_strength": "intensity",
                                "face_warp_strength":
                                    "intensity",
                                "mirror_reflection_strength":
                                    "intensity",
                                "depth_strength": "intensity",
                                "camera_strength": "intensity",
                                "motion_effect_strength":
                                    "intensity",
                                "mask_circle_radius": "intensity",
                                "mask_ellipse_rx": "intensity",
                                "mask_ellipse_ry": "intensity",
                                "mask_polygon_radius":
                                    "intensity",
                                "mask_polygon_sides":
                                    "intensity",
                                "mask_bezier_strength":
                                    "intensity",
                                "mask_animated_strength":
                                    "intensity",
                                "mask_multi_radius": "intensity",
                                "mask_feather_strength":
                                    "intensity",
                                "mask_invert_strength":
                                    "intensity",
                                "effect_pack_strength": "intensity",
                                "mask_freehand_strength": "intensity",
                                "mask_track_strength": "intensity",
                                "mask_roto_strength": "intensity",
                                "luma_key_strength": "intensity",
                                "alpha_channel_strength": "intensity",
                                "composite_multilayer_strength": "intensity",
                                "precompose_strength": "intensity",
                                "nested_composition_strength": "intensity",
                                "layer_composite_strength": "intensity",
                                "video_merge_strength": "intensity",
                                "image_animation_strength": "intensity",
                                # Lot wave32 couleur 450/460/462.
                                "color_nodes": "color_nodes",
                                "aces_pipeline": "aces_pipeline",
                                "aces_strength": "intensity",
                                "custom_space": "custom_space",
                                "track_correction_strength": "intensity",
                                "track_correction_radius": "focal",
                                "track_correction_x_start": "focal",
                                "track_correction_y_start": "focal",
                                "track_correction_x_end": "focal",
                                "track_correction_y_end": "focal",
                                "track_correction_start_ms": "ms",
                                "track_correction_end_ms": "ms",
                                # Lot Caméra 680-690.
                                "camera_pan_strength": "signed_unit",
                                "camera_tilt_strength": "signed_unit",
                                "dolly_zoom_strength": "intensity",
                                "hyperlapse_strength": "intensity",
                                "motion_deblur_strength": "intensity",
                                "lens_simulation_strength":
                                    "intensity",
                                "camera_lens_profile":
                                    "camera_lens_profile",
                                # Vague 36 : ordre d'empilement
                                # (0..999, absent = 500 au tri)
                                # et activation individuelle.
                                "effect_order": "effect_order",
                                "effect_enabled": "bool",
                                # 339 shape_morph (option B).
                                "shape_path_from": "shape_path",
                                "shape_path_to": "shape_path",
                                "shape_fill": "shape_fill",
                                "shape_easing": "shape_easing",
                                "shape_opacity": "intensity",
                                # Lot wave09 compositing.
                                "matte_color": "chroma_color",
                                "matte_similarity": "intensity",
                                "matte_blend": "intensity",
                                "matte_feather": "intensity",
                                "element_shape": "element_shape",
                                "element_size": "intensity",
                                "element_color": "shape_fill",
                                "element_turns": "element_turns",
                                "element_x": "focal",
                                "element_y": "focal",
                                "group_opacity": "intensity",
                                "blend_mode": "blend_mode",
                                "blend_opacity": "intensity",
                                # Lot wave2 x04 optique/sujet.
                                "rs_skew_px": "rs_skew_px",
                                "lens_k1": "signed_unit",
                                "lens_k2": "signed_unit",
                                "lens_cx": "focal",
                                "lens_cy": "focal",
                                "lens_profile": "lens_profile",
                                "lens_profile_strength": "intensity",
                                "fisheye_strength": "intensity",
                                "reposition_zoom":
                                    "reposition_zoom",
                                # Lot wave2 z12 243/224/232.
                                "depth_asset_id": "id",
                                "depth_focus": "focal",
                                "depth_range": "depth_range",
                                "depth_max_sigma":
                                    "depth_max_sigma",
                                "rs_estimate_auto": "bool",
                                "subject_detect_auto": "bool"}},
    # Vague 36 : ordre/activation/préréglages d'effets, posables
    # via timeline_apply_operations (registre 85 gelé).
    # effect.reorder/set_enabled modifient un effet existant ;
    # effect.preset_save copie kind/intensity/params/order/
    # enabled d'un effet dans la section effect_presets du
    # projet ; effect.preset_apply crée un effet depuis un
    # préréglage (plusieurs applies dans un lot = application
    # multi-clips atomique).
    "effect.reorder": {"required": {"effect_id": "id",
                                    "clip_id": "id",
                                    "effect_order": "effect_order"},
                       "optional": {}},
    "effect.set_enabled": {"required": {"effect_id": "id",
                                        "clip_id": "id",
                                        "effect_enabled": "bool"},
                           "optional": {}},
    "effect.preset_save": {"required": {"preset_id": "id",
                                        "effect_id": "id"},
                           "optional": {}},
    "effect.preset_apply": {"required": {"preset_id": "id",
                                         "effect_id": "id",
                                         "clip_id": "id"},
                            "optional": {}},
    "effect.remove": {"required": {"effect_id": "id"}, "optional": {}},
    # Transition entre deux clips adjacents de la même piste ;
    # direction requise ssi wipe/slide, interdite sinon ; cut => 0 ms ;
    # color (#RRGGBB) requise ssi dip_to_color, interdite sinon.
    "transition.set": {"required": {"transition_id": "id",
                                    "from_clip_id": "id",
                                    "to_clip_id": "id",
                                    "transition_kind": "transition_kind",
                                    "duration_ms": "ms"},
                       "optional": {"direction": "direction",
                                    "color": "transition_color"}},
    "transition.remove": {"required": {"transition_id": "id"},
                          "optional": {}},
    # Titre / texte à l'écran (upsert comme caption.set) ; template et
    # position en enums fermés, aucun style libre.
    "text.set": {"required": {"text_id": "id", "track_id": "id",
                              "start_ms": "ms", "end_ms": "ms",
                              "text": "text"},
                 "optional": {"template_id": "template_id",
                              "position": "position",
                              # Texte mot par mot translucide
                              # (P2-11), opt-in seulement :
                              # sélecteur 0->100 % en
                              # reveal_frames images (défaut 20),
                              # opacity du mot révélé.
                              # reveal="pop" : titre pop sans
                              # fondu, apparition instantanée,
                              # échelle pop_scale -> overshoot
                              # -> 1 en pop_frames images.
                              "reveal": "reveal",
                              "reveal_frames": "frames",
                              "opacity": "intensity",
                              "pop_frames": "frames",
                              "pop_scale": "pop_scale",
                              "pop_overshoot": "pop_overshoot",
                              "pop_easing": "pop_easing",
                              # Vague 26 : style de texte borné
                              # (espacement lettres 0..40 px,
                              # alignement/couleur enums fermés,
                              # contour/ombre 0..12 px, halo
                              # 0..1 ; rendu ASS par titre,
                              # aucune couleur/style libre).
                              "letter_spacing_px": "letter_spacing_px",
                              "text_align": "text_align",
                              "text_color": "text_color",
                              "stroke_width_px": "stroke_width_px",
                              "shadow_depth_px": "shadow_depth_px",
                              "glow_strength": "intensity",
                              # Vague 27 : police/taille/graisse
                              # bornées (famille enum fermé
                              # sans/serif/mono, taille 12..160 px,
                              # graisse normal/bold ; rendu ASS).
                              "font_family": "font_family",
                              "font_size_px": "font_size_px",
                              "font_weight": "font_weight",
                              # Vague 28 : espacement des lignes
                              # 0..80 px, dégradé de texte en
                              # enum fermé, reflet 0..1 (rendu
                              # ASS ; combinaisons avec
                              # word_by_word refusées).
                              "line_spacing_px": "line_spacing_px",
                              "text_gradient": "text_gradient",
                              "reflection_strength": "intensity",
                              # Lot wave32 : traduction des
                              # titres (424, dictionnaire local)
                              # + orthographe (425).
                              "language": "text_language",
                              "translate_from": "text_language",
                              "translate_to": "text_language",
                              "spellcheck_mode": "check_mode"}},
    "text.remove": {"required": {"text_id": "id"}, "optional": {}},
    # Image-clé sur une propriété d'effet, at_ms relatif au début du
    # clip ; upsert par (effect_id, property, at_ms).
    "keyframe.set": {"required": {"effect_id": "id", "clip_id": "id",
                                  "property": "keyframe_property",
                                  "at_ms": "ms",
                                  "value": "keyframe_value"},
                     "optional": {"interpolation": "interpolation"}},
    "keyframe.remove": {"required": {"effect_id": "id", "clip_id": "id",
                                     "property": "keyframe_property",
                                     "at_ms": "ms"}, "optional": {}},
    # Lot timeline ops (2026-12-27, matrice 126/150/152-157/
    # 168-173/187/196/197/199) : nouvelles opérations du même
    # outil timeline_apply_operations, aucun nouvel outil MCP.
    # Consommateurs réels : garde piste verrouillée, rendu
    # (piste désactivée/masquée exclue, lecture inversée
    # reverse/areverse), aimantation clip.move/add/duplicate,
    # déplacement groupé de la sélection, boucle sur le
    # déplacement de la tête de lecture, snap sur marqueurs.
    "clip.duplicate": {"required": {"clip_id": "id",
                                   "new_clip_id": "id"},
                       "optional": {"start_ms": "ms",
                                    "track_id": "id"}},
    "clip.set_reverse": {"required": {"clip_id": "id",
                                     "reversed": "bool"},
                         "optional": {}},
    "clip.link": {"required": {"clip_id": "id",
                               "other_clip_id": "id"},
                  "optional": {}},
    "clip.unlink": {"required": {"clip_id": "id"}, "optional": {}},
    "clip.synchronize": {"required": {"clip_id": "id",
                                      "reference_clip_id": "id"},
                         "optional": {"offset_ms": "signed_ms"}},
    "clip.snap": {"required": {"clip_id": "id"},
                  "optional": {"threshold_ms": "snap_threshold_ms"}},
    "timeline.close_gaps": {"required": {},
                            "optional": {"track_id": "id"}},
    "timeline.set_magnetic": {
        "required": {"enabled": "bool"},
        "optional": {"threshold_ms": "snap_threshold_ms"}},
    "track.set_state": {"required": {"track_id": "id"},
                        "optional": {"locked": "bool",
                                     "enabled": "bool",
                                     "hidden": "bool"}},
    "marker.set": {"required": {"marker_id": "id", "at_ms": "ms"},
                   "optional": {"color": "marker_color",
                                "kind": "marker_kind",
                                "comment": "text"}},
    "marker.remove": {"required": {"marker_id": "id"},
                      "optional": {}},
    "timeline.set_in_out": {"required": {"in_ms": "ms",
                                         "out_ms": "ms"},
                            "optional": {}},
    "timeline.set_playhead": {"required": {"at_ms": "ms"},
                              "optional": {}},
    "timeline.step_playhead": {"required": {"delta_ms": "signed_ms"},
                               "optional": {}},
    "timeline.set_loop": {"required": {"enabled": "bool"},
                          "optional": {"in_ms": "ms",
                                       "out_ms": "ms"}},
    "timeline.select": {"required": {"clip_id": "id",
                                     "selected": "bool"},
                        "optional": {}},
    "timeline.move_selected": {"required": {"delta_ms": "signed_ms"},
                               "optional": {}},
    # Lot wave2-x02 (122-125, 129-134) : pistes spéciales posées
    # sur une plage, consommées au rendu sur les clips recouverts ;
    # séquences du projet (réglages propres, imbrication anti-cycle,
    # aplatissement) ; drop = pose snap grille anti-chevauchement.
    "effect_track.add": {
        "required": {"track_id": "id", "effect_kind": "effect_kind",
                     "intensity": "intensity", "start_ms": "ms",
                     "duration_ms": "duration_ms"},
        "optional": {"target_track_id": "id"}},
    "adjustment_track.add": {
        "required": {"track_id": "id", "effect_kind": "effect_kind",
                     "intensity": "intensity", "start_ms": "ms",
                     "duration_ms": "duration_ms"},
        "optional": {"target_track_id": "id"}},
    "mask_track.set": {
        "required": {"track_id": "id", "target_track_id": "id",
                     "start_ms": "ms", "duration_ms": "duration_ms",
                     "shape": "mask_shape", "radius": "intensity",
                     "strength": "intensity"},
        "optional": {}},
    "composition_track.set": {
        "required": {"track_id": "id", "target_track_id": "id",
                     "start_ms": "ms", "duration_ms": "duration_ms",
                     "opacity": "intensity"},
        "optional": {}},
    "sequence.create": {
        "required": {"sequence_id": "id", "width": "dimension",
                     "height": "dimension", "fps_num": "fps_part",
                     "fps_den": "fps_part"},
        "optional": {}},
    "sequence.set_settings": {
        "required": {"sequence_id": "id"},
        "optional": {"width": "dimension", "height": "dimension",
                     "fps_num": "fps_part", "fps_den": "fps_part"}},
    "sequence.add_clip": {
        "required": {"sequence_id": "id", "clip_id": "id",
                     "track_id": "id", "start_ms": "ms",
                     "duration_ms": "duration_ms"},
        "optional": {"asset_id": "id",
                     "nested_sequence_id": "id"}},
    "sequence.nest": {
        "required": {"clip_id": "id", "sequence_id": "id",
                     "track_id": "id", "start_ms": "ms",
                     "duration_ms": "duration_ms"},
        "optional": {}},
    "timeline.flatten_nested": {"required": {}, "optional": {}},
    "timeline.drop_place": {
        "required": {"clip_id": "id", "asset_id": "id",
                     "track_id": "id", "start_ms": "ms",
                     "duration_ms": "duration_ms"},
        "optional": {"snap_ms": "snap_threshold_ms"}},
})


def _check_value(kind: str, name: str, value: Any, logical: str) -> Any:
    def bad(why: str) -> OperationValidationError:
        return OperationValidationError(
            f"{kind}.{name}: {why}", kind=kind, field=name)

    if logical == "id":
        if not isinstance(value, str) or not _ID_RE.match(value):
            raise bad("identifiant invalide (pas de chemin, pas d'espace)")
        return value
    if logical in ("ms", "duration_ms"):
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        lo = 1 if logical == "duration_ms" else 0
        if not lo <= value <= _MAX_MS:
            raise bad(f"hors bornes [{lo}, {_MAX_MS}]")
        return value
    if logical == "speed_part":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not 1 <= value <= 1000:
            raise bad("hors bornes [1, 1000]")
        return value
    if logical in ("gain_db", "intensity"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("nombre attendu")
        value = float(value)
        if not math.isfinite(value):
            raise bad("nombre non fini")
        lo, hi = (-60.0, 12.0) if logical == "gain_db" else (0.0, 1.0)
        if not lo <= value <= hi:
            raise bad(f"hors bornes [{lo}, {hi}]")
        return value
    if logical == "effect_kind":
        if value not in _EFFECT_KINDS:
            if value in ("lut", "lut_apply", "color_lut"):
                # Refus honnête guidé (vague2 agent-09) : aucune LUT
                # attachée à un clip n'est rendue par la timeline ;
                # le parcours réel est l'artefact yourcut.lut_apply
                # (asset .cube du bundle -> MP4/PNG), à réimporter.
                raise bad(
                    "LUT timeline non rendue : pas d'effet 'lut' "
                    "posable ; utiliser yourcut.lut_apply (artefact "
                    "MP4/PNG depuis un asset .cube du bundle, "
                    "intensity 0..1) puis réimporter l'artefact, ou "
                    "l'effet 'color' pour un étalonnage timeline")
            raise bad(f"effet inconnu, autorisés: {sorted(_EFFECT_KINDS)}")
        return value
    if logical == "frames":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not 1 <= value <= 120:
            raise bad("hors bornes [1, 120]")
        return value
    if logical == "transition_color":
        if not isinstance(value, str) \
                or not TRANSITION_COLOR_RE.match(value):
            raise bad("couleur #RRGGBB requise (hexadécimal strict)")
        return value.upper()
    if logical in ("transition_kind", "direction", "keyframe_property",
                   "interpolation", "position", "template_id",
                   "reveal"):
        allowed = {"transition_kind": TRANSITION_KINDS,
                   "direction": _DIRECTIONS,
                   "keyframe_property": KEYFRAME_PROPERTIES,
                   "interpolation": _INTERPOLATIONS,
                   "position": _TEXT_POSITIONS,
                   "template_id": TEXT_TEMPLATES,
                   "reveal": frozenset({"word_by_word", "pop"})}[logical]
        if value not in allowed:
            raise bad(f"valeur inconnue, autorisées: {sorted(allowed)}")
        return value
    if logical == "keyframe_value":
        # Candidates 356+357 : couleur et objet masque acceptés ici,
        # croisés avec la propriété dans Operation.__post_init__
        # (un nombre sur color/mask, une couleur ou un objet sur une
        # propriété numérique y sont refusés).
        if isinstance(value, Mapping):
            try:
                return parse_mask_value(value)
            except ValueError as exc:
                raise bad(str(exc)) from None
        color = normalize_keyframe_color(value)
        if color is not None:
            return color
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("nombre, couleur #RRGGBB/[R,G,B] ou objet masque attendu")
        value = float(value)
        if not math.isfinite(value):
            raise bad("nombre non fini")
        # 3 décimales max : la valeur doit être exacte en milli-unités
        # (encodage de plan sans flottant), jamais arrondie en silence.
        if abs(value * 1000 - round(value * 1000)) > 1e-9:
            raise bad("précision > 3 décimales interdite")
        return round(value, 3)
    if logical == "effect_order":
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 0 <= value <= 999:
            raise bad("entier hors bornes [0, 999]")
        return value
    if logical == "bool":
        if not isinstance(value, bool):
            raise bad("booléen requis")
        return value
    if logical in ("amplitude_px", "frequency_hz", "decay", "peak_pct",
                   "speed_factor", "blur_sigma", "focal",
                   "pop_scale", "pop_overshoot",
                   "blur_radius", "angle_deg",
                   "directional_angle_deg", "signed_unit",
                   "transform_angle_deg",
                   "stabilize_smoothing", "stabilize_shakiness",
                   "stabilize_accuracy", "stabilize_zoom_pct",
                   "saturation_amount", "scale_factor", "target_lufs",
                   "gamma", "sharpen_amount", "element_turns",
                   "rs_skew_px", "reposition_zoom",
                   "depth_range", "depth_max_sigma"):
        bounds = {"amplitude_px": (0.5, 120.0),
                  "frequency_hz": (1.0, 30.0), "decay": (0.0, 30.0),
                  "peak_pct": (0.5, 150.0),
                  "speed_factor": (0.125, 4.0),
                  "blur_sigma": (1.0, 100.0), "focal": (0.0, 1.0),
                  "pop_scale": (0.1, 2.0),
                  "pop_overshoot": (0.0, 0.5),
                  "blur_radius": (0.0, 50.0),
                  "angle_deg": (-15.0, 15.0),
                  "directional_angle_deg": (0.0, 90.0),
                  "transform_angle_deg": (-180.0, 180.0),
                  "stabilize_smoothing": (0.0, 100.0),
                  "stabilize_shakiness": (1.0, 10.0),
                  "stabilize_accuracy": (1.0, 15.0),
                  "stabilize_zoom_pct": (-10.0, 20.0),
                  "signed_unit": (-1.0, 1.0),
                  "saturation_amount": (0.0, 3.0),
                  "scale_factor": (0.05, 4.0),
                  "gamma": (0.1, 3.0),
                  "sharpen_amount": (0.0, 2.0),
                  "element_turns": (0.0, 4.0),
                  "rs_skew_px": (-64.0, 64.0),
                  "reposition_zoom": (1.0, 3.0),
                  "depth_range": (0.05, 1.0),
                  "depth_max_sigma": (0.5, 30.0),
                  "target_lufs": (-40.0, -6.0)}[logical]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise bad("nombre attendu")
        value = float(value)
        if not math.isfinite(value) or not bounds[0] <= value <= bounds[1]:
            raise bad(f"hors bornes [{bounds[0]}, {bounds[1]}]")
        return value
    if logical == "seed":
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 0 <= value <= 999999:
            raise bad("entier hors bornes [0, 999999]")
        return value
    if logical in ("letter_spacing_px", "stroke_width_px",
                   "shadow_depth_px", "line_spacing_px"):
        hi = {"letter_spacing_px": 40,
              "line_spacing_px": 80}.get(logical, 12)
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 0 <= value <= hi:
            raise bad(f"entier hors bornes [0, {hi}]")
        return value
    if logical == "font_size_px":
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 12 <= value <= 160:
            raise bad("entier hors bornes [12, 160]")
        return value
    if logical == "caption_max_lines":
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 1 <= value <= 4:
            raise bad("entier hors bornes [1, 4]")
        return value
    if logical == "caption_font_size_px":
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 12 <= value <= 200:
            raise bad("entier hors bornes [12, 200]")
        return value
    if logical in ("effect_preset", "velocity_curve_kind",
                   "reframe_mode", "pop_easing", "chroma_color",
                   "selective_range", "hsl_range",
                   "tone_map", "color_mask_mode",
                   "color_space_convert", "hdr_delivery",
                   "sdr_delivery", "film_look", "film_grain_mode",
                   "light_leak_side", "camera_lens_profile",
                   "text_align", "text_color",
                   "font_family", "font_weight", "text_gradient",
                   "bg_style", "warp_mode", "blend_mode",
                   "pip_corner", "split_mode",
                   "stabilize_crop_mode",
                   "caption_font", "caption_color",
                   "caption_background", "caption_position",
                   "caption_style_preset",
                   # Lot wave09 compositing.
                   "element_shape", "blend_mode",
                   # Lot wave2 x04.
                   "lens_profile"):
        allowed = {"effect_preset": frozenset(EFFECT_PRESETS),
                   "caption_font": CAPTION_FONT_FAMILIES,
                   "caption_color": CAPTION_COLORS,
                   "caption_background": CAPTION_BACKGROUNDS,
                   "caption_position": CAPTION_POSITIONS,
                   "caption_style_preset": CAPTION_STYLE_PRESETS,
                   "velocity_curve_kind": frozenset(
                       {"linear", "u", "ease_in", "ease_out",
                        "ease_in_out"}),
                   "pop_easing": frozenset(
                       {"linear", "ease_in", "ease_out",
                        "ease_in_out"}),
                   "chroma_color": frozenset({"green", "blue", "magenta"}),
                   "selective_range": frozenset({
                       "reds", "yellows", "greens", "cyans", "blues",
                       "magentas", "whites", "neutrals", "blacks"}),
                   "hsl_range": frozenset({
                       "reds", "yellows", "greens", "cyans", "blues",
                       "magentas"}),
                   "tone_map": frozenset({
                       "reinhard", "hable", "mobius"}),
                   "color_mask_mode": frozenset({
                       "off", "white_black", "color_gray"}),
                   "color_space_convert": frozenset({
                       "off", "bt601_to_bt709", "bt709_to_bt2020",
                       "bt2020_to_bt709"}),
                   "hdr_delivery": frozenset({"off", "pq", "hlg"}),
                   "sdr_delivery": frozenset({
                       "off", "from_pq", "from_hlg"}),
                   "film_look": frozenset({
                       "off", "warm_stock", "cool_stock",
                       "noir_stock"}),
                   "film_grain_mode": frozenset({"mono", "color"}),
                   "light_leak_side": frozenset({
                       "left", "right", "top"}),
                   "camera_lens_profile": frozenset({
                       "wide_24", "standard_50", "tele_135",
                       "anamorphic"}),
                   "text_align": frozenset({
                       "left", "center", "right"}),
                   "text_color": frozenset({
                       "white", "royal_blue", "yellow", "red",
                       "black"}),
                   "font_family": CAPTION_FONT_FAMILIES,
                   "font_weight": frozenset({"normal", "bold"}),
                   "text_gradient": frozenset({
                       "off", "royal_violet", "sunset", "gold"}),
                   "reframe_mode": frozenset({"fill", "blur_fill"}),
                   "bg_style": frozenset({"cover", "mirror"}),
                   "warp_mode": frozenset({
                       "off", "twirl", "wave", "lens", "bulge"}),
                   # Union wave07 (scale_position) + wave09
                   # (layer_blend) ; le spec par kind reste strict.
                   "blend_mode": frozenset({
                       "off", "normal", "multiply", "screen",
                       "overlay", "softlight", "darken", "lighten",
                       "difference", "exclusion", "add", "addition",
                       "subtract"}),
                   "pip_corner": frozenset({
                       "top_left", "top_right", "bottom_left",
                       "bottom_right"}),
                   "split_mode": frozenset({
                       "off", "vertical", "horizontal"}),
                   "stabilize_crop_mode": frozenset({
                       "black", "keep"}),
                   "element_shape": frozenset(
                       {"cube", "pyramid"}),
                   "lens_profile": frozenset(
                       {"wide_action", "smartphone_wide",
                        "standard_zoom_wide",
                        "tele_mild"})}[logical]
        if value not in allowed:
            raise bad(f"valeur inconnue, autorisées: {sorted(allowed)}")
        return value
    if logical == "shape_path":
        try:
            _parse_shape_path(value)
        except ValueError as exc:
            raise bad(str(exc)) from None
        return value
    if logical == "shape_fill":
        try:
            return _validate_shape_fill(value)
        except ValueError as exc:
            raise bad(str(exc)) from None
    if logical == "shape_easing":
        if value not in _SHAPE_EASINGS:
            raise bad(f"easing inconnu, autorisés: "
                      f"{sorted(_SHAPE_EASINGS)} (jamais linéaire)")
        return value
    # Lot wave32 : types logiques fermés.
    if logical in ("text_language", "check_mode",
                   "caption_animation", "clip_role",
                   "aces_pipeline"):
        allowed = {
            "text_language": TEXT_LANGUAGES,
            "check_mode": frozenset({"report", "fix"}),
            "caption_animation": CAPTION_ANIMATIONS,
            "clip_role": frozenset({"normal", "cutaway"}),
            "aces_pipeline": frozenset(
                {"off", "aces_filmic", "aces_cg"})}[logical]
        if value not in allowed:
            raise bad(f"valeur inconnue, autorisées: {sorted(allowed)}")
        return value
    if logical == "pitch_cents":
        if isinstance(value, bool) or not isinstance(value, int) \
                or not -1200 <= value <= 1200:
            raise bad("entier hors bornes [-1200, 1200] cents")
        return value
    if logical in ("hz", "bpm"):
        lo, hi = (20.0, 20000.0) if logical == "hz" else (40.0, 240.0)
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or not lo <= value <= hi:
            raise bad(f"nombre hors bornes [{lo}, {hi}]")
        return float(value)
    if logical in ("color_nodes", "custom_space"):
        try:
            if logical == "color_nodes":
                _wave32.parse_color_nodes(value)
            else:
                _wave32.parse_custom_space(value)
        except ValueError as exc:
            raise bad(str(exc)) from None
        return value
    if logical == "signed_ms":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not -_MAX_MS <= value <= _MAX_MS:
            raise bad(f"hors bornes [{-_MAX_MS}, {_MAX_MS}]")
        return value
    if logical == "snap_threshold_ms":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not 1 <= value <= 5000:
            raise bad("hors bornes [1, 5000]")
        return value
    if logical in ("marker_color", "marker_kind"):
        allowed = MARKER_COLORS if logical == "marker_color" \
            else MARKER_KINDS
        if value not in allowed:
            raise bad(f"valeur inconnue, autorisées: {sorted(allowed)}")
        return value
    if logical == "dimension":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not 16 <= value <= 7680:
            raise bad("hors bornes [16, 7680]")
        return value
    if logical == "fps_part":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("entier attendu")
        if not 1 <= value <= 100000:
            raise bad("hors bornes [1, 100000]")
        return value
    if logical == "mask_shape":
        if value not in MASK_TRACK_SHAPES:
            raise bad(
                f"valeur inconnue, autorisées: "
                f"{sorted(MASK_TRACK_SHAPES)}")
        return value
    if logical == "text":
        if (not isinstance(value, str) or not value.strip()
                or len(value) > _MAX_TEXT or "\x00" in value):
            raise bad(f"texte vide, trop long (>{_MAX_TEXT}) ou invalide")
        return value
    raise AssertionError(logical)  # pragma: no cover


@dataclass(frozen=True)
class Operation:
    """Opération typée et bornée. Construite = validée contre le catalogue.

    ``params`` est copié et gelé : muter le dict d'origine après coup ne
    change pas l'opération (l'approbation porte sur ce qui a été validé).
    """
    kind: str
    params: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        spec = CATALOG.get(self.kind) if isinstance(self.kind, str) else None
        if spec is None:
            raise OperationNotAllowed(
                f"opération hors liste blanche: {self.kind!r}",
                kind=self.kind)
        if not isinstance(self.params, Mapping):
            raise OperationValidationError(
                f"{self.kind}: params doit être un mapping", kind=self.kind)
        required, optional = spec["required"], spec["optional"]
        keys = set(self.params)
        missing, extra = set(required) - keys, keys - set(required) - set(optional)
        if missing or extra:
            raise OperationValidationError(
                f"{self.kind}: champs manquants={sorted(missing)} "
                f"inconnus={sorted(extra)}", kind=self.kind)
        if self.kind == "clip.trim" and not keys & set(optional):
            raise OperationValidationError(
                "clip.trim: start_ms, duration_ms, source_in_ms "
                "et/ou source_duration_ms requis", kind=self.kind)
        if self.kind == "effect.add" and isinstance(
                self.params.get("luma_min"), (int, float)) \
                and isinstance(self.params.get("luma_max"),
                               (int, float)) \
                and self.params["luma_min"] > self.params["luma_max"]:
            raise OperationValidationError(
                "effect.add: luma_min > luma_max, plage de "
                "luminance vide refusée avant approbation",
                kind=self.kind)
        def _pos(name):
            v = self.params.get(name, 0)
            return isinstance(v, (int, float)) \
                and not isinstance(v, bool) and v > 0
        if self.kind == "effect.add" and _pos(
                "mask_ellipse_rx") != _pos("mask_ellipse_ry"):
            raise OperationValidationError(
                "effect.add: mask_ellipse_rx et mask_ellipse_ry "
                "vont ensemble (tous deux > 0 ou 0/0), refus "
                "avant approbation", kind=self.kind)
        if self.kind == "effect.add" \
                and self.params.get("hdr_delivery", "off") != "off" \
                and self.params.get("sdr_delivery", "off") != "off":
            raise OperationValidationError(
                "effect.add: hdr_delivery et sdr_delivery "
                "simultanés, livraison contradictoire refusée "
                "avant approbation", kind=self.kind)
        if self.kind in ("caption.set", "text.set"):
            start, end = self.params["start_ms"], self.params["end_ms"]
            if (isinstance(start, int) and isinstance(end, int)
                    and not isinstance(start, bool)
                    and not isinstance(end, bool) and end <= start):
                raise OperationValidationError(
                    f"{self.kind}: end_ms doit dépasser start_ms",
                    kind=self.kind)
        if self.kind == "transition.set":
            tkind = self.params.get("transition_kind")
            duration = self.params.get("duration_ms")
            if tkind in _DIRECTIONAL_KINDS and "direction" not in keys:
                raise OperationValidationError(
                    f"transition.set: direction requise pour {tkind}",
                    kind=self.kind)
            if tkind in TRANSITION_KINDS - _DIRECTIONAL_KINDS \
                    and "direction" in keys:
                raise OperationValidationError(
                    f"transition.set: direction interdite pour {tkind}",
                    kind=self.kind)
            if tkind == "dip_to_color" and "color" not in keys:
                raise OperationValidationError(
                    "transition.set: color (#RRGGBB) requise pour "
                    "dip_to_color", kind=self.kind)
            if tkind in TRANSITION_KINDS - {"dip_to_color"} \
                    and "color" in keys:
                raise OperationValidationError(
                    f"transition.set: color interdite pour {tkind}",
                    kind=self.kind)
            if isinstance(duration, int) \
                    and not isinstance(duration, bool):
                if tkind == "cut" and duration != 0:
                    raise OperationValidationError(
                        "transition.set: cut exige duration_ms == 0",
                        kind=self.kind)
                if tkind in TRANSITION_KINDS - {"cut"} and duration == 0:
                    raise OperationValidationError(
                        f"transition.set: {tkind} exige duration_ms > 0",
                        kind=self.kind)
            if self.params.get("from_clip_id") \
                    == self.params.get("to_clip_id"):
                raise OperationValidationError(
                    "transition.set: from_clip_id != to_clip_id requis",
                    kind=self.kind)
        if self.kind in ("caption.set", "text.set"):
            has_from = "translate_from" in keys
            has_to = "translate_to" in keys
            if has_from != has_to:
                raise OperationValidationError(
                    f"{self.kind}: translate_from et translate_to "
                    "vont ensemble (dictionnaire local fr/en)",
                    kind=self.kind)
            if has_from and self.params.get("translate_from") \
                    == self.params.get("translate_to"):
                raise OperationValidationError(
                    f"{self.kind}: traduction source = cible refusée",
                    kind=self.kind)
        if self.kind == "audio.set_gain":
            has_det = "pitch_detected_hz" in keys
            has_tgt = "pitch_target_hz" in keys
            if has_det != has_tgt:
                raise OperationValidationError(
                    "audio.set_gain: pitch_detected_hz et "
                    "pitch_target_hz vont ensemble", kind=self.kind)
            if has_det and "pitch_cents" in keys:
                raise OperationValidationError(
                    "audio.set_gain: pitch_cents OU fréquences, "
                    "pas les deux", kind=self.kind)
            has_bpm = "music_bpm" in keys
            has_tbpm = "music_target_bpm" in keys
            if has_bpm != has_tbpm:
                raise OperationValidationError(
                    "audio.set_gain: music_bpm et "
                    "music_target_bpm vont ensemble", kind=self.kind)
        if self.kind == "clip.add":
            role = self.params.get("clip_role", "normal")
            if role == "cutaway" and "cutaway_of" not in keys:
                raise OperationValidationError(
                    "clip.add: clip_role=cutaway exige cutaway_of "
                    "(clip principal recouvert)", kind=self.kind)
            if role != "cutaway" and "cutaway_of" in keys:
                raise OperationValidationError(
                    "clip.add: cutaway_of exige clip_role=cutaway",
                    kind=self.kind)
        if self.kind == "clip.add" and bool(
                {"speed_num", "speed_den"} & keys) and not (
                {"speed_num", "speed_den"} <= keys):
            raise OperationValidationError(
                "clip.add: speed_num et speed_den vont ensemble",
                kind=self.kind)
        if self.kind == "adjustment_track.add" and self.params.get(
                "effect_kind") not in ADJUSTMENT_EFFECT_KINDS:
            raise OperationValidationError(
                "adjustment_track.add: effect_kind de réglage "
                f"requis {sorted(ADJUSTMENT_EFFECT_KINDS)}",
                kind=self.kind)
        if self.kind == "sequence.add_clip" and bool(
                self.params.get("asset_id")) == bool(
                self.params.get("nested_sequence_id")):
            raise OperationValidationError(
                "sequence.add_clip: exactement un de asset_id / "
                "nested_sequence_id", kind=self.kind)
        if self.kind == "sequence.set_settings" and not (
                keys - {"sequence_id"}):
            raise OperationValidationError(
                "sequence.set_settings: width/height/fps requis",
                kind=self.kind)
        if self.kind in ("sequence.create",
                         "sequence.set_settings") and bool(
                {"fps_num", "fps_den"} & keys) and not (
                {"fps_num", "fps_den"} <= keys):
            raise OperationValidationError(
                f"{self.kind}: fps_num et fps_den vont ensemble",
                kind=self.kind)
        normalized = {
            name: _check_value(self.kind, name, self.params[name],
                               {**required, **optional}[name])
            for name in sorted(keys)
        }
        if "speed_num" in normalized:
            # Ratio borné comme le rendu ([0,125 ; 8]) et réduit :
            # 2/2 et 1/1 sont la même opération approuvée (même hash).
            ratio = Fraction(normalized["speed_num"],
                             normalized["speed_den"])
            if not Fraction(1, 8) <= ratio <= 8:
                raise OperationValidationError(
                    f"{self.kind}: vitesse {ratio} hors bornes "
                    "[1/8, 8]", kind=self.kind)
            normalized["speed_num"] = ratio.numerator
            normalized["speed_den"] = ratio.denominator
        if "fps_num" in normalized:
            fps = Fraction(normalized["fps_num"],
                           normalized["fps_den"])
            if not 1 <= fps <= 120:
                raise OperationValidationError(
                    f"{self.kind}: fps {fps} hors bornes [1, 120]",
                    kind=self.kind)
        if self.kind == "effect.add":
            fine = {k: normalized[k] for k in normalized
                    if k in _EFFECT_PARAM_FIELDS or k == "preset"}
            try:
                validate_effect_params(normalized["effect_kind"], fine)
            except ValueError as exc:
                raise OperationValidationError(
                    f"effect.add: {exc}", kind=self.kind) from None
        if self.kind == "keyframe.set":
            if normalized["property"] not in KEYFRAME_RENDERED_PROPERTIES:
                raise OperationValidationError(
                    f"keyframe.set: propriété "
                    f"{normalized['property']!r} non rendue localement "
                    f"(rendues: {sorted(KEYFRAME_RENDERED_PROPERTIES)}) ; "
                    "refus dès la pose, pas au rendu", kind=self.kind)
            if normalized["property"] == KEYFRAME_COLOR_PROPERTY:
                if not isinstance(normalized["value"], str):
                    raise OperationValidationError(
                        "keyframe.set: value couleur #RRGGBB ou "
                        "[R,G,B] requise pour color (nombre refusé)",
                        kind=self.kind)
                # Défaut motion : ease_in_out pour la couleur
                # (jamais de linéaire par défaut en vidéo) ; les
                # autres propriétés gardent leur défaut historique.
                normalized.setdefault("interpolation", "ease_in_out")
            elif normalized["property"] == KEYFRAME_MASK_PROPERTY:
                if not isinstance(normalized["value"], dict):
                    raise OperationValidationError(
                        "keyframe.set: property mask exige une valeur "
                        "objet {cx, cy, radius, ...}, pas un nombre",
                        kind=self.kind)
            elif isinstance(normalized["value"], str):
                raise OperationValidationError(
                    f"keyframe.set: value couleur refusée pour "
                    f"{normalized['property']} (nombre requis)",
                    kind=self.kind)
            elif isinstance(normalized["value"], dict):
                raise OperationValidationError(
                    f"keyframe.set: value objet réservée à mask, "
                    f"pas {normalized['property']}", kind=self.kind)
            else:
                lo, hi = KEYFRAME_VALUE_BOUNDS[normalized["property"]]
                if not lo <= normalized["value"] <= hi:
                    raise OperationValidationError(
                        f"keyframe.set: value {normalized['value']} "
                        f"hors bornes [{lo}, {hi}] pour "
                        f"{normalized['property']}", kind=self.kind)
        object.__setattr__(self, "params", MappingProxyType(normalized))

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "params": dict(self.params)}


# ------------------------------------------------------------- handlers
# Chaque handler mute la copie de travail ou lève BatchFailed (sémantique).
# Toute autre exception est traitée comme un panic : rollback + BatchPanic.
def _clip(state: dict, clip_id: str) -> dict:
    try:
        return state["clips"][clip_id]
    except KeyError:
        raise BatchFailed(f"clip inconnu: {clip_id}", clip_id=clip_id) from None


def _speed_of(clip: Mapping) -> Fraction:
    """Vitesse rationnelle d'un clip d'état (absence = 1/1, legacy)."""
    speed = clip.get("speed") or {"num": 1, "den": 1}
    return Fraction(speed["num"], speed["den"])



# ------------------------------------------------- lot timeline ops
def _settings(state: dict) -> dict:
    return state.setdefault("timeline_settings", {}).setdefault(
        "main", {})


def _snap_targets(state: dict, exclude_clip_id=None) -> list[int]:
    targets = [0]
    for cid, c in state["clips"].items():
        if cid == exclude_clip_id:
            continue
        targets += [c["start_ms"], c["start_ms"] + c["duration_ms"]]
    for m in state.get("markers", {}).values():
        targets.append(m["at_ms"])
    st = state.get("timeline_settings", {}).get("main", {})
    for key in ("playhead_ms", "in_ms", "out_ms"):
        if isinstance(st.get(key), int):
            targets.append(st[key])
    return targets


def _snap_start(state: dict, clip_id, start_ms: int,
                duration_ms: int, threshold_ms: int):
    """Nouveau start aimanté (bord début ou fin aligné) ou None."""
    best = None
    for target in _snap_targets(state, clip_id):
        for candidate in (target, target - duration_ms):
            delta = candidate - start_ms
            if candidate >= 0 and 0 < abs(delta) <= threshold_ms:
                if best is None or abs(delta) < abs(best - start_ms):
                    best = candidate
    return best


def _magnetic_snap(state: dict, clip_id, start_ms: int,
                   duration_ms: int) -> int:
    st = state.get("timeline_settings", {}).get("main", {})
    if not st.get("magnetic_enabled"):
        return start_ms
    snapped = _snap_start(state, clip_id, start_ms, duration_ms,
                          int(st.get("snap_threshold_ms", 250)))
    return start_ms if snapped is None else snapped


def _linked_partner(state: dict, clip: Mapping):
    other = clip.get("linked_clip_id")
    return state["clips"].get(other) if other else None


def _guard_locked_tracks(state: dict, op) -> None:
    """Piste verrouillée (152) : toute mutation de ses clips est
    refusée avant le handler, sauf track.set_state (déverrouiller)
    et les réglages/marqueurs qui ne touchent aucun clip."""
    tracks = state.get("tracks", {})
    if not tracks or op.kind in (
            "track.set_state", "marker.set", "marker.remove",
            "timeline.set_magnetic", "timeline.set_in_out",
            "timeline.set_playhead", "timeline.step_playhead",
            "timeline.set_loop"):
        return
    p = op.params
    affected = set()
    if op.kind == "clip.add":
        affected.add(p["track_id"])
    elif op.kind == "timeline.close_gaps":
        if p.get("track_id"):
            affected.add(p["track_id"])
        else:
            affected.update(c["track_id"]
                            for c in state["clips"].values())
    elif op.kind == "timeline.move_selected":
        affected.update(c["track_id"] for c in state["clips"].values()
                        if c.get("selected"))
    elif op.kind == "text.set":
        affected.add(p["track_id"])
    elif op.kind == "timeline.flatten_nested":
        affected.update(c["track_id"]
                        for c in state["clips"].values()
                        if c.get("nested_sequence_id"))
    else:
        for key in ("clip_id", "other_clip_id", "reference_clip_id",
                    "from_clip_id", "to_clip_id"):
            clip = state["clips"].get(p.get(key) or "")
            if clip:
                affected.add(clip["track_id"])
                partner = _linked_partner(state, clip)
                if partner:
                    affected.add(partner["track_id"])
        if p.get("track_id"):
            affected.add(p["track_id"])
    for track_id in sorted(affected):
        if tracks.get(track_id, {}).get("locked"):
            raise BatchFailed(
                f"piste {track_id} verrouillée : {op.kind} refusée "
                "(déverrouiller via track.set_state d'abord)")


def _h_clip_add(state: dict, p: Mapping) -> None:
    if p["clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['clip_id']}")
    clip = {
        "track_id": p["track_id"], "asset_id": p["asset_id"],
        "start_ms": _magnetic_snap(state, p["clip_id"],
                                   p["start_ms"], p["duration_ms"]),
        "duration_ms": p["duration_ms"],
        "source_in_ms": p.get("source_in_ms", 0),
        "speed": {"num": p.get("speed_num", 1),
                  "den": p.get("speed_den", 1)},
        "gain_db": 0.0}
    if "source_duration_ms" in p:
        # Borne média seulement si fournie (probe) : jamais inventée.
        clip["source_duration_ms"] = p["source_duration_ms"]
    if p.get("clip_role") == "cutaway":
        clip["role"] = "cutaway"
        clip["cutaway_of"] = p["cutaway_of"]
    if p.get("audio_only"):
        # Écrit seulement si vrai : aucun hash d'état legacy ne bouge.
        # clip.split hérite via dict(clip) ; clip.move vers V1 sera
        # refusé par l'invariant d'état final ci-dessous.
        clip["audio_only"] = True
    # Lot wave09 précomposition : écrits seulement si fournis
    # (hash legacy inchangé) ; cohérence/cycles vérifiés sur
    # l'état final du lot (_validate_state).
    if p.get("precomp_id"):
        clip["precomp_id"] = p["precomp_id"]
    if p.get("precomp_parent_id"):
        clip["precomp_parent_id"] = p["precomp_parent_id"]
    state["clips"][p["clip_id"]] = clip


def _h_clip_set_speed(state: dict, p: Mapping) -> None:
    # Durée timeline inchangée : seul le span source consommé change
    # (duration_ms × speed), comme le moteur de rendu local.
    _clip(state, p["clip_id"])["speed"] = {
        "num": p["speed_num"], "den": p["speed_den"]}


def _h_clip_split(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    if p["new_clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['new_clip_id']}")
    start, end = clip["start_ms"], clip["start_ms"] + clip["duration_ms"]
    if not start < p["at_ms"] < end:
        raise BatchFailed(
            f"clip.split hors du clip [{start}, {end}): {p['at_ms']}")
    # Le segment droit continue le média là où la coupe tombe :
    # source_in parent + décalage timeline × vitesse rationnelle.
    # Produit non entier en ms = refus, jamais un arrondi silencieux.
    source_in = clip.get("source_in_ms", 0)
    speed = _speed_of(clip)
    offset = (p["at_ms"] - start) * speed
    if offset.denominator != 1:
        raise BatchFailed(
            f"clip.split à {p['at_ms']} ms : offset source "
            f"{offset} ms non entier à vitesse {speed} ; couper à "
            "une position alignée ou changer la vitesse d'abord")
    right = dict(clip, start_ms=p["at_ms"], duration_ms=end - p["at_ms"],
                 source_in_ms=source_in + int(offset),
                 speed={"num": speed.numerator,
                        "den": speed.denominator})
    clip["source_in_ms"] = source_in
    clip["speed"] = {"num": speed.numerator, "den": speed.denominator}
    clip["duration_ms"] = p["at_ms"] - start
    right.pop("linked_clip_id", None)
    right.pop("selected", None)
    state["clips"][p["new_clip_id"]] = right


def _h_clip_trim(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    partner = _linked_partner(state, clip)
    if "start_ms" in p:
        if partner is not None:
            partner["start_ms"] += p["start_ms"] - clip["start_ms"]
        clip["start_ms"] = p["start_ms"]
    if "duration_ms" in p:
        clip["duration_ms"] = p["duration_ms"]
        if partner is not None:
            partner["duration_ms"] = p["duration_ms"]
    if "source_in_ms" in p:
        clip["source_in_ms"] = p["source_in_ms"]
    if "source_duration_ms" in p:
        clip["source_duration_ms"] = p["source_duration_ms"]


def _h_clip_move(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    partner = _linked_partner(state, clip)
    new_start = _magnetic_snap(state, p["clip_id"], p["start_ms"],
                               clip["duration_ms"])
    if partner is not None:
        partner["start_ms"] += new_start - clip["start_ms"]
    clip["track_id"], clip["start_ms"] = p["track_id"], new_start


def _h_clip_remove(state: dict, p: Mapping) -> None:
    partner = _linked_partner(state, _clip(state, p["clip_id"]))
    if partner is not None:
        partner.pop("linked_clip_id", None)
    del state["clips"][p["clip_id"]]
    # Cascade effets (keyframes inclus, ils vivent dans l'effet) et
    # transitions touchant le clip ; aucun média n'est touché.
    state["effects"] = {eid: e for eid, e in state["effects"].items()
                        if e["clip_id"] != p["clip_id"]}
    if "transitions" in state:
        state["transitions"] = {
            tid: t for tid, t in state["transitions"].items()
            if p["clip_id"] not in (t["from_clip_id"], t["to_clip_id"])}


def _h_set_gain(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    clip["gain_db"] = p["gain_db"]
    # Lot wave32 (519) : correction de tonalité portée par le
    # clip (cents effectifs = cents x force), rendue en
    # asetrate/atempo. Absent = inchangé, 0 = retiré.
    cents = None
    if "pitch_cents" in p:
        cents = p["pitch_cents"]
    elif "pitch_detected_hz" in p:
        cents = _wave32.pitch_cents(
            p["pitch_detected_hz"], p["pitch_target_hz"])
    if cents is not None:
        effective = int(round(
            cents * float(p.get("pitch_strength", 1.0))))
        if effective:
            clip["pitch_cents"] = effective
        else:
            clip.pop("pitch_cents", None)
    # Lot wave32 (538) : synchronisation musique, ratio tempo
    # cible/source en millièmes exacts portés par le clip.
    if "music_bpm" in p:
        clip["music_bpm_milli"] = int(round(1000.0 * p["music_bpm"]))
        clip["music_target_bpm_milli"] = int(round(1000.0 * p["music_target_bpm"]))
        clip["music_tempo_milli"] = int(round(
            1000.0 * p["music_target_bpm"] / p["music_bpm"]))
        if p.get("music_offset_ms"):
            clip["music_offset_ms"] = p["music_offset_ms"]
        else:
            clip.pop("music_offset_ms", None)


def _wave32_text_transform(p: Mapping) -> tuple[str, dict]:
    """Traduction locale + orthographe/langue (424/425/572/586).

    Le texte résultant est celui de l'état approuvé (le diff du
    plan_preview le montre) ; compteurs portés pour preuve.
    """
    text = p["text"]
    meta: dict[str, Any] = {}
    language = p.get("language") or p.get("translate_from") or "fr"
    if "translate_to" in p:
        result = _wave32.translate_text(
            text, p["translate_from"], p["translate_to"])
        text = result["text"]
        language = p["translate_to"]
        meta["translation_unknown_count"] = len(
            result["unknown_words"])
    if p.get("spellcheck_mode"):
        if p["spellcheck_mode"] == "fix":
            text, issues = _wave32.fix_spelling(text, language)
        else:
            issues = _wave32.spellcheck(text, language)
        meta["spell_issue_count"] = len(issues)
    if p.get("linguistic_mode"):
        if p["linguistic_mode"] == "fix":
            text, issues = _wave32.fix_linguistic(text, language)
        else:
            issues = _wave32.linguistic_issues(text, language)
        meta["linguistic_issue_count"] = len(issues)
    if "language" in p or "translate_to" in p:
        meta["language"] = language
    return text, meta


def _h_caption_set(state: dict, p: Mapping) -> None:
    text, meta = _wave32_text_transform(p)
    entry = {"start_ms": p["start_ms"], "end_ms": p["end_ms"],
             "text": text}
    # Style fermé porté tel quel (vague 12) ; absent = défauts.
    for field_name in sorted(CAPTION_STYLE_FIELDS):
        if field_name in p:
            entry[field_name] = p[field_name]
    entry.update(meta)
    state["captions"][p["caption_id"]] = entry


def _h_caption_remove(state: dict, p: Mapping) -> None:
    if state["captions"].pop(p["caption_id"], None) is None:
        raise BatchFailed(f"caption inconnue: {p['caption_id']}")


def _h_effect_add(state: dict, p: Mapping) -> None:
    _clip(state, p["clip_id"])
    if p["effect_id"] in state["effects"]:
        raise BatchFailed(f"effet déjà présent: {p['effect_id']}")
    entry = {"clip_id": p["clip_id"], "effect_kind": p["effect_kind"],
             "intensity": p["intensity"]}
    fine = {k: p[k] for k in p
            if k in _EFFECT_PARAM_FIELDS or k == "preset"}
    if fine:
        # Preset résolu en paramètres explicites : l'état approuvé
        # porte les valeurs rendues, pas seulement un nom.
        entry["params"] = validate_effect_params(p["effect_kind"], fine)
    if "effect_order" in p:
        entry["order"] = p["effect_order"]
    if "effect_enabled" in p:
        entry["enabled"] = p["effect_enabled"]
    state["effects"][p["effect_id"]] = entry


def _h_effect_remove(state: dict, p: Mapping) -> None:
    if state["effects"].pop(p["effect_id"], None) is None:
        raise BatchFailed(f"effet inconnu: {p['effect_id']}")


def _h_effect_reorder(state: dict, p: Mapping) -> None:
    _effect_on_clip(state, p)["order"] = p["effect_order"]


def _h_effect_set_enabled(state: dict, p: Mapping) -> None:
    _effect_on_clip(state, p)["enabled"] = p["effect_enabled"]


def _h_effect_preset_save(state: dict, p: Mapping) -> None:
    effect = state["effects"].get(p["effect_id"])
    if effect is None:
        raise BatchFailed(f"effet inconnu: {p['effect_id']}")
    import copy as _copy
    entry = {"effect_kind": effect["effect_kind"],
             "intensity": effect["intensity"]}
    if effect.get("params"):
        entry["params"] = _copy.deepcopy(effect["params"])
    if "order" in effect:
        entry["order"] = effect["order"]
    if "enabled" in effect:
        entry["enabled"] = effect["enabled"]
    state.setdefault("effect_presets", {})[p["preset_id"]] = entry


def _h_effect_preset_apply(state: dict, p: Mapping) -> None:
    _clip(state, p["clip_id"])
    preset = state.get("effect_presets", {}).get(p["preset_id"])
    if preset is None:
        raise BatchFailed(f"préréglage inconnu: {p['preset_id']}")
    if p["effect_id"] in state["effects"]:
        raise BatchFailed(f"effet déjà présent: {p['effect_id']}")
    import copy as _copy
    entry = {"clip_id": p["clip_id"],
             "effect_kind": preset["effect_kind"],
             "intensity": preset["intensity"]}
    if preset.get("params"):
        entry["params"] = _copy.deepcopy(preset["params"])
    if "order" in preset:
        entry["order"] = preset["order"]
    if "enabled" in preset:
        entry["enabled"] = preset["enabled"]
    state["effects"][p["effect_id"]] = entry


def _h_transition_set(state: dict, p: Mapping) -> None:
    # Upsert par transition_id ; adjacence/piste/durée revérifiées sur
    # l'état final du lot (_validate_state), pas seulement ici : un lot
    # peut poser la transition puis déplacer les clips, ou l'inverse.
    _clip(state, p["from_clip_id"])
    _clip(state, p["to_clip_id"])
    entry = {"from_clip_id": p["from_clip_id"],
             "to_clip_id": p["to_clip_id"],
             "transition_kind": p["transition_kind"],
             "duration_ms": p["duration_ms"]}
    if "direction" in p:
        entry["direction"] = p["direction"]
    if "color" in p:
        entry["color"] = p["color"]
    state.setdefault("transitions", {})[p["transition_id"]] = entry


def _h_transition_remove(state: dict, p: Mapping) -> None:
    if state.get("transitions", {}).pop(p["transition_id"], None) is None:
        raise BatchFailed(f"transition inconnue: {p['transition_id']}")


def _h_text_set(state: dict, p: Mapping) -> None:
    text, meta = _wave32_text_transform(p)
    entry = {"track_id": p["track_id"], "start_ms": p["start_ms"],
             "end_ms": p["end_ms"], "text": text,
             "position": p.get("position", "center")}
    entry.update(meta)
    if "template_id" in p:
        entry["template_id"] = p["template_id"]
    for key in ("reveal", "reveal_frames", "opacity",
                "pop_frames", "pop_scale", "pop_overshoot",
                "pop_easing", "letter_spacing_px", "text_align",
                "text_color", "stroke_width_px",
                "shadow_depth_px", "glow_strength",
                "font_family", "font_size_px", "font_weight",
                "line_spacing_px", "text_gradient",
                "reflection_strength"):
        if key in p:
            entry[key] = p[key]
    state.setdefault("texts", {})[p["text_id"]] = entry


def _h_text_remove(state: dict, p: Mapping) -> None:
    if state.get("texts", {}).pop(p["text_id"], None) is None:
        raise BatchFailed(f"texte inconnu: {p['text_id']}")


def _effect_on_clip(state: dict, p: Mapping) -> dict:
    effect = state["effects"].get(p["effect_id"])
    if effect is None:
        raise BatchFailed(f"effet inconnu: {p['effect_id']}")
    if effect["clip_id"] != p["clip_id"]:
        raise BatchFailed(
            f"effet {p['effect_id']} sur le clip {effect['clip_id']}, "
            f"pas {p['clip_id']}")
    return effect


def _h_keyframe_set(state: dict, p: Mapping) -> None:
    effect = _effect_on_clip(state, p)
    key = f"{p['property']}@{p['at_ms']}"
    value = p["value"]
    effect.setdefault("keyframes", {})[key] = {
        "property": p["property"], "at_ms": p["at_ms"],
        "value": dict(value) if isinstance(value, dict) else value,
        # Défaut masque ease_in_out (jamais linéaire par défaut en
        # vidéo) ; les propriétés numériques gardent linear legacy.
        "interpolation": p.get(
            "interpolation",
            "ease_in_out" if p["property"] == KEYFRAME_MASK_PROPERTY
            else "linear")}


def _h_keyframe_remove(state: dict, p: Mapping) -> None:
    effect = _effect_on_clip(state, p)
    key = f"{p['property']}@{p['at_ms']}"
    if effect.get("keyframes", {}).pop(key, None) is None:
        raise BatchFailed(f"keyframe inconnue: {p['effect_id']}/{key}")



def _h_clip_duplicate(state: dict, p: Mapping) -> None:
    src = _clip(state, p["clip_id"])
    if p["new_clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['new_clip_id']}")
    dup = copy.deepcopy(src)
    dup.pop("linked_clip_id", None)
    dup.pop("selected", None)
    dup["track_id"] = p.get("track_id", src["track_id"])
    start = p.get("start_ms", src["start_ms"] + src["duration_ms"])
    dup["start_ms"] = _magnetic_snap(
        state, p["new_clip_id"], start, dup["duration_ms"])
    # Effets copiés avec ids dérivés déterministes ; collision =
    # refus du lot entier, jamais d'écrasement silencieux.
    new_effects = {}
    for eid, effect in state["effects"].items():
        if effect["clip_id"] != p["clip_id"]:
            continue
        new_id = f"{p['new_clip_id']}__{eid}"
        if len(new_id) > 128 or new_id in state["effects"] \
                or new_id in new_effects:
            raise BatchFailed(
                f"clip.duplicate : id d'effet copié {new_id} "
                "invalide ou déjà présent")
        copied = copy.deepcopy(effect)
        copied["clip_id"] = p["new_clip_id"]
        new_effects[new_id] = copied
    state["clips"][p["new_clip_id"]] = dup
    state["effects"].update(new_effects)


def _h_clip_set_reverse(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    if p["reversed"]:
        clip["reversed"] = True
    else:
        clip.pop("reversed", None)


def _h_clip_link(state: dict, p: Mapping) -> None:
    if p["clip_id"] == p["other_clip_id"]:
        raise BatchFailed("clip.link : un clip ne se lie pas à lui-même")
    a, b = _clip(state, p["clip_id"]), _clip(state, p["other_clip_id"])
    for clip, other_id in ((a, p["other_clip_id"]),
                           (b, p["clip_id"])):
        current = clip.get("linked_clip_id")
        if current and current != other_id:
            raise BatchFailed(
                f"clip.link : déjà lié à {current}, délier d'abord")
    a["linked_clip_id"] = p["other_clip_id"]
    b["linked_clip_id"] = p["clip_id"]


def _h_clip_unlink(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    partner = _linked_partner(state, clip)
    if partner is None:
        raise BatchFailed(f"clip.unlink : {p['clip_id']} non lié")
    partner.pop("linked_clip_id", None)
    clip.pop("linked_clip_id", None)


def _h_clip_synchronize(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    ref = _clip(state, p["reference_clip_id"])
    if p["clip_id"] == p["reference_clip_id"]:
        raise BatchFailed("clip.synchronize : référence = clip lui-même")
    new_start = ref["start_ms"] + p.get("offset_ms", 0)
    if new_start < 0:
        raise BatchFailed("clip.synchronize : start résultant négatif")
    clip["start_ms"] = new_start
    _h_clip_link(state, {"clip_id": p["clip_id"],
                         "other_clip_id": p["reference_clip_id"]})


def _h_clip_snap(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    st = state.get("timeline_settings", {}).get("main", {})
    threshold = p.get("threshold_ms",
                      int(st.get("snap_threshold_ms", 250)))
    snapped = _snap_start(state, p["clip_id"], clip["start_ms"],
                          clip["duration_ms"], threshold)
    if snapped is None:
        raise BatchFailed(
            f"clip.snap : aucun bord/marqueur à {threshold} ms "
            f"du clip {p['clip_id']} (start {clip['start_ms']} ms)")
    partner = _linked_partner(state, clip)
    if partner is not None:
        partner["start_ms"] += snapped - clip["start_ms"]
    clip["start_ms"] = snapped


def _h_timeline_close_gaps(state: dict, p: Mapping) -> None:
    track_ids = [p["track_id"]] if p.get("track_id") else sorted(
        {c["track_id"] for c in state["clips"].values()})
    moved = set()
    for track_id in track_ids:
        clips = sorted(
            ((cid, c) for cid, c in state["clips"].items()
             if c["track_id"] == track_id and cid not in moved),
            key=lambda item: (item[1]["start_ms"], item[0]))
        cursor = None
        for cid, clip in clips:
            if cursor is not None and clip["start_ms"] > cursor:
                delta = cursor - clip["start_ms"]
                clip["start_ms"] = cursor
                moved.add(cid)
                partner = _linked_partner(state, clip)
                if partner is not None:
                    partner["start_ms"] += delta
                    moved.add(clip["linked_clip_id"])
            cursor = clip["start_ms"] + clip["duration_ms"]


def _h_timeline_set_magnetic(state: dict, p: Mapping) -> None:
    st = _settings(state)
    st["magnetic_enabled"] = p["enabled"]
    if "threshold_ms" in p:
        st["snap_threshold_ms"] = p["threshold_ms"]
    elif "snap_threshold_ms" not in st:
        st["snap_threshold_ms"] = 250


def _h_track_set_state(state: dict, p: Mapping) -> None:
    if not any(k in p for k in ("locked", "enabled", "hidden")):
        raise BatchFailed(
            "track.set_state : locked, enabled et/ou hidden requis")
    entry = state.setdefault("tracks", {}).setdefault(
        p["track_id"], {"locked": False, "enabled": True,
                        "hidden": False})
    for key in ("locked", "enabled", "hidden"):
        if key in p:
            entry[key] = p[key]


def _h_marker_set(state: dict, p: Mapping) -> None:
    entry = {"at_ms": p["at_ms"],
             "color": p.get("color", "yellow"),
             "kind": p.get("kind", "note")}
    if "comment" in p:
        entry["comment"] = p["comment"]
    state.setdefault("markers", {})[p["marker_id"]] = entry


def _h_marker_remove(state: dict, p: Mapping) -> None:
    if state.get("markers", {}).pop(p["marker_id"], None) is None:
        raise BatchFailed(f"marqueur inconnu: {p['marker_id']}")


def _h_timeline_set_in_out(state: dict, p: Mapping) -> None:
    if p["in_ms"] >= p["out_ms"]:
        raise BatchFailed("timeline.set_in_out : in_ms < out_ms requis")
    st = _settings(state)
    st["in_ms"], st["out_ms"] = p["in_ms"], p["out_ms"]


def _h_timeline_set_playhead(state: dict, p: Mapping) -> None:
    _settings(state)["playhead_ms"] = p["at_ms"]


def _h_timeline_step_playhead(state: dict, p: Mapping) -> None:
    if p["delta_ms"] == 0:
        raise BatchFailed("timeline.step_playhead : delta_ms non nul")
    st = _settings(state)
    pos = int(st.get("playhead_ms", 0)) + p["delta_ms"]
    # Boucle de lecture (197) : dépasser la zone reboucle dedans.
    if st.get("loop_enabled") and "loop_in_ms" in st \
            and "loop_out_ms" in st:
        lo, hi = st["loop_in_ms"], st["loop_out_ms"]
        span = hi - lo
        if span > 0 and not lo <= pos < hi:
            pos = lo + (pos - lo) % span
    if pos < 0:
        raise BatchFailed(
            "timeline.step_playhead : position résultante négative")
    st["playhead_ms"] = pos


def _h_timeline_set_loop(state: dict, p: Mapping) -> None:
    st = _settings(state)
    if p["enabled"]:
        lo = p.get("in_ms", st.get("in_ms"))
        hi = p.get("out_ms", st.get("out_ms"))
        if lo is None or hi is None or lo >= hi:
            raise BatchFailed(
                "timeline.set_loop : zone in_ms < out_ms requise "
                "(paramètres ou repères in/out déjà posés)")
        st["loop_in_ms"], st["loop_out_ms"] = lo, hi
    st["loop_enabled"] = p["enabled"]


def _h_timeline_select(state: dict, p: Mapping) -> None:
    clip = _clip(state, p["clip_id"])
    if p["selected"]:
        clip["selected"] = True
    else:
        clip.pop("selected", None)


def _h_timeline_move_selected(state: dict, p: Mapping) -> None:
    if p["delta_ms"] == 0:
        raise BatchFailed("timeline.move_selected : delta_ms non nul")
    selected = [c for c in state["clips"].values()
                if c.get("selected")]
    if not selected:
        raise BatchFailed(
            "timeline.move_selected : aucun clip sélectionné")
    for clip in selected:
        if clip["start_ms"] + p["delta_ms"] < 0:
            raise BatchFailed(
                "timeline.move_selected : start résultant négatif")
    for clip in selected:
        clip["start_ms"] += p["delta_ms"]


# ------------------------------------------- lot wave2-x02 handlers
def _special_track(state: dict, p: Mapping, kind: str,
                   extra: dict) -> None:
    tracks = state.setdefault("tracks", {})
    existing = tracks.get(p["track_id"], {})
    if existing.get("kind") not in (None, kind):
        raise BatchFailed(
            f"piste {p['track_id']} déjà de type "
            f"{existing.get('kind')!r}, {kind!r} refusé")
    entry = {"locked": bool(existing.get("locked", False)),
             "enabled": bool(existing.get("enabled", True)),
             "hidden": bool(existing.get("hidden", False)),
             "kind": kind, "start_ms": p["start_ms"],
             "duration_ms": p["duration_ms"], **extra}
    if p.get("target_track_id"):
        entry["target_track_id"] = p["target_track_id"]
    tracks[p["track_id"]] = entry


def _h_effect_track_add(state: dict, p: Mapping) -> None:
    _special_track(state, p, "effect", {
        "effect_kind": p["effect_kind"],
        "intensity": p["intensity"]})


def _h_adjustment_track_add(state: dict, p: Mapping) -> None:
    _special_track(state, p, "adjustment", {
        "effect_kind": p["effect_kind"],
        "intensity": p["intensity"]})


def _h_mask_track_set(state: dict, p: Mapping) -> None:
    if p["radius"] <= 0:
        raise BatchFailed("mask_track.set : radius > 0 requis")
    _special_track(state, p, "mask", {
        "shape": p["shape"], "radius": p["radius"],
        "strength": p["strength"]})


def _h_composition_track_set(state: dict, p: Mapping) -> None:
    _special_track(state, p, "composition",
                   {"opacity": p["opacity"]})


def _sequence(state: dict, sequence_id: str) -> dict:
    try:
        return state["sequences"][sequence_id]
    except KeyError:
        raise BatchFailed(
            f"séquence inconnue: {sequence_id}") from None


def _h_sequence_create(state: dict, p: Mapping) -> None:
    seqs = state.setdefault("sequences", {})
    if p["sequence_id"] in seqs:
        raise BatchFailed(
            f"séquence déjà présente: {p['sequence_id']}")
    seqs[p["sequence_id"]] = {
        "width": p["width"], "height": p["height"],
        "fps_num": p["fps_num"], "fps_den": p["fps_den"],
        "clips": {}}


def _h_sequence_set_settings(state: dict, p: Mapping) -> None:
    seq = _sequence(state, p["sequence_id"])
    for key in ("width", "height", "fps_num", "fps_den"):
        if key in p:
            seq[key] = p[key]


def _h_sequence_add_clip(state: dict, p: Mapping) -> None:
    seq = _sequence(state, p["sequence_id"])
    if p["clip_id"] in seq["clips"]:
        raise BatchFailed(
            f"clip de séquence déjà présent: {p['clip_id']}")
    clip = {"asset_id": p.get("asset_id")
            or p["nested_sequence_id"],
            "track_id": p["track_id"],
            "start_ms": p["start_ms"],
            "duration_ms": p["duration_ms"]}
    if p.get("nested_sequence_id"):
        clip["nested_sequence_id"] = p["nested_sequence_id"]
    seq["clips"][p["clip_id"]] = clip


def _h_sequence_nest(state: dict, p: Mapping) -> None:
    _sequence(state, p["sequence_id"])
    if p["clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['clip_id']}")
    state["clips"][p["clip_id"]] = {
        "track_id": p["track_id"],
        "asset_id": p["sequence_id"],
        "nested_sequence_id": p["sequence_id"],
        "start_ms": p["start_ms"],
        "duration_ms": p["duration_ms"], "source_in_ms": 0,
        "speed": {"num": 1, "den": 1}, "gain_db": 0.0}


def _flatten_leaves(state: dict, sequence_id: str, offset: int,
                    depth: int = 0) -> list[tuple[str, dict]]:
    if depth > 4:
        raise BatchFailed("séquences imbriquées : profondeur > 4")
    seq = _sequence(state, sequence_id)
    out = []
    for cid, c in sorted(seq["clips"].items(),
                         key=lambda kv: (kv[1]["start_ms"],
                                         kv[0])):
        if c.get("nested_sequence_id"):
            out += _flatten_leaves(
                state, c["nested_sequence_id"],
                offset + c["start_ms"], depth + 1)
        else:
            out.append((cid, {
                "track_id": c["track_id"],
                "asset_id": c["asset_id"],
                "start_ms": offset + c["start_ms"],
                "duration_ms": c["duration_ms"],
                "source_in_ms": 0,
                "speed": {"num": 1, "den": 1}, "gain_db": 0.0}))
    return out


def _h_timeline_flatten_nested(state: dict, p: Mapping) -> None:
    nested = {cid: c for cid, c in state["clips"].items()
              if c.get("nested_sequence_id")}
    if not nested:
        raise BatchFailed(
            "timeline.flatten_nested : aucun clip imbriqué")
    for cid, clip in nested.items():
        leaves = _flatten_leaves(
            state, clip["nested_sequence_id"], clip["start_ms"])
        if not leaves:
            raise BatchFailed(
                f"séquence {clip['nested_sequence_id']} vide : "
                "rien à aplatir")
        del state["clips"][cid]
        for leaf_id, leaf in leaves:
            new_id = f"{cid}__{leaf_id}"
            if new_id in state["clips"]:
                raise BatchFailed(f"clip déjà présent: {new_id}")
            leaf["track_id"] = clip["track_id"]
            state["clips"][new_id] = leaf


def _h_timeline_drop_place(state: dict, p: Mapping) -> None:
    # 134 : pose glisser-déposer — snap grille optionnel puis
    # anti-chevauchement explicite sur la piste cible.
    start = p["start_ms"]
    if p.get("snap_ms"):
        start = round(start / p["snap_ms"]) * p["snap_ms"]
    if p["clip_id"] in state["clips"]:
        raise BatchFailed(f"clip déjà présent: {p['clip_id']}")
    for cid, c in state["clips"].items():
        if c["track_id"] == p["track_id"] and (
                start < c["start_ms"] + c["duration_ms"]
                and c["start_ms"] < start + p["duration_ms"]):
            raise BatchFailed(
                f"drop_place : chevauchement avec {cid} sur "
                f"{p['track_id']}")
    state["clips"][p["clip_id"]] = {
        "track_id": p["track_id"], "asset_id": p["asset_id"],
        "start_ms": start, "duration_ms": p["duration_ms"],
        "source_in_ms": 0, "speed": {"num": 1, "den": 1},
        "gain_db": 0.0}


_HANDLERS: dict[str, Callable[[dict, Mapping], None]] = {
    "clip.add": _h_clip_add, "clip.set_speed": _h_clip_set_speed,
    "clip.split": _h_clip_split,
    "clip.trim": _h_clip_trim, "clip.move": _h_clip_move,
    "clip.remove": _h_clip_remove, "audio.set_gain": _h_set_gain,
    "caption.set": _h_caption_set, "caption.remove": _h_caption_remove,
    "effect.add": _h_effect_add, "effect.remove": _h_effect_remove,
    "effect.reorder": _h_effect_reorder,
    "effect.set_enabled": _h_effect_set_enabled,
    "effect.preset_save": _h_effect_preset_save,
    "effect.preset_apply": _h_effect_preset_apply,
    "transition.set": _h_transition_set,
    "transition.remove": _h_transition_remove,
    "text.set": _h_text_set, "text.remove": _h_text_remove,
    "keyframe.set": _h_keyframe_set, "keyframe.remove": _h_keyframe_remove,
    "clip.duplicate": _h_clip_duplicate,
    "clip.set_reverse": _h_clip_set_reverse,
    "clip.link": _h_clip_link, "clip.unlink": _h_clip_unlink,
    "clip.synchronize": _h_clip_synchronize,
    "clip.snap": _h_clip_snap,
    "timeline.close_gaps": _h_timeline_close_gaps,
    "timeline.set_magnetic": _h_timeline_set_magnetic,
    "track.set_state": _h_track_set_state,
    "marker.set": _h_marker_set, "marker.remove": _h_marker_remove,
    "timeline.set_in_out": _h_timeline_set_in_out,
    "timeline.set_playhead": _h_timeline_set_playhead,
    "timeline.step_playhead": _h_timeline_step_playhead,
    "timeline.set_loop": _h_timeline_set_loop,
    "timeline.select": _h_timeline_select,
    "timeline.move_selected": _h_timeline_move_selected,
    "effect_track.add": _h_effect_track_add,
    "adjustment_track.add": _h_adjustment_track_add,
    "mask_track.set": _h_mask_track_set,
    "composition_track.set": _h_composition_track_set,
    "sequence.create": _h_sequence_create,
    "sequence.set_settings": _h_sequence_set_settings,
    "sequence.add_clip": _h_sequence_add_clip,
    "sequence.nest": _h_sequence_nest,
    "timeline.flatten_nested": _h_timeline_flatten_nested,
    "timeline.drop_place": _h_timeline_drop_place,
}
assert set(_HANDLERS) == set(CATALOG)


def _validate_state(state: dict) -> None:
    """Invariants de l'état final du lot (pas des états intermédiaires :
    un échange de positions peut se chevaucher en cours de lot)."""
    # Sections legacy obligatoires ; transitions/texts optionnelles
    # (absence = vide, états journalisés avant ces kinds) ; toute autre
    # section est refusée.
    if not {"clips", "captions", "effects"} <= set(state) \
            <= {"clips", "captions", "effects", "transitions", "texts",
                "effect_presets", "tracks", "markers",
                "timeline_settings", "sequences"} \
            or not all(isinstance(state[s], dict) for s in state):
        raise BatchFailed(
            "état: sections clips/captions/effects requises, "
            "transitions/texts optionnelles, aucune autre")
    for section in state.values():
        if not all(isinstance(v, dict) for v in section.values()):
            raise BatchFailed("état: entrées dict requises")
    by_track: dict[str, list[tuple[int, int, str]]] = {}
    for cid, c in state["clips"].items():
        if c["duration_ms"] <= 0 or c["start_ms"] < 0:
            raise BatchFailed(f"clip invalide: {cid}")
        source_in = c.get("source_in_ms", 0)
        if isinstance(source_in, bool) or not isinstance(source_in, int) \
                or not 0 <= source_in <= _MAX_MS:
            raise BatchFailed(f"clip invalide (source_in_ms): {cid}")
        speed = c.get("speed")
        if speed is not None:
            if not isinstance(speed, dict) \
                    or set(speed) != {"num", "den"} or any(
                        isinstance(speed[k], bool)
                        or not isinstance(speed[k], int)
                        or not 1 <= speed[k] <= 1000
                        for k in ("num", "den")) \
                    or not Fraction(1, 8) <= Fraction(
                        speed["num"], speed["den"]) <= 8:
                raise BatchFailed(f"clip invalide (speed): {cid}")
        source_duration = c.get("source_duration_ms")
        if source_duration is not None:
            if isinstance(source_duration, bool) \
                    or not isinstance(source_duration, int) \
                    or not 1 <= source_duration <= _MAX_MS:
                raise BatchFailed(
                    f"clip invalide (source_duration_ms): {cid}")
            # Span source consommé, exact : source_in + durée ×
            # vitesse. Au-delà du média = refus du lot entier
            # (allongement, trim de tête, accélération), jamais de
            # troncature silencieuse ni d'image figée inventée.
            span_end = source_in + c["duration_ms"] * _speed_of(c)
            if span_end > source_duration:
                raise BatchFailed(
                    f"clip {cid} au-delà du média source : "
                    f"source_in {source_in} ms + durée "
                    f"{c['duration_ms']} ms × vitesse "
                    f"{_speed_of(c)} = {span_end} ms > "
                    f"source_duration_ms {source_duration} ms")
        # Lot wave32 : pitch/tempo/role portés par le clip.
        if "pitch_cents" in c and (
                isinstance(c["pitch_cents"], bool)
                or not isinstance(c["pitch_cents"], int)
                or not -1200 <= c["pitch_cents"] <= 1200):
            raise BatchFailed(f"clip invalide (pitch_cents): {cid}")
        if "music_tempo_milli" in c and (
                isinstance(c["music_tempo_milli"], bool)
                or not isinstance(c["music_tempo_milli"], int)
                or not 167 <= c["music_tempo_milli"] <= 6000):
            raise BatchFailed(
                f"clip invalide (music_tempo_milli): {cid}")
        if c.get("role") not in (None, "cutaway"):
            raise BatchFailed(f"clip invalide (role): {cid}")
        if c.get("role") == "cutaway":
            base = state["clips"].get(c.get("cutaway_of") or "")
            if base is None or c.get("cutaway_of") == cid:
                raise BatchFailed(
                    f"cutaway {cid}: clip principal absent")
            if base["track_id"] == c["track_id"]:
                raise BatchFailed(
                    f"cutaway {cid}: piste supérieure distincte "
                    "du clip principal requise")
            if not (c["start_ms"] < base["start_ms"]
                    + base["duration_ms"]
                    and base["start_ms"] < c["start_ms"]
                    + c["duration_ms"]):
                raise BatchFailed(
                    f"cutaway {cid}: aucun recouvrement du clip "
                    "principal, plan de coupe sans objet")
        if "audio_only" in c and not isinstance(c["audio_only"], bool):
            raise BatchFailed(f"clip invalide (audio_only): {cid}")
        for flag in ("reversed", "selected"):
            if flag in c and not isinstance(c[flag], bool):
                raise BatchFailed(f"clip invalide ({flag}): {cid}")
        linked = c.get("linked_clip_id")
        if linked is not None:
            partner = state["clips"].get(linked)
            if partner is None or linked == cid or partner.get(
                    "linked_clip_id") != cid:
                raise BatchFailed(
                    f"clip invalide (liaison non réciproque): {cid}")
        if c.get("audio_only") is True:
            # Verrou de piste (P1-7, core.audio_only) : son seul =
            # piste audio A1/A2… uniquement ; V1/inconnue refusée,
            # le lot entier est annulé.
            try:
                from .audio_only import track_role
            except ImportError:  # chargement top-level (tests)
                from audio_only import track_role  # type: ignore
            if track_role(c["track_id"]) != "audio":
                raise BatchFailed(
                    f"clip {cid} audio-only sur piste "
                    f"{c['track_id']!r} : image interdite, piste "
                    "audio A1/A2… obligatoire")
        by_track.setdefault(c["track_id"], []).append(
            (c["start_ms"], c["start_ms"] + c["duration_ms"], cid))
    # Lot wave09 précompositions (322/323) : ids valides, parent
    # cohérent par groupe et connu, pas de cycle, profondeur ≤ 4.
    _precomp_parent: dict[str, Any] = {}
    for cid, c in state["clips"].items():
        gid = c.get("precomp_id")
        parent = c.get("precomp_parent_id")
        if parent is not None and gid is None:
            raise BatchFailed(
                f"clip {cid} : precomp_parent_id sans precomp_id")
        for field, value in (("precomp_id", gid),
                             ("precomp_parent_id", parent)):
            if value is not None and (
                    not isinstance(value, str)
                    or not _ID_RE.match(value)):
                raise BatchFailed(f"clip {cid} : {field} invalide")
        if gid is not None:
            if gid in _precomp_parent \
                    and _precomp_parent[gid] != parent:
                raise BatchFailed(
                    f"précomposition {gid} : parents incohérents")
            _precomp_parent[gid] = parent
    for gid, parent in _precomp_parent.items():
        if parent is not None and parent not in _precomp_parent:
            raise BatchFailed(
                f"précomposition {gid} : parent {parent!r} inconnu")
        seen, depth, cur = set(), 0, gid
        while cur is not None:
            if cur in seen:
                raise BatchFailed(
                    f"précompositions imbriquées : cycle via {gid}")
            seen.add(cur)
            depth += 1
            if depth > 4:
                raise BatchFailed(
                    "précompositions imbriquées : profondeur > 4")
            cur = _precomp_parent.get(cur)
    for track, spans in by_track.items():
        spans.sort()
        for (_, prev_end, prev), (start, _, cid) in zip(spans, spans[1:]):
            if start < prev_end:
                raise BatchFailed(
                    f"chevauchement sur {track}: {prev} / {cid}")
    for eid, e in state["effects"].items():
        if e["clip_id"] not in state["clips"]:
            raise BatchFailed(f"effet {eid} sur clip absent {e['clip_id']}")
        if e.get("effect_kind") not in EFFECT_KINDS:
            raise BatchFailed(f"effet {eid}: kind inconnu")
        if "params" in e:
            try:
                validate_effect_params(e["effect_kind"], e["params"])
            except ValueError as exc:
                raise BatchFailed(f"effet {eid}: {exc}") from None
        if "order" in e and (isinstance(e["order"], bool)
                             or not isinstance(e["order"], int)
                             or not 0 <= e["order"] <= 999):
            raise BatchFailed(f"effet {eid}: order invalide")
        if "enabled" in e and not isinstance(e["enabled"], bool):
            raise BatchFailed(f"effet {eid}: enabled invalide")
        _validate_keyframes(eid, e, state["clips"][e["clip_id"]])
    for pid, preset in state.get("effect_presets", {}).items():
        if preset.get("effect_kind") not in EFFECT_KINDS:
            raise BatchFailed(f"préréglage {pid}: kind inconnu")
        inten = preset.get("intensity")
        if isinstance(inten, bool) \
                or not isinstance(inten, (int, float)) \
                or not 0 <= inten <= 1:
            raise BatchFailed(f"préréglage {pid}: intensity invalide")
        if "params" in preset:
            try:
                validate_effect_params(
                    preset["effect_kind"], preset["params"])
            except ValueError as exc:
                raise BatchFailed(f"préréglage {pid}: {exc}") from None
        if "order" in preset and (
                isinstance(preset["order"], bool)
                or not isinstance(preset["order"], int)
                or not 0 <= preset["order"] <= 999):
            raise BatchFailed(f"préréglage {pid}: order invalide")
        if "enabled" in preset \
                and not isinstance(preset["enabled"], bool):
            raise BatchFailed(f"préréglage {pid}: enabled invalide")
    for cid, cap in state["captions"].items():
        if cap["end_ms"] <= cap["start_ms"]:
            raise BatchFailed(f"caption invalide: {cid}")
        # Style relu du bundle : mêmes enums fermés qu'à la pose,
        # jamais une valeur libre injectée dans l'ASS de rendu.
        style_checks = (
            ("font_family", CAPTION_FONT_FAMILIES),
            ("text_color", CAPTION_COLORS),
            ("background_color", CAPTION_BACKGROUNDS),
            ("position", CAPTION_POSITIONS),
            ("style_preset", CAPTION_STYLE_PRESETS))
        for field_name, allowed in style_checks:
            if field_name in cap and cap[field_name] not in allowed:
                raise BatchFailed(
                    f"caption {cid}: {field_name} hors catalogue")
        if "font_size_px" in cap and (
                isinstance(cap["font_size_px"], bool)
                or not isinstance(cap["font_size_px"], int)
                or not 12 <= cap["font_size_px"] <= 200):
            raise BatchFailed(f"caption {cid}: font_size_px invalide")
        if "max_lines" in cap and (
                isinstance(cap["max_lines"], bool)
                or not isinstance(cap["max_lines"], int)
                or not 1 <= cap["max_lines"] <= 4):
            raise BatchFailed(f"caption {cid}: max_lines invalide")
        if "rewrap" in cap and not isinstance(cap["rewrap"], bool):
            raise BatchFailed(f"caption {cid}: rewrap invalide")
        # Lot wave32 : champs style langue/animation/dynamique.
        if "language" in cap and cap["language"] not in TEXT_LANGUAGES:
            raise BatchFailed(f"caption {cid}: language invalide")
        if "caption_animation" in cap and \
                cap["caption_animation"] not in CAPTION_ANIMATIONS:
            raise BatchFailed(
                f"caption {cid}: caption_animation invalide")
        for flag in ("caption_dynamic", "caption_karaoke"):
            if flag in cap and not isinstance(cap[flag], bool):
                raise BatchFailed(f"caption {cid}: {flag} invalide")
        for count in ("spell_issue_count",
                      "linguistic_issue_count",
                      "translation_unknown_count"):
            if count in cap and (
                    isinstance(cap[count], bool)
                    or not isinstance(cap[count], int)
                    or not 0 <= cap[count] <= 500):
                raise BatchFailed(f"caption {cid}: {count} invalide")
    for track_id, entry in state.get("tracks", {}).items():
        if set(entry) - {"locked", "enabled", "hidden", "kind",
                         "start_ms", "duration_ms",
                         "target_track_id", "effect_kind",
                         "intensity", "shape", "radius",
                         "strength", "opacity"} or any(
                not isinstance(entry.get(k, False), bool)
                for k in ("locked", "enabled", "hidden")):
            raise BatchFailed(f"piste invalide: {track_id}")
        kind = entry.get("kind")
        if kind is not None:
            if kind not in SPECIAL_TRACK_KINDS or (
                    isinstance(entry.get("start_ms"), bool)
                    or not isinstance(entry.get("start_ms"), int)
                    or not 0 <= entry["start_ms"] <= _MAX_MS
                    or isinstance(entry.get("duration_ms"), bool)
                    or not isinstance(entry.get("duration_ms"), int)
                    or not 1 <= entry["duration_ms"] <= _MAX_MS):
                raise BatchFailed(
                    f"piste spéciale invalide: {track_id}")
            if kind in ("effect", "adjustment") and (
                    entry.get("effect_kind") not in EFFECT_KINDS
                    or isinstance(entry.get("intensity"), bool)
                    or not isinstance(entry.get("intensity"),
                                      (int, float))
                    or not 0 <= entry["intensity"] <= 1):
                raise BatchFailed(
                    f"piste {kind} invalide: {track_id}")
            if kind == "adjustment" and entry.get(
                    "effect_kind") not in ADJUSTMENT_EFFECT_KINDS:
                raise BatchFailed(
                    f"piste de réglage invalide: {track_id}")
            if kind == "mask" and (
                    entry.get("shape") not in MASK_TRACK_SHAPES
                    or not entry.get("target_track_id")
                    or isinstance(entry.get("radius"), bool)
                    or not isinstance(entry.get("radius"),
                                      (int, float))
                    or not 0 < entry["radius"] <= 1
                    or isinstance(entry.get("strength"), bool)
                    or not isinstance(entry.get("strength"),
                                      (int, float))
                    or not 0 <= entry["strength"] <= 1):
                raise BatchFailed(
                    f"piste de masques invalide: {track_id}")
            if kind == "composition" and (
                    not entry.get("target_track_id")
                    or isinstance(entry.get("opacity"), bool)
                    or not isinstance(entry.get("opacity"),
                                      (int, float))
                    or not 0 <= entry["opacity"] <= 1):
                raise BatchFailed(
                    f"piste de composition invalide: {track_id}")
    # Lot wave2-x02 : séquences (réglages + clips + anti-cycle).
    _seqs = state.get("sequences", {})
    for seq_id, seq in _seqs.items():
        if set(seq) - {"width", "height", "fps_num", "fps_den",
                       "clips"} or not all(
                isinstance(seq.get(k), int)
                and not isinstance(seq.get(k), bool)
                for k in ("width", "height", "fps_num",
                          "fps_den")) or not (
                16 <= seq["width"] <= 7680
                and 16 <= seq["height"] <= 7680
                and 1 <= Fraction(seq["fps_num"],
                                  seq["fps_den"]) <= 120) or not \
                isinstance(seq.get("clips"), dict):
            raise BatchFailed(f"séquence invalide: {seq_id}")
        for cid, c in seq["clips"].items():
            if not isinstance(c, dict) or set(c) - {
                    "asset_id", "track_id", "start_ms",
                    "duration_ms", "nested_sequence_id"} or (
                    isinstance(c.get("start_ms"), bool)
                    or not isinstance(c.get("start_ms"), int)
                    or c["start_ms"] < 0
                    or isinstance(c.get("duration_ms"), bool)
                    or not isinstance(c.get("duration_ms"), int)
                    or c["duration_ms"] <= 0
                    or not _ID_RE.match(str(c.get("asset_id", "")))
                    or not _ID_RE.match(str(c.get("track_id", "")))):
                raise BatchFailed(
                    f"clip de séquence invalide: {seq_id}/{cid}")
            ref = c.get("nested_sequence_id")
            if ref is not None and ref not in _seqs:
                raise BatchFailed(
                    f"séquence {seq_id} : imbriquée inconnue {ref}")
    for cid, c in state["clips"].items():
        ref = c.get("nested_sequence_id")
        if ref is not None and ref not in _seqs:
            raise BatchFailed(
                f"clip {cid} : séquence imbriquée inconnue {ref}")
    _graph = {sid: [c["nested_sequence_id"]
                    for c in seq["clips"].values()
                    if c.get("nested_sequence_id")]
              for sid, seq in _seqs.items()}
    _mark: dict[str, int] = {}

    def _visit(node: str, path: list[str]) -> None:
        if _mark.get(node) == 1:
            raise BatchFailed(
                "séquences imbriquées : cycle "
                + "->".join(path + [node]))
        if _mark.get(node) == 2:
            return
        _mark[node] = 1
        for nxt in _graph.get(node, []):
            _visit(nxt, path + [node])
        _mark[node] = 2

    for _sid in _graph:
        _visit(_sid, [])
    for marker_id, m in state.get("markers", {}).items():
        if isinstance(m.get("at_ms"), bool) \
                or not isinstance(m.get("at_ms"), int) \
                or not 0 <= m["at_ms"] <= _MAX_MS \
                or m.get("color", "yellow") not in MARKER_COLORS \
                or m.get("kind", "note") not in MARKER_KINDS \
                or ("comment" in m and (
                    not isinstance(m["comment"], str)
                    or not m["comment"].strip()
                    or len(m["comment"]) > _MAX_TEXT)):
            raise BatchFailed(f"marqueur invalide: {marker_id}")
    for name, st in state.get("timeline_settings", {}).items():
        if name != "main":
            raise BatchFailed(f"timeline_settings inconnu: {name}")
        for key in ("magnetic_enabled", "loop_enabled"):
            if key in st and not isinstance(st[key], bool):
                raise BatchFailed(f"timeline_settings {key} invalide")
        for key in ("snap_threshold_ms", "in_ms", "out_ms",
                    "playhead_ms", "loop_in_ms", "loop_out_ms"):
            if key in st and (isinstance(st[key], bool)
                              or not isinstance(st[key], int)
                              or not 0 <= st[key] <= _MAX_MS):
                raise BatchFailed(f"timeline_settings {key} invalide")
        if "snap_threshold_ms" in st and not (
                1 <= st["snap_threshold_ms"] <= 5000):
            raise BatchFailed("timeline_settings seuil snap invalide")
        if "in_ms" in st and "out_ms" in st \
                and st["in_ms"] >= st["out_ms"]:
            raise BatchFailed("timeline_settings in/out invalides")
        if "loop_in_ms" in st and "loop_out_ms" in st \
                and st["loop_in_ms"] >= st["loop_out_ms"]:
            raise BatchFailed("timeline_settings boucle invalide")
    _validate_transitions(state)
    _validate_texts(state)


def _validate_keyframes(effect_id: str, effect: dict, clip: dict) -> None:
    frames = effect.get("keyframes")
    if frames is None:
        return
    if not isinstance(frames, dict):
        raise BatchFailed(f"keyframes invalides (dict requis): {effect_id}")
    mask_mode = None
    mask_count = 0
    for key, frame in frames.items():
        if not isinstance(frame, dict) \
                or frame.get("property") not in KEYFRAME_PROPERTIES \
                or isinstance(frame.get("at_ms"), bool) \
                or not isinstance(frame.get("at_ms"), int) \
                or key != f"{frame.get('property')}@{frame.get('at_ms')}" \
                or frame.get("interpolation") not in _INTERPOLATIONS:
            raise BatchFailed(f"keyframe invalide: {effect_id}/{key}")
        if not 0 <= frame["at_ms"] <= clip["duration_ms"]:
            raise BatchFailed(
                f"keyframe hors du clip: {effect_id}/{key} "
                f"(durée {clip['duration_ms']} ms)")
        value = frame.get("value")
        if frame["property"] == KEYFRAME_COLOR_PROPERTY:
            if normalize_keyframe_color(value) != value:
                raise BatchFailed(
                    f"keyframe couleur non normalisée #RRGGBB: "
                    f"{effect_id}/{key}")
            continue
        if frame["property"] == KEYFRAME_MASK_PROPERTY:
            mask_count += 1
            try:
                parsed = parse_mask_value(value)
            except ValueError as exc:
                raise BatchFailed(
                    f"keyframe masque invalide: {effect_id}/{key} "
                    f"({exc})") from None
            if parsed != value:
                raise BatchFailed(
                    f"keyframe masque non normalisée: "
                    f"{effect_id}/{key}")
            if mask_mode is None:
                mask_mode = parsed["mode"]
            elif parsed["mode"] != mask_mode:
                raise BatchFailed(
                    f"keyframe masque: mode constant sur la piste "
                    f"requis ({effect_id})")
            continue
        lo, hi = KEYFRAME_VALUE_BOUNDS[frame["property"]]
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or not lo <= value <= hi \
                or abs(value * 1000 - round(value * 1000)) > 1e-9:
            raise BatchFailed(
                f"keyframe value hors bornes/précision: {effect_id}/{key}")
    if mask_count > _MASK_MAX_POINTS:
        raise BatchFailed(
            f"keyframes masque: {_MASK_MAX_POINTS} points max "
            f"({effect_id})")


def _validate_transitions(state: dict) -> None:
    seen_pairs: dict[tuple[str, str], str] = {}
    for tid, t in state.get("transitions", {}).items():
        src = state["clips"].get(t.get("from_clip_id"))
        dst = state["clips"].get(t.get("to_clip_id"))
        if src is None or dst is None \
                or t["from_clip_id"] == t["to_clip_id"]:
            raise BatchFailed(f"transition {tid}: clips absents ou égaux")
        pair = (t["from_clip_id"], t["to_clip_id"])
        if pair in seen_pairs:
            raise BatchFailed(
                f"transition dupliquée sur la paire {pair}: "
                f"{seen_pairs[pair]} / {tid}")
        seen_pairs[pair] = tid
        if src["track_id"] != dst["track_id"]:
            raise BatchFailed(f"transition {tid}: pistes différentes")
        if src["start_ms"] + src["duration_ms"] != dst["start_ms"]:
            raise BatchFailed(
                f"transition {tid}: clips non adjacents "
                f"({t['from_clip_id']} finit à "
                f"{src['start_ms'] + src['duration_ms']}, "
                f"{t['to_clip_id']} commence à {dst['start_ms']})")
        kind, duration = t.get("transition_kind"), t.get("duration_ms")
        if kind not in TRANSITION_KINDS \
                or isinstance(duration, bool) \
                or not isinstance(duration, int) \
                or not 0 <= duration <= _MAX_MS:
            raise BatchFailed(f"transition {tid}: kind/duration invalides")
        if (kind == "cut") != (duration == 0):
            raise BatchFailed(
                f"transition {tid}: cut <=> duration_ms == 0 requis")
        if duration > min(src["duration_ms"], dst["duration_ms"]):
            raise BatchFailed(
                f"transition {tid}: duration_ms {duration} > plus "
                "petit des deux clips")
        if kind in _DIRECTIONAL_KINDS:
            if t.get("direction") not in _DIRECTIONS:
                raise BatchFailed(f"transition {tid}: direction requise")
        elif "direction" in t:
            raise BatchFailed(f"transition {tid}: direction interdite")
        if kind == "dip_to_color":
            color = t.get("color")
            if not isinstance(color, str) \
                    or not TRANSITION_COLOR_RE.match(color):
                raise BatchFailed(
                    f"transition {tid}: color #RRGGBB requise "
                    "pour dip_to_color")
        elif "color" in t:
            raise BatchFailed(f"transition {tid}: color interdite")


def _validate_texts(state: dict) -> None:
    by_track: dict[str, list[tuple[int, int, str]]] = {}
    for tid, t in state.get("texts", {}).items():
        if isinstance(t.get("start_ms"), bool) \
                or isinstance(t.get("end_ms"), bool) \
                or not isinstance(t.get("start_ms"), int) \
                or not isinstance(t.get("end_ms"), int) \
                or not 0 <= t["start_ms"] < t["end_ms"] <= _MAX_MS \
                or not isinstance(t.get("text"), str) \
                or not t["text"].strip() or len(t["text"]) > _MAX_TEXT \
                or t.get("position", "center") not in _TEXT_POSITIONS \
                or ("template_id" in t
                    and t["template_id"] not in TEXT_TEMPLATES) \
                or ("reveal" in t
                    and t["reveal"] not in ("word_by_word", "pop")) \
                or ("pop_frames" in t
                    and (isinstance(t["pop_frames"], bool)
                         or not isinstance(t["pop_frames"], int)
                         or not 1 <= t["pop_frames"] <= 120)) \
                or ("pop_scale" in t
                    and (isinstance(t["pop_scale"], bool)
                         or not isinstance(t["pop_scale"],
                                           (int, float))
                         or not 0.1 <= t["pop_scale"] <= 2)) \
                or ("pop_overshoot" in t
                    and (isinstance(t["pop_overshoot"], bool)
                         or not isinstance(t["pop_overshoot"],
                                           (int, float))
                         or not 0 <= t["pop_overshoot"] <= 0.5)) \
                or ("pop_easing" in t
                    and t["pop_easing"] not in (
                        "linear", "ease_in", "ease_out",
                        "ease_in_out")) \
                or ("letter_spacing_px" in t
                    and (isinstance(t["letter_spacing_px"], bool)
                         or not isinstance(t["letter_spacing_px"], int)
                         or not 0 <= t["letter_spacing_px"] <= 40)) \
                or ("text_align" in t
                    and t["text_align"] not in (
                        "left", "center", "right")) \
                or ("text_color" in t
                    and t["text_color"] not in (
                        "white", "royal_blue", "yellow", "red",
                        "black")) \
                or any(k in t and (isinstance(t[k], bool)
                                   or not isinstance(t[k], int)
                                   or not 0 <= t[k] <= 12)
                       for k in ("stroke_width_px",
                                 "shadow_depth_px")) \
                or ("font_family" in t
                    and t["font_family"] not in CAPTION_FONT_FAMILIES) \
                or ("font_size_px" in t
                    and (isinstance(t["font_size_px"], bool)
                         or not isinstance(t["font_size_px"], int)
                         or not 12 <= t["font_size_px"] <= 160)) \
                or ("font_weight" in t
                    and t["font_weight"] not in ("normal", "bold")) \
                or ("line_spacing_px" in t \
                    and (isinstance(t["line_spacing_px"], bool) \
                         or not isinstance(t["line_spacing_px"], int) \
                         or not 0 <= t["line_spacing_px"] <= 80)) \
                or ("text_gradient" in t \
                    and t["text_gradient"] not in ( \
                        "off", "royal_violet", "sunset", "gold")) \
                or ("reflection_strength" in t \
                    and (isinstance(t["reflection_strength"], bool) \
                         or not isinstance( \
                             t["reflection_strength"], (int, float)) \
                         or not 0 <= t["reflection_strength"] <= 1)) \
                or (t.get("reveal") == "word_by_word" \
                    and (t.get("line_spacing_px") \
                         or t.get("text_gradient") not in (None, "off") \
                         or t.get("reflection_strength"))) \
                or ("glow_strength" in t
                    and (isinstance(t["glow_strength"], bool)
                         or not isinstance(t["glow_strength"],
                                           (int, float))
                         or not 0 <= t["glow_strength"] <= 1)) \
                or not isinstance(t.get("track_id"), str):
            raise BatchFailed(f"texte invalide: {tid}")
        if "language" in t and t["language"] not in TEXT_LANGUAGES:
            raise BatchFailed(f"texte invalide (language): {tid}")
        for count in ("spell_issue_count",
                      "linguistic_issue_count",
                      "translation_unknown_count"):
            if count in t and (
                    isinstance(t[count], bool)
                    or not isinstance(t[count], int)
                    or not 0 <= t[count] <= 500):
                raise BatchFailed(f"texte invalide ({count}): {tid}")
        by_track.setdefault(t["track_id"], []).append(
            (t["start_ms"], t["end_ms"], tid))
    for track, spans in by_track.items():
        spans.sort()
        for (_, prev_end, prev), (start, _, tid) in zip(spans, spans[1:]):
            if start < prev_end:
                raise BatchFailed(
                    f"chevauchement de textes sur {track}: {prev} / {tid}")


def _canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


# ------------------------------------------------------------ historique
@dataclass(frozen=True)
class BatchResult:
    state_id: str
    parent_state_id: str
    revision: int
    label: str
    operation_count: int
    plan_hash: str
    state_hash: str


@dataclass(frozen=True)
class StateInfo:
    state_id: str
    parent_id: Optional[str]
    children: tuple[str, ...]
    label: str
    operation_count: int
    state_hash: str
    is_head: bool


@dataclass
class _Node:
    state_id: str
    parent_id: Optional[str]
    label: str
    operations: tuple[dict, ...]
    snapshot: dict
    children: list[str] = field(default_factory=list)


class AtomicHistory:
    """Graphe d'états : un lot commité = un nœud = un pas d'undo."""

    def __init__(self, initial_state: Optional[Mapping] = None,
                 label: str = "état initial"):
        state = ({"clips": {}, "captions": {}, "effects": {}}
                 if initial_state is None else copy.deepcopy(dict(initial_state)))
        try:
            _validate_state(state)
        except (BatchFailed, KeyError, TypeError) as exc:
            raise OperationValidationError(
                f"état initial invalide: {exc}") from exc
        self._nodes: dict[str, _Node] = {}
        self._counter = 0
        self._revision = 0
        self._preferred: dict[str, str] = {}   # parent -> enfant désigné
        root = self._new_node(None, label, (), state)
        self._head = root.state_id

    # -- lecture ------------------------------------------------------
    @property
    def head_id(self) -> str:
        return self._head

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def state(self) -> dict:
        """Copie profonde : l'appelant ne peut pas muter l'historique."""
        return copy.deepcopy(self._nodes[self._head].snapshot)

    @property
    def state_hash(self) -> str:
        return _canonical_hash(self._nodes[self._head].snapshot)

    def history(self) -> tuple[StateInfo, ...]:
        return tuple(
            StateInfo(n.state_id, n.parent_id, tuple(n.children), n.label,
                      len(n.operations), _canonical_hash(n.snapshot),
                      n.state_id == self._head)
            for n in self._nodes.values())

    def _new_node(self, parent_id, label, operations, snapshot) -> _Node:
        self._counter += 1
        node = _Node(f"state_{self._counter:06d}", parent_id, label,
                     operations, snapshot)
        self._nodes[node.state_id] = node
        if parent_id is not None:
            self._nodes[parent_id].children.append(node.state_id)
        return node

    # -- lot atomique -------------------------------------------------
    def apply_batch(self, label: str, operations: Sequence[Operation],
                    *, expected_head_id: Optional[str] = None,
                    expected_revision: Optional[int] = None) -> BatchResult:
        """Applique le lot entièrement ou pas du tout ; un seul pas d'undo.

        ``expected_head_id``/``expected_revision`` lient le lot à la base
        prévisualisée : si l'humain a édité entre-temps, refus propre
        (``revision_conflict``), aucune fusion automatique (t14-a §9.2).
        """
        if not isinstance(label, str) or not label.strip() \
                or len(label) > _MAX_LABEL:
            raise OperationValidationError("label de lot invalide")
        if operations is None or isinstance(operations, (str, bytes)):
            raise OperationValidationError("lot: séquence d'Operation requise")
        ops = list(operations)
        if not ops:
            raise OperationValidationError("lot vide refusé")
        if len(ops) > MAX_OPERATIONS:
            raise OperationLimitExceeded(
                f"lot trop grand: {len(ops)} > {MAX_OPERATIONS}")
        for i, op in enumerate(ops):
            if not isinstance(op, Operation):
                raise OperationValidationError(
                    f"opération {i} non typée: {type(op).__name__}",
                    op_index=i)
        # Revalidation défensive : un Operation forgé (object.__new__)
        # ne doit pas contourner la liste blanche.
        ops = [self._revalidate(i, op) for i, op in enumerate(ops)]

        if expected_head_id is not None and expected_head_id != self._head:
            raise RevisionConflict(
                "base du lot périmée", expected=expected_head_id,
                current=self._head, revision=self._revision)
        if expected_revision is not None \
                and expected_revision != self._revision:
            raise RevisionConflict(
                "révision du lot périmée", expected=expected_revision,
                current=self._revision)

        parent = self._nodes[self._head]
        pre_snapshot = copy.deepcopy(parent.snapshot)   # snapshot pré-lot
        pre_head, pre_revision = self._head, self._revision
        pre_preferred = dict(self._preferred)
        plan_hash = _canonical_hash({
            "base_state_id": pre_head, "label": label,
            "operations": [op.to_dict() for op in ops]})
        working = copy.deepcopy(pre_snapshot)
        try:
            for i, op in enumerate(ops):
                try:
                    _guard_locked_tracks(working, op)
                    _HANDLERS[op.kind](working, op.params)
                except BatchFailed as exc:
                    exc.details.setdefault("op_index", i)
                    exc.details.setdefault("kind", op.kind)
                    raise
                except Exception as exc:  # panic simulé / bug handler
                    raise BatchPanic(
                        f"panic à l'opération {i} ({op.kind}): "
                        f"{type(exc).__name__}",
                        op_index=i, kind=op.kind) from exc
            _validate_state(working)
        except BatchFailed:
            # Rollback explicite sur le snapshot pré-lot : même si un
            # handler avait contaminé l'état partagé, on restaure.
            parent.snapshot = pre_snapshot
            self._head, self._revision = pre_head, pre_revision
            self._preferred = pre_preferred
            raise

        node = self._new_node(pre_head, label,
                              tuple(op.to_dict() for op in ops), working)
        self._head = node.state_id
        self._preferred[pre_head] = node.state_id
        self._revision += 1
        return BatchResult(node.state_id, pre_head, self._revision, label,
                           len(ops), plan_hash, _canonical_hash(working))

    @staticmethod
    def _revalidate(index: int, op: Operation) -> Operation:
        try:
            return Operation(op.kind, dict(op.params))
        except OperationsError as exc:
            exc.details.setdefault("op_index", index)
            raise
        except Exception as exc:  # Operation forgée, attributs absents…
            raise OperationValidationError(
                f"opération {index} illisible: {type(exc).__name__}",
                op_index=index) from exc

    # -- undo / redo / goto branchants --------------------------------
    def undo(self) -> str:
        """Recule d'un lot entier. Le futur reste une branche atteignable."""
        node = self._nodes[self._head]
        if node.parent_id is None:
            raise UndoUnavailable("aucun lot à annuler (état initial)")
        self._preferred[node.parent_id] = node.state_id
        self._head = node.parent_id
        self._revision += 1
        return self._head

    def redo(self, target_state_id: Optional[str] = None) -> str:
        """Avance vers l'enfant désigné ; ambiguïté = refus, jamais un choix
        silencieux. ``target_state_id`` désigne explicitement la branche."""
        node = self._nodes[self._head]
        if target_state_id is not None:
            if target_state_id not in node.children:
                raise RedoUnavailable(
                    f"{target_state_id} n'est pas un enfant de {self._head}",
                    candidates=tuple(node.children))
            target = target_state_id
        elif not node.children:
            raise RedoUnavailable("aucun futur à refaire")
        elif self._preferred.get(self._head) in node.children:
            target = self._preferred[self._head]
        elif len(node.children) == 1:
            target = node.children[0]
        else:
            raise RedoAmbiguous(
                "plusieurs branches: désigner target_state_id",
                candidates=tuple(node.children))
        self._preferred[self._head] = target
        self._head = target
        self._revision += 1
        return self._head

    def goto(self, state_id: str) -> str:
        """Déplace head vers un état quelconque du graphe, sans effacer.

        Arriver par goto ne désigne aucune branche enfant : un redo
        ultérieur avec plusieurs enfants sera donc ambigu (t14-a §7.1).
        """
        if state_id not in self._nodes:
            raise StateNotFound(f"état inconnu: {state_id}",
                                state_id=state_id)
        if state_id != self._head:
            self._head = state_id
            self._preferred.pop(state_id, None)
            self._revision += 1
        return self._head
