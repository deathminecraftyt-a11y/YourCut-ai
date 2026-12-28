"""Outils YourCut des 7 modes unifiés (intégration 2026-12-26).

Contexte : Mahmoudi a demandé un seul logiciel YourCut à 7 modes
(Montage central connecté, Animation, Sound, Photo & Design,
VFX & 3D, YourCut CapCut, YourCut Motion), bouton rond flottant,
export dans chaque mode, aucun mode IA/MCP ni Export séparé, et
chaque fonctionnalité utilisable par l'IA via le MCP unique.

Ce module branche les 10 commandes du noyau unifié
(``yourcut/web/core.js``, commandes web ``yourcut.<objet>.<verbe>``)
au serveur MCP du repo, sous les noms plats canoniques du registre
gelé (``yourcut.<objet>[_<qualificatif>]_<verbe>`` ; le gel et la
table des scopes interdisent les noms à points). Correspondance
exacte consignée dans ``yourcut/registry/features.json`` :

==============================  ===========================commande web (core.js)          outil MCP repo
==============================  ===========================yourcut.modes.list              yourcut.mode_list
yourcut.mode.switch             yourcut.mode_set
yourcut.project.get             yourcut.project_unified_get
yourcut.clip.add                yourcut.clip_create
yourcut.clip.update             yourcut.clip_update
yourcut.clip.delete             yourcut.clip_delete
yourcut.template.list           yourcut.template_unified_list
yourcut.template.apply          yourcut.template_apply
yourcut.template.add_to_montage yourcut.template_montage_create
yourcut.export.describe         yourcut.export_format_list
==============================  ===========================
``project_unified_get`` / ``template_unified_list`` sont distincts
de ``project_get`` / ``template_list`` existants (bundles et
catalogue Craft) : le projet unifié 7 modes est un magasin local
séparé (``.yourcut-unified-project.json`` à la racine du serveur,
écriture atomique), même schéma ``yourcut.unified/1`` que le noyau
web. Lectures directes ; écritures en approbation renforcée signée
+ ``idempotency_key``, même patron que ``extra_tools``.

Lot wave35 (2026-12-27, aucun nouvel outil) : templates
personnalisés création/modification persistés/versionnés
(726/727, ``custom_template`` de template_montage_create, listés
par template_unified_list, applicables par template_apply) et
``params.wave35`` typé procédural local étiqueté (747 réfraction,
752 rigging, 754-756 fluides/fumée/feu, 760 suivi caméra,
761 reconstruction, 769 rendu distribué local, 770 preview 3D
proxy, 775 ProRes RAW decode-only, 778 CineForm, 780 MPEG-4
Part 2 via FFmpeg système) rendu/persisté à l'écriture approuvée
(clip_create/clip_update/template_montage_create), capacités
relues par export_format_list. Voir wave35_procedural.py pour les
limites honnêtes (ni Blender/Mantaflow/COLMAP/ferme réseau).

Licences : code propre YourCut. YourCut CapCut prend pour projet
de référence CapCraft (bearcraft-studios/capcraft-android,
réimplémentation open source de CapCut Android, Kotlin + Rust,
bêta v0.0.4, AGPL-3.0-or-later ; CapCraft crédite lui-même
jub0t/Concat comme origine). Aucun code CapCraft ni Concat
(AGPL) n'a été lu ni copié : réimplémentation propre clean-room
depuis les fonctionnalités/comportements publics, ou module
séparé AGPL juridiquement propre si décidé et documenté au
registre. YourCut Motion : concepts AbsentMotion (Apache-2.0),
aucun code copié dans ce lot ; attribution/NOTICE requis si du
code est repris plus tard. « CapCut » est une marque tierce :
nom interne de mode, risque à traiter avant publication.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import secrets
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Mapping

from yourcut.mcp.anim_text import (AnimError, normalize_anim,
                                   render_anim)
from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE
from yourcut.mcp.wave35_procedural import (
    WAVE35_KINDS, Wave35Error, execute_wave35, format_capabilities,
    normalize_wave35)

__all__ = ["MODES_TOOL_SPECS", "ModesToolError", "call_modes",
           "validate_modes", "MODES_READ_TOOLS", "MODES_WRITE_TOOLS",
           "MODES", "TEMPLATES", "SEQUENCE_TEMPLATES", "LAYOUTS",
           "WEB_COMMANDS",
           "CLIP_PARAMS_SCHEMA", "normalize_clip_params"]

MODES = [
    {"id": "montage", "name": "YourCut Montage", "short": "Montage",
     "central": True, "existing_base": "craft/filmcraft"},
    {"id": "animation", "name": "YourCut Animation",
     "short": "Animation", "central": False,
     "existing_base": "craft/effectcraft"},
    {"id": "sound", "name": "YourCut Sound", "short": "Sound",
     "central": False, "existing_base": "craft/soundcraft"},
    {"id": "photo", "name": "YourCut Photo & Design",
     "short": "Photo", "central": False, "existing_base": None},
    {"id": "vfx", "name": "YourCut VFX & 3D", "short": "VFX & 3D",
     "central": False, "existing_base": None},
    {"id": "capcut", "name": "YourCut CapCut", "short": "CapCut",
     "central": False, "existing_base": None,
     "reference": "CapCraft (bearcraft-studios/capcraft-android, "
                  "AGPL-3.0-or-later) : réimplémentation propre "
                  "clean-room, aucun code AGPL lu/copié ; CapCraft "
                  "crédite lui-même jub0t/Concat comme origine"},
    {"id": "motion", "name": "YourCut Motion", "short": "Motion",
     "central": False, "existing_base": None,
     "reference": "AbsentMotion (Apache-2.0) : concepts adaptés, "
                  "aucun code copié dans ce lot"},
]
MODE_IDS = [m["id"] for m in MODES]
_MODE_BY_ID = {m["id"]: m for m in MODES}

# Templates utilisables du noyau unifié (mêmes ids/paramètres que
# yourcut/web/core.js ; le test de cohérence du registre vérifie la
# correspondance des outils, pas une copie de cette liste).
TEMPLATES = [
    {"id": "titre-royal", "name": "Titre royal", "mode": "animation",
     "category": "Titre", "text": "QUANTUM PRÉSENTE",
     "params": {"duration": 3.5, "color": "#93c5fd",
                "easing": "spring", "scale": 1.15}},
    {"id": "short-hook", "name": "Short — accroche", "mode": "capcut",
     "category": "Shorts", "text": "Attends la fin…",
     "params": {"duration": 5, "ratio": "9:16", "filter": "chaud",
                "captionStyle": "karaoke",
                "cues": [
                    {"id": "cue-1", "start": 0, "end": 1.6,
                     "text": "Attends la fin…"},
                    {"id": "cue-2", "start": 1.6, "end": 3.2,
                     "text": "Tu vas voir le résultat"},
                    {"id": "cue-3", "start": 3.2, "end": 5,
                     "text": "Abonne-toi !"}],
                "sticker": {"enabled": True, "text": "🔥",
                            "size": 92, "x": 0.82, "y": 0.2,
                            "animation": "rebond", "speed": 1},
                "mask": {"shape": "arrondi", "x": 0.5, "y": 0.5,
                         "width": 0.92, "height": 0.86,
                         "feather": 0, "invert": False}}},
    {"id": "short-chroma", "name": "Short — fond vert",
     "mode": "capcut", "category": "Shorts",
     "text": "Je suis détouré !",
     "params": {"duration": 5, "ratio": "9:16", "filter": "froid",
                "captionStyle": "bloc",
                "cues": [
                    {"id": "cue-1", "start": 0, "end": 2.5,
                     "text": "Je suis détouré !"},
                    {"id": "cue-2", "start": 2.5, "end": 5,
                     "text": "Sans fond vert"}],
                "chromaKey": {"enabled": True, "color": "#00ff00",
                              "tolerance": 0.42, "softness": 0.18},
                "mask": {"shape": "cercle", "x": 0.5, "y": 0.46,
                         "width": 0.78, "height": 0.62,
                         "feather": 0, "invert": False},
                "sticker": {"enabled": True, "text": "✨",
                            "size": 80, "x": 0.16, "y": 0.18,
                            "animation": "pulse", "speed": 1.2}}},
    {"id": "motion-logo", "name": "Motion — logo pop",
     "mode": "motion", "category": "Motion", "text": "YourCut",
     "params": {"duration": 2.5, "effect": "glow",
                "easing": "elastic", "rotation": 12,
                "keyframes": [
                    {"time": 0, "x": -180, "y": 60, "scale": 0.4,
                     "opacity": 0, "rotation": -18,
                     "easing": "elastic"},
                    {"time": 1.13, "x": 0, "y": 0, "scale": 1.15,
                     "opacity": 1, "rotation": 4,
                     "easing": "smooth"},
                    {"time": 2.5, "x": 0, "y": -30, "scale": 1,
                     "opacity": 1, "rotation": 0,
                     "easing": "smooth"}]}},
    {"id": "motion-trajectoire", "name": "Motion — trajectoire",
     "mode": "motion", "category": "Motion", "text": "Quantum",
     "params": {"duration": 4, "effect": "echo",
                "easing": "smooth", "rotation": 0,
                "keyframes": [
                    {"time": 0, "x": -260, "y": 120, "scale": 0.6,
                     "opacity": 0, "rotation": -24,
                     "easing": "smooth"},
                    {"time": 1.2, "x": -60, "y": -80, "scale": 1,
                     "opacity": 1, "rotation": 10,
                     "easing": "bounce"},
                    {"time": 2.6, "x": 140, "y": 40, "scale": 1.25,
                     "opacity": 1, "rotation": -6,
                     "easing": "elastic"},
                    {"time": 4, "x": 0, "y": 0, "scale": 1,
                     "opacity": 1, "rotation": 0,
                     "easing": "smooth"}]}},
    {"id": "miniature", "name": "Miniature choc", "mode": "photo",
     "category": "Design", "text": "INCROYABLE !",
     "params": {"duration": 4, "brightness": 110, "contrast": 125,
                "saturation": 140}},
    {"id": "vfx-particules", "name": "VFX — particules",
     "mode": "vfx", "category": "VFX", "text": "ÉNERGIE",
     "params": {"duration": 4, "particles": 140, "rotation": 35,
                "glow": 28}},
    {"id": "sound-beat", "name": "Sound — beat simple",
     "mode": "sound", "category": "Audio", "text": "Beat Quantum",
     "params": {"duration": 4, "frequency": 220, "gain": 0.5,
                "tempo": 120}},
    {"id": "montage-intro", "name": "Montage — intro",
     "mode": "montage", "category": "Montage",
     "text": "Nouvelle vidéo",
     "params": {"duration": 3, "transition": "fondu",
                "color": "#1d4ed8"}},
]
TEMPLATE_IDS = [t["id"] for t in TEMPLATES]

# Lot 29 (2026-12-27, ids 23/24/28/39, aucun nouvel outil) :
# - layouts de montage compact/professionnel persistés dans le
#   projet unifié via yourcut.mode_set (layout) et relus par
#   mode_list/project_unified_get ;
# - profils d'utilisation (mode+layout nommés) créés/activés par
#   mode_set (profile_id/profile_name), listés par mode_list ;
# - modèles de séquences : templates multi-clips instanciés en
#   clips réels du Montage par template_montage_create, listés par
#   template_unified_list (kind=sequence), brouillon par
#   template_apply.
LAYOUTS = {
    "standard": {"density": "standard", "panel_width_px": 320,
                 "timeline_height_px": 220,
                 "panels": ["medias", "preview", "timeline",
                            "inspecteur"]},
    "compact": {"density": "compact", "panel_width_px": 220,
                "timeline_height_px": 140,
                "panels": ["preview", "timeline"]},
    "professional": {"density": "professional",
                     "panel_width_px": 380,
                     "timeline_height_px": 320,
                     "panels": ["medias", "preview", "timeline",
                                "inspecteur", "scopes",
                                "audio_meters", "historique"]},
}
LAYOUT_IDS = list(LAYOUTS)

SEQUENCE_TEMPLATES = [
    {"id": "seq-intro-plan-outro", "name": "Séquence intro-plan-outro",
     "mode": "montage", "category": "Séquence", "kind": "sequence",
     "clips": [
         {"title": "Intro", "text": "Nouvelle vidéo", "type": "title",
          "track": "V2", "duration": 3, "sourceMode": "animation",
          "params": {"transition": "fondu"}},
         {"title": "Plan principal", "text": "", "type": "scene",
          "track": "V1", "duration": 8, "sourceMode": "montage",
          "params": {}},
         {"title": "Outro", "text": "Abonne-toi !", "type": "title",
          "track": "V2", "duration": 3, "sourceMode": "capcut",
          "params": {"transition": "fondu"}}]},
    {"id": "seq-short-hook", "name": "Séquence short accroche",
     "mode": "capcut", "category": "Séquence", "kind": "sequence",
     "clips": [
         {"title": "Accroche", "text": "Attends la fin…",
          "type": "text", "track": "V2", "duration": 2,
          "sourceMode": "capcut", "params": {"ratio": "9:16"}},
         {"title": "Révélation", "text": "Tu vas voir le résultat",
          "type": "scene", "track": "V1", "duration": 5,
          "sourceMode": "montage", "params": {"ratio": "9:16"}},
         {"title": "Appel", "text": "Abonne-toi !", "type": "text",
          "track": "V2", "duration": 2, "sourceMode": "capcut",
          "params": {"ratio": "9:16"}}]},
    {"id": "seq-tutoriel", "name": "Séquence tutoriel",
     "mode": "montage", "category": "Séquence", "kind": "sequence",
     "clips": [
         {"title": "Titre tutoriel", "text": "Comment faire",
          "type": "title", "track": "V2", "duration": 3,
          "sourceMode": "animation", "params": {}},
         {"title": "Étape 1", "text": "Première étape",
          "type": "scene", "track": "V1", "duration": 10,
          "sourceMode": "montage", "params": {}},
         {"title": "Étape 2", "text": "Deuxième étape",
          "type": "scene", "track": "V1", "duration": 10,
          "sourceMode": "montage", "params": {}},
         {"title": "Conclusion", "text": "À toi de jouer",
          "type": "title", "track": "V2", "duration": 3,
          "sourceMode": "animation", "params": {}}]},
]
SEQUENCE_TEMPLATE_IDS = [t["id"] for t in SEQUENCE_TEMPLATES]
ALL_TEMPLATE_IDS = TEMPLATE_IDS + SEQUENCE_TEMPLATE_IDS

EXPORT_FORMATS = {
    "montage": ["webm", "png", "srt", "vtt", "json projet"],
    "animation": ["webm", "png", "json projet"],
    "sound": ["wav", "json projet"],
    "photo": ["png", "json projet"],
    "vfx": ["webm", "png", "json projet"],
    "capcut": ["webm", "png", "srt", "vtt", "json projet"],
    "motion": ["webm", "png", "json projet"],
}

# Commande web (core.js) -> outil MCP repo, source de la
# correspondance vérifiée par le test de cohérence du registre.
WEB_COMMANDS = {
    "yourcut.modes.list": "yourcut.mode_list",
    "yourcut.mode.switch": "yourcut.mode_set",
    "yourcut.project.get": "yourcut.project_unified_get",
    "yourcut.clip.add": "yourcut.clip_create",
    "yourcut.clip.update": "yourcut.clip_update",
    "yourcut.clip.delete": "yourcut.clip_delete",
    "yourcut.template.list": "yourcut.template_unified_list",
    "yourcut.template.apply": "yourcut.template_apply",
    "yourcut.template.add_to_montage":
        "yourcut.template_montage_create",
    "yourcut.export.describe": "yourcut.export_format_list",
    # Lot 3 (2026-12-27) : commandes web CapCut/Motion branchées sur
    # les outils existants (plafond 130 outils respecté, aucun nouvel
    # outil) via params typés validés ci-dessous.
    "yourcut.caption.cues_set": "yourcut.clip_update",
    "yourcut.caption.export": "yourcut.export_format_list",
    "yourcut.capcut.effect_set": "yourcut.clip_update",
    "yourcut.motion.keyframes_set": "yourcut.clip_update",
    "yourcut.motion.evaluate": "yourcut.project_unified_get",
}

_LOCK = threading.Lock()
_TRACKS = ["V1", "V2", "V3", "A1", "A2"]
_CLIP_TYPES = ["element", "title", "scene", "text", "audio",
               "image", "video"]


class ModesToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


def _spec(name, description, scope, properties, required, *,
          read_only=False, destructive=False):
    return {
        "name": name, "description": description, "scope": scope,
        "annotations": {"readOnlyHint": read_only,
                        "destructiveHint": destructive,
                        "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object",
                         "additionalProperties": True},
    }


_MODE = _p({"type": "string", "enum": MODE_IDS},
           "Mode YourCut : montage (central), animation, sound, "
           "photo, vfx, capcut ou motion.")
_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement "
           "la même en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au "
               "premier appel ; réappelle avec les mêmes "
               "paramètres après approbation humaine dans YourCut.")
_PARAMS = _p({"type": "object"},
             "Paramètres de l'élément, fusionnés avec ceux "
             "existants. Clés lot 3 validées strictement : "
             "filter (aucun/vivid/chaud/froid/mono), "
             "captionStyle, cues [{start,end,text}] exportables "
             "SRT/VTT, chromaKey, mask, sticker animé, "
             "keyframes Motion [{time,x,y,scale,opacity,"
             "rotation,easing}] courbe par segment. "
             "Clé wave35 typée procédurale locale étiquetée : "
             "{kind refraction/rigging3d/fluid/smoke/fire/"
             "camera_track/scene_reconstruct/render_distributed/"
             "preview3d/prores_raw/cineform/mpeg4_part2, ...} "
             "rendue/persistée à l'écriture approuvée. "
             "Lot wave50-31 animation/texte : anim {operation} "
             "face_track(305) hair_matte(318) video_animation(338) "
             "shapes(339) logo_animation(340) animation_2d(342) "
             "font_library(419) "
             "rendu PNG mesuré, preuve params.anim_proof. "
             "Lot wave3-lot02 physique/squelette : anim "
             "{operation} physics_simulate(365) gravity(366) "
             "collision(367) spring(368) "
             "deform_character(369) rig_validate(370) "
             "skeleton_2d(371) skeleton_3d(372) "
             "path_follow(373) text_stagger(374), paramètres "
             "typés bornés par opération (animation_wave3_"
             "lot02.py), rendu PNG mesuré, preuve "
             "params.anim_proof. "
             "Lot wave5 animation359 : anim {operation} "
             "light_animation(359) depth_animation(360) "
             "procedural_animation(361) "
             "expression_animation(362) "
             "script_animation(363) "
             "particles_animation(364), paramètres typés "
             "bornés par opération (animation_wave5_359.py), "
             "rendu PNG mesuré, preuve params.anim_proof.")
_TEMPLATE_ID = _p({"type": "string", "minLength": 1,
                   "maxLength": 64,
                   "pattern": r"^[A-Za-z0-9_.-]+$"},
                  "Identifiant du template unifié intégré ou "
                  "personnalisé (voir "
                  "yourcut.template_unified_list).")
_CUSTOM_TEMPLATE = _p(
    {"type": "object"},
    "Template personnalisé (726/727) : {action create/edit, "
    "template_id (requis en edit, optionnel en create), name, "
    "mode, category, text, params, add_to_montage bool}. "
    "Persisté/versionné dans le projet unifié ; les templates "
    "intégrés sont en lecture seule.")
_UI = _p({"type": "object"},
         "Opération d'interface (lot wave50-22) : "
         "{operation: theme_set, theme_mode: light|dark|system} ; "
         "{operation: theme_customize, preset: royal|saphir|"
         "ardoise|ocean, glass: subtle|balanced|crystal} ; "
         "{operation: color_set, theme_mode: light|dark, token, "
         "hex: #rrggbb} (contraste texte/fond >= 4.5 exigé) ; "
         "{operation: tab_activate, group_id?, window_id} ; "
         "{operation: global_search, query, scope?: all|projects|"
         "assets|templates|settings} ; {operation: "
         "shortcuts_list, platform?: mac|windows|linux|other} ; "
         "{operation: tooltips_list, control_ids?} ; {operation: "
         "tutorial_start, tutorial_id} ; {operation: "
         "onboarding_state} ; {operation: onboarding_update, "
         "choice?: quantum|local, action?: skip|"
         "complete_first_project} ; {operation: guide_advance, "
         "guide_id, action: next|back|progress} ; {operation: "
         "favorite_toggle, asset_id} ; {operation: "
         "panel_set_collapsed, panel_id, collapsed} ; "
         "{operation: zoom_set, factor: 0.75..2.0} ; {operation: "
         "touch_audit, targets: [{id,w,h}], min_px?} ; "
         "{operation: focus_order, elements: [{id,tabindex?,x?,"
         "y?,disabled?,focusable?}]} ; {operation: layout_save, "
         "layout_id, panels: [{panel,x,y,w,h,screen?}]}. "
         "Lot wave50-28 (sécurité/accessibilité/plateformes, "
         "aucun nouvel outil) : {operation: layout_restore, "
         "layout_id, screens?} (1052) ; {operation: "
         "display_scale, css_w, css_h, dpr} (1054) ; "
         "{operation: connection_status, transport: "
         "https|http|local, tls_verified?, pkce?} (1056) ; "
         "{operation: session_create, session_id, user_id, "
         "ttl_minutes?, now_epoch?} / sessions_list / "
         "session_revoke (1058) ; {operation: "
         "user_permissions_set, user_id, role: "
         "viewer|editor|admin} / permission_check {user_id, "
         "action} (1060) ; {operation: transfer_check, "
         "direction, destination, size_bytes, approved?, "
         "contains_private?} (1066) ; {operation: "
         "secure_delete_fixture, fixture_id, confirm: true} "
         "(1067, fixtures .yourcut-fixtures/ seulement) ; "
         "{operation: access_record, asset_id, actor_id, "
         "action} / access_history {asset_id?} (1068, chaîne "
         "de hash) ; {operation: api_key_status, key_id, "
         "storage: vault|env|plain|absent, present?} (1070, "
         "jamais de valeur) ; {operation: access_grant, "
         "grant_id, user_id, asset_id, permission} / "
         "access_check / access_revoke {grant_id} (1078) ; "
         "{operation: asset_privacy_set, asset_id, "
         "visibility: private|shared} / "
         "asset_privacy_status {asset_id} (1079, aucun "
         "chemin/URL) ; {operation: keyboard_audit, "
         "elements} (1081) ; {operation: "
         "screen_reader_audit, controls} (1082) ; "
         "{operation: reduced_motion_set, enabled, source?} "
         "(1085) ; {operation: touch_targets_audit, "
         "targets, min_px?} (1086) ; {operation: "
         "accessible_controls_audit, controls} (1087) ; "
         "{operation: platform_check, platform: windows|"
         "macos|android|ipados|tablet|touch|mouse} "
         "(1089/1090/1092-1096, appareil réel non testé). "
         "Lot wave5 access1071 (1071/1080/1083/1084, aucun nouvel "
         "outil) : {operation: secret_reference_set, secret_id, "
         "reference: vault://…|env:NOM|keyring://…} / "
         "secret_reference_list / secret_reference_rotate / "
         "secret_reference_revoke / secret_reference_check "
         "{secret_id} (1071, références seulement, valeur brute "
         "refusée, présence env sans lire la valeur, aucun vault "
         "contacté) ; {operation: asset_rights_set, asset_id, "
         "license, attribution?, source?} / asset_rights_check "
         "{asset_id, use: commercial|noncommercial} / "
         "asset_rights_export_check {asset_ids, use} (1080, "
         "manifeste d'attributions, inconnu bloque) ; "
         "{operation: screen_reader_audit_web} (1082, audit "
         "mesuré du vrai yourcut/web/index.html, noms calculés, "
         "aucun lecteur d'écran réel) ; {operation: "
         "contrast_check, pairs: [{id,foreground,background,"
         "large_text?}]} / high_contrast_set {enabled} (1083, "
         "ratios WCAG mesurés) ; {operation: text_scale_set, "
         "scale: 0.85..2.0} (1084).")
_LAYOUT = _p({"type": "string", "enum": LAYOUT_IDS},
             "Disposition du montage : standard, compact (id 23, "
             "panneaux réduits) ou professional (id 24, panneaux "
             "scopes/mètres/historique). Persistée et relue par "
             "yourcut.mode_list.")
_PROFILE_ID = _p({"type": "string", "minLength": 1,
                  "maxLength": 64,
                  "pattern": r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$"},
                 "Identifiant du profil d'utilisation (id 28). "
                 "Avec profile_name : crée/met à jour et active le "
                 "profil ; seul : active le profil existant.")
_PROFILE_NAME = _p({"type": "string", "minLength": 1,
                    "maxLength": 120},
                   "Nom affiché du profil d'utilisation à créer "
                   "avec le mode/layout courants.")


def _write_props(extra: Mapping[str, Any]) -> dict:
    return {**extra, "idempotency_key": _IDEM,
            "approval_request_id": _APPROVAL}


MODES_TOOL_SPECS: list[dict[str, Any]] = [
    _spec("yourcut.mode_list",
          "Liste les 7 modes YourCut du logiciel unifié (Montage "
          "central connecté, Animation, Sound, Photo & Design, "
          "VFX & 3D, YourCut CapCut, YourCut Motion) et le mode "
          "actif, le layout (standard/compact/professional) et "
          "les profils d'utilisation du projet unifié. Lecture "
          "seule.", SCOPE_READ,
          {}, [], read_only=True),
    _spec("yourcut.mode_set",
          "Change le mode actif du projet unifié 7 modes (même "
          "action que le bouton rond flottant) et/ou applique "
          "une opération d'interface ui (lot wave50-22, ids "
          "1026-1028 thèmes/couleurs, 1032 onglet, 1033 "
          "recherche globale, 1039 raccourcis, 1040 infobulles, "
          "1041 tutoriel, 1042 prise en main, 1043 guide, 1045 "
          "favori, 1046 panneau repliable, 1047 zoom, 1048 "
          "audit tactile, 1049 ordre de focus clavier, 1051 "
          "disposition sauvegardée ; lot wave50-28 ids "
          "1052/1054/1056/1058/1060/1066-1068/1070/1078/"
          "1079/1081/1082/1085-1087/1089/1090/1092-1096 "
          "sécurité/accessibilité/plateformes via ui ; "
          "état persisté dans le "
          "projet unifié, relu par yourcut.project_unified_get) ; "
          "et/ou layout compact/professionnel et profil "
          "d'utilisation (profile_id/profile_name). "
          "Approbation renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({"mode": _MODE, "ui": _UI, "layout": _LAYOUT,
                        "profile_id": _PROFILE_ID,
                        "profile_name": _PROFILE_NAME}),
          ["idempotency_key"]),
    _spec("yourcut.project_unified_get",
          "Lit le projet central unifié 7 modes (mode actif, "
          "clips du Montage, révision). Distinct de "
          "yourcut.project_get (bundles Craft). Lecture seule.",
          SCOPE_READ, {}, [], read_only=True),
    _spec("yourcut.clip_create",
          "Ajoute un clip/élément au Montage central du projet "
          "unifié, depuis n'importe quel mode. Approbation "
          "renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "title": _p({"type": "string", "maxLength": 200},
                          "Titre du clip (défaut : nom du mode "
                          "source)."),
              "text": _p({"type": "string", "maxLength": 2000,
                          "default": ""},
                         "Texte affiché par le clip."),
              "type": _p({"type": "string", "enum": _CLIP_TYPES,
                          "default": "element"},
                         "Type d'élément du clip."),
              "start": _p({"type": "number", "minimum": 0,
                           "maximum": 86400},
                          "Début en secondes sur la piste "
                          "(défaut : après le dernier clip de la "
                          "piste)."),
              "duration": _p({"type": "number", "minimum": 0.1,
                              "maximum": 86400, "default": 3},
                             "Durée en secondes."),
              "track": _p({"type": "string", "enum": _TRACKS},
                          "Piste du Montage (défaut : A1 pour "
                          "sound, V2 sinon)."),
              "source_mode": _p({"type": "string",
                                 "enum": MODE_IDS},
                                "Mode d'origine de l'élément "
                                "(défaut : mode actif)."),
              "color": _p({"type": "string",
                           "pattern": r"^#[0-9a-fA-F]{6}$"},
                          "Couleur du clip au format #rrggbb "
                          "(défaut : couleur du mode)."),
              "params": _PARAMS,
          }), ["idempotency_key"]),
    _spec("yourcut.clip_update",
          "Modifie un clip du Montage central du projet unifié "
          "(titre, texte, début, durée, piste, paramètres). "
          "Approbation renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "id": _p({"type": "string", "minLength": 1,
                        "maxLength": 128},
                       "Identifiant du clip (voir "
                       "yourcut.project_unified_get)."),
              "title": _p({"type": "string", "maxLength": 200},
                          "Nouveau titre du clip."),
              "text": _p({"type": "string", "maxLength": 2000},
                         "Nouveau texte affiché."),
              "start": _p({"type": "number", "minimum": 0,
                           "maximum": 86400},
                          "Nouveau début en secondes."),
              "duration": _p({"type": "number", "minimum": 0.1,
                              "maximum": 86400},
                             "Nouvelle durée en secondes."),
              "track": _p({"type": "string", "enum": _TRACKS},
                          "Nouvelle piste du Montage."),
              "params": _PARAMS,
          }), ["id", "idempotency_key"]),
    _spec("yourcut.clip_delete",
          "Supprime un clip du Montage central du projet unifié. "
          "Approbation renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "id": _p({"type": "string", "minLength": 1,
                        "maxLength": 128},
                       "Identifiant du clip à supprimer."),
          }), ["id", "idempotency_key"], destructive=True),
    _spec("yourcut.template_unified_list",
          "Liste les templates utilisables du logiciel unifié "
          "7 modes (intégrés + personnalisés persistés 726/727), "
          "filtrables par mode. Distinct de "
          "yourcut.template_list (catalogue Craft). Avec genre : "
          "modèles de projet production (long métrage, "
          "TV, journal TV, sport, spectacle, multicam) ou "
          "genre=all ; appliquer via yourcut.media_organize "
          "production.genre. Lecture seule.", SCOPE_READ,
          {"mode": _p({"type": "string", "enum": MODE_IDS},
                      "Ne lister que les templates de ce mode "
                      "(optionnel)."),
           "genre": _p({"type": "string",
                        "enum": ["all", "long_metrage",
                                 "documentaire", "serie",
                                 "publicite", "clip_musical",
                                 "emission_tv", "journal_tv",
                                 "sport", "spectacle",
                                 "multicam"]},
                       "Modèle(s) de projet production à lister "
                       "(optionnel)."),
           "kind": _p({"type": "string",
                       "enum": ["element", "sequence", "intro",
                                "outro", "transition",
                                "animation", "workflow"]},
                      "element = template un clip ; sequence = "
                      "modèle de séquence multi-clips (id 39) ; "
                      "lot 39 : intro/outro/transition/animation "
                      "réutilisables, workflow modèles de "
                      "workflows ; absent = element+sequence.")},
          [], read_only=True),
    _spec("yourcut.template_apply",
          "Ouvre un template unifié dans son mode avec "
          "texte/paramètres modifiés et renvoie le brouillon, "
          "sans rien enregistrer (yourcut.template_montage_create "
          "ajoute le résultat au Montage). Lecture seule.",
          SCOPE_READ,
          {"template_id": _TEMPLATE_ID,
           "workflow_id": _p({"type": "string", "maxLength": 64},
                             "Modèle de workflow lot 39 "
                             "(voir template_unified_list "
                             "kind=workflow)."),
           "marketplace_item_id": _p(
               {"type": "string", "maxLength": 64},
               "Template marketplace local (type=modele)."),
           "reuse_clip_id": _p({"type": "string",
                                "maxLength": 128},
                               "Clip existant à réutiliser "
                               "(intro/outro/transition/"
                               "animation)."),
           "reuse_template_id": _p(
               {"type": "string", "maxLength": 64},
               "Template réutilisable intro/outro/transition/"
               "animation (lot 39)."),
           "title": _p({"type": "string", "maxLength": 200},
                       "Titre du brouillon (défaut : nom du "
                       "template)."),
           "text": _p({"type": "string", "maxLength": 2000},
                      "Texte modifié (défaut : texte du "
                      "template)."),
           "duration": _p({"type": "number", "minimum": 0.1,
                           "maximum": 86400},
                          "Durée en secondes (défaut : durée du "
                          "template)."),
           "params": _PARAMS},
          [], read_only=True),
    _spec("yourcut.template_montage_create",
          "Applique un template unifié intégré/personnalisé "
          "(texte/paramètres modifiables) et ajoute le résultat "
          "comme clip éditable au Montage central ; ou crée/"
          "modifie un template personnalisé persisté/versionné "
          "via custom_template (726/727, partage local par fichier "
          "728 share_export/share_import sans compte/réseau, "
          "add_to_montage "
          "optionnel) ; un modèle de séquence seq-* instancie "
          "tous ses clips à la suite. Approbation renforcée "
          "sur l'appareil.",
          SCOPE_WRITE,
          _write_props({
              "template_id": _TEMPLATE_ID,
              "workflow_id": _p({"type": "string",
                                 "maxLength": 64},
                                "Workflow lot 39 : clips des "
                                "étapes + checklist persistée."),
              "marketplace_item_id": _p(
                  {"type": "string", "maxLength": 64},
                  "Template marketplace à installer et poser "
                  "au Montage (lot 39 id 1320)."),
              "reuse_clip_id": _p({"type": "string",
                                   "maxLength": 128},
                                  "Clip existant à réutiliser."),
              "reuse_template_id": _p(
                  {"type": "string", "maxLength": 64},
                  "Intro/outro/transition/animation "
                  "réutilisable (lot 39)."),
              "series_episodes": _p({"type": "integer",
                                     "minimum": 1,
                                     "maximum": 20},
                                    "Productions en série : "
                                    "répéter pour N épisodes."),
              "episode_titles": _p({"type": "array",
                                    "maxItems": 20,
                                    "items": {"type": "string",
                                              "maxLength": 200}},
                                   "Titres des épisodes."),
              "title": _p({"type": "string", "maxLength": 200},
                          "Titre du clip créé (défaut : nom du "
                          "template)."),
              "text": _p({"type": "string", "maxLength": 2000},
                         "Texte modifié (défaut : texte du "
                         "template)."),
              "duration": _p({"type": "number", "minimum": 0.1,
                              "maximum": 86400},
                             "Durée en secondes (défaut : durée "
                             "du template)."),
              "params": _PARAMS,
              "custom_template": _CUSTOM_TEMPLATE,
          }), ["idempotency_key"]),
    _spec("yourcut.export_format_list",
          "Décrit les formats d'export disponibles dans chaque "
          "mode (export présent dans chaque mode, jamais un mode "
          "Export séparé) et les capacités réelles FFmpeg "
          "wave35 (CineForm cfhd, MPEG-4 Part 2, ProRes RAW "
          "decode-only). Lecture seule.", SCOPE_READ,
          {"mode": _p({"type": "string", "enum": MODE_IDS},
                      "Mode dont décrire l'export (défaut : mode "
                      "actif du projet unifié)."),
           "format": _p({"type": "string",
                         "enum": ["cineform", "mpeg4_part2",
                                  "prores_raw"]},
                        "Ne décrire que ce format wave35 "
                        "(optionnel).")},
          [], read_only=True),
]

MODES_READ_TOOLS = tuple(s["name"] for s in MODES_TOOL_SPECS
                         if s["scope"] == SCOPE_READ)
MODES_WRITE_TOOLS = tuple(s["name"] for s in MODES_TOOL_SPECS
                          if s["scope"] == SCOPE_WRITE)
_BY_NAME = {s["name"]: s for s in MODES_TOOL_SPECS}



# ---------------------------------------------------------------------------
# Lot 3 : paramètres typés CapCut/Motion dans clip.params
# (miroir de yourcut/web/core.js ; validation avant approbation,
# normalisation à l'écriture ; clés inconnues historiques tolérées)
# ---------------------------------------------------------------------------

CLIP_PARAMS_SCHEMA = {
    "filter": {"type": "string",
               "values": ["aucun", "vivid", "chaud", "froid", "mono"],
               "default": "aucun",
               "description_fr": "Filtre CapCut réellement rendu "
               "(chaud/froid = teinte + voile coloré)."},
    "captionStyle": {"type": "string",
                     "values": ["karaoke", "bloc", "minimal"],
                     "default": "karaoke",
                     "description_fr": "Style d'affichage des cues "
                     "sous-titres."},
    "cues": {"type": "array", "default": [],
             "description_fr": "Cues sous-titres éditables "
             "[{id,start,end,text}] en secondes, exportables "
             "SRT/VTT depuis CapCut et Montage."},
    "chromaKey": {"type": "object", "default": None,
                  "description_fr": "Chroma key {enabled,color "
                  "#rrggbb,tolerance 0-1,softness 0-0.9} : fond "
                  "de la couleur clé rendu transparent."},
    "mask": {"type": "object", "default": None,
             "description_fr": "Masque {shape aucun/cercle/"
             "rectangle/arrondi,x,y,width,height 0-1,feather,"
             "invert} appliqué à la carte du clip."},
    "sticker": {"type": "object", "default": None,
                "description_fr": "Sticker animé {enabled,text,"
                "size,x,y,animation rebond/rotation/pulse/"
                "flottant/aucune,speed}."},
    "wave35": {"type": "object", "default": None,
               "description_fr": "Procédural local étiqueté "
               "wave35 {kind, width, height, frames, seed, "
               "paramètres typés par kind} : réfraction, "
               "rigging3d, fluid/smoke/fire, camera_track, "
               "scene_reconstruct, render_distributed, "
               "preview3d, prores_raw decode-only, cineform, "
               "mpeg4_part2. Rendu/persisté à l'écriture."},
    "anim": {"type": "object", "default": None,
             "description_fr": "Lot wave50-31 : animation/texte "
             "ids 305/318/338-342/391/392/395/397/409-411/413/"
             "419 rendus en PNG mesurés (yourcut/mcp/"
             "anim_text.py), preuve dans params.anim_proof. "
             "Lot wave3-lot02 : ids 365-374 physique/squelette "
             "physics_simulate/gravity/collision/spring/"
             "deform_character/rig_validate/skeleton_2d/"
             "skeleton_3d/path_follow/text_stagger rendus en "
             "PNG mesurés (yourcut/mcp/"
             "animation_wave3_lot02.py), preuve dans "
             "params.anim_proof."},
    "keyframes": {"type": "array", "default": [],
                  "description_fr": "Keyframes Motion [{time,x,y,"
                  "scale,opacity,rotation,easing}] ; la courbe "
                  "easing d'un keyframe s'applique au segment "
                  "jusqu'au suivant."},
}
_EASINGS = ["smooth", "linear", "spring", "bounce", "elastic"]
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _bad_params(message: str) -> ModesToolError:
    return ModesToolError("invalid_argument", message)


def _num(value, champ, mini, maxi):
    if (isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise _bad_params(f"params.{champ} doit être un nombre fini.")
    return min(maxi, max(mini, float(value)))


def _normalize_cues(cues):
    if not isinstance(cues, list) or len(cues) > 500:
        raise _bad_params("params.cues doit être un tableau "
                          "(500 maximum).")
    out = []
    for i, cue in enumerate(cues):
        if not isinstance(cue, dict):
            raise _bad_params(f"params.cues[{i}] invalide.")
        text = str(cue.get("text") or "").strip()[:500]
        start = _num(cue.get("start", 0), f"cues[{i}].start",
                     0, 86400)
        end = _num(cue.get("end", 0), f"cues[{i}].end", 0, 86400)
        if not text:
            raise _bad_params(f"params.cues[{i}].text vide.")
        if not end > start:
            raise _bad_params(
                f"params.cues[{i}] : fin <= début.")
        out.append({"id": str(cue.get("id") or f"cue-{i + 1}")[:64],
                    "start": round(start, 3),
                    "end": round(end, 3), "text": text})
    return sorted(out, key=lambda c: (c["start"], c["end"]))


def _normalize_keyframes(keyframes):
    if not isinstance(keyframes, list) or len(keyframes) > 200:
        raise _bad_params("params.keyframes doit être un tableau "
                          "(200 maximum).")
    by_time = {}
    for i, kf in enumerate(keyframes):
        if not isinstance(kf, dict):
            raise _bad_params(f"params.keyframes[{i}] invalide.")
        time = round(_num(kf.get("time", 0),
                          f"keyframes[{i}].time", 0, 86400), 3)
        easing = kf.get("easing", "smooth")
        by_time[time] = {
            "time": time,
            "x": _num(kf.get("x", 0), f"keyframes[{i}].x",
                      -4000, 4000),
            "y": _num(kf.get("y", 0), f"keyframes[{i}].y",
                      -4000, 4000),
            "scale": _num(kf.get("scale", 1),
                          f"keyframes[{i}].scale", 0.01, 10),
            "opacity": _num(kf.get("opacity", 1),
                            f"keyframes[{i}].opacity", 0, 1),
            "rotation": _num(kf.get("rotation", 0),
                             f"keyframes[{i}].rotation",
                             -1440, 1440),
            "easing": easing if easing in _EASINGS else "smooth",
        }
    return [by_time[t] for t in sorted(by_time)]


def normalize_clip_params(params, root=None):
    """Valide/normalise les clés lot 3 ; lève ModesToolError."""
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise _bad_params("params doit être un objet.")
    out = dict(params)
    if "wave35" in out:
        try:
            out["wave35"] = normalize_wave35(out["wave35"], root)
        except Wave35Error as exc:
            raise ModesToolError(exc.code, exc.message_fr) from None
    if "filter" in out and out["filter"] not in \
            CLIP_PARAMS_SCHEMA["filter"]["values"]:
        raise _bad_params(
            f"params.filter hors {CLIP_PARAMS_SCHEMA['filter']['values']}.")
    if "captionStyle" in out and out["captionStyle"] not in \
            CLIP_PARAMS_SCHEMA["captionStyle"]["values"]:
        raise _bad_params("params.captionStyle invalide "
                          "(karaoke/bloc/minimal).")
    if "anim" in out and out["anim"] is not None:
        try:
            out["anim"] = normalize_anim(out["anim"])
        except AnimError as exc:
            raise ModesToolError(exc.code, exc.message_fr) \
                from None
    if "cues" in out:
        out["cues"] = _normalize_cues(out["cues"])
    if "keyframes" in out:
        out["keyframes"] = _normalize_keyframes(out["keyframes"])
    if "chromaKey" in out:
        ck = out["chromaKey"]
        if not isinstance(ck, dict):
            raise _bad_params("params.chromaKey doit être un objet.")
        color = ck.get("color", "#00ff00")
        out["chromaKey"] = {
            "enabled": bool(ck.get("enabled")),
            "color": color.lower() if isinstance(color, str)
            and _HEX.match(color) else "#00ff00",
            "tolerance": _num(ck.get("tolerance", 0.42),
                              "chromaKey.tolerance", 0.02, 1),
            "softness": _num(ck.get("softness", 0.18),
                             "chromaKey.softness", 0, 0.9),
        }
    if "mask" in out:
        mk = out["mask"]
        if not isinstance(mk, dict):
            raise _bad_params("params.mask doit être un objet.")
        shape = mk.get("shape", "aucun")
        out["mask"] = {
            "shape": shape if shape in
            ("aucun", "cercle", "rectangle", "arrondi") else "aucun",
            "x": _num(mk.get("x", 0.5), "mask.x", 0, 1),
            "y": _num(mk.get("y", 0.5), "mask.y", 0, 1),
            "width": _num(mk.get("width", 0.9), "mask.width",
                          0.05, 1),
            "height": _num(mk.get("height", 0.85), "mask.height",
                           0.05, 1),
            "feather": _num(mk.get("feather", 0), "mask.feather",
                            0, 0.5),
            "invert": bool(mk.get("invert")),
        }
    if "sticker" in out:
        st = out["sticker"]
        if not isinstance(st, dict):
            raise _bad_params("params.sticker doit être un objet.")
        animation = st.get("animation", "rebond")
        out["sticker"] = {
            "enabled": bool(st.get("enabled")),
            "text": str(st.get("text") or "🔥")[:16],
            "size": _num(st.get("size", 88), "sticker.size",
                         16, 320),
            "x": _num(st.get("x", 0.82), "sticker.x", 0, 1),
            "y": _num(st.get("y", 0.2), "sticker.y", 0, 1),
            "animation": animation if animation in
            ("rebond", "rotation", "pulse", "flottant", "aucune")
            else "rebond",
            "speed": _num(st.get("speed", 1), "sticker.speed",
                          0.1, 5),
        }
    return out

# ---------------------------------------------------------------------------
# Magasin du projet unifié (même schéma que yourcut/web/core.js)
# ---------------------------------------------------------------------------

def _store_path(root: Path) -> Path:
    return Path(root) / ".yourcut-unified-project.json"


def _default_project() -> dict:
    return {
        "schema": "yourcut.unified/1",
        "id": "project-" + secrets.token_hex(6),
        "name": "Projet YourCut",
        "activeMode": "montage",
        "playhead": 0,
        "ratio": "16:9",
        "revision": 0,
        "clips": [
            {"id": "clip-" + secrets.token_hex(6), "type": "title",
             "title": "Intro Quantum", "text": "YourCut",
             "start": 0, "duration": 3, "track": "V2",
             "color": "#1d4ed8", "sourceMode": "montage",
             "params": {"transition": "fondu"}},
            {"id": "clip-" + secrets.token_hex(6), "type": "scene",
             "title": "Plan principal",
             "text": "Ton montage commence ici", "start": 0,
             "duration": 6, "track": "V1", "color": "#0f2a63",
             "sourceMode": "montage", "params": {}},
        ],
        "assets": [],
        "history": [],
        "customTemplates": [],
        "layout": "standard",
        "profiles": [],
        "activeProfile": None,
    }


def _load_project(root: Path) -> dict:
    path = _store_path(root)
    if not path.is_file():
        return _default_project()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ModesToolError(
            "unified_store_corrupt",
            "Projet unifié illisible sur l'appareil ; rien n'a "
            "été modifié.") from None
    if (not isinstance(data, dict)
            or data.get("schema") != "yourcut.unified/1"
            or not isinstance(data.get("clips"), list)):
        raise ModesToolError(
            "unified_store_corrupt",
            "Projet unifié invalide sur l'appareil ; rien n'a "
            "été modifié.")
    data.setdefault("revision", 0)
    data.setdefault("history", [])
    if not isinstance(data.get("customTemplates"), list):
        data["customTemplates"] = []
    if data.get("layout") not in LAYOUTS:
        data["layout"] = "standard"
    if not isinstance(data.get("profiles"), list):
        data["profiles"] = []
    data.setdefault("activeProfile", None)
    if data.get("activeMode") not in MODE_IDS:
        data["activeMode"] = "montage"
    return data


def _save_project(root: Path, project: dict) -> None:
    path = _store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(project, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Lot wave50-22 : interface (ids 1026-1028, 1032, 1033, 1039-1043,
# 1045-1049, 1051) étendue sur yourcut.mode_set existant — plafond
# 130 outils atteint, aucun nouvel outil. État persisté dans
# project["ui"] du magasin unifié, relu par project_unified_get.
# Logique propre (les prototypes catalogue agent_117..120 ne sont
# pas importés par le produit). Limite : état UI du projet unifié,
# pas de rendu web/desktop prouvé ici ; les lectures ui passent
# par la même approbation renforcée que l'écriture mode_set.
# ---------------------------------------------------------------------------

_UI_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_THEME_TOKENS = ("surface.background", "surface.panel",
                 "text.normal", "text.muted", "accent.solid")
_BASE_COLORS = {
    "light": {"surface.background": "#ffffff",
              "surface.panel": "#eef2ff", "text.normal": "#111827",
              "text.muted": "#475569", "accent.solid": "#1d4ed8"},
    "dark": {"surface.background": "#0b1026",
             "surface.panel": "#131a3a", "text.normal": "#f8fafc",
             "text.muted": "#a5b4fc", "accent.solid": "#60a5fa"}}
_SHORTCUTS = {
    "lecture_pause": ["space"], "annuler": ["ctrl", "z"],
    "retablir": ["ctrl", "shift", "z"],
    "couper_clip": ["ctrl", "k"], "exporter": ["ctrl", "e"],
    "recherche_globale": ["ctrl", "f"],
    "sauvegarder": ["ctrl", "s"]}
_TOOLTIPS = {
    "bouton_modes": "Changer de mode YourCut (bouton rond).",
    "bouton_export": "Exporter dans le mode actif.",
    "recherche": "Recherche globale : projets, médias, réglages.",
    "zoom_interface": "Zoom de l'interface (0,75 à 2).",
    "panneau_media": "Médias du projet ; repliable."}
_GUIDES = {
    "premiers-pas": [
        {"id": "bienvenue", "title": "Bienvenue dans YourCut",
         "target": "bouton_modes"},
        {"id": "premier-clip", "title": "Ajoute un premier clip",
         "target": "panneau_media"},
        {"id": "export", "title": "Exporte ta vidéo",
         "target": "bouton_export"}],
    "montage-rapide": [
        {"id": "importer", "title": "Importe tes médias",
         "target": "panneau_media"},
        {"id": "couper", "title": "Coupe avec Ctrl+K",
         "target": "timeline"}]}
_SETTINGS_INDEX = [
    {"id": "theme", "title": "Thème clair sombre",
     "keywords": "apparence couleurs"},
    {"id": "zoom", "title": "Zoom de l'interface",
     "keywords": "taille affichage"},
    {"id": "raccourcis", "title": "Raccourcis clavier",
     "keywords": "touches"},
    {"id": "panneaux", "title": "Panneaux repliables disposition",
     "keywords": "layout fenêtres"}]
_UI_READ_OPS = frozenset({"global_search", "shortcuts_list",
                          "tooltips_list", "onboarding_state",
                          "touch_audit", "focus_order"})
_UI_KEYS = {
    "theme_set": {"theme_mode"},
    "theme_customize": {"preset", "glass"},
    "color_set": {"theme_mode", "token", "hex"},
    "tab_activate": {"group_id", "window_id"},
    "global_search": {"query", "scope"},
    "shortcuts_list": {"platform"},
    "tooltips_list": {"control_ids"},
    "tutorial_start": {"tutorial_id"},
    "onboarding_state": set(),
    "onboarding_update": {"choice", "action"},
    "guide_advance": {"guide_id", "action"},
    "favorite_toggle": {"asset_id", "item_id"},
    "panel_set_collapsed": {"panel_id", "collapsed"},
    "zoom_set": {"factor"},
    "touch_audit": {"targets", "min_px"},
    "focus_order": {"elements"},
    "layout_save": {"layout_id", "panels"},
    # Lot wave50-28 (sécurité/accessibilité/plateformes).
    "layout_restore": {"layout_id", "screens"},
    "display_scale": {"css_w", "css_h", "dpr"},
    "connection_status": {"transport", "tls_verified", "pkce"},
    "session_create": {"session_id", "user_id", "ttl_minutes",
                       "now_epoch"},
    "sessions_list": {"now_epoch"},
    "session_revoke": {"session_id"},
    "user_permissions_set": {"user_id", "role"},
    "permission_check": {"user_id", "action"},
    "transfer_check": {"direction", "destination", "size_bytes",
                       "approved", "contains_private"},
    "secure_delete_fixture": {"fixture_id", "confirm"},
    "access_record": {"asset_id", "actor_id", "action"},
    "access_history": {"asset_id"},
    "api_key_status": {"key_id", "storage", "present"},
    "access_grant": {"grant_id", "user_id", "asset_id",
                     "permission"},
    "access_check": {"grant_id"},
    "access_revoke": {"grant_id"},
    "asset_privacy_set": {"asset_id", "visibility"},
    "asset_privacy_status": {"asset_id"},
    "keyboard_audit": {"elements"},
    "screen_reader_audit": {"controls"},
    "reduced_motion_set": {"enabled", "source"},
    "touch_targets_audit": {"targets", "min_px"},
    "accessible_controls_audit": {"controls"},
    "platform_check": {"platform"},
    # Lot wave5 access1071 (1071/1080/1083/1084).
    "secret_reference_set": {"secret_id", "reference"},
    "secret_reference_list": set(),
    "secret_reference_rotate": {"secret_id", "reference"},
    "secret_reference_revoke": {"secret_id"},
    "secret_reference_check": {"secret_id"},
    "asset_rights_set": {"asset_id", "license", "attribution",
                         "source"},
    "asset_rights_check": {"asset_id", "use"},
    "asset_rights_export_check": {"asset_ids", "use"},
    "screen_reader_audit_web": set(),
    "contrast_check": {"pairs"},
    "high_contrast_set": {"enabled"},
    "text_scale_set": {"scale"}}


def _ui_err(msg: str) -> ModesToolError:
    return ModesToolError("invalid_argument", f"ui : {msg}")


def _default_ui() -> dict:
    return {
        "theme": {"mode": "system", "preset": "royal",
                  "glass": "balanced",
                  "colors": copy.deepcopy(_BASE_COLORS)},
        "tabs": {"groups": {"main": list(MODE_IDS),
                            "side": ["media", "inspector",
                                     "effects", "audio"]},
                 "active": {"main": "montage", "side": "media"}},
        "favorites": [], "panels": {}, "zoom": 1.0,
        "onboarding": {"step": "welcome", "choice": None,
                       "done": False},
        "guides": {}, "layouts": {},
        # Lot wave50-28.
        "active_layout": None, "display": None,
        "security": {"connection": None, "sessions": {},
                     "permissions": {}, "grants": {},
                     "privacy": {}, "audit": [],
                     "last_transfer": None,
                     "secret_refs": {}, "rights": {}},
        "a11y": {"reduced_motion": False,
                 "reduced_motion_source": None,
                 "high_contrast": False, "text_scale": 1.0},
        "platform_checks": {}}


def _ui_state(project: dict) -> dict:
    ui = project.get("ui")
    if not isinstance(ui, dict):
        ui = _default_ui()
        project["ui"] = ui
    for key, value in _default_ui().items():
        ui.setdefault(key, value)
    return ui


def _contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        vals = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        vals = [c / 12.92 if c <= 0.03928
                else ((c + 0.055) / 1.055) ** 2.4 for c in vals]
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _norm(s: Any) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s
                   if not unicodedata.combining(c)).lower().strip()


def _check_ui_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _UI_ID.match(value):
        raise _ui_err(f"{label} : identifiant opaque invalide")
    return value


_ROLE_ACTIONS = {
    "viewer": {"read"},
    "editor": {"read", "write", "export", "transfer"},
    "admin": {"read", "write", "export", "transfer",
              "manage_permissions", "revoke", "secure_delete"}}
_PLATFORM_SUPPORT = {
    # id, statut honnête, preuve packaging connue du repo.
    # Aucun appareil réel testé dans ce lot.
    "windows": (1089, "packaging_present_unverified",
                "packaging/windows (WiX/MSI non signé)"),
    "macos": (1090, "packaging_present_unverified",
              "packaging/macos (DMG non signé/non notarisé)"),
    "android": (1092, "apk_and_pwa_present_unverified",
                "android/ (APK) + PWA responsive"),
    "ipados": (1093, "pwa_responsive_unverified",
               "PWA responsive, aucun packaging iPadOS"),
    "tablet": (1094, "pwa_responsive_unverified",
               "breakpoints 600/840/1150, cibles >=48px"),
    "touch": (1095, "native_controls_unverified",
              "boutons natifs, cibles >=48px, aucun handler "
              "pointer dédié prouvé"),
    "mouse": (1096, "native_controls_unverified",
              "boutons natifs web + UI native, QA souris "
              "réelle non faite")}


def _audit(ui: dict, asset_id: str, actor_id: str,
           action: str) -> dict:
    """1068 : journal append-only chaîné par hash, sans secret."""
    log = ui["security"]["audit"]
    prev = log[-1]["hash"] if log else "0" * 64
    entry = {"seq": len(log) + 1, "asset_id": asset_id,
             "actor_id": actor_id, "action": action,
             "at": int(time.time()), "prev": prev}
    entry["hash"] = hashlib.sha256(json.dumps(
        entry, sort_keys=True).encode()).hexdigest()
    log.append(entry)
    return entry


def _audit_valid(log: list) -> bool:
    prev = "0" * 64
    for entry in log:
        body = {k: entry[k] for k in
                ("seq", "asset_id", "actor_id", "action", "at",
                 "prev")}
        if entry.get("prev") != prev:
            return False
        if hashlib.sha256(json.dumps(
                body, sort_keys=True).encode()).hexdigest() \
                != entry.get("hash"):
            return False
        prev = entry["hash"]
    return True


def _apply_ui(project: dict, ui_args: Any, root=None,
              dry_run: bool = False) -> tuple[dict, bool]:
    """Applique (ou lit) une opération ui ; retourne (résultat,
    muté). Lève ModesToolError typée avant toute persistance."""
    if not isinstance(ui_args, dict):
        raise _ui_err("objet requis")
    op = ui_args.get("operation")
    if op not in _UI_KEYS:
        raise _ui_err(f"operation inconnue : {op!r}")
    unknown = sorted(set(ui_args) - {"operation"} - _UI_KEYS[op])
    if unknown:
        raise _ui_err(f"{op} : paramètre(s) non autorisé(s) "
                      + ", ".join(unknown))
    ui = _ui_state(project)
    a = ui_args

    if op == "theme_set":  # 1026
        if a.get("theme_mode") not in ("light", "dark", "system"):
            raise _ui_err("theme_mode : light|dark|system")
        ui["theme"]["mode"] = a["theme_mode"]
        return {"ui_operation": op, "theme": ui["theme"]}, True
    if op == "theme_customize":  # 1027
        if a.get("preset") is None and a.get("glass") is None:
            raise _ui_err("preset et/ou glass requis")
        if a.get("preset") is not None:
            if a["preset"] not in ("royal", "saphir", "ardoise",
                                   "ocean"):
                raise _ui_err("preset inconnu")
            ui["theme"]["preset"] = a["preset"]
        if a.get("glass") is not None:
            if a["glass"] not in ("subtle", "balanced", "crystal"):
                raise _ui_err("glass inconnu")
            ui["theme"]["glass"] = a["glass"]
        return {"ui_operation": op, "theme": ui["theme"]}, True
    if op == "color_set":  # 1028
        mode, token, hexv = (a.get("theme_mode"), a.get("token"),
                             a.get("hex"))
        if mode not in ("light", "dark"):
            raise _ui_err("theme_mode : light|dark")
        if token not in _THEME_TOKENS:
            raise _ui_err(f"token hors {list(_THEME_TOKENS)}")
        if not isinstance(hexv, str) or not _HEX.match(hexv):
            raise _ui_err("hex : #rrggbb requis")
        colors = {**ui["theme"]["colors"][mode],
                  token: hexv.lower()}
        ratio = _contrast(colors["text.normal"],
                          colors["surface.background"])
        if ratio < 4.5:
            raise _ui_err(f"contraste texte/fond {ratio:.2f} "
                          "< 4.5 (WCAG AA), couleur refusée")
        ui["theme"]["colors"][mode] = colors
        return {"ui_operation": op, "theme": ui["theme"],
                "contrast_text_background": round(ratio, 2)}, True
    if op == "tab_activate":  # 1032
        group = _check_ui_id(a.get("group_id", "main"), "group_id")
        window = _check_ui_id(a.get("window_id"), "window_id")
        if window not in ui["tabs"]["groups"].get(group, []):
            raise _ui_err(f"onglet {window} absent du groupe "
                          f"{group}")
        ui["tabs"]["active"][group] = window
        return {"ui_operation": op, "tabs": ui["tabs"]}, True
    if op == "global_search":  # 1033
        query = a.get("query")
        if not isinstance(query, str) or not query.strip():
            raise _ui_err("query non vide requise")
        scope = a.get("scope", "all")
        if scope not in ("all", "projects", "assets",
                         "templates", "settings"):
            raise _ui_err("scope inconnu")
        items = []
        if scope in ("all", "templates"):
            items += [{"kind": "template", "id": t["id"],
                       "title": t["name"],
                       "keywords": t["mode"] + " " + t["category"]}
                      for t in TEMPLATES]
        if scope in ("all", "projects"):
            items += [{"kind": "clip", "id": c["id"],
                       "title": c.get("title", ""),
                       "keywords": c.get("text", "")}
                      for c in project.get("clips", [])]
            items += [{"kind": "mode", "id": m["id"],
                       "title": m["name"], "keywords": m["short"]}
                      for m in MODES]
        if scope in ("all", "assets"):
            items += [{"kind": "asset", "id": str(x.get("id", "")),
                       "title": str(x.get("name", "")),
                       "keywords": str(x.get("kind", ""))}
                      for x in project.get("assets", [])
                      if isinstance(x, dict)]
        if scope in ("all", "settings"):
            items += [{"kind": "setting", **s}
                      for s in _SETTINGS_INDEX]
        q, scored = _norm(query), []
        for it in items:
            hay = [_norm(it["title"]), _norm(it["keywords"]),
                   _norm(it["id"])]
            score = max((3 if h == q else 2 if h.startswith(q)
                         else 1 if q in h else 0) for h in hay)
            if score:
                scored.append((-score, _norm(it["title"]), it))
        hits = [it for _, _, it in
                sorted(scored, key=lambda t: (t[0], t[1]))]
        return {"ui_operation": op, "query": query, "scope": scope,
                "results": hits, "total": len(hits)}, False
    if op == "shortcuts_list":  # 1039
        platform = a.get("platform", "other")
        if platform not in ("mac", "windows", "linux", "other"):
            raise _ui_err("platform inconnue")
        mods = {"ctrl": "Cmd" if platform == "mac" else "Ctrl",
                "shift": "Shift", "alt": "Alt"}
        listing = {cmd: "+".join(mods.get(k, k.capitalize()
                                         if len(k) > 1
                                         else k.upper())
                                 for k in keys)
                   for cmd, keys in sorted(_SHORTCUTS.items())}
        return {"ui_operation": op, "platform": platform,
                "shortcuts": listing}, False
    if op == "tooltips_list":  # 1040
        ids = a.get("control_ids")
        if ids is None:
            ids = sorted(_TOOLTIPS)
        if (not isinstance(ids, list) or len(ids) > 100
                or not all(isinstance(i, str) for i in ids)):
            raise _ui_err("control_ids : liste de chaînes (≤100)")
        return {"ui_operation": op,
                "tooltips": {i: _TOOLTIPS[i] for i in ids
                             if i in _TOOLTIPS},
                "missing": [i for i in ids
                            if i not in _TOOLTIPS]}, False
    if op in ("tutorial_start", "guide_advance"):  # 1041 / 1043
        gid = _check_ui_id(a.get("tutorial_id") or a.get("guide_id"),
                           "guide_id")
        if gid not in _GUIDES:
            raise _ui_err(f"guide inconnu : {gid} "
                          f"(connus : {sorted(_GUIDES)})")
        steps = _GUIDES[gid]
        state = ui["guides"].setdefault(
            gid, {"index": 0, "done": False})
        mutated = True
        if op == "tutorial_start":
            state.update(index=0, done=False)
        elif a.get("action") == "next":
            if not state["done"]:
                state["index"] += 1
                if state["index"] >= len(steps):
                    state["done"] = True
        elif a.get("action") == "back":
            state["done"] = False
            state["index"] = max(0, state["index"] - 1)
        elif a.get("action") == "progress":
            mutated = False
        else:
            raise _ui_err("action : next|back|progress")
        return {"ui_operation": op, "guide_id": gid,
                "step": None if state["done"]
                else steps[state["index"]],
                "progress": {"step": min(state["index"] + 1,
                                         len(steps)),
                             "total": len(steps),
                             "done": state["done"]}}, mutated
    if op == "onboarding_state":  # 1042
        return {"ui_operation": op,
                "onboarding": ui["onboarding"]}, False
    if op == "onboarding_update":  # 1042 (choix/étapes)
        ob = ui["onboarding"]
        if a.get("choice") is not None:
            if a["choice"] not in ("quantum", "local"):
                raise _ui_err("choice : quantum|local (jamais de "
                              "mot de passe via l'IA)")
            ob.update(choice=a["choice"], step="first_project")
        elif a.get("action") == "skip":
            ob.update(step="done", done=True)
        elif a.get("action") == "complete_first_project":
            if ob["step"] != "first_project":
                raise _ui_err("étape invalide : choix du compte "
                              "d'abord")
            ob.update(step="done", done=True)
        else:
            raise _ui_err("choice ou action requis")
        return {"ui_operation": op, "onboarding": ob}, True
    if op == "favorite_toggle":  # 1045
        item = _check_ui_id(a.get("asset_id") or a.get("item_id"),
                            "asset_id")
        favs = ui["favorites"]
        if item in favs:
            favs.remove(item)
            active = False
        else:
            favs.append(item)
            favs.sort()
            active = True
        return {"ui_operation": op, "item_id": item,
                "favorite": active, "favorites": favs}, True
    if op == "panel_set_collapsed":  # 1046
        panel = _check_ui_id(a.get("panel_id"), "panel_id")
        if not isinstance(a.get("collapsed"), bool):
            raise _ui_err("collapsed : booléen requis")
        ui["panels"][panel] = a["collapsed"]
        return {"ui_operation": op, "panels": ui["panels"]}, True
    if op == "zoom_set":  # 1047
        factor = a.get("factor")
        if (isinstance(factor, bool)
                or not isinstance(factor, (int, float))
                or not math.isfinite(factor)):
            raise _ui_err("factor : nombre fini requis")
        ui["zoom"] = max(0.75, min(2.0, round(float(factor), 2)))
        return {"ui_operation": op, "zoom": ui["zoom"]}, True
    if op == "touch_audit":  # 1048
        targets, min_px = a.get("targets"), a.get("min_px", 48)
        if (not isinstance(targets, list) or not targets
                or len(targets) > 200
                or not isinstance(min_px, (int, float))
                or isinstance(min_px, bool) or min_px <= 0):
            raise _ui_err("targets [{id,w,h}] (1..200), min_px > 0")
        too_small = []
        for t in targets:
            if (not isinstance(t, dict)
                    or not isinstance(t.get("w"), (int, float))
                    or not isinstance(t.get("h"), (int, float))):
                raise _ui_err("chaque cible : {id,w,h} numériques")
            if t["w"] < min_px or t["h"] < min_px:
                too_small.append(str(t.get("id", "?")))
        return {"ui_operation": op, "ok": not too_small,
                "min_px": min_px, "too_small": too_small}, False
    if op == "focus_order":  # 1049
        elements = a.get("elements")
        if (not isinstance(elements, list) or not elements
                or len(elements) > 200
                or not all(isinstance(e, dict) and e.get("id")
                           for e in elements)):
            raise _ui_err("elements [{id,tabindex?,x?,y?,"
                          "disabled?}] (1..200)")
        els = [e for e in elements if e.get("focusable", True)
               and not e.get("disabled", False)]
        order = [str(e["id"]) for e in sorted(
            els, key=lambda e: ((e.get("tabindex", 0) or 0) <= 0,
                                e.get("tabindex", 0) or 0,
                                e.get("y", 0) or 0,
                                e.get("x", 0) or 0))]
        return {"ui_operation": op, "focus_order": order}, False
    if op == "layout_save":  # 1051
        layout_id = a.get("layout_id")
        if (not isinstance(layout_id, str)
                or not re.fullmatch(r"[a-z][a-z0-9_-]{2,63}",
                                    layout_id)):
            raise _ui_err("layout_id : [a-z][a-z0-9_-]{2,63}")
        panels = a.get("panels")
        allowed = {"timeline", "preview", "inspector", "media",
                   "audio", "effects", "export"}
        if not isinstance(panels, list) or not panels:
            raise _ui_err("panels non vide requis")
        seen = set()
        for p in panels:
            if not isinstance(p, dict) or p.get("panel") not in allowed:
                raise _ui_err(f"panel hors {sorted(allowed)}")
            if p["panel"] in seen:
                raise _ui_err(f"panel en double : {p['panel']}")
            seen.add(p["panel"])
            for k in ("x", "y", "w", "h"):
                if (isinstance(p.get(k), bool)
                        or not isinstance(p.get(k), (int, float))):
                    raise _ui_err(f"géométrie {k} numérique requise")
            if p["w"] <= 0 or p["h"] <= 0 or p["x"] < 0 or p["y"] < 0:
                raise _ui_err("géométrie hors bornes")
            if (not isinstance(p.get("screen", 0), int)
                    or p.get("screen", 0) < 0):
                raise _ui_err("screen : entier ≥ 0")
        ui["layouts"][layout_id] = {"layout_id": layout_id,
                                    "panels": copy.deepcopy(panels)}
        return {"ui_operation": op,
                "layout": ui["layouts"][layout_id],
                "layouts": sorted(ui["layouts"])}, True
    # ---- Lot wave50-28 : sécurité / accessibilité / plateformes ----
    sec = ui["security"]
    if op == "layout_restore":  # 1052
        layout_id = a.get("layout_id")
        screens = a.get("screens", 1)
        if layout_id not in ui["layouts"]:
            raise _ui_err(f"disposition inconnue : {layout_id!r}")
        if (isinstance(screens, bool)
                or not isinstance(screens, int) or screens < 1):
            raise _ui_err("screens : entier >= 1")
        panels = copy.deepcopy(ui["layouts"][layout_id]["panels"])
        fallback = []
        for panel in panels:  # repli écran absent -> écran 0
            if panel.get("screen", 0) >= screens:
                fallback.append(panel["panel"])
                panel["screen"] = 0
        ui["active_layout"] = layout_id
        return {"ui_operation": op, "feature_id": 1052,
                "layout_id": layout_id, "panels": panels,
                "screen_fallback": fallback}, True
    if op == "display_scale":  # 1054
        w, h, dpr = a.get("css_w"), a.get("css_h"), a.get("dpr")
        for label, v, hi in (("css_w", w, 20000), ("css_h", h, 20000),
                             ("dpr", dpr, 8)):
            if (isinstance(v, bool)
                    or not isinstance(v, (int, float))
                    or not math.isfinite(v) or v <= 0 or v > hi):
                raise _ui_err(f"{label} : nombre 0<..<={hi}")
        display = {"css": [w, h], "dpr": dpr,
                   "device_px": [round(w * dpr), round(h * dpr)],
                   "hidpi": dpr > 1,
                   "real_device_tested": False}
        ui["display"] = display
        return {"ui_operation": op, "feature_id": 1054,
                "display": display}, True
    if op == "connection_status":  # 1056
        transport = a.get("transport")
        if transport not in ("https", "http", "local"):
            raise _ui_err("transport : https|http|local")
        tls = a.get("tls_verified") is True
        pkce = a.get("pkce") is True
        if transport == "https":
            status = "secure" if (tls and pkce) else "unverified"
        elif transport == "local":
            status = "local_only"
        else:
            status = "insecure_blocked"
        conn = {"transport": transport, "tls_verified": tls,
                "pkce": pkce, "status": status,
                "live_account_tested": False}
        sec["connection"] = conn
        return {"ui_operation": op, "feature_id": 1056,
                "connection": conn}, True
    if op in ("session_create", "sessions_list",
              "session_revoke"):  # 1058 (+ révocation 1078 session)
        now = a.get("now_epoch", int(time.time()))
        if (isinstance(now, bool)
                or not isinstance(now, (int, float))):
            raise _ui_err("now_epoch : nombre")
        if op == "session_create":
            sid = _check_ui_id(a.get("session_id"), "session_id")
            uid = _check_ui_id(a.get("user_id"), "user_id")
            ttl = a.get("ttl_minutes", 60)
            if (isinstance(ttl, bool)
                    or not isinstance(ttl, (int, float))
                    or ttl <= 0 or ttl > 10080):
                raise _ui_err("ttl_minutes : 0<..<=10080")
            sec["sessions"][sid] = {
                "session_id": sid, "user_id": uid,
                "issued_at": int(now),
                "expires_at": int(now + ttl * 60),
                "revoked": False}
            return {"ui_operation": op, "feature_id": 1058,
                    "session": sec["sessions"][sid]}, True
        if op == "session_revoke":
            sid = _check_ui_id(a.get("session_id"), "session_id")
            if sid not in sec["sessions"]:
                raise _ui_err(f"session inconnue : {sid}")
            sec["sessions"][sid]["revoked"] = True
            return {"ui_operation": op, "feature_id": 1058,
                    "session": sec["sessions"][sid]}, True
        listing = [{**s, "active": (not s["revoked"]
                                    and s["expires_at"] > now)}
                   for s in sec["sessions"].values()]
        return {"ui_operation": op, "feature_id": 1058,
                "sessions": listing,
                "active": sum(1 for s in listing if s["active"])}, False
    if op == "user_permissions_set":  # 1060
        uid = _check_ui_id(a.get("user_id"), "user_id")
        if a.get("role") not in _ROLE_ACTIONS:
            raise _ui_err(f"role hors {sorted(_ROLE_ACTIONS)}")
        sec["permissions"][uid] = a["role"]
        return {"ui_operation": op, "feature_id": 1060,
                "user_id": uid, "role": a["role"],
                "actions": sorted(_ROLE_ACTIONS[a["role"]])}, True
    if op == "permission_check":  # 1060
        uid = _check_ui_id(a.get("user_id"), "user_id")
        action = a.get("action")
        known = set().union(*_ROLE_ACTIONS.values())
        if action not in known:
            raise _ui_err(f"action hors {sorted(known)}")
        role = sec["permissions"].get(uid)
        return {"ui_operation": op, "feature_id": 1060,
                "user_id": uid, "role": role, "action": action,
                "allowed": bool(role and action
                                in _ROLE_ACTIONS[role])}, False
    if op == "transfer_check":  # 1066
        direction, dest = a.get("direction"), a.get("destination")
        size = a.get("size_bytes")
        if direction not in ("import", "export", "cloud_upload"):
            raise _ui_err("direction : import|export|cloud_upload")
        if dest not in ("local", "cloud_trusted",
                        "external_unknown"):
            raise _ui_err("destination : local|cloud_trusted|"
                          "external_unknown")
        if (isinstance(size, bool)
                or not isinstance(size, (int, float)) or size < 0):
            raise _ui_err("size_bytes : nombre >= 0")
        reasons = []
        if dest == "external_unknown":
            reasons.append("destination externe inconnue")
        if a.get("contains_private") is True and dest != "local":
            reasons.append("média privé vers l'extérieur")
        if dest != "local" and a.get("approved") is not True:
            reasons.append("approbation requise")
        if size > 2_000_000_000:
            reasons.append("taille > 2 Go")
        verdict = {"direction": direction, "destination": dest,
                   "size_bytes": size, "allowed": not reasons,
                   "reasons": reasons}
        sec["last_transfer"] = verdict
        return {"ui_operation": op, "feature_id": 1066,
                "transfer": verdict}, True
    if op == "secure_delete_fixture":  # 1067 fixtures seulement
        fid = a.get("fixture_id")
        if (not isinstance(fid, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", fid)):
            raise _ui_err("fixture_id : [A-Za-z0-9_-]{1,64}")
        if a.get("confirm") is not True:
            raise _ui_err("confirm: true requis")
        if root is None:
            raise _ui_err("racine serveur requise")
        base = Path(root) / ".yourcut-fixtures"
        path = base / f"{fid}.bin"
        if path.is_symlink() or not path.is_file():
            raise _ui_err("fixture absente ou lien symbolique "
                          "refusé (fixtures seulement)")
        size = path.stat().st_size
        if size > 10_000_000:
            raise _ui_err("fixture > 10 Mo refusée")
        if dry_run:  # validation avant approbation : ne rien effacer
            return {"ui_operation": op, "feature_id": 1067,
                    "fixture_id": fid, "would_delete": True,
                    "size_bytes": size}, False
        for _ in range(2):  # écrasement + fsync, caveat SSD/CoW
            with open(path, "r+b") as fh:
                fh.write(secrets.token_bytes(size) if size else b"")
                fh.flush()
                os.fsync(fh.fileno())
        path.unlink()
        _audit(ui, fid, "mcp", "secure_delete_fixture")
        return {"ui_operation": op, "feature_id": 1067,
                "fixture_id": fid, "deleted": True,
                "size_bytes": size, "passes": 2,
                "caveat": "SSD/copy-on-write : écrasement non "
                          "garanti au niveau physique"}, True
    if op == "access_record":  # 1068
        entry = _audit(ui,
                       _check_ui_id(a.get("asset_id"), "asset_id"),
                       _check_ui_id(a.get("actor_id"), "actor_id"),
                       _check_ui_id(a.get("action"), "action"))
        return {"ui_operation": op, "feature_id": 1068,
                "entry": entry}, True
    if op == "access_history":  # 1068
        asset = a.get("asset_id")
        if asset is not None:
            _check_ui_id(asset, "asset_id")
        log = [e for e in sec["audit"]
               if asset is None or e["asset_id"] == asset]
        return {"ui_operation": op, "feature_id": 1068,
                "history": log, "total": len(log),
                "chain_valid": _audit_valid(sec["audit"])}, False
    if op == "api_key_status":  # 1070 jamais de valeur
        kid = _check_ui_id(a.get("key_id"), "key_id")
        storage = a.get("storage")
        if storage not in ("vault", "env", "plain", "absent"):
            raise _ui_err("storage : vault|env|plain|absent")
        present = a.get("present", storage != "absent") is True
        status = ("absent" if not present or storage == "absent"
                  else "protected" if storage in ("vault", "env")
                  else "exposed_plain_refused")
        return {"ui_operation": op, "feature_id": 1070,
                "key_id": kid, "storage": storage,
                "present": present, "status": status,
                "value_exposed": False}, False
    if op in ("access_grant", "access_check",
              "access_revoke"):  # 1078
        gid = _check_ui_id(a.get("grant_id"), "grant_id")
        if op == "access_grant":
            if a.get("permission") not in ("read", "write"):
                raise _ui_err("permission : read|write")
            sec["grants"][gid] = {
                "grant_id": gid,
                "user_id": _check_ui_id(a.get("user_id"),
                                        "user_id"),
                "asset_id": _check_ui_id(a.get("asset_id"),
                                         "asset_id"),
                "permission": a["permission"], "revoked": False}
            return {"ui_operation": op, "feature_id": 1078,
                    "grant": sec["grants"][gid]}, True
        grant = sec["grants"].get(gid)
        if grant is None:
            raise _ui_err(f"octroi inconnu : {gid}")
        if op == "access_revoke":
            grant["revoked"] = True
            _audit(ui, grant["asset_id"], "mcp", "access_revoke")
            return {"ui_operation": op, "feature_id": 1078,
                    "grant": grant, "access_allowed": False}, True
        return {"ui_operation": op, "feature_id": 1078,
                "grant": grant,
                "access_allowed": not grant["revoked"]}, False
    if op in ("asset_privacy_set",
              "asset_privacy_status"):  # 1079
        asset = _check_ui_id(a.get("asset_id"), "asset_id")
        if op == "asset_privacy_set":
            if a.get("visibility") not in ("private", "shared"):
                raise _ui_err("visibility : private|shared "
                              "(public refusé)")
            sec["privacy"][asset] = a["visibility"]
            return {"ui_operation": op, "feature_id": 1079,
                    "asset_id": asset,
                    "visibility": a["visibility"]}, True
        visibility = sec["privacy"].get(asset, "private")
        return {"ui_operation": op, "feature_id": 1079,
                "asset_id": asset, "visibility": visibility,
                "owner_only": visibility == "private",
                "path_exposed": False, "public_url": None,
                "encryption_at_rest": "not_claimed"}, False
    if op == "keyboard_audit":  # 1081
        elements = a.get("elements")
        if (not isinstance(elements, list) or not elements
                or len(elements) > 200
                or not all(isinstance(e, dict) and e.get("id")
                           for e in elements)):
            raise _ui_err("elements [{id,...}] (1..200)")
        issues = []
        for e in elements:
            if e.get("focusable", True) and not e.get("disabled"):
                if (e.get("tabindex", 0) or 0) > 0:
                    issues.append({"id": e["id"],
                                   "issue": "tabindex_positif"})
                if e.get("focus_visible") is False:
                    issues.append({"id": e["id"],
                                   "issue": "focus_invisible"})
                if e.get("keyboard_operable") is False:
                    issues.append({"id": e["id"],
                                   "issue": "non_operable_clavier"})
        return {"ui_operation": op, "feature_id": 1081,
                "ok": not issues, "issues": issues,
                "real_browser_tested": False}, False
    if op in ("screen_reader_audit",
              "accessible_controls_audit"):  # 1082 / 1087
        controls = a.get("controls")
        if (not isinstance(controls, list) or not controls
                or len(controls) > 200
                or not all(isinstance(c, dict) and c.get("id")
                           for c in controls)):
            raise _ui_err("controls [{id,label?,...}] (1..200)")
        issues = []
        for c in controls:
            name = c.get("aria_label") or c.get("label")
            if not (isinstance(name, str) and name.strip()):
                issues.append({"id": c["id"],
                               "issue": "nom_accessible_manquant"})
            if op == "accessible_controls_audit":
                if c.get("focusable") is False:
                    issues.append({"id": c["id"],
                                   "issue": "non_focusable"})
                if c.get("keyboard_operable") is False:
                    issues.append({"id": c["id"],
                                   "issue": "non_operable_clavier"})
        return {"ui_operation": op,
                "feature_id": 1082 if op == "screen_reader_audit"
                else 1087,
                "ok": not issues, "issues": issues,
                "real_screen_reader_tested": False}, False
    if op == "reduced_motion_set":  # 1085
        if not isinstance(a.get("enabled"), bool):
            raise _ui_err("enabled : booléen requis")
        source = a.get("source", "user")
        if source not in ("user", "system"):
            raise _ui_err("source : user|system")
        ui["a11y"].update(reduced_motion=a["enabled"],
                          reduced_motion_source=source)
        return {"ui_operation": op, "feature_id": 1085,
                "a11y": ui["a11y"],
                "animations": "disabled" if a["enabled"]
                else "enabled",
                "real_browser_tested": False}, True
    if op == "touch_targets_audit":  # 1086 (cf. touch_audit 1048)
        targets, min_px = a.get("targets"), a.get("min_px", 48)
        if (not isinstance(targets, list) or not targets
                or len(targets) > 200
                or not isinstance(min_px, (int, float))
                or isinstance(min_px, bool) or min_px <= 0):
            raise _ui_err("targets [{id,w,h}] (1..200), min_px > 0")
        too_small = []
        for t in targets:
            if (not isinstance(t, dict)
                    or not isinstance(t.get("w"), (int, float))
                    or not isinstance(t.get("h"), (int, float))):
                raise _ui_err("chaque cible : {id,w,h} numériques")
            if t["w"] < min_px or t["h"] < min_px:
                too_small.append(str(t.get("id", "?")))
        return {"ui_operation": op, "feature_id": 1086,
                "ok": not too_small, "min_px": min_px,
                "too_small": too_small,
                "real_tablet_tested": False}, False
    if op == "platform_check":  # 1089/1090/1092-1096
        platform = a.get("platform")
        if platform not in _PLATFORM_SUPPORT:
            raise _ui_err(f"platform hors "
                          f"{sorted(_PLATFORM_SUPPORT)}")
        fid, status, evidence = _PLATFORM_SUPPORT[platform]
        check = {"platform": platform, "feature_id": fid,
                 "status": status, "evidence": evidence,
                 "real_device_tested": False,
                 "claim": "non prouvé sur appareil réel"}
        ui["platform_checks"][platform] = check
        return {"ui_operation": op, **check}, True
    # Lot wave5 access1071 : 1071/1080/1083/1084.
    from yourcut.mcp.access_security_wave5 import apply as _acc
    handled = _acc(ui, op, a, _ui_err, _check_ui_id, _audit)
    if handled is not None:
        return handled
    raise _ui_err(f"operation non gérée : {op}")  # pragma: no cover


# ---------------------------------------------------------------------------
# Validation (avant toute demande d'approbation)
# ---------------------------------------------------------------------------

def _check_value(name: str, key: str, value: Any, prop: dict) -> None:
    def bad(why: str) -> ModesToolError:
        return ModesToolError(
            "invalid_argument", f"{name} : {key} {why}.")
    kind = prop.get("type")
    if kind == "string":
        if not isinstance(value, str):
            raise bad("doit être une chaîne")
        if "minLength" in prop and len(value) < prop["minLength"]:
            raise bad("trop court")
        if "maxLength" in prop and len(value) > prop["maxLength"]:
            raise bad("trop long")
        if "pattern" in prop and not re.match(prop["pattern"],
                                              value):
            raise bad("format invalide")
        if "enum" in prop and value not in prop["enum"]:
            raise bad(f"valeur hors {prop['enum']}")
    elif kind == "number":
        if (isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)):
            raise bad("doit être un nombre fini")
        if "minimum" in prop and value < prop["minimum"]:
            raise bad(f"< {prop['minimum']}")
        if "maximum" in prop and value > prop["maximum"]:
            raise bad(f"> {prop['maximum']}")
    elif kind == "object":
        if not isinstance(value, dict):
            raise bad("doit être un objet")


def _all_templates(project: dict) -> list[dict]:
    return list(TEMPLATES) + list(project.get("customTemplates", []))


def _resolve_template(project: dict, template_id: str) -> dict:
    template = next((t for t in _all_templates(project)
                     + list(SEQUENCE_TEMPLATES)
                     if t["id"] == template_id), None)
    if template is None:
        raise ModesToolError(
            "invalid_argument",
            f"Template inconnu : {template_id}. Voir "
            "yourcut.template_unified_list.")
    return template


def _normalize_custom_template(raw: Any, project: dict,
                               root: Path) -> dict:
    """726/727 : valide création/édition avant approbation."""
    if not isinstance(raw, dict):
        raise _bad_params("custom_template doit être un objet.")
    unknown = sorted(set(raw) - {"action", "template_id", "name",
                                 "mode", "category", "text",
                                 "params", "add_to_montage",
                                 "share_id"})
    if unknown:
        raise _bad_params("custom_template clé(s) non autorisée(s) : "
                          + ", ".join(unknown))
    action = raw.get("action")
    if action not in ("create", "edit", "share_export",
                      "share_import"):
        raise _bad_params(
            "custom_template.action create/edit/share_export/"
            "share_import.")
    out: dict[str, Any] = {"action": action,
                           "add_to_montage": bool(
                               raw.get("add_to_montage"))}
    if "add_to_montage" in raw and not isinstance(
            raw["add_to_montage"], bool):
        raise _bad_params("custom_template.add_to_montage booléen.")
    template_id = raw.get("template_id")
    if template_id is not None and (
            not isinstance(template_id, str)
            or not re.match(r"^[A-Za-z0-9_.-]{1,64}$", template_id)):
        raise _bad_params("custom_template.template_id invalide.")
    custom = {t["id"]: t for t in project.get("customTemplates", [])}
    if action == "share_export":
        # 728 (wave2-z13) : partage par fichier local confiné.
        if not template_id:
            raise _bad_params(
                "custom_template.template_id requis en "
                "share_export (728).")
        if template_id not in custom:
            raise ModesToolError(
                "template_not_found",
                f"Template personnalisé introuvable : "
                f"{template_id}.")
        out["template_id"] = template_id
        return out
    if action == "share_import":
        share_id = raw.get("share_id")
        if not isinstance(share_id, str) or not re.match(
                r"^[a-z0-9][a-z0-9_\-]{0,63}$", share_id):
            raise _bad_params(
                "custom_template.share_id invalide (728).")
        # Lecture/validation du fichier partagé dès la demande :
        # un partage absent/corrompu est refusé avant approbation.
        _read_template_share(root, share_id)
        if template_id and (template_id in custom
                            or template_id in TEMPLATE_IDS):
            raise ModesToolError(
                "template_exists",
                f"Template déjà existant : {template_id}.")
        out["template_id"] = template_id
        out["share_id"] = share_id
        return out
    if action == "create":
        if template_id and (template_id in custom
                            or template_id in TEMPLATE_IDS):
            raise ModesToolError(
                "template_exists",
                f"Template déjà existant : {template_id}.")
        if not str(raw.get("name") or "").strip():
            raise _bad_params("custom_template.name requis en "
                              "création (726).")
    else:
        if not template_id:
            raise _bad_params("custom_template.template_id requis "
                              "en modification (727).")
        if template_id in TEMPLATE_IDS:
            raise ModesToolError(
                "template_builtin_readonly",
                "Template intégré en lecture seule ; crée une "
                "copie personnalisée (726).")
        if template_id not in custom:
            raise ModesToolError(
                "template_not_found",
                f"Template personnalisé introuvable : {template_id}.")
        if not any(raw.get(k) is not None for k in
                   ("name", "mode", "category", "text", "params")):
            raise _bad_params("Rien à modifier dans le template.")
    out["template_id"] = template_id
    for key, maxi in (("name", 200), ("category", 80),
                      ("text", 2000)):
        if raw.get(key) is not None:
            if not isinstance(raw[key], str) \
                    or len(raw[key]) > maxi:
                raise _bad_params(f"custom_template.{key} invalide.")
            out[key] = raw[key].strip() if key != "text" else raw[key]
    if raw.get("mode") is not None:
        if raw["mode"] not in MODE_IDS:
            raise _bad_params(f"custom_template.mode hors {MODE_IDS}.")
        out["mode"] = raw["mode"]
    if raw.get("params") is not None:
        out["params"] = normalize_clip_params(raw["params"], root)
    return out


def validate_modes(root: Path, name: str,
                   args: Mapping[str, Any]) -> dict:
    """Valide complètement ; retourne les paramètres figés."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise ModesToolError("unknown_tool",
                             f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise ModesToolError(
            "invalid_argument",
            f"Paramètre(s) non autorisé(s) pour {name} : "
            + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            raise ModesToolError(
                "invalid_argument",
                f"Paramètre requis manquant pour {name} : {req}")
    if name in ("yourcut.template_apply",
                "yourcut.template_montage_create") \
            and args.get("template_id") is None \
            and not any(args.get(k) is not None for k in
                        ("workflow_id", "marketplace_item_id",
                         "reuse_clip_id", "reuse_template_id",
                         "custom_template", "series_episodes")):
        raise ModesToolError(
            "invalid_argument",
            "Donne template_id ou un paramètre lot 39 "
            "(workflow_id/marketplace_item_id/reuse_clip_id/"
            "reuse_template_id).")
    for key, value in args.items():
        if value is not None:
            _check_value(name, key, value, props[key])
    if args.get("params") is not None:
        normalized = normalize_clip_params(args["params"], root)
        anim = normalized.get("anim") or {}
        if anim.get("operation") == "font_import" and not (
                Path(root) / ".yourcut-fonts"
                / anim["filename"]).is_file():
            raise ModesToolError(
                "font_not_found",
                "Police absente : dépose "
                f"{anim['filename']} dans .yourcut-fonts/ de la "
                "racine serveur avant l'import (397).")
    if name in ("yourcut.template_apply",
                "yourcut.template_montage_create"):
        project = _load_project(Path(root))
        if name == "yourcut.template_apply":
            _resolve_template(project, args["template_id"])
        else:
            has_template = args.get("template_id") is not None
            has_custom = args.get("custom_template") is not None
            if has_template == has_custom:
                raise ModesToolError(
                    "invalid_argument",
                    "Donne exactement un de template_id / "
                    "custom_template.")
            if has_template:
                _resolve_template(project, args["template_id"])
            else:
                _normalize_custom_template(
                    args["custom_template"], project, Path(root))
    if name == "yourcut.mode_set":
        if not any(args.get(k) is not None for k in
                   ("mode", "layout", "profile_id", "ui")):
            raise ModesToolError(
                "invalid_argument",
                "Donne au moins mode, layout, profile_id ou ui.")
        if args.get("profile_name") is not None and \
                args.get("profile_id") is None:
            raise ModesToolError(
                "invalid_argument",
                "profile_name exige profile_id.")
        if args.get("profile_id") is not None and \
                args.get("profile_name") is None:
            # Activation seule : le profil doit déjà exister
            # (validation avant approbation, rien n'est déposé).
            project = _load_project(Path(root))
            if not any(isinstance(p, dict)
                       and p.get("id") == args["profile_id"]
                       for p in project["profiles"]):
                raise ModesToolError(
                    "profile_not_found",
                    f"Profil inconnu : {args['profile_id']}. "
                    "Le créer avec profile_id + profile_name, "
                    "voir yourcut.mode_list.")
    if name == "yourcut.clip_update" and not any(
            args.get(k) is not None for k in
            ("title", "text", "start", "duration", "track",
             "params")):
        raise ModesToolError(
            "invalid_argument",
            "Rien à modifier : donne au moins un champ du clip.")
    if name == "yourcut.mode_set":
        if args.get("ui") is not None:
            # Dry-run sur copie : refus typé (contraste, onglet,
            # guide, géométrie…) avant toute demande d'approbation.
            _apply_ui(copy.deepcopy(_load_project(Path(root))),
                      args["ui"], root=Path(root), dry_run=True)
    return {k: v for k, v in args.items()
            if k != "approval_request_id"}


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def _next_start(project: dict, track: str) -> float:
    ends = [c.get("start", 0) + c.get("duration", 0)
            for c in project["clips"] if c.get("track") == track]
    return max(ends) if ends else 0


def _add_clip(project: dict, args: Mapping[str, Any]) -> dict:
    mode_id = args.get("source_mode") or project["activeMode"]
    mode = _MODE_BY_ID[mode_id]
    track = args.get("track") or ("A1" if mode_id == "sound"
                                  else "V2")
    clip = {
        "id": "clip-" + secrets.token_hex(6),
        "type": args.get("type", "element"),
        "title": args.get("title") or mode["short"],
        "text": args.get("text", ""),
        "start": (args["start"] if args.get("start") is not None
                  else _next_start(project, track)),
        "duration": args.get("duration", 3),
        "track": track,
        "color": args.get("color") or "#3b82f6",
        "sourceMode": mode_id,
        "params": normalize_clip_params(args.get("params")),
    }
    project["clips"].append(clip)
    project["history"].append(
        {"action": "clip.add", "clipId": clip["id"],
         "mode": mode_id})
    return clip


def _sequence_draft(template: dict,
                    args: Mapping[str, Any]) -> dict:
    clips = []
    start = 0.0
    for clip in template["clips"]:
        duration = float(clip["duration"])
        clips.append({**clip, "start": start,
                      "duration": duration,
                      "params": normalize_clip_params(
                          clip.get("params"))})
        start += duration
    return {"title": args.get("title") or template["name"],
            "text": args.get("text") or "",
            "duration": start, "clips": clips,
            "params": normalize_clip_params(args.get("params")),
            "sourceMode": template["mode"], "kind": "sequence"}


def _apply_template(args: Mapping[str, Any],
                    project: dict | None = None) -> tuple[dict, dict]:
    seq = next((t for t in SEQUENCE_TEMPLATES
                if t["id"] == args["template_id"]), None)
    if seq is not None:
        return seq, _sequence_draft(seq, args)
    template = _resolve_template(
        project or {"customTemplates": []}, args["template_id"])
    draft = {
        "title": args.get("title") or template["name"],
        "text": (template["text"] if args.get("text") is None
                 else args["text"]),
        "duration": (template["params"].get("duration", 3)
                     if args.get("duration") is None
                     else args["duration"]),
        "params": normalize_clip_params(
            {**template["params"], **(args.get("params") or {})}),
        "sourceMode": template["mode"],
    }
    return template, draft


def _run_wave35(root: Path, clip: dict, result: dict) -> None:
    """Rendu procédural wave35 approuvé, preuve persistée au clip."""
    spec = (clip.get("params") or {}).get("wave35")
    if not spec:
        return
    try:
        proof = execute_wave35(root, spec, clip["id"])
    except Wave35Error as exc:
        raise ModesToolError(exc.code, exc.message_fr) from None
    clip["wave35"] = proof
    result["wave35"] = proof


def _template_share_dir(root: Path) -> Path:
    return Path(root) / ".yourcut-template-shares"


def _read_template_share(root: Path, share_id: str) -> dict:
    """728 : relit un fichier de partage local confiné, validé."""
    path = _template_share_dir(root) / f"{share_id}.json"
    if not path.is_file() or path.is_symlink():
        raise ModesToolError(
            "share_not_found",
            f"Partage de template introuvable sur l'appareil : "
            f"{share_id}.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ModesToolError(
            "share_corrupt",
            "Fichier de partage de template illisible.") from None
    template = data.get("template") if isinstance(data, dict) \
        else None
    if not isinstance(data, dict) or \
            data.get("schema") != "yourcut.template-share/1" or \
            not isinstance(template, dict) or \
            not str(template.get("name") or "").strip():
        raise ModesToolError(
            "share_corrupt",
            "Fichier de partage de template invalide "
            "(schéma yourcut.template-share/1 attendu).")
    return data


def _execute_custom_template(root: Path, project: dict,
                             raw: Mapping[str, Any]) -> dict:
    """726 création / 727 modification versionnée, persistées."""
    spec = _normalize_custom_template(raw, project, root)
    custom = project.setdefault("customTemplates", [])
    if spec["action"] == "share_export":
        import hashlib as _hashlib
        source = next(t for t in custom
                      if t["id"] == spec["template_id"])
        share_id = "share-" + secrets.token_hex(6)
        payload = {
            "schema": "yourcut.template-share/1",
            "share_id": share_id,
            "template": {k: source.get(k) for k in
                         ("id", "name", "mode", "category",
                          "text", "params", "version")},
            "note_fr": "Partage local par fichier : aucun "
                       "compte, aucun cloud, aucun réseau ; "
                       "transmettre le fichier à la main.",
        }
        data = json.dumps(payload, ensure_ascii=False,
                          indent=1).encode("utf-8")
        folder = _template_share_dir(root)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{share_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        share = {"share_id": share_id,
                 "template_id": source["id"],
                 "sha256": _hashlib.sha256(data).hexdigest(),
                 "bytes": len(data),
                 "network_used": False, "published": False,
                 "account_required": False,
                 "note_fr": payload["note_fr"]}
        project["history"].append(
            {"action": "template.share_export",
             "templateId": source["id"], "share_id": share_id})
        return {**source, "share": share}
    if spec["action"] == "share_import":
        data = _read_template_share(root, spec["share_id"])
        source = data["template"]
        template_id = spec.get("template_id") or (
            "cust-" + secrets.token_hex(4))
        while any(t["id"] == template_id for t in custom):
            template_id = "cust-" + secrets.token_hex(4)
        template = {
            "id": template_id,
            "name": str(source.get("name"))[:200],
            "mode": source.get("mode")
                    if source.get("mode") in MODE_IDS
                    else "montage",
            "category": str(source.get("category")
                            or "Partagé")[:80],
            "text": str(source.get("text") or "")[:2000],
            "params": source.get("params")
                      if isinstance(source.get("params"), dict)
                      else {},
            "custom": True, "version": 1, "versions": [],
            "shared_from": spec["share_id"],
        }
        custom.append(template)
        project["history"].append(
            {"action": "template.share_import",
             "templateId": template_id,
             "share_id": spec["share_id"]})
        return template
    if spec["action"] == "create":
        template_id = spec.get("template_id")
        if not template_id:
            template_id = "cust-" + secrets.token_hex(4)
            while any(t["id"] == template_id for t in custom):
                template_id = "cust-" + secrets.token_hex(4)
        template = {
            "id": template_id, "name": spec["name"],
            "mode": spec.get("mode", "montage"),
            "category": spec.get("category", "Personnalisé"),
            "text": spec.get("text", ""),
            "params": spec.get("params", {}),
            "custom": True, "version": 1, "versions": [],
        }
        custom.append(template)
    else:
        template = next(t for t in custom
                        if t["id"] == spec["template_id"])
        snapshot = {k: template.get(k) for k in
                    ("name", "mode", "category", "text", "params",
                     "version")}
        template.setdefault("versions", []).append(snapshot)
        template["versions"] = template["versions"][-20:]
        for key in ("name", "mode", "category", "text"):
            if spec.get(key) is not None:
                template[key] = spec[key]
        if spec.get("params") is not None:
            template["params"] = {**template.get("params", {}),
                                  **spec["params"]}
        template["version"] = template.get("version", 1) + 1
    project["history"].append(
        {"action": f"template.{spec['action']}",
         "templateId": template["id"],
         "version": template["version"]})
    return template
def _render_anim_if_any(root: Path, project: dict,
                        clip: dict) -> dict | None:
    """Lot wave50-31 : rend params.anim, persiste la preuve."""
    if not clip.get("params", {}).get("anim"):
        return None
    try:
        proof = render_anim(root, clip, project)
    except AnimError as exc:
        raise ModesToolError(exc.code, exc.message_fr) from None
    clip["params"]["anim_proof"] = proof
    return proof


def call_modes(root: Path, name: str,
               args: Mapping[str, Any]) -> dict:
    root = Path(root)
    args = dict(args)
    with _LOCK:
        if name == "yourcut.mode_list":
            project = _load_project(root)
            return {"modes": MODES,
                    "active_mode": project["activeMode"],
                    "central_mode": "montage",
                    "layout": project["layout"],
                    "layout_detail": LAYOUTS[project["layout"]],
                    "layouts": LAYOUTS,
                    "profiles": project["profiles"],
                    "active_profile": project["activeProfile"]}
        if name == "yourcut.project_unified_get":
            # B4/1071 : références/attributions héritées d'allure
            # secret masquées, jamais réémises brutes.
            from yourcut.mcp.access_security_wave5 import (
                mask_project_secrets)
            return {"project": mask_project_secrets(
                _load_project(root))}
        if name == "yourcut.template_unified_list":
            project = _load_project(root)
            elements = [{**t, "kind": t.get("kind", "element")}
                        for t in _all_templates(project)]
            sequences = [dict(t) for t in SEQUENCE_TEMPLATES]
            kind = args.get("kind")
            templates = (elements if kind == "element" else
                         sequences if kind == "sequence" else
                         [t for t in elements + sequences
                          if kind is None
                          or t.get("kind") == kind])
            templates = [t for t in templates
                         if args.get("mode") is None
                         or t["mode"] == args["mode"]]
            result = {"templates": templates,
                      "total": len(templates)}
            if args.get("genre"):
                from yourcut.mcp.production_ops import (
                    GENRE_PROFILES)
                wanted = (list(GENRE_PROFILES)
                          if args["genre"] == "all"
                          else [args["genre"]])
                result["production_templates"] = [
                    {"genre": gid, **GENRE_PROFILES[gid]}
                    for gid in wanted]
                result["production_total"] = len(wanted)
            return result
        if name == "yourcut.template_apply":
            template, draft = _apply_template(
                args, _load_project(root))
            return {"template": template, "draft": draft,
                    "active_mode": template["mode"],
                    "saved": False}
        if name == "yourcut.export_format_list":
            mode_id = args.get("mode") or \
                _load_project(root)["activeMode"]
            caps = format_capabilities()
            if args.get("format"):
                caps = {"engine": caps["engine"],
                        args["format"]: caps[args["format"]]}
            return {"mode": mode_id,
                    "formats": EXPORT_FORMATS[mode_id],
                    "formats_par_mode": EXPORT_FORMATS,
                    "wave35_formats": caps}
        # Écritures (approbation renforcée déjà vérifiée par le
        # serveur avant cet appel).
        project = _load_project(root)
        if name == "yourcut.mode_set":
            result = {}
            mutated = False
            if args.get("mode") is not None:
                project["activeMode"] = args["mode"]
                mutated = True
            if args.get("layout") is not None:
                project["layout"] = args["layout"]
                mutated = True
            if args.get("profile_id") is not None:
                if args.get("profile_name") is not None:
                    profile = {
                        "id": args["profile_id"],
                        "name": args["profile_name"],
                        "mode": project["activeMode"],
                        "layout": project["layout"]}
                    project["profiles"] = [
                        p for p in project["profiles"]
                        if not (isinstance(p, dict)
                                and p.get("id") == profile["id"])]
                    project["profiles"].append(profile)
                else:
                    profile = next(
                        p for p in project["profiles"]
                        if isinstance(p, dict)
                        and p.get("id") == args["profile_id"])
                    project["activeMode"] = profile["mode"]
                    project["layout"] = profile["layout"]
                project["activeProfile"] = args["profile_id"]
                mutated = True
            if args.get("ui") is not None:
                ui_result, ui_mutated = _apply_ui(
                    project, args["ui"], root=root)
                result.update(ui_result)
                mutated = mutated or ui_mutated
            result.update({
                "active_mode": project["activeMode"],
                "layout": project["layout"],
                "layout_detail": LAYOUTS[project["layout"]],
                "profiles": project["profiles"],
                "active_profile": project["activeProfile"]})
            if not mutated:
                # Lecture ui seule : rien à persister.
                result["revision"] = project.get("revision", 0)
                return result
            project["history"].append(
                {"action": "mode.set",
                 "mode": project["activeMode"],
                 "layout": project["layout"],
                 "profile": project["activeProfile"]})
        elif name == "yourcut.clip_create":
            clip = _add_clip(project, args)
            result = {"clip": clip}
            _run_wave35(root, clip, result)
            proof = _render_anim_if_any(root, project, clip)
            if proof is not None:
                result["anim_render"] = proof
        elif name == "yourcut.clip_update":
            clip = next((c for c in project["clips"]
                         if c["id"] == args["id"]), None)
            if clip is None:
                raise ModesToolError(
                    "clip_not_found",
                    f"Clip introuvable dans le projet unifié : "
                    f"{args['id']}. Voir "
                    "yourcut.project_unified_get.")
            for key in ("title", "text", "start", "duration",
                        "track"):
                if args.get(key) is not None:
                    clip[key] = args[key]
            if args.get("params"):
                clip["params"] = {
                    **clip.get("params", {}),
                    **normalize_clip_params(args["params"], root)}
            result = {"clip": clip}
            if (args.get("params") or {}).get("wave35"):
                _run_wave35(root, clip, result)
            if args.get("params", {}).get("anim"):
                proof = _render_anim_if_any(root, project, clip)
                if proof is not None:
                    result["anim_render"] = proof
        elif name == "yourcut.clip_delete":
            before = len(project["clips"])
            project["clips"] = [c for c in project["clips"]
                                if c["id"] != args["id"]]
            result = {"deleted": before - len(project["clips"])}
        elif name == "yourcut.template_montage_create":
            if args.get("custom_template") is not None:
                template = _execute_custom_template(
                    root, project, args["custom_template"])
                result = {"template": template, "saved": True,
                          "active_mode": project["activeMode"]}
                if isinstance(template, dict) and \
                        template.get("share"):
                    result["share"] = template["share"]
                if args["custom_template"].get("add_to_montage"):
                    _, draft = _apply_template(
                        {**args, "template_id": template["id"]},
                        project)
                    clip = _add_clip(project, {
                        "title": draft["title"],
                        "text": draft["text"],
                        "duration": draft["duration"],
                        "source_mode": draft["sourceMode"],
                        "params": draft["params"]})
                    project["activeMode"] = "montage"
                    result.update({"clip": clip,
                                   "active_mode": "montage"})
                    _run_wave35(root, clip, result)
            else:
                template, draft = _apply_template(args, project)
            if args.get("custom_template") is not None:
                pass  # résultat custom déjà construit ci-dessus
            elif draft.get("kind") == "sequence":
                base = _next_start(project, "V1")
                clips = []
                for item in draft["clips"]:
                    clips.append(_add_clip(project, {
                        "title": item["title"],
                        "text": item["text"],
                        "type": item["type"],
                        "start": base + item["start"],
                        "duration": item["duration"],
                        "track": item["track"],
                        "source_mode": item["sourceMode"],
                        "params": {**item["params"],
                                   **draft["params"]}}))
                project["activeMode"] = "montage"
                result = {"template": template, "clips": clips,
                          "clip": clips[0] if clips else None,
                          "active_mode": "montage"}
            else:
                clip = _add_clip(project, {
                    "title": draft["title"], "text": draft["text"],
                    "duration": draft["duration"],
                    "source_mode": draft["sourceMode"],
                    "params": draft["params"]})
                project["activeMode"] = "montage"
                result = {"template": template, "clip": clip,
                          "active_mode": "montage"}
                _run_wave35(root, clip, result)
        else:
            raise ModesToolError("unknown_tool",
                                 f"Outil inconnu : {name}")
        project["revision"] = project.get("revision", 0) + 1
        _save_project(root, project)
        result["revision"] = project["revision"]
        return result
