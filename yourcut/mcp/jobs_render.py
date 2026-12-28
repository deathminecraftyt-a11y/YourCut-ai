"""Rendu vidéo + export d'échange branchés au serveur MCP local.

Zone jobs/render/export : ce module est le moteur derrière
``yourcut.render_create`` (job persistant kind ``render``, approbation
renforcée vérifiée par le serveur avant ``start_approved``) et
``yourcut.export_interchange`` (synchrone, même approbation).

Principes, alignés sur le reste du noyau :

- aucun chemin, filtre ou argument libre du client : ids de projet/
  timeline/preset du catalogue fermé, CRF borné optionnel, dimensions
  bornées. Les assets sont résolus dans le bundle (confinement,
  symlink refusé, SHA-256 vérifié quand le bundle le déclare) ;
- timeline rendue telle quelle : clips vidéo séquentiels (trous =
  noir+silence), audio embarqué + pistes audio mixées, gain, vitesse,
  effets du catalogue (fade/blur/zoom/color), sous-titres incrustés
  si le preset le demande + sidecar SRT. Transitions du bundle
  (section ``transitions``) rendues en xfade FFmpeg, fenêtre centrée
  sur le cut, durée de timeline préservée (handles = première/
  dernière frame clonées, fondu audio symétrique) ; types non
  rendables (``dip_to_color`` legacy sans couleur, kind inconnu,
  clips non adjacents…) = coupe franche + warning explicite et
  entrée ``transitions.refused`` dans le résultat, jamais silencieux.
  Lot wave09 compositing réel : la piste vidéo la plus basse
  (V1) est la base séquentielle, les pistes V2/V3… sont des
  calques composités en overlay (alpha opacity/chroma/matte,
  PiP scale_position transparent, fusion layer_blend,
  précompositions precomp_id aplaties/imbriquées) ; le
  chevauchement dans une même piste reste refusé ;
- qualité : CRF recommandé par preset/résolution (table ci-dessous,
  rationale renvoyée), plafond débit VBV du preset, loudnorm
  **deux passes** (mesure sur le mix PCM intermédiaire, puis
  normalisation linéaire au mux, vidéo copiée sans ré-encodage) ;
- QA après rendu, toujours : ffprobe (dimensions/fps/codecs),
  décodage complet, loudness LUFS/true peak mesurés, débit réel
  global/vidéo/audio contre le plafond, noir/silence, hash du
  fichier, images début/milieu/fin (hash), aperçu avant/après
  (``yourcut.mcp.previews``) sauf refus explicite. Rapport stocké
  dans ``previews/qa/<render_id>.json`` (relu par ``qa_report``) ;
- publication atomique dans ``<bundle>/exports/`` seulement après
  QA structurelle ; annulation/échec = aucun artefact partiel.
  Les résultats publics ne contiennent ni chemin ni URL : ids
  opaques + hash + métadonnées.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import zipfile
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.core.audio_only import (
    placement_violations as _audio_only_violations)
from yourcut.core.operations import EFFECT_KINDS as _CORE_EFFECT_KINDS
from yourcut.core.operations import (
    EFFECT_PARAM_ALIASES as _EFFECT_PARAM_ALIASES)
from yourcut.core.operations import (
    EFFECT_PARAM_SPECS as _EFFECT_PARAM_SPECS)
from yourcut.core.operations import (
    resolve_effect_params as _resolve_effect_params)
from yourcut.core.shape_animation import (
    render_morph_overlay_frames as _shape_overlay_frames)
from yourcut.mcp.effect_render import (
    punch_filters as _punch_filters)
from yourcut.mcp.effect_render import (
    reframe_blur_graph as _reframe_blur_graph,
    transform_filters as _transform_filters)
from yourcut.mcp.effect_render import color_filters as _color_filters
from yourcut.mcp.effect_render import (
    stabilize_filters as _stabilize_filters)
from yourcut.mcp.effect_render import (
    optics_filters as _optics_filters)
from yourcut.mcp.effect_render import shake_filters as _shake_filters
from yourcut.mcp.effect_render import (
    velocity_audio_graph as _velocity_audio_graph)
from yourcut.mcp.effect_render import (
    velocity_setpts as _velocity_setpts)
from yourcut.mcp.effect_render import (
    velocity_source_duration as _velocity_source_duration)
from yourcut.export.interchange import InterchangeError, export_interchange
from yourcut.export.presets import get_preset as _delivery_preset
from yourcut.mcp.delivery_qc import (
    STANDARDS as _DELIVERY_STANDARDS,
    delivery_encoder_args as _delivery_encoder_args,
    delivery_qc_report as _delivery_qc_report,
    delivery_video_filter as _delivery_video_filter,
    measure_hdr10 as _measure_hdr10,
    probe_media as _probe_media,
    validate_delivery as _validate_delivery)
from yourcut.engines._confinement import reject_nested_manifest
from yourcut.mcp.jobs import JobCancelled, JobError
from yourcut.mcp.keyframe_render import (KeyframeRenderError,
                                         keyframe_filters,
                                         parse_effect_keyframes)
from yourcut.mcp.previews import PreviewError, Previews
from yourcut.mcp.render_budget import (RenderBudgetPlan,
                                       classify_ffmpeg_failure,
                                       estimate_seconds,
                                       plan_render_budget)
from yourcut.mcp.subject_tracking import (TrackingError,
                                          TemplateTracker,
                                          _result_or_refuse,
                                          crop_filter as _track_crop,
                                          recenter_offsets)
from yourcut.mcp.title_render import (TitleRenderError,
                                      build_titles_ass,
                                      check_titles_within,
                                      parse_bundle_texts)
from yourcut.mcp.compositing import (
    camera_marker_frames as _camera_marker_frames)
from yourcut.mcp.compositing import (
    element_3d_frames as _element_3d_frames)
from yourcut.mcp.compositing import (
    matte_filter_chain as _matte_chain)
from yourcut.mcp.compositing import (
    precomp_groups as _precomp_groups)
from yourcut.mcp.compositing import (
    track_order_key as _track_order_key)

__all__ = [
    "RENDER_PRESET_IDS", "RENDER_PRESET_PATTERN",
    "USER_PRESET_ID_PATTERN", "is_user_preset_id",
    "resolve_render_preset", "user_preset_sha256", "recommended_crf",
    "preset_codec_combo_error", "preset_encoding_error",
    "preset_hdr_error",
    "color_depth_error", "pix_fmt_for",
    "validate_render_params", "validate_export_params",
    "RenderEngine", "register_render_job",
]

TICKS_PER_SECOND = 254_016_000_000
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_MAX_CLIPS = 500
_MAX_DURATION_S = 7200.0
_MAX_OUTPUT_BYTES = 8 * 1024**3
# Source unique core.operations.EFFECT_KINDS + text_center legacy
# (bundle existant, non créable par opération : texte non modélisé).
_EFFECT_KINDS = tuple(sorted(_CORE_EFFECT_KINDS | {"text_center"}))
# Effets purement audio / purement vidéo (fade_in/fade_out sont
# mixtes) : posés sur un clip qui ne porte pas le flux concerné,
# le rendu refuse honnêtement au lieu de les perdre en silence
# (silence généré ou fond noir à la place).
_AUDIO_EFFECT_KINDS = frozenset({
    "audio_gain", "audio_fade", "loudness_normalize"})
_VIDEO_EFFECT_KINDS = frozenset(
    set(_EFFECT_KINDS) - _AUDIO_EFFECT_KINDS
    - {"fade_in", "fade_out"})

# Transitions du modèle (core TRANSITION_KINDS) -> xfade FFmpeg.
# ``cut`` = coupe franche voulue (rendue telle quelle). ``dip_to_color``
# (D4b 2026-12-23) porte ``color`` #RRGGBB dans le bundle : rendu en
# deux demi-fondus xfade ``fade`` via une source couleur unie (clip ->
# couleur sur la première moitié de la fenêtre, couleur -> clip sur la
# seconde ; pixel au cut = couleur). Legacy sans couleur : refusé
# honnêtement (warning + coupe franche), jamais un noir inventé.
_DIP_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
# wipe/slide : direction du modèle accolée au nom xfade
# (wipeleft = le nouveau clip est révélé depuis la droite).
_XFADE_BY_KIND = {
    "crossfade": "fade",
    "fade_to_black": "fadeblack",
    "fade_to_white": "fadewhite",
    "zoom": "zoomin",
}
_TRANSITION_DIRECTIONS = ("left", "right", "up", "down")

# Presets de livraison rendables ici (catalogue fermé yourcut.export).
# Alias FFmpeg historiques acceptés et mappés sur le preset de livraison.
_PRESET_ALIASES = {
    "shorts-1080x1920": "yourcut-shorts",
    "youtube-1080p": "yourcut-youtube-1080p",
    "youtube-4k": "yourcut-youtube-4k",
    "youtube-8k": "yourcut-youtube-8k",
    "proxy-540p": "yourcut-apercu-rapide",
}
RENDER_PRESET_IDS = (
    "yourcut-youtube-1080p", "yourcut-youtube-4k",
    "yourcut-youtube-8k", "yourcut-shorts",
    "yourcut-tiktok", "yourcut-reels",
    # Wave6 publication : presets plateforme dédiés rendables.
    "yourcut-instagram", "yourcut-facebook",
    "yourcut-facebook-reels", "yourcut-x", "yourcut-linkedin",
    "yourcut-master-prores",
    "yourcut-apercu-rapide", *_PRESET_ALIASES,
)
# Presets utilisateur (preset_create, store local de la racine) :
# rendables comme le catalogue fermé, existence vérifiée à la
# résolution (avant approbation côté serveur, et dans le job).
USER_PRESET_ID_PATTERN = r"^user-[a-z0-9][a-z0-9_\-]{1,63}$"
_USER_PRESET_RE = re.compile(USER_PRESET_ID_PATTERN)
# Schéma publié (render_create / render_batch_create /
# export_preview) : catalogue fermé + alias + user-* borné. Le
# validateur de schéma enforce pattern ET enum ensemble, donc un
# pattern unique, jamais les deux.
RENDER_PRESET_PATTERN = (
    r"^(?:"
    + "|".join(re.escape(pid) for pid in RENDER_PRESET_IDS)
    + r"|user-[a-z0-9][a-z0-9_\-]{1,63})$")

# Lot wave2-z11 : fps rationnels NTSC exprimables (24000/1001 =
# 23,976 ; 30000/1001 = 29,97 ; jusqu'à 120000/1001). Bornes
# alignées sur le ratio déjà appliqué au rendu (_fps : [1, 120]) :
# num <= 120*1001, den <= 1001, ratio [1, 120] vérifié avant
# approbation (avant z11 : num/den <= 1000, NTSC refusé, limite
# z02 id 818 ; un ratio > 120 passait la validation puis échouait
# dans le job).
FPS_NUM_MAX = 120120
FPS_DEN_MAX = 1001
FPS_RATIO_MIN = 1
FPS_RATIO_MAX = 120


# Vague 13 : conteneur/codecs surchargeables bornés (preset_create),
# matrice de compatibilité fermée — seules les combinaisons que le
# rendu encode réellement (ffmpeg local) sont acceptées, à la
# création comme à la relecture du store.
# Lot wave45 (moteur séparé) : hevc 772 (libx265, tag hvc1 mp4),
# av1 773 (libsvtav1), ogg 797 (theora+vorbis), opus 798 (ogg/mkv),
# ac3 800 (natif, mp4/mkv) ; h264 771 / mp4 831 déjà là.
PRESET_CONTAINER_CODECS = {
    # eac3 (vague 14, ligne 801) : encodeur natif ffmpeg, mp4/mkv.
    # Union vague50 (hevc/av1/theora/ogg/ac3) + lot
    # audio/export 2026-12-27 (mjpeg/dnxhd/dnxhr/mpeg2/mpeg4,
    # vorbis) : combinaisons fermées seulement.
    "mp4": (frozenset({"h264", "hevc", "av1", "mpeg4"}),
            frozenset({"aac", "mp3", "eac3", "ac3"})),
    "webm": (frozenset({"vp9", "vp8"}),
             frozenset({"opus", "vorbis"})),
    "mov": (frozenset({"prores_422_hq", "h264", "hevc", "mjpeg",
                       "dnxhd", "dnxhr"}),
            frozenset({"pcm_s16le", "pcm_s24le", "aac"})),
    "mkv": (frozenset({"h264", "hevc", "av1", "vp9", "vp8",
                       "mjpeg", "mpeg2", "mpeg4", "dnxhd",
                       "dnxhr"}),
            frozenset({"aac", "opus", "vorbis", "mp3", "eac3",
                       "ac3", "pcm_s16le", "pcm_s24le"})),
    "ogg": (frozenset({"theora"}),
            frozenset({"vorbis", "opus"})),
}


def preset_codec_combo_error(container: Any, video_codec: Any,
                             audio_codec: Any) -> Optional[str]:
    """None si la combinaison est rendable, sinon message FR."""
    combo = PRESET_CONTAINER_CODECS.get(container)
    if combo is None:
        return (f"container {container!r} hors catalogue "
                f"{sorted(PRESET_CONTAINER_CODECS)}")
    videos, audios = combo
    if video_codec not in videos:
        return (f"video_codec {video_codec!r} incompatible avec "
                f"{container} (autorisés : {sorted(videos)})")
    if audio_codec not in audios:
        return (f"audio_codec {audio_codec!r} incompatible avec "
                f"{container} (autorisés : {sorted(audios)})")
    return None


def preset_encoding_error(video_codec: Any, bitrate_mode: Any,
                          passes: Any,
                          video_bitrate_mbps: Any) -> Optional[str]:
    """None si le mode d'encodage (vague 14) est rendable.

    Mêmes règles que ``DeliveryPreset.__post_init__``, vérifiées
    avant approbation dans preset_create et à la relecture du
    store : cbr exige un débit cible et un codec à débit
    (pas prores intra) ; passes=2 exige cbr + h264 (deux passes
    x264 réel, passlog confiné)."""
    if bitrate_mode not in ("vbr", "cbr"):
        return (f"bitrate_mode {bitrate_mode!r} hors catalogue "
                "['cbr', 'vbr']")
    if isinstance(passes, bool) or passes not in (1, 2):
        return f"passes {passes!r} hors bornes [1, 2]"
    if bitrate_mode == "cbr":
        if video_codec == "prores_422_hq":
            return ("bitrate_mode=cbr incompatible avec "
                    "prores_422_hq (codec intra, pas de débit cible)")
        if video_codec in ("hevc", "av1", "theora"):
            # Lot wave45 : hevc/av1/theora rendus en VBR qualité
            # (CRF/q bornés + plafond) ; pas de CBR strict promis.
            return ("bitrate_mode=cbr non exposé pour "
                    f"{video_codec} (VBR qualité + plafond du "
                    "preset seulement, lot wave45)")
        if not video_bitrate_mbps:
            return ("bitrate_mode=cbr exige video_bitrate_mbps "
                    "(débit constant cible borné 0,5-200 Mb/s)")
    if bitrate_mode == "cbr" and video_codec in (
            "mjpeg", "dnxhd", "dnxhr"):
        return (f"bitrate_mode=cbr incompatible avec {video_codec} "
                "(codec intra, pas de débit constant cible)")
    if passes == 2 and not (bitrate_mode == "cbr"
                            and video_codec == "h264"):
        return ("passes=2 exige bitrate_mode=cbr et "
                "video_codec=h264 (deux passes x264 réel ; "
                "vp9/vp8/prores non exposés en multipasse)")
    return None


def preset_hdr_error(container: Any, video_codec: Any,
                     hdr_mode: Any, max_cll_nits: Any = 1000,
                     max_fall_nits: Any = 400) -> Optional[str]:
    """Lot36 (865) : HDR fermé, vérifié avant approbation + store."""
    if hdr_mode not in ("off", "hdr10", "hlg"):
        return (f"hdr_mode {hdr_mode!r} hors catalogue "
                "['hdr10', 'hlg', 'off']")
    if hdr_mode != "off" and video_codec != "hevc":
        return ("hdr_mode hdr10/hlg exige video_codec=hevc "
                "(Main10 10 bits réel)")
    if hdr_mode != "off" and container not in ("mp4", "mkv", "mov"):
        return "hdr_mode hdr10/hlg exige container mp4|mkv|mov"
    for field_name, value in (("max_cll_nits", max_cll_nits),
                              ("max_fall_nits", max_fall_nits)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 1 <= value <= 10000:
            return f"{field_name} hors bornes [1, 10000]"
    return None


def is_user_preset_id(preset_id: Any) -> bool:
    return isinstance(preset_id, str) \
        and bool(_USER_PRESET_RE.match(preset_id))


def _check_user_preset_bounds(preset_id: str, preset: Any) -> None:
    """Mêmes bornes que preset_create, appliquées au store relu.

    Le store est un fichier local modifiable hors approbation : sans
    ce contrôle, width=100000/bitrate=99999 passaient tels quels
    (critique vague 2 agent 14, P1-1)."""
    def bad(field: str, value: Any) -> None:
        raise _err("preset_store_corrupt",
                   f"Preset utilisateur {preset_id} : {field}="
                   f"{value!r} hors bornes preset_create, refusé.")
    for field in ("width", "height"):
        value = getattr(preset, field)
        if value is not None and (isinstance(value, bool)
                or not isinstance(value, int)
                or not 16 <= value <= 7680 or value % 2):
            bad(field, value)
    checks = (("video_bitrate_mbps", 0.5, 200),
              ("audio_bitrate_kbps", 32, 512),
              ("loudness_lufs", -40, -5),
              ("true_peak_dbtp", -9, 0))
    for field, lo, hi in checks:
        value = getattr(preset, field)
        if value is not None and (isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value) or not lo <= value <= hi):
            bad(field, value)
    combo_error = preset_codec_combo_error(
        preset.container, preset.video_codec, preset.audio_codec)
    if combo_error:
        bad("container/codecs", combo_error)
    # Lot wave47 (862/863) : fréquence audio du store relu bornée
    # au même catalogue fermé que preset_create.
    from yourcut.mcp.encoding_engines import audio_sample_rate_error
    rate_error = audio_sample_rate_error(
        preset.audio_codec, preset.audio_sample_rate_hz)
    if rate_error:
        bad("audio_sample_rate_hz", rate_error)
    encoding_error = preset_encoding_error(
        preset.video_codec,
        getattr(preset, "bitrate_mode", "vbr"),
        getattr(preset, "passes", 1),
        preset.video_bitrate_mbps)
    if encoding_error:
        bad("bitrate_mode/passes", encoding_error)
    hdr_error = preset_hdr_error(
        preset.container, preset.video_codec,
        getattr(preset, "hdr_mode", "off"),
        getattr(preset, "max_cll_nits", 1000),
        getattr(preset, "max_fall_nits", 400))
    if hdr_error:
        bad("hdr_mode", hdr_error)


def user_preset_sha256(root: str | Path, preset_id: str) -> Optional[str]:
    """Empreinte du preset utilisateur résolu (None si catalogue).

    Figée dans les paramètres approuvés : si le store change entre
    approbation et exécution du job, le rendu refuse
    ``preset_changed_since_approval`` au lieu de rendre autre chose
    que ce qui a été approuvé (agent 14, P1-1)."""
    if not is_user_preset_id(preset_id):
        return None
    preset = resolve_render_preset(root, preset_id)
    payload = json.dumps(preset.to_dict(), sort_keys=True,
                         ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def resolve_render_preset(root: str | Path, preset_id: str):
    """Preset de rendu : catalogue fermé, alias, ou store utilisateur.

    Refus typés : ``preset_not_found`` (user-* absent du store),
    ``preset_store_corrupt`` (store illisible/incohérent),
    ``invalid_argument`` (id hors catalogue et hors user-*).
    Mêmes bornes que ``registry_tools._load_user_presets`` (100 max,
    pas de symlink) ; validation par le type fermé DeliveryPreset,
    champs inconnus ignorés comme côté estimate.
    """
    canonical = _PRESET_ALIASES.get(preset_id, preset_id)
    if canonical in RENDER_PRESET_IDS:
        return _delivery_preset(canonical)
    if not is_user_preset_id(preset_id):
        raise _err("invalid_argument",
                   f"preset_id inconnu : {preset_id} (catalogue "
                   f"fermé : {', '.join(RENDER_PRESET_IDS)} ; ou "
                   "preset utilisateur user-* de preset_create)")
    path = Path(root) / ".yourcut-mcp" / "user-presets.json"
    entries: list = []
    if path.is_file() and not path.is_symlink():
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise _err("preset_store_corrupt",
                       "Store de presets utilisateur illisible : "
                       f"{exc}") from exc
        entries = doc.get("presets") if isinstance(doc, dict) else None
        if not isinstance(entries, list) or len(entries) > 100 \
                or not all(isinstance(p, dict) and isinstance(
                    p.get("id"), str) for p in entries):
            raise _err("preset_store_corrupt",
                       "Store de presets utilisateur incohérent : "
                       "refusé.")
    matches = [e for e in entries if e.get("id") == preset_id]
    if len(matches) > 1:
        raise _err("preset_store_corrupt",
                   f"Preset utilisateur {preset_id} en double dans "
                   "le store : refusé (aucun premier gagnant silencieux).")
    for entry in matches:
        from dataclasses import fields as _dc_fields

        from yourcut.export.presets import DeliveryPreset
        allowed = {f.name for f in _dc_fields(DeliveryPreset)}
        try:
            preset = DeliveryPreset(**{
                k: v for k, v in entry.items() if k in allowed})
        except (TypeError, ValueError) as exc:
            raise _err("preset_store_corrupt",
                       f"Preset utilisateur {preset_id} "
                       f"invalide : {exc}") from exc
        _check_user_preset_bounds(preset_id, preset)
        return preset
    raise _err("preset_not_found",
               f"Preset utilisateur introuvable : {preset_id} "
               "(le créer avec preset_create, le lister avec "
               "preset_list).")


def _err(code: str, message: str) -> JobError:
    return JobError(code, message)


def recommended_crf(preset_id: str, width: int, height: int,
                    fps: Fraction,
                    preset: Any = None) -> tuple[Optional[int], str]:
    """CRF x264 recommandé : qualité visuellement quasi sans perte
    pour la livraison, plus léger pour l'aperçu. Le plafond VBV du
    preset borne le débit dans tous les cas. ``preset`` = objet déjà
    résolu (preset utilisateur) ; sinon résolution catalogue/alias."""
    if preset is None:
        preset = _delivery_preset(
            _PRESET_ALIASES.get(preset_id, preset_id))
    if preset.video_codec != "h264":
        return None, (f"Preset {preset.id} en {preset.video_codec} : "
                      "pas de CRF x264, débit du preset "
                      f"({preset.video_bitrate_mbps} Mb/s plafond).")
    pixels = width * height
    if preset.id == "yourcut-apercu-rapide":
        crf, why = 23, "aperçu rapide : CRF 23, fichier léger"
    elif pixels >= 3840 * 2160:
        crf, why = 20, "4K : CRF 20 (plus de pixels, même qualité perçue)"
    elif pixels >= 1920 * 1080 or pixels >= 1080 * 1920:
        crf, why = 18, "1080p/vertical HD : CRF 18, quasi sans perte"
    elif pixels >= 1280 * 720:
        crf, why = 19, "720p : CRF 19"
    else:
        crf, why = 21, "petite résolution : CRF 21"
    if fps > 30 and preset.id != "yourcut-apercu-rapide":
        why += f" ; fps {float(fps):g} conservé de la séquence"
    return crf, why + f" ; plafond débit {preset.video_bitrate_mbps} Mb/s."


# --------------------------------------------------------------------------
# Validation des paramètres (job kind + outils serveur)
# --------------------------------------------------------------------------

def _check_id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _err("invalid_argument", f"{name} : identifiant attendu")
    return value


# Lot wave50-48 (864/866/872/873) : profondeur de couleur,
# métadonnées de sortie en allowlist fermée, zones de rendu.
# Aucun nouvel outil : paramètres des outils existants
# render_create / render_batch_create. Combinaison codec/profondeur
# non rendable par le moteur local = refus typé
# ``color_depth_unsupported`` non promouvable, jamais un repli
# silencieux vers une autre profondeur.
OUTPUT_METADATA_KEYS = ("title", "comment", "copyright")


def color_depth_error(video_codec: Any,
                      color_depth: Any) -> Optional[str]:
    """None si le moteur local rend cette profondeur, sinon FR."""
    if color_depth is None:
        return None
    if video_codec == "prores_422_hq" and color_depth != 10:
        return ("color_depth=8 incompatible avec prores_422_hq "
                "(ProRes 422 HQ est nativement 10 bits "
                "yuv422p10le ; choisir color_depth=10 ou un "
                "preset h264/vp9)")
    if video_codec == "vp8" and color_depth != 8:
        return ("color_depth=10 incompatible avec vp8 "
                "(libvpx VP8 est 8 bits ; choisir vp9 ou h264 "
                "pour du 10 bits)")
    if video_codec not in ("h264", "vp9", "vp8", "prores_422_hq"):
        return (f"color_depth non branché pour le codec "
                f"{video_codec!r} du preset")
    return None


def pix_fmt_for(video_codec: str,
                color_depth: Optional[int]) -> str:
    """pix_fmt FFmpeg exact selon codec + profondeur demandée."""
    if video_codec == "prores_422_hq":
        return "yuv422p10le"
    if color_depth == 10:
        return "yuv420p10le"
    return "yuv420p"


def validate_render_params(params: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {"project_id", "preset_id", "timeline_id", "width",
               "height", "fps_num", "fps_den", "crf",
               "include_before_after", "expected_revision",
               "memory_budget_mb", "preset_sha256",
               "checkpoint_segments", "watermark_text",
               "color_depth", "output_metadata", "ranges",
               "delivery", "encoder_preference",
               "subtitle_mode", "range", "audio_only",
               "audio_format"}
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise _err("invalid_argument",
                   "params render non autorisés : " + ", ".join(unknown))
    clean: dict[str, Any] = {
        "project_id": _check_id(params.get("project_id"), "project_id"),
        "preset_id": _check_id(params.get("preset_id"), "preset_id"),
    }
    if clean["preset_id"] not in RENDER_PRESET_IDS \
            and not is_user_preset_id(clean["preset_id"]):
        raise _err("invalid_argument",
                   f"preset_id inconnu : {clean['preset_id']} (catalogue "
                   f"fermé : {', '.join(RENDER_PRESET_IDS)} ; ou "
                   "preset utilisateur user-* de preset_create, "
                   "existence vérifiée à la résolution)")
    if params.get("timeline_id") is not None:
        clean["timeline_id"] = _check_id(params["timeline_id"],
                                         "timeline_id")
    for key in ("width", "height"):
        if params.get(key) is not None:
            value = params[key]
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 16 <= value <= 7680 or value % 2:
                raise _err("invalid_argument",
                           f"{key} : entier pair entre 16 et 7680")
            clean[key] = value
    if ("width" in clean) != ("height" in clean):
        raise _err("invalid_argument", "width et height vont ensemble")
    for key, bound in (("fps_num", FPS_NUM_MAX),
                       ("fps_den", FPS_DEN_MAX)):
        if params.get(key) is not None:
            value = params[key]
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 1 <= value <= bound:
                raise _err("invalid_argument",
                           f"{key} : entier entre 1 et {bound} "
                           "(fps rationnel, ex. 24000/1001)")
            clean[key] = value
    if ("fps_num" in clean) != ("fps_den" in clean):
        raise _err("invalid_argument", "fps_num et fps_den vont ensemble")
    if "fps_num" in clean:
        fps = Fraction(clean["fps_num"], clean["fps_den"])
        if not FPS_RATIO_MIN <= fps <= FPS_RATIO_MAX:
            raise _err("invalid_argument",
                       f"fps {clean['fps_num']}/{clean['fps_den']} "
                       f"hors bornes [{FPS_RATIO_MIN}, "
                       f"{FPS_RATIO_MAX}] images/s")
    if params.get("crf") is not None:
        value = params["crf"]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 12 <= value <= 32:
            raise _err("invalid_argument",
                       "crf : entier entre 12 et 32 (défaut : CRF "
                       "recommandé du preset)")
        clean["crf"] = value
    if params.get("memory_budget_mb") is not None:
        value = params["memory_budget_mb"]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 64 <= value <= 65536:
            raise _err("invalid_argument",
                       "memory_budget_mb : entier entre 64 et 65536 "
                       "(plafond mémoire du rendu ; défaut : 50 % de "
                       "la RAM disponible)")
        clean["memory_budget_mb"] = value
    if params.get("preset_sha256") is not None:
        value = params["preset_sha256"]
        if not isinstance(value, str) or not re.fullmatch(
                r"[0-9a-f]{64}", value):
            raise _err("invalid_argument",
                       "preset_sha256 : empreinte hexadécimale "
                       "de 64 caractères attendue")
        clean["preset_sha256"] = value
    if params.get("color_depth") is not None:
        depth = params["color_depth"]
        if isinstance(depth, bool) or depth not in (8, 10):
            raise _err("invalid_argument",
                       "color_depth : 8 ou 10 attendu "
                       "(profondeur de couleur de sortie)")
        clean["color_depth"] = depth
    if params.get("output_metadata") is not None:
        meta = params["output_metadata"]
        if not isinstance(meta, Mapping) or not meta:
            raise _err("invalid_argument",
                       "output_metadata : objet non vide attendu "
                       f"(clés allowlist : "
                       f"{', '.join(OUTPUT_METADATA_KEYS)})")
        unknown_meta = sorted(set(meta) - set(OUTPUT_METADATA_KEYS))
        if unknown_meta:
            raise _err("invalid_argument",
                       "output_metadata : clés hors allowlist "
                       + ", ".join(unknown_meta)
                       + f" (autorisées : "
                       f"{', '.join(OUTPUT_METADATA_KEYS)} ; aucune "
                       "métadonnée source n'est recopiée)")
        clean_meta = {}
        for key in OUTPUT_METADATA_KEYS:
            if key not in meta:
                continue
            value = meta[key]
            if not isinstance(value, str) \
                    or not value.strip() or len(value) > 200 \
                    or any(ord(c) < 32 for c in value):
                raise _err("invalid_argument",
                           f"output_metadata.{key} : texte de "
                           "1 à 200 caractères sans caractère de "
                           "contrôle attendu")
            clean_meta[key] = value.strip()
        clean["output_metadata"] = clean_meta
    if params.get("ranges") is not None:
        ranges = params["ranges"]
        if not isinstance(ranges, (list, tuple)) \
                or not 1 <= len(ranges) <= 8:
            raise _err("invalid_argument",
                       "ranges : liste de 1 à 8 zones "
                       "{start_s, end_s} attendue (rendu partiel "
                       "/ zones sélectionnées)")
        clean_ranges = []
        previous_end = 0.0
        for index, zone in enumerate(ranges):
            if not isinstance(zone, Mapping) \
                    or set(zone) != {"start_s", "end_s"}:
                raise _err("invalid_argument",
                           f"ranges[{index}] : objet exact "
                           "{start_s, end_s} attendu")
            start, end = zone["start_s"], zone["end_s"]
            for label, value in (("start_s", start),
                                 ("end_s", end)):
                if isinstance(value, bool) \
                        or not isinstance(value, (int, float)) \
                        or not math.isfinite(value):
                    raise _err("invalid_argument",
                               f"ranges[{index}].{label} : nombre "
                               "fini attendu (secondes timeline)")
            start, end = round(float(start), 3), round(float(end), 3)
            if start < 0 or end - start < 0.1:
                raise _err("invalid_argument",
                           f"ranges[{index}] : 0 <= start_s et "
                           "durée de zone >= 0,1 s requis")
            if start < previous_end:
                raise _err("invalid_argument",
                           "ranges : zones triées et sans "
                           "chevauchement requises (ordre timeline)")
            previous_end = end
            clean_ranges.append({"start_s": start, "end_s": end})
        clean["ranges"] = clean_ranges
    if params.get("encoder_preference") is not None:
        # Lot wave47 (858/859/860) : cpu/software = libx264 local
        # branché ; gpu = refus typé non promouvable AVANT
        # approbation (aucun encodeur matériel branché/prouvé).
        from yourcut.mcp.encoding_engines import (
            ENCODER_PREFERENCES, gpu_refusal_message,
            hardware_refusal_message)
        preference = params["encoder_preference"]
        if preference not in ENCODER_PREFERENCES:
            raise _err("invalid_argument",
                       "encoder_preference : "
                       "cpu|software|gpu|hardware attendu "
                       "(catalogue fermé wave47 + wave2-z10)")
        if preference == "gpu":
            raise _err("engine_unavailable", gpu_refusal_message())
        if preference == "hardware":
            raise _err("engine_unavailable",
                       hardware_refusal_message())
        clean["encoder_preference"] = preference
    if params.get("delivery") is not None:
        # Lot wave24 (1147-1150, 1166) : master de livraison sur
        # l'outil existant, catalogue fermé validé avant approbation.
        try:
            clean["delivery"] = _validate_delivery(params["delivery"])
        except ValueError as exc:
            raise _err("invalid_argument", str(exc)) from None
    # Lot audio/export 2026-12-27 : sous-titres incrustés/
    # intégrés/aucun (590/591), filigrane texte borné (884),
    # zone in/out (172), export audio seule (836/797).
    subtitle_mode = params.get("subtitle_mode", "auto")
    if subtitle_mode not in ("auto", "burned", "embedded", "none"):
        raise _err("invalid_argument",
                   "subtitle_mode : auto|burned|embedded|none")
    clean["subtitle_mode"] = subtitle_mode
    watermark = params.get("watermark_text")
    if watermark is not None:
        if not isinstance(watermark, str) \
                or not watermark.strip() or len(watermark) > 40 \
                or any(ord(c) < 32 or c in "{}<>" for c in watermark):
            raise _err("invalid_argument",
                       "watermark_text : texte 1-40 caractères, "
                       "sans accolades/chevrons")
        clean["watermark_text"] = watermark.strip()
    range_mode = params.get("range", "full")
    if range_mode not in ("full", "in_out"):
        raise _err("invalid_argument", "range : full|in_out")
    clean["range"] = range_mode
    audio_only = params.get("audio_only", False)
    if not isinstance(audio_only, bool):
        raise _err("invalid_argument", "audio_only : booléen")
    clean["audio_only"] = audio_only
    audio_format = params.get("audio_format", "mp3")
    if audio_format not in ("mp3", "wav", "ogg", "flac", "m4a"):
        raise _err("invalid_argument",
                   "audio_format : mp3|wav|ogg|flac|m4a")
    clean["audio_format"] = audio_format
    if audio_only and subtitle_mode == "embedded":
        raise _err("invalid_argument",
                   "audio_only + subtitle_mode=embedded : "
                   "incompatible (pas de conteneur vidéo)")
    if clean.get("delivery") and audio_only:
        raise _err("invalid_argument",
                   "delivery + audio_only : incompatible "
                   "(master de livraison vidéo)")
    if clean.get("delivery") and subtitle_mode == "embedded":
        raise _err("invalid_argument",
                   "delivery + subtitle_mode=embedded : "
                   "incompatible (sous-titres sidecar du master)")
    include = params.get("include_before_after", True)
    if not isinstance(include, bool):
        raise _err("invalid_argument",
                   "include_before_after : booléen attendu")
    clean["include_before_after"] = include
    # Lot36 (874) : reprise forcée par segments checkpointés.
    checkpoint = params.get("checkpoint_segments", False)
    if not isinstance(checkpoint, bool):
        raise _err("invalid_argument",
                   "checkpoint_segments : booléen attendu")
    if checkpoint:
        clean["checkpoint_segments"] = True
    revision = params.get("expected_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) \
            or revision < 0:
        raise _err("invalid_argument",
                   "expected_revision : entier >= 0 requis")
    clean["expected_revision"] = revision
    return clean


def validate_export_params(params: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {"project_id", "format", "timeline_id",
               "expected_revision", "handoff_target",
               "consolidate_media", "handle_ms"}
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise _err("invalid_argument",
                   "params export non autorisés : " + ", ".join(unknown))
    fmt = params.get("format")
    if isinstance(fmt, str) and fmt.lower() == "omf":
        # OMF reste non branché : refus typé, aucun fichier exporté.
        # AAF (843) et projet complet (845) sont branchés lot 14
        # (export_lot14, limites dans le rapport de pertes).
        raise _err("binary_format_unsupported",
                   "format 'omf' connu mais non branché : binaire "
                   "CFB ; aucun fichier exporté")
    if fmt not in ("otio", "edl", "fcpxml", "srt", "vtt", "ass",
                   "mp4_subtitles", "aaf", "project"):
        raise _err("invalid_argument",
                   "format : otio|edl|fcpxml|srt|vtt|ass|"
                   "mp4_subtitles|aaf|project attendu")
    clean: dict[str, Any] = {
        "project_id": _check_id(params.get("project_id"), "project_id"),
        "format": fmt,
    }
    if params.get("timeline_id") is not None:
        clean["timeline_id"] = _check_id(params["timeline_id"],
                                         "timeline_id")
    revision = params.get("expected_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) \
            or revision < 0:
        raise _err("invalid_argument",
                   "expected_revision : entier >= 0 requis")
    clean["expected_revision"] = revision
    # Lot26 (1294/1296/1297) : remise Audition/Fusion/Fairlight.
    # Formats d'échange compatibles seulement, refus typé sinon ;
    # aucun logiciel externe n'est lancé ni contacté.
    target = params.get("handoff_target")
    if target is not None:
        compat = {"audition": ("edl", "otio"),
                  "fusion": ("otio", "fcpxml"),
                  "fairlight": ("otio", "edl")}
        if target not in compat:
            raise _err("invalid_argument",
                       "handoff_target : audition|fusion|fairlight "
                       "attendu")
        if fmt not in compat[target]:
            raise _err("handoff_format_incompatible",
                       f"handoff {target} : format {fmt} "
                       f"incompatible (attendu "
                       f"{'|'.join(compat[target])}) ; rien exporté")
        clean["handoff_target"] = target
    # Lot36 (846) : médias consolidés à côté de l'échange.
    consolidate = params.get("consolidate_media", False)
    if not isinstance(consolidate, bool):
        raise _err("invalid_argument",
                   "consolidate_media : booléen attendu")
    handle_ms = params.get("handle_ms", 500 if consolidate else 0)
    if isinstance(handle_ms, bool) \
            or not isinstance(handle_ms, int) \
            or not 0 <= handle_ms <= 5000:
        raise _err("invalid_argument",
                   "handle_ms : entier entre 0 et 5000")
    if consolidate:
        if fmt in ("srt", "vtt", "ass"):
            raise _err(
                "consolidate_format_incompatible",
                "consolidate_media exige un format timeline "
                "(otio|edl|fcpxml), pas un format sous-titres ; "
                "rien exporté")
        clean["consolidate_media"] = True
        clean["handle_ms"] = handle_ms
    elif handle_ms:
        raise _err("invalid_argument",
                   "handle_ms sans consolidate_media=true refusé")
    return clean


# --------------------------------------------------------------------------
# Bundle / timeline
# --------------------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class RenderEngine:
    """Moteur local : racine de bundles + binaires FFmpeg du système."""

    def __init__(self, root: str | Path, *, ffmpeg: str = "ffmpeg",
                 ffprobe: str = "ffprobe") -> None:
        self.root = Path(root)
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe

    # -- découverte ---------------------------------------------------------

    def _find_bundle(self, project_id: str) -> tuple[Path, dict]:
        candidates: list[Path] = []
        if (self.root / "yourcut.json").is_file():
            candidates = [self.root]
        elif self.root.is_dir():
            candidates = [
                child for child in sorted(self.root.iterdir(),
                                          key=lambda p: p.name)
                if child.is_dir() and not child.is_symlink()
                and (child / "yourcut.json").is_file()]
        for bundle_dir in candidates:
            try:
                doc = json.loads((bundle_dir / "yourcut.json")
                                 .read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) \
                    and doc.get("format") == "yourcut.project" \
                    and doc.get("project_id") == project_id:
                return bundle_dir, doc
        raise _err("project_not_found",
                   f"Projet introuvable : {project_id}.")

    @staticmethod
    def _check_revision(doc: Mapping, expected: int) -> None:
        if doc.get("revision") != expected:
            raise _err(
                "revision_conflict",
                f"Révision du bundle {doc.get('revision')} != "
                f"expected_revision {expected} : relire le projet, "
                "rien rendu/exporté.")

    @staticmethod
    def _timeline(doc: Mapping,
                  timeline_id: Optional[str]) -> dict:
        timelines = [t for t in doc.get("timelines") or []
                     if isinstance(t, dict)]
        if not timelines:
            raise _err("timeline_not_found",
                       "Aucune timeline dans le projet.")
        if timeline_id:
            for timeline in timelines:
                if timeline.get("id") == timeline_id:
                    return timeline
            raise _err("timeline_not_found",
                       f"Timeline introuvable : {timeline_id}.")
        return timelines[0]

    @staticmethod
    def _expand_nested(clip: dict, doc: Optional[Mapping],
                       depth: int = 0) -> list[dict]:
        """Lot wave2-x02 (130) : clip de séquence imbriquée ->
        feuilles de la séquence, décalées et bornées à la durée
        du clip imbriqué ; cycle/profondeur = refus typé."""
        ref = clip.get("nested_sequence_id")
        if not ref:
            return [clip]
        if depth > 4:
            raise _err("render_not_supported",
                       "Séquences imbriquées : profondeur > 4.")
        seq = next((e for e in (doc or {}).get("sequences") or []
                    if isinstance(e, dict)
                    and e.get("id") == ref), None)
        if seq is None:
            raise _err(
                "invalid_bundle",
                f"Clip {clip.get('id')} : séquence imbriquée "
                f"{ref!r} absente du bundle.")
        start = clip.get("start_ticks") or 0
        end = start + (clip.get("duration_ticks") or 0)
        out = []
        for raw in seq.get("clips") or []:
            if not isinstance(raw, dict):
                continue
            leaf_start = start + (raw.get("start_ticks") or 0)
            leaf_end = min(
                end, leaf_start
                + (raw.get("duration_ticks") or 0))
            if leaf_end <= leaf_start or leaf_start >= end:
                continue
            leaf = {
                "id": f"{clip.get('id')}__{raw.get('id')}",
                "track": clip.get("track")
                or clip.get("track_id"),
                "asset": raw.get("asset")
                or raw.get("asset_id"),
                "start_ticks": leaf_start,
                "duration_ticks": leaf_end - leaf_start,
                "source_in_ticks": raw.get(
                    "source_in_ticks", 0),
                "speed": raw.get("speed", 1),
                "effects": list(raw.get("effects") or []),
                "gain_db": raw.get("gain_db", 0)}
            if raw.get("nested_sequence_id"):
                leaf["nested_sequence_id"] = \
                    raw["nested_sequence_id"]
                leaf["asset"] = raw["nested_sequence_id"]
            out += RenderEngine._expand_nested(
                leaf, doc, depth + 1)
        if not out:
            raise _err(
                "render_not_available",
                f"Séquence imbriquée {ref} vide dans la plage "
                f"du clip {clip.get('id')}.")
        return out

    @staticmethod
    def _clips(timeline: Mapping,
               doc: Optional[Mapping] = None) -> list[dict]:
        # Pistes désactivées/masquées (153/154) : exclues du
        # rendu, jamais rendues en silence.
        excluded_tracks = {
            e.get("id") for e in timeline.get("tracks_state") or []
            if isinstance(e, dict) and (
                e.get("enabled") is False or e.get("hidden") is True)}
        clips = []
        for raw in timeline.get("clips") or []:
            if isinstance(raw, dict) and (
                    raw.get("track") or raw.get("track_id")
            ) in excluded_tracks:
                continue
            if not isinstance(raw, dict):
                continue
            clip = dict(raw)
            clip["track"] = clip.get("track") or clip.get("track_id")
            clip["asset"] = clip.get("asset") or clip.get("asset_id")
            clips += RenderEngine._expand_nested(clip, doc)
        if not clips:
            raise _err("render_not_available",
                       "Timeline vide : aucun clip à rendre/exporter.")
        if len(clips) > _MAX_CLIPS:
            raise _err("render_not_available",
                       f"Trop de clips ({len(clips)} > {_MAX_CLIPS}).")
        for clip in clips:
            for field in ("start_ticks", "duration_ticks"):
                value = clip.get(field)
                if isinstance(value, bool) or not isinstance(value, int) \
                        or value < 0 or (field == "duration_ticks"
                                         and value == 0):
                    raise _err("invalid_bundle",
                               f"Clip {clip.get('id')} : {field} "
                               "entier de ticks invalide.")
            clip.setdefault("source_in_ticks", 0)
            if not isinstance(clip.get("track"), str) \
                    or not clip["track"]:
                raise _err("invalid_bundle",
                           f"Clip {clip.get('id')} : piste manquante.")
        return clips

    @staticmethod
    def _cues(doc: Mapping) -> tuple[list[dict], list[str]]:
        """Cues fusionnées triées + avertissements (jamais de perte muette)."""
        warnings: list[str] = []
        tracks = [t for t in doc.get("captions") or []
                  if isinstance(t, dict) and t.get("cues")]
        if len(tracks) > 1:
            warnings.append(
                f"{len(tracks)} pistes de sous-titres fusionnées en "
                "une pour le rendu/export (chevauchements possibles).")
        cues = []
        for track in tracks:
            for cue in track.get("cues") or []:
                if not isinstance(cue, dict) \
                        or not isinstance(cue.get("text"), str):
                    continue
                start, end = cue.get("start_ticks"), cue.get("end_ticks")
                if not isinstance(start, int) or not isinstance(end, int) \
                        or not 0 <= start < end:
                    warnings.append(
                        f"Cue {cue.get('id')} ignorée : bornes invalides.")
                    continue
                entry = {"id": cue.get("id"),
                         "start_s": start / TICKS_PER_SECOND,
                         "end_s": end / TICKS_PER_SECOND,
                         "text": cue["text"]}
                # Style fermé (vague 12) : relu du bundle, valeurs
                # hors enum ignorées avec avertissement (jamais
                # injectées dans l'ASS).
                style = cue.get("style")
                if isinstance(style, dict) and style:
                    clean_style = {}
                    for field_name, allowed in (
                            ("font_family", _CAPTION_FONTS),
                            ("text_color", _CAPTION_COLOR_HEX),
                            ("background_color",
                             ("none", "black", "white")),
                            ("position",
                             ("bottom", "center", "top")),
                            ("style_preset",
                             ("shorts-quantum", "broadcast"))):
                        if field_name in style:
                            if style[field_name] in allowed:
                                clean_style[field_name] = \
                                    style[field_name]
                            else:
                                warnings.append(
                                    f"Cue {cue.get('id')} : style "
                                    f"{field_name} hors catalogue "
                                    "ignoré.")
                    max_lines = style.get("max_lines")
                    if max_lines is not None:
                        if isinstance(max_lines, int) \
                                and not isinstance(max_lines, bool) \
                                and 1 <= max_lines <= 4:
                            clean_style["max_lines"] = max_lines
                        else:
                            warnings.append(
                                f"Cue {cue.get('id')} : style "
                                "max_lines invalide ignoré.")
                    rewrap = style.get("rewrap")
                    if rewrap is not None:
                        if isinstance(rewrap, bool):
                            clean_style["rewrap"] = rewrap
                        else:
                            warnings.append(
                                f"Cue {cue.get('id')} : style "
                                "rewrap invalide ignoré.")
                    # Lot wave32 : langue/animation/dynamique/
                    # karaoké + compteurs, enums fermés relus.
                    for field_name, allowed in (
                            ("language", ("fr", "en")),
                            ("caption_animation",
                             ("none", "fade", "pop", "rise"))):
                        if field_name in style:
                            if style[field_name] in allowed:
                                clean_style[field_name] = \
                                    style[field_name]
                            else:
                                warnings.append(
                                    f"Cue {cue.get('id')} : style "
                                    f"{field_name} hors catalogue "
                                    "ignoré.")
                    for flag in ("caption_dynamic",
                                 "caption_karaoke"):
                        if flag in style:
                            if isinstance(style[flag], bool):
                                clean_style[flag] = style[flag]
                            else:
                                warnings.append(
                                    f"Cue {cue.get('id')} : style "
                                    f"{flag} invalide ignoré.")
                    for count in ("spell_issue_count",
                                  "linguistic_issue_count",
                                  "translation_unknown_count"):
                        if count in style and isinstance(
                                style[count], int) and not isinstance(
                                style[count], bool) \
                                and 0 <= style[count] <= 500:
                            clean_style[count] = style[count]
                    size = style.get("font_size_px")
                    if size is not None:
                        if isinstance(size, int) \
                                and not isinstance(size, bool) \
                                and 12 <= size <= 200:
                            clean_style["font_size_px"] = size
                        else:
                            warnings.append(
                                f"Cue {cue.get('id')} : style "
                                "font_size_px invalide ignoré.")
                    if clean_style:
                        entry["style"] = clean_style
                cues.append(entry)
        cues.sort(key=lambda c: (c["start_s"], c["end_s"]))
        return cues, warnings

    def _asset_file(self, bundle_dir: Path, doc: Mapping,
                    asset_id: Any) -> tuple[dict, Path]:
        assets = {a.get("id"): a for a in doc.get("assets") or []
                  if isinstance(a, dict)}
        asset = assets.get(asset_id)
        if asset is None:
            raise _err("asset_not_found",
                       f"Asset introuvable dans le bundle : {asset_id}.")
        base = bundle_dir.resolve()
        for relative in asset.get("paths") or []:
            if not isinstance(relative, str) or not relative \
                    or "\\" in relative or relative.startswith("/") \
                    or any(part in ("", ".", "..")
                           for part in relative.split("/")):
                continue
            target = (bundle_dir / relative)
            if target.is_symlink() or not target.is_file():
                continue
            resolved = target.resolve()
            if not resolved.is_relative_to(base):
                raise _err("asset_offline",
                           f"Asset {asset_id} hors bundle (lien "
                           "symbolique) : refusé.")
            declared = asset.get("sha256")
            if isinstance(declared, str) and declared:
                actual = _sha256_file(resolved)
                if actual != declared.removeprefix("sha256:"):
                    raise _err(
                        "asset_hash_mismatch",
                        f"Asset {asset_id} : SHA-256 différent du "
                        "bundle, rendu refusé plutôt que média "
                        "substitué.")
            # Playlist/manifest : ffmpeg suivrait ses références
            # hors du bundle malgré le confinement du fichier lui-même.
            try:
                reject_nested_manifest(resolved)
            except ValueError:
                raise _err(
                    "asset_manifest_refused",
                    f"Asset {asset_id} : playlist/manifest refusé "
                    "(références imbriquées hors confinement).") from None
            return asset, resolved
        raise _err("asset_offline",
                   f"Asset {asset_id} hors ligne dans le bundle "
                   "(aucun fichier confiné trouvé).")

    # -- processus FFmpeg borné, annulable, progression ----------------------

    def _probe(self, path: Path) -> dict:
        proc = self._run_simple(self.ffprobe, [
            "-v", "error", "-protocol_whitelist", "file",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,avg_frame_rate,"
            "sample_rate,channels,bit_rate,pix_fmt,profile,"
            "color_range,color_space,color_transfer,"
            "color_primaries",
            "-show_entries",
            "format=duration,size,bit_rate:format_tags",
            "-of", "json", str(path)])
        try:
            return json.loads(proc.stdout.decode("utf-8", "replace"))
        except ValueError:
            raise _err("render_failed",
                       "ffprobe n'a pas pu lire un média du bundle.") \
                from None

    def _run_simple(self, binary: str, args: list[str],
                    timeout: int = 600) -> subprocess.CompletedProcess:
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            proc = subprocess.run(
                [binary, *args], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=timeout, env=env, check=False)
        except FileNotFoundError:
            raise _err("render_not_available",
                       f"Binaire introuvable : {binary} (FFmpeg requis "
                       "pour le rendu local).") from None
        except subprocess.TimeoutExpired:
            raise _err("render_failed",
                       f"Timeout {binary} après {timeout}s.") from None
        if len(proc.stdout) + len(proc.stderr) > 8 * 1024 * 1024:
            raise _err("render_failed",
                       "Sortie FFmpeg au-delà du plafond.")
        return proc

    def _run_ffmpeg(self, args: list[str], *, work: Path,
                    duration_s: float, timeout: float,
                    cancelled: Callable[[], bool],
                    on_progress: Callable[[float], None],
                    watch: tuple[Path, ...] = ()) -> int:
        """FFmpeg avec -progress fichier, annulation coopérative réelle
        (SIGTERM du groupe), timeout, stderr borné, taille surveillée.
        Retourne le pic RSS mesuré de l'enfant (octets, 0 si non
        mesurable). Un kill système (-9 OOM) est classifié avec
        cause + reprise, jamais un échec silencieux (§8)."""
        progress_file = work / "progress.txt"
        stderr_file = work / "ffmpeg.stderr"
        full = [self.ffmpeg, "-hide_banner", "-nostdin", "-y",
                "-nostats", "-progress", str(progress_file), *args]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            with open(stderr_file, "wb") as stderr_handle:
                proc = subprocess.Popen(
                    full, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=stderr_handle,
                    env=env, cwd=str(work), start_new_session=True)
        except FileNotFoundError:
            raise _err("render_not_available",
                       "FFmpeg introuvable : rendu local impossible.") \
                from None
        deadline = time.monotonic() + timeout
        last = -1.0
        peak_rss = 0
        try:
            while proc.poll() is None:
                if cancelled():
                    self._kill(proc)
                    raise JobCancelled()
                if time.monotonic() > deadline:
                    self._kill(proc)
                    raise _err("render_failed",
                               f"Rendu interrompu : timeout "
                               f"{int(timeout)}s dépassé.")
                if stderr_file.exists() \
                        and stderr_file.stat().st_size > 8 * 1024 * 1024:
                    self._kill(proc)
                    raise _err("render_failed",
                               "Journal FFmpeg au-delà du plafond.")
                for watched in watch:
                    if watched.exists() and watched.stat().st_size \
                            > _MAX_OUTPUT_BYTES:
                        self._kill(proc)
                        raise _err("render_failed",
                                   "Sortie au-delà du plafond de taille.")
                peak_rss = max(peak_rss, self._child_rss(proc.pid))
                fraction = self._progress_fraction(progress_file,
                                                   duration_s)
                if fraction is not None and fraction - last >= 0.01:
                    last = fraction
                    on_progress(fraction)
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                self._kill(proc)
        if proc.returncode != 0:
            tail = ""
            try:
                tail = stderr_file.read_text(
                    encoding="utf-8", errors="replace")[-400:]
            except OSError:
                pass
            # Le tail peut contenir des chemins du bundle : ne jamais
            # le renvoyer au client, seulement le code de sortie.
            del tail
            failure = classify_ffmpeg_failure(proc.returncode)
            error = _err(
                "render_oom_killed"
                if failure["cause"] == "oom_killed"
                else "render_failed",
                f"{failure['cause_fr']} Aucun artefact publié. "
                f"Reprise : {failure['resume_fr']}")
            error.ffmpeg_returncode = proc.returncode  # type: ignore[attr-defined]
            error.failure = failure  # type: ignore[attr-defined]
            error.peak_rss_bytes = peak_rss  # type: ignore[attr-defined]
            raise error
        return peak_rss

    @staticmethod
    def _child_rss(pid: int) -> int:
        try:
            for line in Path(f"/proc/{pid}/status").read_text(
                    encoding="ascii", errors="replace").splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            pass
        return 0

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()
            proc.wait(timeout=5)

    @staticmethod
    def _progress_fraction(path: Path,
                           duration_s: float) -> Optional[float]:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        values = re.findall(r"out_time_ms=(\d+)", text)
        if not values or duration_s <= 0:
            return None
        return min(1.0, int(values[-1]) / 1_000_000 / duration_s)

    # -- rendu ---------------------------------------------------------------

    @staticmethod
    def _apply_in_out_range(doc, timeline, warnings):
        """Zone in/out (172) : doc copié, clips/cues/textes
        intersectés et décalés à 0 ; transitions traversant la
        zone retirées avec warning, jamais silencieuses."""
        settings = timeline.get("timeline_settings") or {}
        in_ticks, out_ticks = settings.get("in_ticks"), \
            settings.get("out_ticks")
        if not isinstance(in_ticks, int) \
                or not isinstance(out_ticks, int) \
                or in_ticks >= out_ticks:
            raise _err("invalid_argument",
                       "range=in_out : repères in/out absents ou "
                       "invalides (timeline.set_in_out d'abord)")
        import copy as _copy
        doc = _copy.deepcopy(doc)
        timeline = next(t for t in doc["timelines"]
                        if t.get("id") == timeline.get("id"))
        kept = []
        for clip in timeline.get("clips") or []:
            start = clip.get("start_ticks") or 0
            end = start + (clip.get("duration_ticks") or 0)
            if end <= in_ticks or start >= out_ticks:
                continue
            cut_left = max(0, in_ticks - start)
            clip["start_ticks"] = max(start, in_ticks) - in_ticks
            clip["duration_ticks"] = min(end, out_ticks) \
                - max(start, in_ticks)
            speed = clip.get("speed", 1)
            ratio = (speed["num"] / speed["den"]
                     if isinstance(speed, dict) else float(speed))
            clip["source_in_ticks"] = int(
                (clip.get("source_in_ticks") or 0)
                + cut_left * ratio)
            kept.append(clip)
        if not kept:
            raise _err("render_not_available",
                       "range=in_out : aucun clip dans la zone")
        timeline["clips"] = kept
        kept_ids = {c.get("id") for c in kept}
        if doc.get("transitions"):
            before = len(doc["transitions"])
            doc["transitions"] = [
                t for t in doc["transitions"]
                if t.get("from_clip") in kept_ids
                and t.get("to_clip") in kept_ids]
            if len(doc["transitions"]) < before:
                warnings.append(
                    "range=in_out : transitions traversant la "
                    "zone retirées du rendu (coupe franche).")
        for track in doc.get("captions") or []:
            cues = []
            for cue in track.get("cues") or []:
                start, end = cue.get("start_ticks"), \
                    cue.get("end_ticks")
                if not isinstance(start, int) \
                        or not isinstance(end, int) \
                        or end <= in_ticks or start >= out_ticks:
                    continue
                cue["start_ticks"] = max(start, in_ticks) - in_ticks
                cue["end_ticks"] = min(end, out_ticks) - in_ticks
                cues.append(cue)
            track["cues"] = cues
        texts = []
        for text in doc.get("texts") or []:
            start, end = text.get("start_ticks"), \
                text.get("end_ticks")
            if not isinstance(start, int) \
                    or not isinstance(end, int) \
                    or end <= in_ticks or start >= out_ticks:
                continue
            text["start_ticks"] = max(start, in_ticks) - in_ticks
            text["end_ticks"] = min(end, out_ticks) - in_ticks
            texts.append(text)
        if "texts" in doc:
            doc["texts"] = texts
        markers = []
        for marker in timeline.get("markers") or []:
            at = marker.get("at_ticks")
            if isinstance(at, int) and in_ticks <= at < out_ticks:
                marker["at_ticks"] = at - in_ticks
                markers.append(marker)
        if "markers" in timeline:
            timeline["markers"] = markers
        return doc, timeline

    @staticmethod
    def _watermark_ass(text, width, height, duration_s):
        safe = text.replace("\\", "").replace("{", "").replace(
            "}", "")
        size = max(14, height // 18)
        end = _timestamp(duration_s, comma=False)
        return (
            "[Script Info]\nScriptType: v4.00+\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n"
            "[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, "
            "SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, "
            "Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Watermark,DejaVu Sans,{size},&H80FFFFFF,"
            "&H80FFFFFF,&H80000000,&H80000000,0,0,0,0,100,100,0,0,"
            "1,1,0,9,10,10,10,1\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, "
            "MarginR, MarginV, Effect, Text\n"
            f"Dialogue: 0,0:00:00.00,{end},Watermark,,0,0,0,,"
            f"{safe}\n")

    def render(self, ctx: Any, params: Mapping[str, Any]) -> dict:
        clean = validate_render_params(params)
        bundle_dir, doc = self._find_bundle(clean["project_id"])
        self._check_revision(doc, clean["expected_revision"])
        preset = resolve_render_preset(self.root, clean["preset_id"])
        depth_error = color_depth_error(
            preset.video_codec, clean.get("color_depth"))
        if depth_error:
            raise _err("color_depth_unsupported", depth_error)
        frozen = clean.get("preset_sha256")
        if frozen is not None and frozen != user_preset_sha256(
                self.root, clean["preset_id"]):
            raise _err("preset_changed_since_approval",
                       "Le preset utilisateur a changé depuis "
                       "l'approbation : rendu refusé, redemander "
                       "une approbation sur le preset actuel.")
        timeline = self._timeline(doc, clean.get("timeline_id"))
        range_warnings: list[str] = []
        if clean.get("range") == "in_out":
            doc, timeline = self._apply_in_out_range(
                doc, timeline, range_warnings)
        clips = self._clips(timeline, doc)
        settings = doc.get("settings") or {}
        # Lot wave2-x02 (132/133) : réglages propres de la
        # séquence/timeline rendue priment sur le projet.
        if isinstance(timeline.get("settings"), dict):
            settings = {**settings, **timeline["settings"]}
        # Lot wave24 : master de livraison = preset effectif dérivé
        # (conteneur/codecs/loudness de la norme), dimensions de la
        # séquence sauf override explicite ; preset de base relu tel
        # quel dans le résultat (preset_requested).
        delivery = clean.get("delivery")
        base_preset = preset
        if delivery and delivery["kind"] != "international":
            from dataclasses import replace as _dc_replace
            std = _DELIVERY_STANDARDS[delivery["standard_id"]]
            spec = {
                "broadcast": ("mxf", "dnxhr_hqx", "pcm_s24le", None, 24),
                "hdr": ("mp4", "hevc_main10", "aac", 320, None),
                "sdr": ("mov", "prores_422_hq", "pcm_s24le", None, 24),
            }[delivery["kind"]]
            preset = _dc_replace(
                preset, container=spec[0], video_codec=spec[1],
                video_profile=None, video_bitrate_mbps=None,
                audio_codec=spec[2], audio_bitrate_kbps=spec[3],
                audio_sample_rate_hz=std["audio_sample_rate_hz"],
                audio_bit_depth=spec[4],
                loudness_lufs=std["loudness_lufs"],
                true_peak_dbtp=std["true_peak_max_dbtp"],
                subtitles="sidecar_srt", width=None, height=None,
                scale=1.0, bitrate_mode="vbr", passes=1)
        width, height = self._dimensions(clean, preset, settings)
        if preset.video_codec in ("dnxhd", "dnxhr") and \
                not clean["audio_only"] and \
                (width < 256 or height < 120):
            raise _err(
                "invalid_argument",
                f"{preset.video_codec} : dimensions "
                f"{width}x{height} trop petites, minimum "
                "256x120 (contrainte encodeur DNx).")
        fps = self._fps(clean, settings)
        if delivery and delivery["kind"] == "broadcast":
            if (width, height) not in {(1280, 720), (1920, 1080),
                                       (3840, 2160)}:
                raise _err("invalid_argument",
                           "Master broadcast : format 1280x720, "
                           "1920x1080 ou 3840x2160 requis "
                           f"({width}x{height} demandé ; poser "
                           "width/height explicites)")
            if not any(abs(float(fps) - ok) < 0.01 for ok in
                       (23.976, 24, 25, 29.97, 30, 50, 59.94, 60)):
                raise _err("invalid_argument",
                           "Master broadcast : fps broadcast requis "
                           f"({float(fps):g} demandé)")
        crf_recommended, crf_rationale = recommended_crf(
            clean["preset_id"], width, height, fps, preset=preset)
        crf_used = clean.get("crf", crf_recommended)
        if preset.video_codec != "h264" \
                or getattr(preset, "bitrate_mode", "vbr") == "cbr":
            # CBR (vague 14) : aucun CRF, débit constant cible.
            crf_used = None
        cues, warnings = self._cues(doc)
        warnings = range_warnings + warnings
        # Titres du bundle : rendus (ASS translucide) ou refusés,
        # jamais perdus en silence (voir title_render).
        try:
            titles = parse_bundle_texts(doc, TICKS_PER_SECOND)
        except TitleRenderError as exc:
            raise _err(exc.code, exc.message) from None
        plan = self._plan_segments(bundle_dir, doc, clips, warnings,
                                   timeline=timeline)
        # Source HDR détectée par ffprobe sur les assets vidéo du
        # plan (jamais déclarée par le client) : SDR sans tone-map
        # explicite = refus, HDR d'un autre transfert = refus
        # (pas de simple re-tag mensonger).
        source_transfers = set()
        if delivery:
            for seg in plan["segments"]:
                if seg.get("kind") != "clip" or not seg.get("file"):
                    continue
                try:
                    probed = _probe_media(seg["file"])
                except Exception:
                    continue
                for stream in probed.get("streams") or []:
                    if stream.get("codec_type") == "video" and \
                            stream.get("color_transfer"):
                        source_transfers.add(stream["color_transfer"])
        source_is_hdr = bool(source_transfers
                             & {"smpte2084", "arib-std-b67"})
        if delivery and delivery["kind"] == "sdr" and source_is_hdr \
                and not delivery.get("tone_map"):
            raise _err("invalid_argument",
                       "Master SDR depuis une source HDR : "
                       "delivery.tone_map=true explicite requis "
                       "(aucun écrêtage silencieux)")
        if delivery and delivery["kind"] == "hdr" and source_is_hdr:
            wanted = ("smpte2084" if delivery["transfer"] == "pq"
                      else "arib-std-b67")
            if wanted not in source_transfers:
                raise _err("invalid_argument",
                           "Source HDR d'un autre transfert "
                           f"({sorted(source_transfers)}) que le "
                           f"master demandé ({wanted}) : conversion "
                           "PQ<->HLG non branchée, refus honnête")
        # Tracking sujet (P2-10) : recentrage après zoom/shake,
        # calculé avant la passe 1 ; refus honnête si perdu.
        tracking_reports = self._track_segments(
            plan, width, height, fps, warnings)
        duration_s = plan["duration_s"]
        ranges = clean.get("ranges") or []
        for zone in ranges:
            if zone["end_s"] > duration_s + 0.001:
                raise _err(
                    "invalid_argument",
                    f"ranges : zone {zone['start_s']}-"
                    f"{zone['end_s']} s au-delà de la durée de la "
                    f"timeline ({duration_s:.3f} s), rien rendu.")
        output_duration_s = (
            round(sum(z["end_s"] - z["start_s"] for z in ranges), 3)
            if ranges else duration_s)
        try:
            warnings.extend(check_titles_within(titles, duration_s))
            titles_ass = (build_titles_ass(titles, width, height,
                                           fps=float(fps))
                          if titles else None)
        except TitleRenderError as exc:
            raise _err(exc.code, exc.message) from None
        if clean.get("watermark_text"):
            # 884 : filigrane ASS coin haut-droit, même canal
            # titles.ass que les titres (fusion si titres présents).
            from yourcut.mcp.export_lot14 import watermark_ass
            wm = watermark_ass(clean["watermark_text"], width,
                               height, duration_s)
            if titles_ass:
                style = next(line for line in wm.splitlines()
                             if line.startswith("Style:"))
                event = next(line for line in wm.splitlines()
                             if line.startswith("Dialogue:"))
                titles_ass = titles_ass.replace(
                    "[Events]", style + "\n\n[Events]", 1)
                titles_ass = titles_ass.rstrip("\n") + "\n" \
                    + event + "\n"
            else:
                titles_ass = wm
        render_id = "render_" + ctx.job_id.removeprefix("job_")
        exports_dir = bundle_dir / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        work = exports_dir / f".tmp-{render_id}"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        final_ext = (clean["audio_format"] if clean.get("audio_only")
                     else preset.container)
        final = exports_dir / f"{render_id}.{final_ext}"
        published = False
        # 686 lot wave44 : passe 1 vidstabdetect par clip
        # stabilize_advanced, transforms confinés à work.
        stabilization_reports = self._stabilize_segments(
            plan, width, height, fps, work, warnings)
        # Lot wave2 z12 : 224/232 mesure locale puis 243 pré-passe
        # profondeur (intermédiaires confinés à work).
        optics_auto_reports = self._auto_optics_segments(
            plan, width, height, warnings)
        depth_blur_reports = self._depth_blur_segments(
            plan, width, height, fps, work, warnings,
            bundle_dir, doc)
        # -- Budget mémoire + checkpoint (§8 : OOM à 57 % sans reprise)
        fingerprint = self._render_fingerprint(
            clean, preset, width, height, fps, crf_used, plan)
        checkpoint_dir = (exports_dir / ".checkpoints"
                          / fingerprint[:16])
        manifest = self._load_manifest(checkpoint_dir, fingerprint)
        tighten = int(manifest.get("failures", 0)) if manifest else 0
        effect_kinds = [kind for seg in (
            plan["segments"] + list(plan.get("overlays") or []))
            for kind, _i, _p in seg.get("effects") or []]
        budget = plan_render_budget(
            width=width, height=height,
            segment_count=len(plan["segments"])
            + len(plan.get("overlays") or []),
            effect_kinds=effect_kinds,
            audio_extras=len(plan["audio_extras"]),
            memory_budget_mb=clean.get("memory_budget_mb"),
            tighten_level=tighten)
        # Lot36 (874) : checkpoint explicite = segments d'1 clip,
        # reprise granulaire même si le budget tiendrait en 1 passe.
        # Les ranges déjà checkpointés restent figés au manifeste.
        if clean.get("checkpoint_segments"):
            budget.segmented = True
            budget.segment_clips = 1
            warnings.append(
                "checkpoint_segments=true : rendu par segments "
                "d'1 clip checkpointés ; une interruption se "
                "reprend en relançant les mêmes paramètres "
                "(segments finis réutilisés, hash vérifié).")
        # Lot36 (865) : honnêteté HDR source.
        hdr_mode = getattr(preset, "hdr_mode", "off")
        if hdr_mode != "off":
            warnings.append(
                f"Export HDR {hdr_mode} : HEVC Main10 10 bits "
                "BT.2020 "
                + ("PQ ST 2084 + mastering/MaxCLL"
                   if hdr_mode == "hdr10" else "HLG ARIB STD-B67")
                + " ; une source SDR reste SDR en contenu "
                  "(conversion d'espace, pas de hautes lumières "
                  "inventées), QA tags dans qa.probe.")
        if plan.get("overlays") and budget.segmented:
            # Les chunks checkpointés ne portent pas les
            # calques : passe unique dite, jamais de calque
            # perdu en silence.
            budget.segmented = False
            warnings.append(
                "Compositing multi-pistes : passe unique "
                "forcée (checkpoint segmenté incompatible "
                "avec les calques overlay).")
        estimate = estimate_seconds(
            width=width, height=height, fps=float(fps),
            duration_s=duration_s, effect_count=len(effect_kinds),
            segment_count=len(plan["segments"]),
            threads=budget.threads)
        # Avertissement AVANT rendu (warnings du résultat + message
        # de progression visible pendant le job).
        warnings.extend(budget.warnings_fr)
        segments_report: dict[str, Any] = {
            "mode": "segments_checkpoint" if budget.segmented
                    else "passe_unique",
            "total": 1, "rendered": 0, "reused_from_checkpoint": 0,
            "resumed_after_failures": tighten,
            "degraded_transitions": [],
        }
        peak_rss = 0
        started_at = time.monotonic()
        try:
            ctx.progress(
                0.03,
                f"Budget mémoire {budget.budget_bytes // (1024*1024)} "
                f"Mio, {segments_report['mode']}, estimation "
                f"{estimate['estimated_seconds_min']:.0f}-"
                f"{estimate['estimated_seconds_max']:.0f}s…")
            # Burn-in : ASS si au moins une cue porte un style
            # (vague 12, style réellement rendu), SRT historique
            # sinon (rendus existants inchangés).
            burn = ""
            subtitle_mode = clean.get("subtitle_mode", "auto")
            want_burn = subtitle_mode == "burned" or (
                subtitle_mode == "auto"
                and preset.subtitles == "burned_optional")
            if cues and want_burn and not clean.get("audio_only"):
                if any(cue.get("style") for cue in cues):
                    burn = "captions.ass"
                    (work / burn).write_text(
                        _ass_content(cues, width, height),
                        encoding="utf-8")
                else:
                    burn = "captions.srt"
                    (work / burn).write_text(
                        _srt_content(cues), encoding="utf-8")
            if titles_ass:
                (work / "titles.ass").write_text(
                    titles_ass, encoding="utf-8")
            # Filigrane 884 porté par titles.ass (fusion
            # vague50 ci-dessus) : pas de watermark.ass en
            # double, watermark=False aux passes.
            watermark = False
            embedded_srt = None
            if subtitle_mode == "embedded" and cues:
                embedded_srt = work / "embedded.srt"
                embedded_srt.write_text(_srt_content(cues),
                                        encoding="utf-8")
            elif subtitle_mode == "embedded" and not cues:
                warnings.append(
                    "subtitle_mode=embedded sans sous-titre : "
                    "aucun flux intégré.")
            if delivery and budget.segmented:
                warnings.append(
                    "Master de livraison en passe unique (mode "
                    "segments checkpoint désactivé pour ce rendu : "
                    "conversion couleur/encodeur master en une passe).")
            if budget.segmented and not delivery:
                video_tmp, audio_tmp, peak_rss = \
                    self._render_segmented(
                        ctx, plan, preset, width, height, fps,
                        crf_used, burn, bool(titles_ass), work,
                        duration_s, warnings, budget, checkpoint_dir,
                        fingerprint, manifest, segments_report,
                        color_depth=clean.get("color_depth"),
                        watermark=watermark)
            else:
                video_tmp, audio_tmp, peak_rss = self._render_pass1(
                    ctx, plan, preset, width, height, fps, crf_used,
                    burn, work, duration_s, warnings,
                    titles=bool(titles_ass), budget=budget,
                    color_depth=clean.get("color_depth"),
                    delivery=delivery, source_is_hdr=source_is_hdr,
                    watermark=watermark)
            if ranges:
                video_tmp, audio_tmp = self._apply_ranges(
                    ctx, preset, video_tmp, audio_tmp, ranges,
                    work, fps, crf_used, width, height, budget,
                    clean.get("color_depth"))
                if cues:
                    warnings.append(
                        "ranges : le sidecar SRT garde les temps "
                        "de la timeline complète (non recalé sur "
                        "les zones) ; les sous-titres incrustés, "
                        "eux, sont aux bons temps dans les zones.")
            ctx.progress(0.78, "Mesure loudness du mix…")
            loudnorm_filter, loud_warnings = self._loudnorm_filter(
                preset, audio_tmp)
            warnings.extend(loud_warnings)
            ctx.progress(0.84, "Mux final + normalisation…")
            muxed = work / f"final.{final_ext}"
            chapters = [
                (m["at_ticks"] / TICKS_PER_SECOND,
                 m.get("comment") or "Chapitre")
                for m in timeline.get("markers") or []
                if isinstance(m, dict) and m.get("kind") == "chapter"
                and isinstance(m.get("at_ticks"), int)]
            if clean.get("audio_only"):
                self._mux_audio_only(
                    ctx, clean["audio_format"], audio_tmp,
                    loudnorm_filter, muxed, work,
                    output_duration_s)
            else:
                self._mux(ctx, preset, video_tmp, audio_tmp,
                          loudnorm_filter, muxed, work,
                          output_duration_s, budget=budget,
                          output_metadata=clean.get(
                              "output_metadata"),
                          delivery=delivery,
                          subtitle_file=embedded_srt,
                          chapters=chapters)
            # 829/830 : tags couleur de livraison (espace/HDR)
            # écrits dans le bitstream H.264 (ffprobe relit
            # primaries/transfer/matrix) ; 8 bits, pas de
            # métadonnées MaxCLL/mdcv (limite déclarée).
            from yourcut.mcp.export_lot14 import (
                color_delivery_tags)
            tags = (None if clean.get("audio_only")
                    else color_delivery_tags(plan))
            if tags and preset.video_codec == "h264":
                tagged = work / f"tagged.{preset.container}"
                self._run_ffmpeg(
                    ["-protocol_whitelist", "file", "-i",
                     str(muxed), "-map", "0", "-c", "copy",
                     "-bsf:v",
                     "h264_metadata=colour_primaries=%d:"
                     "transfer_characteristics=%d:"
                     "matrix_coefficients=%d" % tags,
                     str(tagged)],
                    work=work, duration_s=duration_s, timeout=300,
                    cancelled=lambda: ctx.cancelled,
                    on_progress=lambda f: ctx.progress(
                        0.90, "Tags couleur de livraison…"),
                    watch=(tagged,))
                os.replace(tagged, muxed)
                warnings.append(
                    "Livraison couleur taguée primaries/"
                    f"transfer/matrix={tags} (8 bits, sans "
                    "MaxCLL/mdcv).")
            # 1166 measure=true : MaxCLL/MaxFALL mesurés sur la 1re
            # passe PQ, puis ré-encodage avec ces valeurs (les
            # valeurs provisoires ne sont jamais livrées).
            hdr10_measured = None
            if delivery and not clean.get("audio_only") \
                    and delivery["kind"] == "hdr" \
                    and delivery["transfer"] == "pq" \
                    and delivery["hdr10"].get("measure"):
                hdr10_measured = _measure_hdr10(muxed)
                remuxed = work / "final-hdr10.mp4"
                self._run_ffmpeg(
                    ["-protocol_whitelist", "file", "-i", str(muxed),
                     "-map", "0:v:0", "-map", "0:a:0",
                     "-vf", "format=yuv420p10le",
                     *_delivery_encoder_args(
                         delivery, measured=hdr10_measured),
                     "-c:a", "copy", "-movflags", "+faststart",
                     str(remuxed)],
                    work=work, duration_s=duration_s, timeout=900,
                    cancelled=lambda: ctx.cancelled,
                    on_progress=lambda f: ctx.progress(
                        0.90 + 0.02 * f,
                        "HDR10 : ré-encodage avec MaxCLL/MaxFALL "
                        "mesurés…"),
                    watch=(remuxed,))
                os.replace(remuxed, muxed)
                warnings.append(
                    "HDR10 : MaxCLL/MaxFALL mesurés sur la première "
                    "passe puis ré-encodage (2e génération HEVC "
                    "déclarée) ; mesure échantillonnée, pas "
                    "certifiée frame-accurate.")
            ctx.progress(0.92, "QA du rendu (loudness, débit, décodage)…")
            if clean.get("audio_only"):
                qa = self._qa_audio_only(muxed, output_duration_s)
            else:
                qa = self._qa(muxed, preset, width, height, fps,
                              output_duration_s, work,
                              color_depth=clean.get("color_depth"),
                              output_metadata=clean.get(
                                  "output_metadata"))
            if qa["structural_fail"]:
                raise _err("render_failed",
                           "QA structurelle en échec (dimensions/codec/"
                           "décodage) : aucun artefact publié. "
                           + "; ".join(qa["structural_fail"]))
            # QC livraison mesuré sur le fichier muxé (1151 norme,
            # 1152 niveaux, 1158 coupures, 1160 plage légale,
            # 1166 HDR10 relu + remesuré) avant publication.
            delivery_qc = None
            intl_versions = []
            if delivery:
                delivery_qc = _delivery_qc_report(
                    muxed,
                    standard_id=delivery.get("standard_id"),
                    loudness_lufs=qa["loudness"].get("integrated_lufs"),
                    true_peak_dbtp=qa["loudness"].get("true_peak_dbtp"))
                if delivery["kind"] == "international":
                    intl_versions = self._international_versions(
                        ctx, bundle_dir, doc, delivery, muxed, work,
                        render_id, duration_s, preset)
            before_after = None
            if clean["include_before_after"] \
                    and not clean.get("audio_only"):
                ctx.progress(0.96, "Aperçu avant/après…")
                before_after = self._before_after(
                    bundle_dir, plan, muxed, width, warnings)
            # Publication atomique seulement après QA structurelle.
            os.replace(muxed, final)
            published = True
            published_paths = [final]
            for version in intl_versions:
                for item in version.pop("_files"):
                    target = exports_dir / item["name"]
                    os.replace(item["work_path"], target)
                    published_paths.append(target)
            if intl_versions:
                manifest_path = (exports_dir
                                 / f"{render_id}_international.json")
                _atomic_write(manifest_path, json.dumps({
                    "render_id": render_id,
                    "feature_id": 1150,
                    "versions": intl_versions,
                    "note_fr": "Droits par territoire non vérifiés "
                               "(responsabilité de l'utilisateur) ; "
                               "chaque version = sous-titres SRT "
                               "validés et/ou doublage + stem M&E.",
                }, ensure_ascii=False, indent=2).encode("utf-8"))
                published_paths.append(manifest_path)
            artifact = {
                "artifact_id": render_id,
                "render_id": render_id,
                "container": final_ext,
                "sha256": "sha256:" + _sha256_file(final),
                "bytes": final.stat().st_size,
                "width": width, "height": height,
                "fps": {"num": fps.numerator, "den": fps.denominator},
                "duration_s": qa["probe"]["duration_s"],
                "video_codec": qa["probe"]["video_codec"],
                "audio_codec": qa["probe"]["audio_codec"],
            }
            sidecar = None
            if cues and preset.subtitles != "none" \
                    and subtitle_mode in ("auto", "burned"):
                sidecar_path = exports_dir / f"{render_id}.srt"
                _atomic_write(sidecar_path,
                              _srt_content(cues).encode("utf-8"))
                sidecar = {
                    "artifact_id": render_id + "_captions",
                    "format": "srt", "cue_count": len(cues),
                    "sha256": "sha256:" + _sha256_file(sidecar_path),
                    "bytes": sidecar_path.stat().st_size,
                    "burned_in": bool(burn),
                }
            result = {
                "project_id": clean["project_id"],
                "timeline_id": timeline.get("id"),
                "revision": doc.get("revision"),
                "preset_id": preset.id,
                "preset_requested": clean["preset_id"],
                "color_depth": clean.get("color_depth"),
                "pix_fmt": qa["probe"].get("pix_fmt"),
                "output_metadata": clean.get("output_metadata"),
                "format_tags": qa["probe"].get("format_tags"),
                "ranges": ranges or None,
                "timeline_duration_s": round(duration_s, 3),
                "output_duration_s": round(output_duration_s, 3),
                "ranges_note_fr": (
                    "Sortie = zones demandées concaténées ; la "
                    "passe timeline complète a eu lieu en interne "
                    "(calcul non partiel, sortie partielle)."
                    if ranges else None),
                "crf_recommended": crf_recommended,
                "crf_used": crf_used,
                "crf_rationale_fr": crf_rationale,
                "encoding": {
                    # Lot wave47 (852-863 sauf 857/859) : état
                    # d'encodage mesuré du fichier livré.
                    "feature_ids": [852, 853, 854, 855, 856, 858,
                                    860, 861, 862, 863],
                    "encoder_preference": clean.get(
                        "encoder_preference", "cpu"),
                    "encoder_used": {
                        "h264": "libx264", "vp9": "libvpx-vp9",
                        "vp8": "libvpx",
                        "prores_422_hq": "prores_ks"}.get(
                            preset.video_codec, preset.video_codec),
                    "hardware_encoder_used": False,
                    "audio_codec": preset.audio_codec,
                    "audio_bitrate_kbps": preset.audio_bitrate_kbps,
                    "audio_sample_rate_hz": (
                        preset.audio_sample_rate_hz),
                    "measured_audio_sample_rate_hz": qa["probe"].get(
                        "sample_rate"),
                    "bitrate_mode": getattr(
                        preset, "bitrate_mode", "vbr"),
                    "passes": getattr(preset, "passes", 1),
                    "target_video_bitrate_mbps": (
                        round(self._bitrate_cap_mbps(
                            preset, width, height), 3)
                        if self._bitrate_cap_mbps(
                            preset, width, height) else None),
                    "measured_video_kbps": qa["bitrate"].get(
                        "video_kbps"),
                    "note_fr": (
                        "CBR strict (b:v=minrate=maxrate, bufsize "
                        "1 s, nal-hrd=cbr x264) ; passes=2 = deux "
                        "passes x264 réel, passlog confiné au "
                        "dossier de travail puis supprimé"
                        if getattr(preset, "bitrate_mode",
                                   "vbr") == "cbr" else
                        "VBR historique (CRF + plafond VBV h264, "
                        "débit plafond libvpx) ; une passe"),
                },
                "artifact": artifact,
                "captions_sidecar": sidecar,
                "subtitle_mode": subtitle_mode,
                "subtitles_embedded": bool(embedded_srt),
                "watermark_text": clean.get("watermark_text"),
                "range": clean.get("range", "full"),
                "audio_only": bool(clean.get("audio_only")),
                "chapters": len(chapters),
                "titles": {
                    "count": len(titles),
                    "rendered": bool(titles),
                    "positions": sorted({t.position
                                         for t in titles}),
                    "style_fr": "centre translucide (texte 82 %, "
                                "cartouche verre royal 45 %, fondu + "
                                "tracking typographique, mot par "
                                "mot translucide sélecteur 20 images "
                                "si reveal=word_by_word, ou pop "
                                "sans fondu à échelle paramétrable "
                                "si reveal=pop) ; aucun "
                                "texte décoratif par défaut, aucun "
                                "style libre",
                    "word_by_word": sum(
                        1 for t in titles
                        if t.reveal == "word_by_word"),
                    "pop": sum(
                        1 for t in titles
                        if t.reveal == "pop"),
                },
                "tracking": tracking_reports,
                "stabilization": stabilization_reports,
                "optics_auto": optics_auto_reports,
                "depth_blur": depth_blur_reports,
                "compositing": {
                    "base_track": plan.get("base_track"),
                    "layers": [
                        {"clip_id": seg["clip_id"],
                         "track": seg.get("track"),
                         "start_s": round(seg["start_s"], 3),
                         "duration_s": round(
                             seg["duration_s"], 3),
                         "precomp_id": seg.get("precomp_id"),
                         "precomp_parent_id": seg.get(
                             "precomp_parent_id"),
                         "effects": [k for k, _i, _p
                                     in seg["effects"]]}
                        for seg in plan.get("overlays") or []],
                    "precomp_groups": plan.get(
                        "precomp_groups") or [],
                    "semantics_fr": "base séquentielle + "
                                    "calques V2+ overlay "
                                    "(alpha opacity/chroma/"
                                    "matte, PiP transparent), "
                                    "précompositions aplaties/"
                                    "imbriquées, fusion "
                                    "layer_blend",
                },
                "transitions": {
                    "count": len(plan.get("transitions") or []),
                    "rendered": sum(
                        1 for item in plan.get("transitions") or []
                        if item["rendered"]),
                    "refused": [item for item
                                in plan.get("transitions") or []
                                if not item["rendered"]],
                    "items": plan.get("transitions") or [],
                    "semantics_fr": "xfade FFmpeg, fenêtre centrée "
                                    "sur le cut, durée de timeline "
                                    "préservée, handles = frames "
                                    "clonées, fondu audio symétrique",
                },
                "memory_budget": {
                    **budget.public(),
                    "peak_rss_mb_measured": (
                        round(peak_rss / (1024 * 1024), 1)
                        if peak_rss else None),
                    "peak_rss_note_fr": (
                        "pic RSS FFmpeg échantillonné pendant la "
                        "passe principale (Linux /proc), pas une "
                        "estimation" if peak_rss else
                        "pic RSS non mesurable sur cette plateforme"),
                },
                "segments": segments_report,
                # Lot36 (874/865) : reprise + HDR explicites.
                "resume": {
                    "checkpoint_segments": bool(
                        clean.get("checkpoint_segments")),
                    "mode": segments_report["mode"],
                    "segments_total": segments_report["total"],
                    "segments_rendered":
                        segments_report["rendered"],
                    "segments_reused_from_checkpoint":
                        segments_report["reused_from_checkpoint"],
                    "resumed_after_failures":
                        segments_report["resumed_after_failures"],
                    "checkpoint_kept_after_success": False,
                    "note_fr": "Checkpoint supprimé après succès ; "
                               "en cas d'échec/annulation il est "
                               "conservé et la relance des mêmes "
                               "paramètres réutilise les segments "
                               "finis (hash vérifié)."},
                "hdr": {
                    "mode": getattr(preset, "hdr_mode", "off"),
                    "video_codec": preset.video_codec,
                    "pix_fmt": qa["probe"].get("pix_fmt"),
                    "color_primaries":
                        qa["probe"].get("color_primaries"),
                    "color_transfer":
                        qa["probe"].get("color_transfer"),
                    "color_space": qa["probe"].get("color_space"),
                    "max_cll_nits": getattr(
                        preset, "max_cll_nits", None)
                    if getattr(preset, "hdr_mode", "off")
                    == "hdr10" else None,
                    "max_fall_nits": getattr(
                        preset, "max_fall_nits", None)
                    if getattr(preset, "hdr_mode", "off")
                    == "hdr10" else None},
                "estimate": {
                    **estimate,
                    "actual_seconds": round(
                        time.monotonic() - started_at, 1),
                },
                "delivery": None if not delivery else {
                    **delivery,
                    "feature_ids": {
                        "broadcast": [1147, 1151, 1152, 1158, 1160],
                        "hdr": [1148, 1151, 1152, 1158, 1160, 1166],
                        "sdr": [1149, 1151, 1152, 1158, 1160],
                        "international": [1150, 1152, 1158, 1160],
                    }[delivery["kind"]],
                    "container": preset.container,
                    "video_codec": preset.video_codec,
                    "audio_codec": preset.audio_codec,
                    "source_is_hdr": source_is_hdr,
                    "source_color_transfers": sorted(source_transfers),
                    "hdr10_measured_first_pass": hdr10_measured,
                    "qc": delivery_qc,
                    "versions": intl_versions,
                    "limits_fr": [
                        "Composition timeline yuv420p 8 bits du "
                        "moteur historique avant conversion "
                        "livraison (upconversion SDR->HDR déclarée, "
                        "pas un étalonnage HDR natif)",
                        "Aucun contrôle AS-11/DPP, Dolby Vision ni "
                        "lecture écran HDR revendiqué",
                    ],
                },
                "qa": {key: qa[key] for key in
                       ("status", "checks", "loudness", "bitrate",
                        "probe", "frames", "file_sha256")},
                "before_after": before_after,
                "warnings": warnings,
                "unverified": [
                    "Visionnage complet de la vidéo rendue",
                    "Rendu sur l'appareil réel de Nlox",
                    "Qualité visuelle comparée (pas de VMAF)",
                    "Superpositions hors modèle refusées ; "
                    "transitions refusées listées dans "
                    "transitions.refused + warnings, coupe franche "
                    "rendue à la place",
                ],
            }
            self._write_metadata(bundle_dir, render_id, result, final)
            shutil.rmtree(checkpoint_dir, ignore_errors=True)
            ctx.progress(0.99, "Rendu publié dans le bundle.")
            return result
        except BaseException as exc:
            self._record_render_failure(
                exports_dir, render_id, clean, budget, estimate,
                segments_report, checkpoint_dir, fingerprint,
                manifest, exc)
            if published:
                # Annulation après publication : retirer l'artefact,
                # aucun résultat partiel ne doit survivre.
                for extra in locals().get("published_paths") or []:
                    Path(extra).unlink(missing_ok=True)
                final.unlink(missing_ok=True)
                (exports_dir / f"{render_id}.srt").unlink(missing_ok=True)
                (exports_dir / f"{render_id}.json").unlink(missing_ok=True)
            raise
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @staticmethod
    def _dimensions(clean, preset, settings) -> tuple[int, int]:
        if "width" in clean:
            return clean["width"], clean["height"]
        if preset.width and preset.height:
            return preset.width, preset.height
        base_w = settings.get("width") or 1920
        base_h = settings.get("height") or 1080
        scale = preset.scale or 1.0
        width = max(16, int(round(base_w * scale)) // 2 * 2)
        height = max(16, int(round(base_h * scale)) // 2 * 2)
        return width, height

    @staticmethod
    def _fps(clean, settings) -> Fraction:
        if "fps_num" in clean:
            fps = Fraction(clean["fps_num"], clean["fps_den"])
        else:
            raw = settings.get("fps") or {"num": 30, "den": 1}
            try:
                fps = Fraction(int(raw["num"]), int(raw["den"]))
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                fps = Fraction(30)
        if not FPS_RATIO_MIN <= fps <= FPS_RATIO_MAX:
            raise _err("invalid_argument",
                       "fps de séquence hors bornes "
                       f"[{FPS_RATIO_MIN}, {FPS_RATIO_MAX}].")
        return fps

    def _apply_special_tracks(self, timeline, clips, effects,
                              warnings) -> list[dict]:
        """Lot wave2-x02 (122-125) : pistes d'effets/réglage/
        masques/composition consommées au rendu. Les clips
        recouverts sont découpés aux bornes de la plage, puis
        l'effet de la piste est injecté sur le sous-clip dans
        la plage (jamais sur tout le clip)."""
        specials = [e for e in (timeline or {}).get(
            "tracks_state") or []
            if isinstance(e, dict) and e.get("kind") in (
                "effect", "adjustment", "mask", "composition")
            and e.get("enabled") is not False
            and e.get("hidden") is not True]
        if not specials:
            return clips
        for entry in specials:
            start = entry.get("start_ticks")
            duration = entry.get("duration_ticks")
            if not isinstance(start, int) or not isinstance(
                    duration, int) or duration <= 0:
                raise _err(
                    "invalid_bundle",
                    f"Piste spéciale {entry.get('id')} : plage "
                    "ticks invalide.")
            end = start + duration
            target = entry.get("target_track_id")
            split_clips: list[dict] = []
            touched = 0
            for clip in clips:
                track = clip.get("track") or ""
                c_start = clip["start_ticks"]
                c_end = c_start + clip["duration_ticks"]
                if (target and track != target) or \
                        track[:1].upper() == "A" or \
                        c_end <= start or c_start >= end:
                    split_clips.append(clip)
                    continue
                # Découpe aux bornes [start, end).
                speed_raw = clip.get("speed", 1)
                if isinstance(speed_raw, dict):
                    speed = Fraction(int(speed_raw["num"]),
                                     int(speed_raw["den"]))
                elif isinstance(speed_raw, (int, float)):
                    speed = Fraction(speed_raw).limit_denominator(
                        1000)
                else:
                    speed = Fraction(1)
                bounds = sorted({c_start, c_end,
                                 max(c_start, start),
                                 min(c_end, end)})
                for lo, hi in zip(bounds, bounds[1:]):
                    if hi <= lo:
                        continue
                    sub = dict(clip)
                    sub["effects"] = list(
                        clip.get("effects") or [])
                    sub["start_ticks"] = lo
                    sub["duration_ticks"] = hi - lo
                    offset = int((lo - c_start) * speed)
                    sub["source_in_ticks"] = int(
                        clip.get("source_in_ticks", 0)) + offset
                    if lo != c_start or hi != c_end:
                        sub["id"] = f"{clip.get('id')}__{lo}"
                    if start <= lo and hi <= end:
                        touched += 1
                        fx_id = (f"fx_{entry.get('id')}_"
                                 f"{sub['id']}")
                        if entry["kind"] in ("effect",
                                             "adjustment"):
                            effects[fx_id] = {
                                "id": fx_id,
                                "effect_kind":
                                    entry.get("effect_kind"),
                                "intensity":
                                    entry.get("intensity", 0.5),
                                "params": {}}
                        elif entry["kind"] == "composition":
                            effects[fx_id] = {
                                "id": fx_id,
                                "effect_kind": "opacity",
                                "intensity":
                                    entry.get("opacity", 1.0),
                                "params": {}}
                        else:  # mask, cercle statique centré
                            radius = int(round(
                                float(entry.get("radius", 0.25))
                                * 1000))
                            strength = int(round(
                                float(entry.get("strength", 1.0))
                                * 1000))
                            effects[fx_id] = {
                                "id": fx_id,
                                "effect_kind": "opacity",
                                "intensity": 1.0,
                                "params": {"mask": {
                                    "keyframes": [{
                                        "ticks": 0,
                                        "mask_milli": {
                                            "cx": 500, "cy": 500,
                                            "radius": radius,
                                            "feather": 0,
                                            "opacity": strength,
                                            "expansion": 0},
                                        "mask_mode": "add",
                                        "interpolation":
                                            "linear"}]}}}
                        sub["effects"].append(fx_id)
                    split_clips.append(sub)
            if not touched:
                warnings.append(
                    f"Piste {entry.get('kind')} "
                    f"{entry.get('id')} : aucun clip recouvert "
                    "dans sa plage, rien rendu pour elle.")
            clips = split_clips
        return clips

    def _plan_segments(self, bundle_dir, doc, clips, warnings,
                       timeline=None) -> dict:
        """Base vidéo séquentielle (piste la plus basse) + calques
        overlay V2/V3… (wave09 compositing) + audio additionnel."""
        # Garde audio-only (P1-7) : un asset son-seul hors piste
        # audio montrerait ses images ; refus avant toute composition.
        _ao = _audio_only_violations(doc)
        if _ao:
            raise _err("audio_only_track_locked", _ao[0]["detail_fr"])
        effects = {e.get("id"): e for e in doc.get("effects") or []
                   if isinstance(e, dict)}
        # Lot wave2-x03 (166) : expansion des clips composés
        # (section compounds du bundle) en clips internes décalés,
        # intersectés à la fenêtre du clip composé, pistes
        # relatives à la piste du composé, récursion bornée et
        # cycle refusé. Effets posés sur le composé lui-même :
        # non appliqués, dit en warning, jamais en silence.
        compounds = {c.get("id"): c
                     for c in doc.get("compounds") or []
                     if isinstance(c, dict)}

        def _expand(clip_list, chain):
            expanded = []
            for clip in clip_list:
                if clip.get("kind") != "compound":
                    expanded.append(clip)
                    continue
                compound_id = clip.get("compound_timeline_id")
                compound = compounds.get(compound_id)
                if compound is None:
                    raise _err(
                        "invalid_bundle",
                        f"Clip composé {clip.get('id')} : composé "
                        f"{compound_id} absent du bundle.")
                if compound_id in chain or len(chain) >= 4:
                    raise _err(
                        "render_not_supported",
                        f"Clip composé {clip.get('id')} : cycle "
                        "ou imbrication > 4 refusés.")
                if clip.get("effects"):
                    warnings.append(
                        f"Clip composé {clip.get('id')} : effets "
                        "sur le composé non appliqués au rendu "
                        "(poser les effets sur les clips internes).")
                c_start = int(clip.get("start_ticks") or 0)
                c_end = c_start + int(
                    clip.get("duration_ticks") or 0)
                c_track = str(clip.get("track") or "V1")
                inner_clips = []
                for raw in compound.get("clips") or []:
                    if not isinstance(raw, dict):
                        continue
                    inner = dict(raw)
                    inner["track"] = inner.get("track") \
                        or inner.get("track_id")
                    inner["asset"] = inner.get("asset") \
                        or inner.get("asset_id")
                    i_start = c_start + int(
                        inner.get("start_ticks") or 0)
                    i_end = i_start + int(
                        inner.get("duration_ticks") or 0)
                    if i_end <= c_start or i_start >= c_end:
                        continue
                    cut_left = max(0, c_start - i_start)
                    if cut_left:
                        speed = inner.get("speed", 1)
                        factor = speed["num"] / speed["den"] \
                            if isinstance(speed, dict) \
                            and speed.get("den") else (
                                speed if isinstance(
                                    speed, (int, float)) else 1)
                        inner["source_in_ticks"] = int(
                            inner.get("source_in_ticks") or 0) \
                            + int(cut_left * factor)
                    inner["start_ticks"] = max(i_start, c_start)
                    inner["duration_ticks"] = (
                        min(i_end, c_end) - inner["start_ticks"])
                    inner.setdefault("source_in_ticks", 0)
                    track = str(inner.get("track") or "V1")
                    if track[:1].upper() == c_track[:1].upper() \
                            and track[1:].isdigit() \
                            and c_track[1:].isdigit():
                        inner["track"] = (
                            f"{track[:1].upper()}"
                            f"{int(c_track[1:]) + int(track[1:]) - 1}")
                    inner["gain_db"] = (
                        float(inner.get("gain_db") or 0)
                        + float(clip.get("gain_db") or 0))
                    inner_clips.append(inner)
                expanded.extend(_expand(
                    inner_clips, chain + (compound_id,)))
            return expanded

        clips = _expand(clips, ())
        clips = self._apply_special_tracks(
            timeline, clips, effects, warnings)
        video_clips, audio_clips = [], []
        for clip in clips:
            track = clip["track"]
            (audio_clips if track[:1].upper() == "A"
             else video_clips).append(clip)
            if clip.get("transition_in") or clip.get("transition"):
                # Champ legacy hors modèle : la forme rendue est la
                # section ``transitions`` du bundle (voir
                # _plan_transitions). Jamais ignoré en silence.
                warnings.append(
                    f"Clip {clip.get('id')} : champ legacy "
                    "transition_in/transition non rendu (coupe "
                    "franche) ; poser la transition via la section "
                    "transitions du bundle pour la rendre en xfade.")
        if not video_clips:
            raise _err("render_not_available",
                       "Aucun clip vidéo : rendu vidéo impossible "
                       "(pistes audio seules).")
        # Intégration wave04+wave09 : les plans de coupe
        # (role=cutaway, piste supérieure) sont extraits des
        # calques compositing et splicés dans la base (image
        # remplacée, audio principal conservé, audio cutaway
        # coupé) ; les autres pistes supérieures sont des
        # calques overlay composités (321/328).
        cutaways = [c for c in video_clips
                    if c.get("role") == "cutaway"]
        if cutaways and all(c.get("role") == "cutaway"
                             for c in video_clips):
            raise _err("render_not_available",
                       "Aucun clip vidéo principal (cutaways seuls).")
        cutaways.sort(key=lambda c: (c["start_ticks"],
                                     c["id"] or ""))
        for prev, cur in zip(cutaways, cutaways[1:]):
            if cur["start_ticks"] < prev["start_ticks"] \
                    + prev["duration_ticks"]:
                raise _err(
                    "render_not_supported",
                    "Plans de coupe superposés entre eux : refus "
                    "plutôt qu'empilement deviné.")
        cutaway_audio: list[dict] = []
        # Wave09 compositing : piste la plus basse = base
        # séquentielle, pistes supérieures = calques overlay
        # superposés (321/328). Chevauchement dans une même
        # piste = refus, comme avant.
        base_track = min((c["track"] for c in video_clips
                          if c.get("role") != "cutaway"),
                         key=_track_order_key)
        base_clips = sorted(
            (c for c in video_clips if c["track"] == base_track
             and c.get("role") != "cutaway"),
            key=lambda c: (c["start_ticks"], c["id"] or ""))
        overlay_clips = sorted(
            (c for c in video_clips if c["track"] != base_track
             and c.get("role") != "cutaway"),
            key=lambda c: (_track_order_key(c["track"]),
                           c["start_ticks"], c["id"] or ""))
        by_id = {c.get("id"): c for c in base_clips}
        shots = [dict(c) for c in base_clips]
        cutaway_audio: list[dict] = []
        for cut in cutaways:
            base = by_id.get(cut.get("cutaway_of"))
            if base is None:
                raise _err(
                    "invalid_bundle",
                    f"Cutaway {cut.get('id')} : clip principal "
                    f"{cut.get('cutaway_of')} absent de la timeline.")
            cut_start = cut["start_ticks"]
            cut_end = cut_start + cut["duration_ticks"]
            if not (cut_start < base["start_ticks"]
                    + base["duration_ticks"]
                    and base["start_ticks"] < cut_end):
                raise _err(
                    "invalid_bundle",
                    f"Cutaway {cut.get('id')} : aucun recouvrement "
                    "du clip principal.")
            # Audio principal conservé sur l'intervalle cutaway.
            speed_raw = base.get("speed", 1)
            if isinstance(speed_raw, dict):
                base_speed = Fraction(int(speed_raw["num"]),
                                      int(speed_raw["den"]))
            elif isinstance(speed_raw, (int, float)):
                base_speed = Fraction(speed_raw).limit_denominator(
                    1000)
            else:
                base_speed = Fraction(1)
            audio_slice = dict(base)
            audio_slice["start_ticks"] = cut_start
            audio_slice["duration_ticks"] = cut["duration_ticks"]
            audio_slice["source_in_ticks"] = int(
                base.get("source_in_ticks", 0)
                + (cut_start - base["start_ticks"]) * base_speed)
            cutaway_audio.append(audio_slice)
            spliced: list[dict] = []
            inserted = False
            for shot in shots:
                shot_start = shot["start_ticks"]
                shot_end = shot_start + shot["duration_ticks"]
                if shot_end <= cut_start or shot_start >= cut_end:
                    spliced.append(shot)
                    continue
                if shot_start < cut_start:
                    left = dict(shot)
                    left["duration_ticks"] = cut_start - shot_start
                    spliced.append(left)
                if not inserted:
                    cut_shot = dict(cut)
                    cut_shot["gain_db"] = -60.0
                    spliced.append(cut_shot)
                    inserted = True
                if shot_end > cut_end:
                    right = dict(shot)
                    right["start_ticks"] = cut_end
                    right["duration_ticks"] = shot_end - cut_end
                    right["source_in_ticks"] = int(
                        shot.get("source_in_ticks", 0)
                        + (cut_end - shot_start) * base_speed)
                    spliced.append(right)
            shots = spliced
        base_clips = sorted(
            shots, key=lambda c: (c["start_ticks"],
                                  c["id"] or ""))
        for group in [base_clips] + [
                [c for c in overlay_clips if c["track"] == track]
                for track in {c["track"] for c in overlay_clips}]:
            for prev, cur in zip(group, group[1:]):
                if cur["start_ticks"] < prev["start_ticks"] \
                        + prev["duration_ticks"]:
                    raise _err(
                        "render_not_supported",
                        f"Clips vidéo {prev.get('id')} et "
                        f"{cur.get('id')} se superposent sur la "
                        f"même piste {cur['track']} : refus plutôt "
                        "que perte silencieuse (superposer via "
                        "une piste supérieure V2/V3…).")
        for clip in base_clips:
            if clip.get("precomp_id"):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip.get('id')} : precomp_id sur la "
                    f"piste de base {base_track} ; une "
                    "précomposition se pose sur V2+ au-dessus "
                    "de la base.")
        segments: list[dict] = []
        cursor = 0
        for clip in base_clips:
            if clip["start_ticks"] > cursor:
                segments.append({
                    "kind": "gap",
                    "duration_s": (clip["start_ticks"] - cursor)
                    / TICKS_PER_SECOND})
            segments.append(self._clip_segment(
                bundle_dir, doc, clip, effects, video=True))
            cursor = clip["start_ticks"] + clip["duration_ticks"]
        overlays = [self._clip_segment(
            bundle_dir, doc, clip, effects, video=True)
            for clip in overlay_clips]
        # Un calque qui dépasse la base prolonge la timeline
        # (base noire sous le calque, dit par le gap explicite).
        end_ticks = max(
            [cursor] + [c["start_ticks"] + c["duration_ticks"]
                        for c in overlay_clips])
        if end_ticks > cursor:
            segments.append({
                "kind": "gap",
                "duration_s": (end_ticks - cursor)
                / TICKS_PER_SECOND})
            cursor = end_ticks
        duration_s = cursor / TICKS_PER_SECOND
        if not 0 < duration_s <= _MAX_DURATION_S:
            raise _err("render_not_available",
                       f"Durée de timeline {duration_s:.1f}s hors "
                       f"bornes (max {_MAX_DURATION_S:.0f}s).")
        # Précompositions (322/323) : arbre validé avant rendu.
        try:
            groups = _precomp_groups(overlays)
        except ValueError as exc:
            raise _err("render_not_supported", str(exc)) from None
        for segment in segments + overlays:
            kinds = [k for k, _i, _p in segment.get("effects") or []]
            if "precompose" in kinds \
                    and not segment.get("precomp_id"):
                raise _err(
                    "render_not_supported",
                    f"Clip {segment['clip_id']} : effet "
                    "precompose sans precomp_id (clip.add "
                    "precomp_id requis), refus plutôt que "
                    "group_opacity ignorée.")
            if "layer_blend" in kinds and segment in segments:
                raise _err(
                    "render_not_supported",
                    f"Clip {segment['clip_id']} : layer_blend "
                    "sur la piste de base, rien en dessous à "
                    "fusionner ; poser le clip sur V2+.")
        extras = [self._clip_segment(bundle_dir, doc, clip, effects,
                                     video=False)
                  for clip in audio_clips + cutaway_audio]
        first_video = next((s["file"] for s in segments
                            if s["kind"] == "clip" and s["has_video"]),
                           None)
        boundaries, transitions = self._plan_transitions(
            doc, segments, warnings)
        return {"segments": segments, "overlays": overlays,
                "base_track": base_track,
                "precomp_groups": sorted(groups),
                "audio_extras": extras,
                "duration_s": duration_s,
                "first_video_file": first_video,
                "boundaries": boundaries, "transitions": transitions}

    @staticmethod
    def _plan_transitions(doc, segments, warnings):
        """Section ``transitions`` du bundle -> frontières rendables.

        Retourne (boundaries, items) : ``boundaries[i]`` décrit la
        jonction segments[i] -> segments[i+1] (dict xfade ou None),
        ``items`` est le compte rendu public (rendues + refusées avec
        raison). Tout refus ajoute un warning explicite : coupe
        franche rendue à la place, jamais de perte silencieuse.
        Les transitions d'une autre timeline sont hors périmètre du
        rendu demandé (ignorées, ce n'est pas une perte).
        """
        raw = doc.get("transitions")
        boundaries: list[Optional[dict]] = [None] * max(
            0, len(segments) - 1)
        items: list[dict] = []
        if raw is None:
            return boundaries, items
        if not isinstance(raw, list):
            raise _err("invalid_bundle",
                       "Section transitions du bundle : liste "
                       "attendue, rendu refusé.")
        seg_index = {s["clip_id"]: i for i, s in enumerate(segments)
                     if s["kind"] == "clip" and s.get("clip_id")}
        # Clips connus d'autres timelines : hors périmètre, pas un refus.
        other_clips = set()
        for timeline in doc.get("timelines") or []:
            if not isinstance(timeline, dict):
                continue
            for clip in timeline.get("clips") or []:
                if isinstance(clip, dict) and clip.get("id") \
                        and clip["id"] not in seg_index:
                    other_clips.add(clip["id"])

        def refuse(entry, kind, duration_s, reason):
            items.append({
                "id": entry.get("id"), "from_clip": entry.get("from_clip"),
                "to_clip": entry.get("to_clip"), "kind": kind,
                "duration_s": duration_s, "rendered": False,
                "xfade": None, "reason_fr": reason})
            warnings.append(
                f"Transition {entry.get('id')} ({kind}) non rendue : "
                f"{reason} Coupe franche rendue à la place.")

        for entry in raw:
            if not isinstance(entry, dict):
                warnings.append(
                    "Transition illisible dans le bundle (entrée non "
                    "objet) : ignorée, coupe franche rendue.")
                continue
            kind = entry.get("kind")
            from_clip, to_clip = (entry.get("from_clip"),
                                  entry.get("to_clip"))
            ticks = entry.get("duration_ticks")
            duration_s = (ticks / TICKS_PER_SECOND
                          if isinstance(ticks, int)
                          and not isinstance(ticks, bool)
                          and ticks >= 0 else None)
            if from_clip in other_clips and to_clip in other_clips:
                continue  # autre timeline : hors de ce rendu
            if from_clip not in seg_index or to_clip not in seg_index:
                refuse(entry, kind, duration_s,
                       "clips absents de la timeline rendue.")
                continue
            index = seg_index[from_clip]
            if seg_index[to_clip] != index + 1:
                refuse(entry, kind, duration_s,
                       "clips non adjacents dans la timeline rendue "
                       "(trou ou autre clip entre les deux).")
                continue
            if boundaries[index] is not None or any(
                    item["from_clip"] == from_clip
                    and item["to_clip"] == to_clip for item in items):
                refuse(entry, kind, duration_s,
                       "paire de clips déjà en transition, doublon "
                       "ignoré.")
                continue
            if kind == "cut":
                if duration_s not in (0, 0.0):
                    warnings.append(
                        f"Transition {entry.get('id')} (cut) : "
                        "duration_ticks non nul contraire au modèle, "
                        "coupe franche rendue quand même.")
                boundaries[index] = {"id": entry.get("id"),
                                     "kind": "cut", "xfade": None,
                                     "duration_s": 0.0}
                items.append({
                    "id": entry.get("id"), "from_clip": from_clip,
                    "to_clip": to_clip, "kind": "cut",
                    "duration_s": 0.0, "rendered": True,
                    "xfade": None, "reason_fr": None})
                continue
            color = None
            if kind == "dip_to_color":
                raw_color = entry.get("color")
                if not isinstance(raw_color, str) \
                        or not _DIP_COLOR_RE.match(raw_color):
                    refuse(entry, kind, duration_s,
                           "couleur du fondu absente ou invalide "
                           "dans le bundle (color #RRGGBB requis), "
                           "rendu fidèle impossible.")
                    continue
                color = raw_color.upper()
                xfade_name = "dip_to_color"
            elif kind in ("wipe", "slide"):
                direction = entry.get("direction")
                if direction not in _TRANSITION_DIRECTIONS:
                    refuse(entry, kind, duration_s,
                           "direction absente ou hors catalogue "
                           f"{_TRANSITION_DIRECTIONS}.")
                    continue
                xfade_name = f"{kind}{direction}"
            elif kind in _XFADE_BY_KIND:
                xfade_name = _XFADE_BY_KIND[kind]
            else:
                refuse(entry, kind, duration_s,
                       "type hors catalogue rendu "
                       f"{sorted(_XFADE_BY_KIND) + ['wipe', 'slide', 'cut']}.")
                continue
            if not duration_s:
                refuse(entry, kind, duration_s,
                       "duration_ticks absent, nul ou invalide pour "
                       "une transition non-cut.")
                continue
            limit = min(segments[index]["duration_s"],
                        segments[index + 1]["duration_s"])
            if duration_s > limit + 1e-9:
                refuse(entry, kind, duration_s,
                       f"durée {duration_s:.3f}s supérieure au plus "
                       f"court des deux clips ({limit:.3f}s).")
                continue
            boundary = {"id": entry.get("id"), "kind": kind,
                        "xfade": xfade_name,
                        "duration_s": duration_s}
            item = {
                "id": entry.get("id"), "from_clip": from_clip,
                "to_clip": to_clip, "kind": kind,
                "duration_s": round(duration_s, 6), "rendered": True,
                "xfade": xfade_name, "reason_fr": None}
            if color is not None:
                boundary["color"] = color
                item["color"] = color
            boundaries[index] = boundary
            items.append(item)
        return boundaries, items

    def _clip_segment(self, bundle_dir, doc, clip, effects,
                      *, video: bool) -> dict:
        asset, path = self._asset_file(bundle_dir, doc, clip.get("asset"))
        probe = self._probe(path)
        streams = probe.get("streams") or []
        has_video = any(s.get("codec_type") == "video" for s in streams)
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        speed_raw = clip.get("speed", 1)
        if isinstance(speed_raw, dict):
            speed = Fraction(int(speed_raw["num"]),
                             int(speed_raw["den"]))
        elif isinstance(speed_raw, (int, float)) \
                and not isinstance(speed_raw, bool):
            speed = Fraction(speed_raw).limit_denominator(1000)
        else:
            raise _err("invalid_bundle",
                       f"Clip {clip.get('id')} : speed invalide.")
        if not Fraction(1, 8) <= speed <= 8:
            raise _err("invalid_bundle",
                       f"Clip {clip.get('id')} : speed hors [0.125, 8].")
        gain = clip.get("gain_db", 0.0)
        if isinstance(gain, bool) or not isinstance(gain, (int, float)) \
                or not -60 <= gain <= 12:
            raise _err("invalid_bundle",
                       f"Clip {clip.get('id')} : gain_db hors [-60, 12].")
        clip_effects = []
        clip_keyframes: dict = {}
        for effect_id in clip.get("effects") or []:
            entry = effects.get(effect_id)
            if entry is None:
                raise _err("invalid_bundle",
                           f"Effet {effect_id} introuvable dans le "
                           "bundle : rendu refusé plutôt qu'effet perdu.")
            # Vague 36 : effet désactivé = conservé dans le
            # bundle, jamais rendu (aucune validation de kind
            # audio/vidéo ne doit le refuser).
            if entry.get("enabled") is False:
                continue
            kind = entry.get("effect_kind") or entry.get("effect")
            if kind not in _EFFECT_KINDS:
                raise _err("render_not_supported",
                           f"Effet {kind!r} hors catalogue rendu "
                           f"{_EFFECT_KINDS} : refus honnête.")
            params = entry.get("params") if isinstance(
                entry.get("params"), dict) else {}
            # Keyframes zoom/rotation/opacité rendues visuellement
            # (keyframe_render) ; hors zone = refus explicite.
            try:
                effect_keyframes = parse_effect_keyframes(
                    params, str(effect_id), clip["duration_ticks"])
            except KeyframeRenderError as exc:
                raise _err(exc.code, exc.message) from None
            for prop, points in effect_keyframes.items():
                if prop in clip_keyframes:
                    raise _err(
                        "render_not_supported",
                        f"Clip {clip.get('id')} : keyframes {prop} "
                        "sur plusieurs effets, ambigu au rendu local.")
                clip_keyframes[prop] = points
            intensity = entry.get("intensity")
            if intensity is None:
                raw_intensity = params.get("intensity", 0.5)
                intensity = raw_intensity if isinstance(
                    raw_intensity, (int, float)) else 0.5
            if isinstance(intensity, bool) \
                    or not isinstance(intensity, (int, float)) \
                    or not 0 <= intensity <= 1:
                raise _err("invalid_bundle",
                           f"Effet {effect_id} : intensity hors [0, 1].")
            clean_params = {}
            for key in ("amplitude_px", "frequency_hz", "angle_deg",
                        "speed_from", "speed_to", "opacity",
                        "font_size",
                        # subject_track (P2-10) : seed normalisé
                        # source + paramètres bornés du skill.
                        "seed_x", "seed_y", "seed_w", "seed_h",
                        "deadzone_px", "smooth_frames", "overscan",
                        "min_confidence"):
                # Un param dict = keyframes (parsées ci-dessus), pas
                # une valeur statique.
                if key in params and not isinstance(params[key], dict):
                    value = params[key]
                    if isinstance(value, bool) or not isinstance(
                            value, (int, float)) or not math.isfinite(value):
                        raise _err("invalid_bundle",
                                   f"Effet {effect_id} : {key} invalide.")
                    clean_params[key] = float(value)
            if "text" in params:
                text = params["text"]
                if not isinstance(text, str) or not text.strip() \
                        or len(text) > 80 or any(
                            ord(c) < 32 for c in text):
                    raise _err("invalid_bundle",
                               f"Effet {effect_id} : texte invalide.")
                clean_params["text"] = text.strip()
            # Paramètres fins P0-4 : validés/résolus (preset inclus),
            # aucun clamp silencieux ; legacy sans paramètres =
            # défauts intensity inchangés.
            if kind in _EFFECT_PARAM_SPECS:
                fine = {k: v for k, v in params.items()
                        if (k in _EFFECT_PARAM_SPECS[kind]
                            or k == "preset"
                            or k in _EFFECT_PARAM_ALIASES.get(kind, {}))
                        and not isinstance(v, dict)}
                # Un paramètre fin d'un autre kind présent dans le
                # bundle = refus, pas un ignoré silencieux.
                stray = {k for spec in _EFFECT_PARAM_SPECS.values()
                         for k in spec} - set(_EFFECT_PARAM_SPECS[kind])
                bad_stray = [k for k in stray
                             if k in params
                             and not isinstance(params[k], dict)]
                if bad_stray:
                    raise _err(
                        "invalid_bundle",
                        f"Effet {effect_id} ({kind}) : paramètres "
                        f"hors kind {sorted(bad_stray)}, refus.")
                try:
                    clean_params.update(_resolve_effect_params(
                        kind, float(intensity), fine))
                except ValueError as exc:
                    raise _err(
                        "invalid_bundle",
                        f"Effet {effect_id} : {exc}") from None
            clip_effects.append((kind, float(intensity), clean_params))
        for kind, _intensity, _params in clip_effects:
            if kind in _AUDIO_EFFECT_KINDS and (
                    not has_audio or asset.get("kind") == "image"):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip.get('id')} : effet audio {kind} sur "
                    "un clip sans piste audio, refus plutôt que "
                    "perte silencieuse.")
            if kind in _VIDEO_EFFECT_KINDS and (
                    not video or not has_video
                    or asset.get("kind") == "audio"):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip.get('id')} : effet vidéo {kind} "
                    "sur un clip sans image rendue, refus plutôt "
                    "que perte silencieuse.")
        if clip_keyframes and (not video or not has_video):
            raise _err(
                "render_not_supported",
                f"Clip {clip.get('id')} : keyframes visuelles sur un "
                "clip sans image rendue, refus plutôt que perte.")
        source_duration = clip["duration_ticks"] / TICKS_PER_SECOND \
            * float(speed)
        for kind, _intensity, params in clip_effects:
            if kind == "velocity_curve":
                source_duration = _velocity_source_duration(
                    params, clip["duration_ticks"] / TICKS_PER_SECOND)
        video_stream = next((st for st in streams
                             if st.get("codec_type") == "video"),
                            {})
        return {
            "src_width": video_stream.get("width"),
            "src_height": video_stream.get("height"),
            "source_duration_s": source_duration,
            "kind": "clip", "clip_id": clip.get("id"), "asset": asset,
            "file": path, "has_video": has_video, "has_audio": has_audio,
            "is_image": asset.get("kind") == "image",
            "start_s": clip["start_ticks"] / TICKS_PER_SECOND,
            "duration_s": clip["duration_ticks"] / TICKS_PER_SECOND,
            "source_in_s": clip["source_in_ticks"] / TICKS_PER_SECOND,
            "speed": speed, "gain_db": float(gain),
            # Lot wave32 : pitch/tempo/cutaway portés au segment.
            "pitch_cents": clip.get("pitch_cents", 0),
            "music_tempo_milli": clip.get("music_tempo_milli"),
            "music_offset_ms": clip.get("music_offset_ms", 0),
            "role": clip.get("role"),
            "cutaway_of": clip.get("cutaway_of"),
            "track": clip.get("track"),
            "reversed": clip.get("reversed") is True,
            "effects": clip_effects, "want_video": video,
            "keyframes": clip_keyframes,
            # Wave09 compositing : piste + groupe précomp.
            "track": clip.get("track"),
            "precomp_id": clip.get("precomp_id"),
            "precomp_parent_id": clip.get("precomp_parent_id"),
        }

    def _stabilize_segments(self, plan, width, height, fps,
                            work, warnings) -> list[dict]:
        """686 lot wave44 : passe 1 vidstabdetect par clip.

        Mêmes frames que la passe 2 : fenêtre source du clip,
        échelle/pad canvas + fps de la chaîne de base. Refus
        typés honnêtes : image fixe, vitesse != 1, velocity/
        reframe, effet vidéo avant la stabilisation (les
        transforms ne verraient pas ces frames), clip > 120 s,
        plusieurs stabilize_advanced, vidstab absent du ffmpeg
        local (engine_unavailable, non promouvable).
        """
        reports: list[dict] = []
        fps_str = f"{fps.numerator}/{fps.denominator}"
        for n, segment in enumerate(plan["segments"]):
            found = [(i, inten, prm) for i, (kind, inten, prm)
                     in enumerate(segment.get("effects") or [])
                     if kind == "stabilize_advanced"]
            if not found:
                continue
            clip_id = segment.get("clip_id")
            if len(found) > 1:
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : plusieurs "
                    "stabilize_advanced, ambigu au rendu.")
            index, intensity, params = found[0]
            if segment.get("is_image") or not segment.get(
                    "has_video"):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : stabilize_advanced sur "
                    "clip sans vidéo.")
            if float(segment["speed"]) != 1.0 or any(
                    k in ("velocity_curve", "reframe_fill")
                    for k, _i, _p in segment["effects"]):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : stabilize_advanced avec "
                    "vitesse != 1 / velocity_curve / reframe_fill "
                    "non modélisé (mapping frames), refus honnête.")
            prior_video = [k for k, _i, _p in
                           segment["effects"][:index]
                           if k not in _AUDIO_EFFECT_KINDS]
            if prior_video:
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : stabilize_advanced doit "
                    "être le premier effet vidéo (avant : "
                    f"{prior_video}), sinon les transforms "
                    "vidstab ne correspondent pas aux frames.")
            if segment["duration_s"] > 120:
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : stabilize_advanced borné "
                    "à 120 s par clip.")
            resolved = _resolve_effect_params(
                "stabilize_advanced", float(intensity), {
                    k: v for k, v in params.items()
                    if k in _EFFECT_PARAM_SPECS[
                        "stabilize_advanced"]})
            name = f"vidstab_{n}.trf"
            detect = (
                f"scale={width}:{height}"
                ":force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
                f"fps={fps_str},setsar=1,"
                f"vidstabdetect=result={name}"
                f":shakiness={resolved['stabilize_shakiness']:.3f}"
                f":accuracy={resolved['stabilize_accuracy']:.3f}")
            # Transforms relatifs : cwd=work, comme la passe 1.
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
            try:
                proc = subprocess.run(
                    [self.ffmpeg, "-hide_banner", "-nostdin",
                     "-y", "-v", "error",
                     "-ss", f"{segment['source_in_s']:.3f}",
                     "-t", f"{segment['duration_s']:.3f}",
                     "-protocol_whitelist", "file",
                     "-i", str(segment["file"]),
                     "-vf", detect, "-f", "null", "-"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, timeout=600,
                    env=env, cwd=str(work), check=False)
            except FileNotFoundError:
                raise _err(
                    "engine_unavailable",
                    "ffmpeg introuvable : stabilize_advanced "
                    "(686) refusé typé, non promouvable.") from None
            except subprocess.TimeoutExpired:
                raise _err(
                    "render_failed",
                    f"Clip {clip_id} : vidstabdetect timeout."
                ) from None
            transforms = work / name
            if proc.returncode != 0 or not transforms.is_file() \
                    or transforms.stat().st_size == 0:
                tail = proc.stderr.decode(
                    "utf-8", "replace")[-400:]
                if "vidstab" in tail or "No such filter" in tail:
                    raise _err(
                        "engine_unavailable",
                        "vidstab absent du ffmpeg local : "
                        "stabilize_advanced (686) refusé typé, "
                        "non promouvable.")
                raise _err(
                    "render_failed",
                    f"Clip {clip_id} : vidstabdetect en échec "
                    f"({tail.strip()}).")
            segment["stabilization"] = {"transforms": name}
            report = {
                "clip_id": clip_id, "id_matrice": 686,
                "engine": "ffmpeg vidstabdetect/"
                          "vidstabtransform",
                "smoothing": resolved["stabilize_smoothing"],
                "shakiness": resolved["stabilize_shakiness"],
                "accuracy": resolved["stabilize_accuracy"],
                "zoom_pct": resolved["stabilize_zoom_pct"],
                "crop_mode": resolved["stabilize_crop_mode"],
                "transforms_bytes": transforms.stat().st_size,
                "semantics_fr": "stabilisation avancée deux "
                                "passes sur la fenêtre du clip, "
                                "optzoom dynamique, aucun "
                                "modèle IA prétendu",
            }
            reports.append(report)
            warnings.append(
                f"Stabilisation clip {clip_id} : vidstab "
                f"smoothing={resolved['stabilize_smoothing']:g}, "
                "transforms mesurés passe 1.")
        return reports

    # -- Lot wave2 z12 : 224 estimation auto, 232 détection
    # simple, 243 flou de profondeur par carte locale -------------

    def _gray_frame(self, segment, width, height):
        """Une frame grise du clip, échelle/pad canvas bornée à
        320 px de large (coordonnées normalisées préservées)."""
        scale = min(1.0, 320 / max(1, width))
        w = max(16, int(round(width * scale)) // 2 * 2)
        h = max(16, int(round(height * scale)) // 2 * 2)
        args = [self.ffmpeg, "-hide_banner", "-nostdin", "-v",
                "error"]
        if not segment.get("is_image"):
            at = segment["source_in_s"] + min(
                0.2, segment["duration_s"] / 2)
            args += ["-ss", f"{at:.3f}"]
        args += ["-protocol_whitelist", "file", "-i",
                 str(segment["file"]), "-frames:v", "1", "-vf",
                 f"scale={w}:{h}:force_original_aspect_ratio"
                 f"=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                 "format=gray", "-f", "rawvideo", "-"]
        try:
            proc = subprocess.run(
                args, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=120,
                env={"PATH": os.environ.get("PATH",
                                            "/usr/bin:/bin")},
                check=False)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            raise _err(
                "engine_unavailable",
                "ffmpeg indisponible pour l'analyse locale "
                "224/232, refus typé.") from None
        if proc.returncode != 0 or len(proc.stdout) < w * h:
            raise _err(
                "render_failed",
                f"Clip {segment.get('clip_id')} : extraction de "
                "frame d'analyse 224/232 en échec.")
        return proc.stdout[:w * h], w, h

    @staticmethod
    def _estimate_skew(frame, w, h):
        """224 : inclinaison (px canvas) maximisant la
        concentration des gradients verticaux après redressement
        candidat ; None si aucun gradient mesurable."""
        grad = []
        total = 0
        for y in range(h):
            row = frame[y * w:(y + 1) * w]
            grow = [abs(row[x + 1] - row[x]) for x in range(w - 1)]
            grad.append(grow)
            total += sum(grow)
        if total < 20 * w:
            return None

        def score(skew):
            cols = [0.0] * w
            for y in range(h):
                shift = skew * (y / h - 0.5)
                for x, g in enumerate(grad[y]):
                    if g:
                        cx = int(round(x - shift))
                        if 0 <= cx < w:
                            cols[cx] += g
            return sum(c * c for c in cols)

        limit = 64.0 * w / max(w, 1)
        best = max(
            (score(c / 2), c / 2)
            for c in range(int(-limit * 2), int(limit * 2) + 1, 4))
        centre = best[1]
        best = max(
            (score(centre + d / 2), centre + d / 2)
            for d in range(-4, 5))
        return best[1], best[0], score(0.0)

    @staticmethod
    def _detect_subject(frame, w, h):
        """232 : plus grande composante 4-connexe contrastée par
        rapport au fond des bords ; boîte normalisée ou None."""
        border = ([frame[x] for x in range(w)]
                  + [frame[(h - 1) * w + x] for x in range(w)]
                  + [frame[y * w] for y in range(h)]
                  + [frame[y * w + w - 1] for y in range(h)])
        border.sort()
        bg = border[len(border) // 2]
        mask = bytearray(
            1 if abs(v - bg) > 40 else 0 for v in frame)
        seen = bytearray(w * h)
        best = None
        for start in range(w * h):
            if not mask[start] or seen[start]:
                continue
            stack, seen[start] = [start], 1
            area = 0
            x0 = x1 = start % w
            y0 = y1 = start // w
            while stack:
                i = stack.pop()
                area += 1
                x, y = i % w, i // w
                x0, x1 = min(x0, x), max(x1, x)
                y0, y1 = min(y0, y), max(y1, y)
                for j in (i - 1 if x else -1,
                          i + 1 if x < w - 1 else -1,
                          i - w if y else -1,
                          i + w if y < h - 1 else -1):
                    if j >= 0 and mask[j] and not seen[j]:
                        seen[j] = 1
                        stack.append(j)
            if best is None or area > best[0]:
                best = (area, x0, y0, x1, y1)
        if best is None:
            return None
        area, x0, y0, x1, y1 = best
        frac = area / (w * h)
        if not 0.002 <= frac <= 0.6:
            return None
        return {"seed_x": round(x0 / w, 3),
                "seed_y": round(y0 / h, 3),
                "seed_w": round(max(0.01, (x1 - x0 + 1) / w), 3),
                "seed_h": round(max(0.01, (y1 - y0 + 1) / h), 3),
                "area_ratio": round(frac, 3),
                "background_gray": bg}

    def _auto_optics_segments(self, plan, width, height, warnings):
        """224 rs_estimate_auto / 232 subject_detect_auto :
        mesure locale sur une frame, paramètres effectifs posés
        dans le segment (rapport dans le résultat), refus typé
        si rien de mesurable plutôt qu'une valeur devinée."""
        reports = []
        for segment in (plan["segments"]
                        + list(plan.get("overlays") or [])):
            if segment.get("kind") != "clip":
                continue
            effects = list(segment.get("effects") or [])
            for index, (kind, intensity, params) in enumerate(
                    effects):
                if kind == "rolling_shutter_repair" and params.get(
                        "rs_estimate_auto"):
                    frame, w, h = self._gray_frame(
                        segment, width, height)
                    found = self._estimate_skew(frame, w, h)
                    if found is None:
                        raise _err(
                            "render_not_supported",
                            f"Clip {segment['clip_id']} : "
                            "rs_estimate_auto sans gradient "
                            "vertical mesurable, inclinaison "
                            "non devinée (fournir rs_skew_px).")
                    skew_small, best, zero = found
                    skew = round(skew_small * width / w, 3)
                    if abs(skew) > 64:
                        raise _err(
                            "render_not_supported",
                            f"Clip {segment['clip_id']} : "
                            f"inclinaison estimée {skew:g} px hors "
                            "bornes -64..64, refus honnête.")
                    effects[index] = (kind, intensity, {
                        **params, "rs_estimate_auto": False,
                        "rs_skew_px": skew})
                    reports.append({
                        "clip_id": segment["clip_id"],
                        "kind": kind, "id_matrice": 224,
                        "estimated_skew_px": skew,
                        "concentration_gain": round(
                            best / zero, 3) if zero else None,
                        "semantics_fr": "estimation locale par "
                        "projection des gradients verticaux sur "
                        "une frame, puis redressement par ligne ; "
                        "pas de modèle IA"})
                    warnings.append(
                        f"Obturateur roulant clip "
                        f"{segment['clip_id']} : inclinaison "
                        f"estimée {skew:g} px localement.")
                elif kind == "subject_reposition" and params.get(
                        "subject_detect_auto"):
                    frame, w, h = self._gray_frame(
                        segment, width, height)
                    box = self._detect_subject(frame, w, h)
                    if box is None:
                        raise _err(
                            "render_not_supported",
                            f"Clip {segment['clip_id']} : "
                            "subject_detect_auto sans composante "
                            "contrastée fiable (fond quasi "
                            "uniforme requis), sujet non deviné "
                            "(fournir seed_x/y/w/h).")
                    seed = {k: box[k] for k in (
                        "seed_x", "seed_y", "seed_w", "seed_h")}
                    effects[index] = (kind, intensity, {
                        **params, "subject_detect_auto": False,
                        **seed})
                    reports.append({
                        "clip_id": segment["clip_id"],
                        "kind": kind, "id_matrice": 232,
                        "detected_seed": seed,
                        "area_ratio": box["area_ratio"],
                        "background_gray": box["background_gray"],
                        "semantics_fr": "détection simple locale : "
                        "plus grande composante contrastée sur "
                        "fond quasi uniforme, aucun modèle IA ; "
                        "puis crop recentré"})
                    warnings.append(
                        f"Sujet clip {segment['clip_id']} : boîte "
                        f"détectée localement {seed}.")
            segment["effects"] = effects
        return reports

    def _depth_blur_segments(self, plan, width, height, fps, work,
                             warnings, bundle_dir, doc):
        """243 : pré-passe flou variable guidé par la carte de
        profondeur locale (asset image du bundle, confinement +
        SHA-256 via _asset_file). Niveaux net / sigma/2 / sigma
        fusionnés par maskedmerge selon |profondeur-focus|.
        Le fichier intermédiaire remplace la source du segment
        (audio de la fenêtre conservé) ; refus honnêtes : carte
        absente/non-image, vitesse != 1, velocity/reframe, effet
        vidéo avant depth_blur, clip > 120 s, calque overlay."""
        reports = []
        fps_str = f"{fps.numerator}/{fps.denominator}"
        for segment in list(plan.get("overlays") or []):
            if any(k == "depth_blur"
                   for k, _i, _p in segment.get("effects") or []):
                raise _err(
                    "render_not_supported",
                    f"Clip {segment.get('clip_id')} : depth_blur "
                    "sur calque overlay non modélisé (alpha "
                    "perdu), refus honnête.")
        for n, segment in enumerate(plan["segments"]):
            found = [(i, inten, prm) for i, (kind, inten, prm)
                     in enumerate(segment.get("effects") or [])
                     if kind == "depth_blur"]
            if not found:
                continue
            clip_id = segment.get("clip_id")
            if len(found) > 1:
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : plusieurs depth_blur, "
                    "ambigu au rendu.")
            index, intensity, params = found[0]
            if not segment.get("has_video"):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : depth_blur sur clip sans "
                    "vidéo.")
            if float(segment["speed"]) != 1.0 or any(
                    k in ("velocity_curve", "reframe_fill")
                    for k, _i, _p in segment["effects"]):
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : depth_blur avec vitesse "
                    "!= 1 / velocity_curve / reframe_fill non "
                    "modélisé, refus honnête.")
            prior = [k for k, _i, _p
                     in segment["effects"][:index]
                     if k not in _AUDIO_EFFECT_KINDS]
            if prior:
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : depth_blur doit être le "
                    f"premier effet vidéo (avant : {prior}), "
                    "sinon la carte ne correspond pas aux frames.")
            if segment["duration_s"] > 120:
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : depth_blur borné à 120 s "
                    "par clip.")
            resolved = _resolve_effect_params(
                "depth_blur", float(intensity), {
                    k: v for k, v in params.items()
                    if k in _EFFECT_PARAM_SPECS["depth_blur"]})
            asset, depth_path = self._asset_file(
                bundle_dir, doc, resolved["depth_asset_id"])
            if asset.get("kind") != "image":
                raise _err(
                    "render_not_supported",
                    f"Clip {clip_id} : depth_asset_id "
                    f"{resolved['depth_asset_id']} n'est pas un "
                    "asset image du bundle, carte refusée.")
            focus = resolved["depth_focus"]
            rng = resolved["depth_range"]
            sigma = resolved["depth_max_sigma"]
            dur = segment["duration_s"]
            graph = (
                f"[0:v]scale={width}:{height}"
                ":force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
                f"fps={fps_str},setsar=1,split=3[sharp][m0][f0];"
                f"[m0]gblur=sigma={sigma / 2:.3f}[mid];"
                f"[f0]gblur=sigma={sigma:.3f}[far];"
                f"[1:v]scale={width}:{height},format=gray,"
                "split=2[d1][d2];"
                f"[d1]lut=y='255*clip(abs(val/255-{focus:.4f})"
                f"/{rng:.4f},0,1)'[mask1];"
                f"[d2]lut=y='255*clip((abs(val/255-{focus:.4f})"
                f"-{rng / 2:.4f})/{rng / 2:.4f},0,1)'[mask2];"
                "[sharp][mid][mask1]maskedmerge[t1];"
                "[t1][far][mask2]maskedmerge,format=yuv420p[out]")
            out = work / f"depth_blur_{n}.mp4"
            args = [self.ffmpeg, "-hide_banner", "-nostdin", "-y",
                    "-v", "error"]
            if segment.get("is_image"):
                args += ["-loop", "1", "-framerate", fps_str,
                         "-t", f"{dur:.3f}"]
            else:
                args += ["-ss", f"{segment['source_in_s']:.3f}",
                         "-t", f"{dur:.3f}"]
            args += ["-protocol_whitelist", "file", "-i",
                     str(segment["file"]),
                     "-loop", "1", "-framerate", fps_str,
                     "-t", f"{dur:.3f}",
                     "-protocol_whitelist", "file", "-i",
                     str(depth_path),
                     "-filter_complex", graph, "-map", "[out]"]
            keep_audio = bool(segment.get("has_audio")
                              and not segment.get("is_image"))
            if keep_audio:
                args += ["-map", "0:a?", "-c:a", "aac",
                         "-b:a", "192k"]
            else:
                args += ["-an"]
            args += ["-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "10", "-pix_fmt", "yuv420p",
                     str(out)]
            try:
                proc = subprocess.run(
                    args, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=600,
                    env={"PATH": os.environ.get(
                        "PATH", "/usr/bin:/bin")}, check=False)
            except FileNotFoundError:
                raise _err(
                    "engine_unavailable",
                    "ffmpeg introuvable : depth_blur (243) "
                    "refusé typé, non promouvable.") from None
            except subprocess.TimeoutExpired:
                raise _err(
                    "render_failed",
                    f"Clip {clip_id} : depth_blur timeout."
                ) from None
            if proc.returncode != 0 or not out.is_file() \
                    or out.stat().st_size == 0:
                tail = proc.stderr.decode(
                    "utf-8", "replace")[-400:]
                raise _err(
                    "render_failed",
                    f"Clip {clip_id} : depth_blur en échec "
                    f"(carte illisible ? {tail.strip()}).")
            segment["file"] = out
            segment["source_in_s"] = 0.0
            segment["source_duration_s"] = dur
            segment["is_image"] = False
            segment["has_audio"] = keep_audio
            segment["src_width"] = width
            segment["src_height"] = height
            segment["depth_blur_applied"] = True
            segment["depth_blur_sha"] = _sha256_file(depth_path)
            reports.append({
                "clip_id": clip_id, "id_matrice": 243,
                "depth_asset_id": resolved["depth_asset_id"],
                "depth_focus": focus, "depth_range": rng,
                "depth_max_sigma": sigma,
                "semantics_fr": "flou variable guidé par la "
                "carte de profondeur locale fournie (asset "
                "image du bundle, étirée au canvas) : niveaux "
                "net/sigma/2/sigma fusionnés par maskedmerge "
                "selon l'écart au focus ; aucune estimation IA "
                "de profondeur"})
            warnings.append(
                f"Flou de profondeur clip {clip_id} : carte "
                f"{resolved['depth_asset_id']}, focus={focus:g}, "
                f"sigma max={sigma:g}.")
        return reports

    def _track_segments(self, plan, width, height, fps,
                        warnings) -> list[dict]:
        """Passe tracking sujet (P2-10) avant la passe 1.

        Pour chaque clip portant un effet ``subject_track`` : suivi
        template NCC sur frames grises échantillonnées (288×288,
        coordonnées normalisées préservées), offsets de recentrage
        lissés/deadzone stockés dans le segment pour
        ``_video_effects``. Refus honnêtes : pas de seed (pas de
        modèle visage dans l'environnement), vitesse ≠ 1 ou
        velocity_curve (mapping temps source non modélisé), image
        fixe, clip trop long, sujet perdu trop souvent.
        """
        reports: list[dict] = []
        # Wave09 suivi caméra (334) : même template NCC, points
        # stockés pour le marqueur épinglé en passe 1 ; rapport
        # mesuré (confiance, déplacement) dans le résultat.
        for segment in (plan["segments"]
                        + list(plan.get("overlays") or [])):
            if segment.get("kind") != "clip":
                continue
            found_cam = [(inten, prm) for kind, inten, prm
                         in segment.get("effects") or []
                         if kind == "camera_track"]
            if not found_cam:
                continue
            if len(found_cam) > 1:
                raise _err("render_not_supported",
                           f"Clip {segment['clip_id']} : plusieurs "
                           "camera_track, ambigu au rendu.")
            _inten, params = found_cam[0]
            if segment["is_image"] or not segment["has_video"]:
                raise _err("render_not_supported",
                           f"Clip {segment['clip_id']} : "
                           "camera_track sur clip sans vidéo.")
            if float(segment["speed"]) != 1.0 or any(
                    k == "velocity_curve"
                    for k, _i, _p in segment["effects"]):
                raise _err(
                    "render_not_supported",
                    f"Clip {segment['clip_id']} : camera_track "
                    "avec vitesse ≠ 1 / velocity_curve non "
                    "modélisé, refus honnête.")
            if segment["duration_s"] > 60:
                raise _err("render_not_supported",
                           f"Clip {segment['clip_id']} : "
                           "camera_track borné à 60 s par clip.")
            seed = None
            if all(k in params for k in
                   ("seed_x", "seed_y", "seed_w", "seed_h")):
                seed = (params["seed_x"], params["seed_y"],
                        params["seed_w"], params["seed_h"])
            try:
                tracker = TemplateTracker(seed)
                points = self._track_frames(segment, tracker, fps)
                result = _result_or_refuse(points)
            except TrackingError as exc:
                raise _err(exc.code, exc.message) from None
            segment["camera_track_points"] = [
                (p.cx, p.cy) for p in result.points]
            first, last = result.points[0], result.points[-1]
            reports.append({
                "clip_id": segment["clip_id"],
                "kind": "camera_track",
                "frames": len(result.points),
                "mean_confidence": round(
                    result.mean_confidence, 3),
                "lost_ratio": round(result.lost_ratio, 3),
                "displacement_px": [
                    round((last.cx - first.cx) * width, 1),
                    round((last.cy - first.cy) * height, 1)],
                "semantics_fr": "suivi caméra par template NCC "
                                "seed explicite, marqueur "
                                "épinglé au point suivi ; "
                                "translation 2D mesurée, pas "
                                "de solve caméra 3D "
                                "(focale/rotation non "
                                "estimées)",
            })
            warnings.append(
                f"Suivi caméra clip {segment['clip_id']} : "
                + result.report_fr() + ".")
        for segment in (plan["segments"]
                        + list(plan.get("overlays") or [])):
            if segment.get("kind") != "clip":
                continue
            found = [(i, prm) for i, (kind, _inten, prm)
                     in enumerate(segment.get("effects") or [])
                     if kind == "subject_track"]
            if not found:
                continue
            if len(found) > 1:
                raise _err("render_not_supported",
                           f"Clip {segment['clip_id']} : plusieurs "
                           "subject_track, ambigu au rendu.")
            index, params = found[0]
            if segment["is_image"] or not segment["has_video"]:
                raise _err("render_not_supported",
                           f"Clip {segment['clip_id']} : "
                           "subject_track sur clip sans vidéo.")
            if float(segment["speed"]) != 1.0 or any(
                    k == "velocity_curve"
                    for k, _i, _p in segment["effects"]):
                raise _err(
                    "render_not_supported",
                    f"Clip {segment['clip_id']} : subject_track "
                    "avec vitesse ≠ 1 / velocity_curve non modélisé "
                    "(mapping temps source), refus honnête.")
            if segment["duration_s"] > 60:
                raise _err("render_not_supported",
                           f"Clip {segment['clip_id']} : "
                           "subject_track borné à 60 s par clip.")
            seed = None
            if all(k in params for k in
                   ("seed_x", "seed_y", "seed_w", "seed_h")):
                seed = (params["seed_x"], params["seed_y"],
                        params["seed_w"], params["seed_h"])
            # Zoom amont (avant subject_track dans la chaîne) :
            # le déplacement du sujet est amplifié d'autant.
            pre_zoom = 1.0
            for kind, intensity, _prm in \
                    segment["effects"][:index]:
                if kind == "zoom":
                    pre_zoom *= 1 + 0.5 * intensity
                    pre_zoom *= 1 + 0.45 * intensity / 2
            overscan = params.get("overscan", 1.18)
            try:
                tracker = TemplateTracker(
                    seed,
                    min_confidence=params.get(
                        "min_confidence", 0.75))
                points = self._track_frames(segment, tracker, fps)
                result = _result_or_refuse(points)
                offsets = recenter_offsets(
                    result, width, height,
                    int(segment["src_width"]),
                    int(segment["src_height"]),
                    overscan=overscan,
                    deadzone_px=params.get("deadzone_px", 55.0),
                    smooth_frames=int(params.get(
                        "smooth_frames", 7)),
                    pre_zoom=pre_zoom,
                    fill=any(k == "reframe_fill" for k, _i, _p
                             in segment["effects"]))
            except TrackingError as exc:
                raise _err(exc.code, exc.message) from None
            except (TypeError, ValueError):
                raise _err(
                    "invalid_bundle",
                    f"Clip {segment['clip_id']} : dimensions "
                    "source inconnues pour le tracking.")
            segment["tracking"] = {"offsets": offsets,
                                   "overscan": overscan}
            report = {
                "clip_id": segment["clip_id"],
                "frames": len(result.points),
                "mean_confidence": round(
                    result.mean_confidence, 3),
                "lost_ratio": round(result.lost_ratio, 3),
                "overscan": overscan,
                "clamped_ratio": round(
                    sum(1 for _t, ox, oy in offsets
                        if ox <= 0.5 or oy <= 0.5
                        or ox >= width * (overscan - 1) - 0.5
                        or oy >= height * (overscan - 1) - 0.5)
                    / max(1, len(offsets)), 3),
                "pre_zoom": round(pre_zoom, 3),
                "semantics_fr": "template NCC seed explicite, "
                                "deadzone ±55 px/1080, lissage "
                                "7 frames, recentrage après "
                                "zoom/shake ; aucun modèle visage "
                                "automatique dans cet "
                                "environnement",
            }
            reports.append(report)
            warnings.append(
                f"Tracking clip {segment['clip_id']} : "
                + result.report_fr() + ".")
        return reports

    def _track_frames(self, segment, tracker, fps) -> list:
        """Frames grises du clip en flux -> points de tracking."""
        import numpy as np  # local : seulement si tracking demandé
        sample_fps = min(30.0, float(fps))
        size = 288
        args = [self.ffmpeg, "-v", "error",
                "-ss", f"{segment['source_in_s']:.3f}",
                "-t", f"{segment['duration_s']:.3f}",
                "-protocol_whitelist", "file",
                "-i", str(segment["file"]),
                "-vf", f"fps={sample_fps:g},scale={size}:{size},"
                       "format=gray",
                "-f", "rawvideo", "-"]
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        try:
            proc = subprocess.Popen(
                args, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=env)
        except FileNotFoundError:
            raise _err("render_failed",
                       "ffmpeg introuvable pour le tracking.") \
                from None
        points = []
        frame_bytes = size * size
        try:
            while True:
                raw = proc.stdout.read(frame_bytes)
                if len(raw) < frame_bytes:
                    break
                frame = np.frombuffer(raw, dtype=np.uint8) \
                    .reshape(size, size)
                try:
                    points.append(tracker.update(
                        frame, len(points) / sample_fps))
                except TrackingError:
                    proc.kill()
                    raise
                if len(points) > 1800:
                    proc.kill()
                    raise _err(
                        "render_not_supported",
                        "subject_track : plus de 1800 frames "
                        "échantillonnées, clip trop long.")
            proc.wait(timeout=120)
        except TrackingError as exc:
            raise _err(exc.code, exc.message) from None
        if proc.returncode not in (0, None):
            raise _err(
                "render_failed",
                "Extraction des frames de tracking en échec "
                "(ffmpeg).")
        if not points:
            raise _err(
                "render_failed",
                "Aucune frame extraite pour le tracking du clip "
                f"{segment['clip_id']}.")
        return points

    def _render_pass1(self, ctx, plan, preset, width, height, fps,
                      crf_used, burn, work, duration_s, warnings,
                      titles=False, budget=None, watermark=False,
                      progress_base=0.05, progress_span=0.70,
                      video_name=None, audio_name="mix.wav",
                      color_depth=None, delivery=None,
                      source_is_hdr=False):
        """Passe 1 : vidéo encodée (CRF) + mix audio PCM, en un FFmpeg.
        Threads/buffers bornés par le budget mémoire (§8). Retourne
        (vidéo, audio, pic RSS mesuré)."""
        inputs: list[str] = []
        filters: list[str] = []
        input_index = 0
        # Lot36 (865) : HDR = chaîne 10 bits de bout en bout dans
        # cette passe (pas de downconvert 8 bits avant encodeur).
        pix_fmt = ("yuv420p10le"
                   if getattr(preset, "hdr_mode", "off") != "off"
                   else "yuv420p")
        fps_str = f"{fps.numerator}/{fps.denominator}"
        concat_labels: list[str] = []
        boundaries = plan.get("boundaries") or []
        xf_durations = [
            (boundaries[i]["duration_s"]
             if i < len(boundaries) and boundaries[i]
             and boundaries[i].get("xfade") else 0.0)
            for i in range(max(0, len(plan["segments"]) - 1))]

        def add_input(segment) -> int:
            nonlocal input_index
            source_dur = segment.get("source_duration_s") or (
                segment["duration_s"] * float(segment["speed"]))
            queue = (["-threads", str(budget.decoder_threads)]
                     if budget else [])
            if segment["is_image"]:
                inputs.extend([*queue, "-loop", "1", "-framerate",
                               fps_str,
                               "-t", f"{segment['duration_s']:.3f}",
                               "-protocol_whitelist", "file",
                               "-i", str(segment["file"])])
            else:
                inputs.extend([*queue, "-ss",
                               f"{segment['source_in_s']:.3f}",
                               "-t", f"{source_dur:.3f}",
                               "-protocol_whitelist", "file",
                               "-i", str(segment["file"])])
            index = input_index
            input_index += 1
            return index

        def png_sequences(segment, dur):
            """Séquences PNG transparentes du clip : shape_morph
            (339), element_3d (333), camera_track (334).
            Borné 3600 frames, refus honnête au-delà."""
            wanted = [(k, inten, prm) for k, inten, prm
                      in segment["effects"]
                      if k in ("shape_morph", "element_3d",
                               "camera_track")]
            if not wanted:
                return []
            frames = int(math.ceil(dur * float(fps))) + 1
            if frames > 3600:
                raise _err(
                    "render_not_supported",
                    f"Clip {segment['clip_id']} : overlay PNG "
                    f"borné à 3600 frames ({frames} requises à "
                    f"{float(fps):g} fps), refus honnête.")
            sequences = []
            for kind, inten, prm in wanted:
                try:
                    if kind == "shape_morph":
                        images = _shape_overlay_frames(
                            prm["shape_path_from"],
                            prm["shape_path_to"], frames, width,
                            height, fill=prm.get(
                                "shape_fill", "#FFFFFF"),
                            opacity=prm.get("shape_opacity", 1.0),
                            easing=prm.get("shape_easing",
                                           "ease_in_out"))
                    elif kind == "element_3d":
                        images = _element_3d_frames(
                            prm, frames, width, height)
                    else:  # camera_track
                        points = segment.get(
                            "camera_track_points")
                        if not points:
                            raise ValueError(
                                "camera_track sans passe tracking "
                                "(seed manquant ou clip non suivi)")
                        images = _camera_marker_frames(
                            points, frames, width, height,
                            opacity=max(0.1, inten))
                except (ValueError, RuntimeError) as exc:
                    raise _err(
                        "render_not_supported",
                        f"Clip {segment['clip_id']} : {kind} "
                        f"refusé : {exc}") from None
                sequences.append((kind, images))
            return sequences

        def apply_png_overlays(cur, segment, dur, prefix,
                               out_format):
            """Overlay chaque séquence PNG sur ``cur`` ; retourne
            le nouveau label (``cur`` inchangé sans séquence)."""
            nonlocal input_index
            for k, (kind, images) in enumerate(
                    png_sequences(segment, dur)):
                seq_dir = work / f"{prefix}_{kind}{k}"
                seq_dir.mkdir(parents=True, exist_ok=True)
                for fi, img in enumerate(images):
                    img.save(seq_dir / f"f{fi:04d}.png")
                inputs.extend([
                    "-framerate", fps_str,
                    "-protocol_whitelist", "file",
                    "-i", str(seq_dir / "f%04d.png")])
                sidx = input_index
                input_index += 1
                nxt = f"{prefix}png{k}"
                filters.append(
                    f"[{cur}][{sidx}:v]overlay=0:0:format=auto"
                    f",setsar=1,format={out_format}[{nxt}]")
                cur = nxt
            return cur

        for n, segment in enumerate(plan["segments"]):
            dur = segment["duration_s"]
            if segment["kind"] == "gap":
                filters.append(
                    f"color=c=black:s={width}x{height}:r={fps_str}"
                    f":d={dur:.3f},format={pix_fmt},setsar=1[v{n}]")
                filters.append(
                    f"anullsrc=cl=stereo:r=48000,atrim=0:{dur:.3f},"
                    f"asetpts=PTS-STARTPTS[a{n}]")
            else:
                idx = add_input(segment)
                speed = float(segment["speed"])
                if segment["has_video"] and not (
                        segment["asset"].get("kind") == "audio"):
                    velocity = next((pr for k, _i, pr in
                                     segment["effects"]
                                     if k == "velocity_curve"), None)
                    if velocity:
                        chain = [_velocity_setpts(velocity, dur)]
                    else:
                        chain = [f"setpts=(PTS-STARTPTS)/{speed:.6f}"]
                    reframe = next((pr for k, _i, pr in
                                    segment["effects"]
                                    if k == "reframe_fill"), None)
                    video_in = f"{idx}:v"
                    if reframe and reframe.get(
                            "reframe_mode") == "blur_fill":
                        filters.append(
                            f"[{idx}:v]" + ",".join(chain)
                            + f"[rf{n}in]")
                        filters.extend(_reframe_blur_graph(
                            reframe, width, height,
                            f"rf{n}in", f"rf{n}",
                            src_width=segment.get("src_width"),
                            src_height=segment.get("src_height")))
                        video_in = f"rf{n}"
                        chain = []
                    elif reframe:
                        chain += [f"scale={width}:{height}"
                                  ":force_original_aspect_ratio=increase",
                                  f"crop={width}:{height}"
                                  f":x='(iw-ow)*{reframe.get('focal_x', 0.5):.4f}'"
                                  f":y='(ih-oh)*{reframe.get('focal_y', 0.5):.4f}'"]
                    else:
                        chain += [f"scale={width}:{height}"
                                  ":force_original_aspect_ratio=decrease",
                                  f"pad={width}:{height}"
                                  ":(ow-iw)/2:(oh-ih)/2"]
                    chain += [f"fps={fps_str}", "setsar=1"]
                    if segment.get("reversed"):
                        # Lecture inversée (196) : reverse vidéo
                        # sur le span source du clip.
                        chain.append("reverse")
                    chain.extend(self._video_effects(
                        segment, width, height, fps=fps,
                        instance=f"kf{n}"))
                    chain += ["setsar=1", f"trim=duration={dur:.3f}",
                              "setpts=PTS-STARTPTS", f"format={pix_fmt}"]
                    # Overlays PNG du clip (339 shape_morph,
                    # 333 element_3d, 334 camera_track) après
                    # les effets, bornés 3600 frames.
                    filters.append(
                        f"[{video_in}]" + ",".join(chain)
                        + f"[v{n}pre]")
                    cur = apply_png_overlays(
                        f"v{n}pre", segment, dur, f"v{n}",
                        pix_fmt)
                    if cur != f"v{n}":
                        filters.append(f"[{cur}]null[v{n}]")
                else:
                    filters.append(
                        f"color=c=black:s={width}x{height}:r={fps_str}"
                        f":d={dur:.3f},format={pix_fmt},setsar=1[v{n}]")
                if segment["has_audio"] and not segment["is_image"]:
                    audio_chain = self._audio_chain(segment, dur)
                    fade_in = (xf_durations[n - 1] / 2 if n else 0.0)
                    fade_out = (xf_durations[n] / 2
                                if n < len(xf_durations) else 0.0)
                    if fade_in:
                        audio_chain.append(
                            f"afade=t=in:st=0:d={fade_in:.6f}")
                    if fade_out:
                        audio_chain.append(
                            f"afade=t=out:st={dur - fade_out:.6f}"
                            f":d={fade_out:.6f}")
                    filters.extend(self._audio_filters(
                        segment, dur, f"{idx}:a", f"a{n}",
                        audio_chain))
                else:
                    filters.append(
                        f"anullsrc=cl=stereo:r=48000,atrim=0:{dur:.3f},"
                        f"asetpts=PTS-STARTPTS[a{n}]")
            concat_labels += [f"[v{n}]", f"[a{n}]"]
        count = len(plan["segments"])
        if any(xf_durations):
            for n, segment in enumerate(plan["segments"]):
                pad_in = xf_durations[n - 1] / 2 if n else 0.0
                pad_out = (xf_durations[n] / 2
                           if n < len(xf_durations) else 0.0)
                chain = []
                if pad_in or pad_out:
                    tpad = []
                    if pad_in:
                        tpad.append("start_mode=clone"
                                    f":start_duration={pad_in:.6f}")
                    if pad_out:
                        tpad.append("stop_mode=clone"
                                    f":stop_duration={pad_out:.6f}")
                    chain.append("tpad=" + ":".join(tpad))
                chain += ["setpts=PTS-STARTPTS", f"fps={fps_str}",
                          "settb=AVTB", f"format={pix_fmt}", "setsar=1"]
                filters.append(f"[v{n}]" + ",".join(chain) + f"[vx{n}]")
            acc_label = "[vx0]"
            acc_len = (plan["segments"][0]["duration_s"]
                       + xf_durations[0] / 2)
            for i, xf_dur in enumerate(xf_durations):
                next_len = (xf_dur / 2
                            + plan["segments"][i + 1]["duration_s"]
                            + (xf_durations[i + 1] / 2
                               if i + 1 < len(xf_durations) else 0.0))
                if xf_dur and boundaries[i].get("kind") \
                        == "dip_to_color":
                    # Deux demi-fondus via source couleur unie :
                    # acc -> couleur sur [cut-D/2, cut], couleur ->
                    # suivant sur [cut, cut+D/2]. La source couleur
                    # dure D (de l'offset du 1er xfade) : la sortie
                    # intermédiaire garde la longueur acc_len, puis
                    # le 2e xfade consomme la couleur pure restante.
                    hex_color = boundaries[i]["color"][1:]
                    half = xf_dur / 2
                    filters.append(
                        f"color=c=0x{hex_color}:s={width}x{height}"
                        f":r={fps_str}:d={xf_dur:.6f},format={pix_fmt}"
                        f",setsar=1,settb=AVTB[dipcol{i}]")
                    filters.append(
                        f"{acc_label}[dipcol{i}]xfade=transition=fade"
                        f":duration={half:.6f}"
                        f":offset={acc_len - xf_dur:.6f}"
                        f",settb=AVTB,format={pix_fmt}[dip{i}]")
                    filters.append(
                        f"[dip{i}][vx{i + 1}]xfade=transition=fade"
                        f":duration={half:.6f}"
                        f":offset={acc_len - half:.6f}"
                        f",settb=AVTB,format={pix_fmt}[xf{i + 1}]")
                    acc_len += next_len - xf_dur
                elif xf_dur:
                    filters.append(
                        f"{acc_label}[vx{i + 1}]xfade=transition="
                        f"{boundaries[i]['xfade']}"
                        f":duration={xf_dur:.6f}"
                        f":offset={acc_len - xf_dur:.6f}"
                        f",settb=AVTB,format={pix_fmt}[xf{i + 1}]")
                    acc_len += next_len - xf_dur
                else:
                    filters.append(
                        f"{acc_label}[vx{i + 1}]"
                        f"concat=n=2:v=1:a=0,settb=AVTB,format={pix_fmt}"
                        f"[xf{i + 1}]")
                    acc_len += next_len
                acc_label = f"[xf{i + 1}]"
            filters.append(
                f"{acc_label}trim=duration={duration_s:.6f},"
                "setpts=PTS-STARTPTS[vcat]")
            filters.append(
                "".join(f"[a{n}]" for n in range(count))
                + f"concat=n={count}:v=0:a=1[abase]")
        else:
            filters.append("".join(concat_labels)
                           + f"concat=n={count}:v=1:a=1[vcat][abase]")
        video_label = "[vcat]"
        # ---- Wave09 compositing multi-pistes (321/328/329) ----
        # Calques V2+ composités sur la base, précompositions
        # aplaties/imbriquées (322/323), fusion layer_blend.
        overlays = list(plan.get("overlays") or [])
        if overlays:
            layer_counter = [0]

            def layer_stream(segment):
                """Flux RGBA pleine durée du calque (transparent
                hors de sa fenêtre), effets alpha appliqués."""
                layer_counter[0] += 1
                tag = f"lay{layer_counter[0]}"
                dur = segment["duration_s"]
                idx = add_input(segment)
                speed = float(segment["speed"])
                chain = [f"setpts=(PTS-STARTPTS)/{speed:.6f}",
                         f"scale={width}:{height}"
                         ":force_original_aspect_ratio=decrease",
                         "format=rgba",
                         f"pad={width}:{height}"
                         ":(ow-iw)/2:(oh-ih)/2:color=black@0",
                         f"fps={fps_str}", "setsar=1"]
                chain.extend(self._video_effects(
                    segment, width, height, fps=fps,
                    instance=tag, overlay=True))
                chain += ["setsar=1", "format=rgba",
                          f"trim=duration={dur:.3f}",
                          "setpts=PTS-STARTPTS"]
                filters.append(
                    f"[{idx}:v]" + ",".join(chain) + f"[{tag}pre]")
                cur = apply_png_overlays(
                    f"{tag}pre", segment, dur, tag, "rgba")
                # Pleine durée : canvas transparent + overlay
                # décalé au start du clip.
                start = segment["start_s"]
                filters.append(
                    f"[{cur}]setpts=PTS-STARTPTS"
                    f"+{start:.3f}/TB[{tag}t]")
                filters.append(
                    f"color=c=black@0:s={width}x{height}"
                    f":r={fps_str}:d={duration_s:.3f}"
                    f",format=rgba,setsar=1[{tag}canvas]")
                filters.append(
                    f"[{tag}canvas][{tag}t]overlay=0:0"
                    f":eof_action=pass,format=rgba[{tag}]")
                return tag

            def composite_onto(base_label, layer_label, segment,
                               out_label):
                """Overlay normal ou fusion layer_blend (329)."""
                blend = next(
                    (prm for k, _i, prm in segment["effects"]
                     if k == "layer_blend"), None) \
                    if segment else None
                if blend and blend.get("blend_mode") != "normal":
                    start = segment["start_s"]
                    end = start + segment["duration_s"]
                    # Blend en RGB : en YUV, screen/multiply sur
                    # les plans chroma donne une couleur fausse.
                    filters.append(
                        f"[{layer_label}]format=rgb24"
                        f"[{out_label}top]")
                    filters.append(
                        f"{base_label}format=rgb24"
                        f"[{out_label}bottom]")
                    filters.append(
                        f"[{out_label}top][{out_label}bottom]"
                        f"blend=all_mode={blend['blend_mode']}"
                        f":all_opacity="
                        f"{blend.get('blend_opacity', 1.0):.4f}"
                        f":enable='between(t,{start:.3f},"
                        f"{end:.3f})',"
                        # Retour RGB full -> YUV limited bt709
                        # explicite : format=yuv420p seul produit
                        # une matrice/range incohérente relue
                        # fausse (pixel magenta mesuré).
                        "scale=in_range=full:out_range=limited"
                        ":out_color_matrix=bt709,format=yuv420p"
                        f"[{out_label}]")
                else:
                    if blend:  # normal + blend_opacity = alpha
                        filters.append(
                            f"[{layer_label}]format=rgba,"
                            "colorchannelmixer=aa="
                            f"{blend.get('blend_opacity', 1.0):.4f}"
                            f"[{out_label}top]")
                        layer_label = f"{out_label}top"
                    filters.append(
                        f"{base_label}[{layer_label}]overlay=0:0"
                        f":eof_action=pass,format=yuv420p"
                        f"[{out_label}]")
                return f"[{out_label}]"

            groups = _precomp_groups(overlays)

            def group_stream(gid):
                """Groupe aplati RGBA pleine durée (322), enfants
                imbriqués récursifs (323), group_opacity du
                premier effet precompose membre appliquée au
                résultat aplati."""
                group = groups[gid]
                layer_counter[0] += 1
                tag = f"grp{layer_counter[0]}"
                filters.append(
                    f"color=c=black@0:s={width}x{height}"
                    f":r={fps_str}:d={duration_s:.3f}"
                    f",format=rgba,setsar=1[{tag}canvas]")
                cur = f"[{tag}canvas]"
                items = []
                for member in group["members"]:
                    items.append((
                        _track_order_key(member["track"]),
                        member["start_s"], "clip", member))
                for child in group["children"]:
                    child_members = groups[child]["members"]
                    items.append((
                        min(_track_order_key(m["track"])
                            for m in child_members),
                        min(m["start_s"] for m in child_members),
                        "group", child))
                items.sort(key=lambda item: (item[0], item[1]))
                for j, (_ord, _start, kind_item, item) in \
                        enumerate(items):
                    if kind_item == "clip":
                        label = layer_stream(item)
                        segment = item
                    else:
                        label = group_stream(item)
                        segment = None
                    # Dans un groupe, le fond est transparent :
                    # overlay RGBA (pas de conversion yuv420p
                    # qui perdrait l'alpha du groupe).
                    out = f"{tag}step{j}"
                    blend = next(
                        (prm for k, _i, prm
                         in segment["effects"]
                         if k == "layer_blend"), None) \
                        if segment else None
                    if blend and blend.get(
                            "blend_mode") != "normal":
                        warnings.append(
                            f"Clip {segment['clip_id']} : "
                            "layer_blend dans une précomposition "
                            "appliqué en overlay normal (fond "
                            "transparent du groupe).")
                    if blend:
                        filters.append(
                            f"[{label}]format=rgba,"
                            "colorchannelmixer=aa="
                            f"{blend.get('blend_opacity', 1.0):.4f}"
                            f"[{out}top]")
                        label = f"{out}top"
                    filters.append(
                        f"{cur}[{label}]overlay=0:0"
                        f":eof_action=pass,format=rgba[{out}]")
                    cur = f"[{out}]"
                opacity = next(
                    (prm.get("group_opacity", 1.0)
                     for m in group["members"]
                     for k, _i, prm in m["effects"]
                     if k == "precompose"), None)
                if opacity is not None and opacity < 1.0:
                    filters.append(
                        f"{cur}format=rgba,colorchannelmixer="
                        f"aa={opacity:.4f}[{tag}]")
                else:
                    filters.append(f"{cur}format=rgba[{tag}]")
                return tag

            top_items = []
            for segment in overlays:
                if not segment.get("precomp_id"):
                    top_items.append((
                        _track_order_key(segment["track"]),
                        segment["start_s"], "clip", segment))
            for gid, group in groups.items():
                if group["parent"] is None:
                    top_items.append((
                        min(_track_order_key(m["track"])
                            for m in group["members"]),
                        min(m["start_s"]
                            for m in group["members"]),
                        "group", gid))
            top_items.sort(key=lambda item: (item[0], item[1]))
            for j, (_ord, _start, kind_item, item) in \
                    enumerate(top_items):
                if kind_item == "clip":
                    label = layer_stream(item)
                    segment = item
                else:
                    label = group_stream(item)
                    segment = None
                video_label = composite_onto(
                    video_label, label, segment, f"vcomp{j}")
            warnings.append(
                f"Compositing multi-pistes : {len(overlays)} "
                f"calque(s) sur la base {plan.get('base_track')}"
                + (f", précompositions "
                   f"{plan.get('precomp_groups')}"
                   if plan.get("precomp_groups") else "")
                + ".")
        if burn:
            filters.append(
                f"{video_label}subtitles={burn}:charenc=UTF-8"
                "[vcap]")
            video_label = "[vcap]"
        if titles:
            filters.append(f"{video_label}ass=titles.ass[vout]")
            video_label = "[vout]"
        if delivery and delivery["kind"] != "international":
            filters.append(
                f"{video_label}"
                + _delivery_video_filter(
                    delivery, source_is_hdr=source_is_hdr)
                + "[vdel]")
            video_label = "[vdel]"
        if watermark:
            filters.append(
                f"{video_label}ass=watermark.ass[vwm]")
            video_label = "[vwm]"
        audio_label = "[abase]"
        # Audio des calques overlay mixé comme les pistes audio.
        extras = list(plan["audio_extras"]) + [
            segment for segment in overlays
            if segment["has_audio"] and not segment["is_image"]]
        if extras:
            labels = ["[abase]"]
            for m, segment in enumerate(extras):
                if not segment["has_audio"]:
                    warnings.append(
                        f"Clip audio {segment['clip_id']} sans piste "
                        "audio : ignoré dans le mix.")
                    continue
                idx = add_input(segment)
                delay_ms = int(round(segment["start_s"] * 1000))
                chain = self._audio_chain(segment,
                                          segment["duration_s"])
                chain += [f"adelay={delay_ms}|{delay_ms}",
                          "apad", f"atrim=0:{duration_s:.3f}",
                          "asetpts=PTS-STARTPTS"]
                filters.extend(self._audio_filters(
                    segment, segment["duration_s"], f"{idx}:a",
                    f"ax{m}", chain))
                labels.append(f"[ax{m}]")
            if len(labels) > 1:
                filters.append(
                    "".join(labels)
                    + f"amix=inputs={len(labels)}:duration=first"
                      ":normalize=0,alimiter=limit=0.95[aout]")
                audio_label = "[aout]"
        video_tmp = work / (video_name or f"video.{preset.container}")
        audio_tmp = work / audio_name
        thread_args = (["-filter_threads", str(budget.filter_threads),
                        "-filter_complex_threads",
                        str(budget.filter_threads)] if budget else [])
        head = [*inputs, *thread_args, "-filter_complex",
                ";".join(filters), "-map", video_label]
        if budget:
            head += ["-threads", str(budget.threads),
                     "-max_muxing_queue_size",
                     str(budget.max_muxing_queue_size)]
        # Vague 14 : passes=2 (cbr+h264 validé au preset) = vrai
        # deux passes x264 : passe 1 vidéo seule vers null avec
        # passlog confiné au dossier de travail, passe 2 normale.
        two_pass = getattr(preset, "passes", 1) == 2
        passlog = work / "x264-passlog"

        def build(pass_number):
            encoder = (_delivery_encoder_args(delivery)
                       if delivery
                       and delivery["kind"] != "international"
                       else self._video_encoder_args(
                           preset, crf_used, fps, budget, width,
                           height, pass_number=pass_number,
                           passlog=passlog if pass_number else None,
                           color_depth=color_depth))
            args = [*head, *encoder]
            if pass_number == 1:
                # Audio mappé vers un WAV jetable : le graphe
                # filter_complex produit les deux labels, un
                # label non connecté fait échouer FFmpeg.
                args += ["-r", fps_str, "-an", "-f", "null",
                         str(work / "x264-pass1.null"),
                         "-map", audio_label, "-vn",
                         "-c:a", "pcm_s16le", "-ar", "48000",
                         "-ac", "2", str(work / "x264-pass1.wav")]
            else:
                args += ["-r", fps_str, "-an", str(video_tmp),
                         "-map", audio_label, "-vn",
                         "-c:a", "pcm_s16le",
                         "-ar", "48000", "-ac", "2", str(audio_tmp)]
            return args

        timeout = min(7200.0, max(300.0, 120 + duration_s * 30))
        try:
            peak_rss = 0
            if two_pass:
                peak_rss = self._run_ffmpeg(
                    build(1), work=work, duration_s=duration_s,
                    timeout=timeout,
                    cancelled=lambda: ctx.cancelled,
                    on_progress=lambda f: ctx.progress(
                        progress_base + progress_span * 0.5 * f,
                        "Encodage x264 passe 1/2 (analyse)…"),
                    watch=())
            peak_rss = max(peak_rss, self._run_ffmpeg(
                build(2 if two_pass else None), work=work,
                duration_s=duration_s, timeout=timeout,
                cancelled=lambda: ctx.cancelled,
                on_progress=lambda f: ctx.progress(
                    progress_base + progress_span * (
                        0.5 + 0.5 * f if two_pass else f),
                    "Encodage x264 passe 2/2 + mix audio…"
                    if two_pass else "Rendu vidéo + mix audio…"),
                watch=(video_tmp, audio_tmp)))
        except JobError as exc:
            if not burn or getattr(exc, "failure", {}).get(
                    "cause") == "oom_killed":
                raise
            warnings.append(
                "Sous-titres non incrustés (filtre subtitles en échec) "
                ": sidecar SRT fourni à la place.")
            return self._render_pass1(
                ctx, plan, preset, width, height, fps, crf_used,
                False, work, duration_s, warnings, titles=titles,
                budget=budget, progress_base=progress_base,
                progress_span=progress_span, video_name=video_name,
                audio_name=audio_name, color_depth=color_depth,
                delivery=delivery, source_is_hdr=source_is_hdr)
        return video_tmp, audio_tmp, peak_rss

    @staticmethod
    def _render_fingerprint(clean, preset, width, height, fps,
                            crf_used, plan) -> str:
        """Empreinte du contenu rendu (hors budget : changer le
        plafond ne doit pas invalider les segments checkpointés)."""
        def seg_sig(seg):
            if seg["kind"] == "gap":
                return ["gap", round(seg["duration_s"], 6)]
            asset = seg.get("asset") or {}

            def val(b):
                # Masque 357 : valeur objet (champs triés) ; couleur
                # 356 : tuple (R, G, B) ; numérique sinon. Changer
                # la valeur invalide le checkpoint, comme changer
                # la courbe (interpolation incluse ci-dessous).
                if isinstance(b, dict):
                    return sorted(
                        (f, round(x, 6) if isinstance(x, float) else x)
                        for f, x in b.items())
                if isinstance(b, tuple):
                    return [round(x, 6) if isinstance(x, float) else x
                            for x in b]
                return round(b, 6)
            return [
                seg.get("clip_id"), asset.get("id"),
                asset.get("sha256"),
                round(seg["start_s"], 6),
                round(seg["duration_s"], 6),
                round(seg["source_in_s"], 6), str(seg["speed"]),
                seg["gain_db"], seg.get("track"),
                seg.get("precomp_id"),
                seg.get("precomp_parent_id"),
                seg["gain_db"], bool(seg.get("reversed")),
                seg.get("depth_blur_sha"),
                [[k, i, sorted(pr.items())]
                 for k, i, pr in seg["effects"]],
                {k: [[round(a, 6), val(b), kind]
                     for a, b, kind in v]
                 for k, v in sorted(
                     (seg.get("keyframes") or {}).items())},
            ]
        payload = {
            "project_id": clean["project_id"],
            "revision": clean["expected_revision"],
            "preset_id": preset.id, "width": width, "height": height,
            "fps": [fps.numerator, fps.denominator], "crf": crf_used,
            "bitrate_mode": getattr(preset, "bitrate_mode", "vbr"),
            "passes": getattr(preset, "passes", 1),
            "video_bitrate_mbps": preset.video_bitrate_mbps,
            "video_codec": preset.video_codec,
            "audio_codec": preset.audio_codec,
            "color_depth": clean.get("color_depth"),
            "ranges": clean.get("ranges"),
            "delivery": clean.get("delivery"),
            "encoder_preference": clean.get("encoder_preference"),
            "segments": [seg_sig(sg) for sg in plan["segments"]],
            "overlays": [seg_sig(sg)
                         for sg in plan.get("overlays") or []],
            "audio_extras": [seg_sig(sg)
                             for sg in plan["audio_extras"]],
            "subtitle_mode": clean.get("subtitle_mode"),
            "watermark_text": clean.get("watermark_text"),
            "range": clean.get("range"),
            "audio_only": clean.get("audio_only"),
            "audio_format": clean.get("audio_format"),
            "boundaries": [
                [b.get("xfade"),
                 round(b.get("duration_s") or 0, 6),
                 b.get("color")] if b else None
                for b in (plan.get("boundaries") or [])],
        }
        return hashlib.sha256(json.dumps(
            payload, sort_keys=True, ensure_ascii=False,
            default=str).encode("utf-8")).hexdigest()

    @staticmethod
    def _load_manifest(checkpoint_dir, fingerprint):
        path = checkpoint_dir / "manifest.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"fingerprint": fingerprint, "failures": 0,
                    "segments": {}, "corrupt": True}
        if not isinstance(data, dict) \
                or data.get("fingerprint") != fingerprint:
            return None
        data.setdefault("segments", {})
        data.setdefault("failures", 0)
        return data

    @staticmethod
    def _save_manifest(checkpoint_dir, manifest) -> None:
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            checkpoint_dir / "manifest.json",
            (json.dumps(manifest, ensure_ascii=False, indent=2)
             + "\n").encode("utf-8"))

    def _record_render_failure(self, exports_dir, render_id, clean,
                               budget, estimate, segments_report,
                               checkpoint_dir, fingerprint, manifest,
                               exc) -> None:
        """Rapport d'échec durable : cause + reprise, jamais silencieux.
        Le checkpoint est conservé ; relancer les mêmes paramètres
        réutilise les segments et resserre le budget."""
        try:
            if isinstance(exc, JobCancelled):
                failure = {
                    "cause": "cancelled",
                    "cause_fr": "Rendu annulé par l'utilisateur.",
                    "resume_fr": "Relancer le même rendu : les "
                                 "segments checkpointés sont "
                                 "réutilisés."}
                code = "cancelled"
            else:
                failure = getattr(exc, "failure", None) or {
                    "cause": "render_error",
                    "cause_fr": str(getattr(exc, "message", exc)),
                    "resume_fr": "Relancer le même rendu : reprise "
                                 "sur les segments checkpointés, "
                                 "budget resserré."}
                code = getattr(exc, "code", "render_failed")
            # Relire le manifeste disque : _render_segmented a pu
            # checkpointé des segments dans son propre objet ; ne
            # jamais écraser ces entrées avec un manifeste vide.
            manifest = self._load_manifest(
                checkpoint_dir, fingerprint) or manifest or {
                    "fingerprint": fingerprint, "failures": 0,
                    "segments": {}}
            manifest["failures"] = int(
                manifest.get("failures", 0)) + 1
            manifest["last_failure"] = {"render_id": render_id,
                                        "code": code}
            self._save_manifest(checkpoint_dir, manifest)
            done = max(
                len(manifest.get("segments") or {}),
                int(segments_report.get("rendered", 0))
                + int(segments_report.get(
                    "reused_from_checkpoint", 0)))
            report = {
                "render_id": render_id,
                "project_id": clean.get("project_id"),
                "preset_id": clean.get("preset_id"),
                "status": "failed", "error_code": code,
                **failure,
                "ffmpeg_returncode": getattr(
                    exc, "ffmpeg_returncode", None),
                "peak_rss_mb_measured": (
                    round(getattr(exc, "peak_rss_bytes", 0) / 1048576, 1)
                    if getattr(exc, "peak_rss_bytes", 0) else None),
                "memory_budget": budget.public() if budget else None,
                "estimate": estimate,
                "segments": segments_report,
                "checkpoint": {
                    "kept": True,
                    "fingerprint": fingerprint[:16],
                    "segments_done": done,
                    "segments_total": segments_report.get("total"),
                    "failures_so_far": manifest["failures"],
                    "next_attempt_fr": "budget resserré et segments "
                                       "réduits automatiquement à "
                                       "la relance"},
                "artifact_published": False,
            }
            _atomic_write(
                exports_dir / f"{render_id}.failure.json",
                (json.dumps(report, ensure_ascii=False, indent=2)
                 + "\n").encode("utf-8"))
        except Exception:
            pass  # le rapport ne doit jamais masquer l'erreur d'origine

    @staticmethod
    def _chunk_ranges(plan, budget, warnings, report):
        """Groupes de segments tenant dans le budget. Une frontière
        xfade n'est coupée qu'en dernier recours, et alors la
        transition dégradée en coupe franche est dite (jamais muette)."""
        segments = plan["segments"]
        boundaries = plan.get("boundaries") or []
        ranges = []
        start = 0
        while start < len(segments):
            end = start
            dur = 0.0
            while end < len(segments):
                dur += segments[end]["duration_s"]
                end += 1
                if end - start >= budget.segment_clips \
                        or dur >= budget.segment_max_s:
                    break
            ranges.append((start, end))
            if end < len(segments):
                boundary = (boundaries[end - 1]
                            if end - 1 < len(boundaries) else None)
                if boundary and boundary.get("xfade"):
                    trans_id = boundary.get("id")
                    report.setdefault(
                        "degraded_transitions", []).append(trans_id)
                    warnings.append(
                        f"Transition {trans_id} dégradée en coupe "
                        "franche : frontière de segment checkpoint "
                        "(budget mémoire), xfade non rendable entre "
                        "deux segments.")
            start = end
        return ranges

    def _render_segmented(self, ctx, plan, preset, width, height, fps,
                          crf_used, burn, titles, work, duration_s,
                          warnings, budget, checkpoint_dir,
                          fingerprint, manifest, report,
                          color_depth=None, watermark=False):
        """Rendu par segments checkpointés + assemblage (§8).

        Chaque segment est un FFmpeg borné (peu d'entrées ouvertes) ;
        son résultat est fsync+renommé dans le checkpoint et inscrit
        au manifeste avant de passer au suivant. Un OOM ne perd que
        le segment en cours. Captions/titres/pistes audio extra sont
        appliqués à l'assemblage (une seule entrée vidéo : mémoire
        bornée), au prix d'un ré-encodage dit en warning."""
        manifest = manifest or {"fingerprint": fingerprint,
                                "failures": 0, "segments": {}}
        # Plages figées au premier essai : resserrer le budget à la
        # reprise (threads/lookahead) ne doit pas changer le
        # découpage, sinon les segments checkpointés (clip_ids
        # différents) deviennent inutilisables — exactement la
        # perte §8 à éviter.
        stored = manifest.get("ranges")
        if (isinstance(stored, list) and stored
                and all(isinstance(r, list) and len(r) == 2
                        for r in stored)
                and stored[0][0] == 0
                and stored[-1][1] == len(plan["segments"])
                and all(stored[i][1] == stored[i + 1][0]
                        for i in range(len(stored) - 1))):
            ranges = [(int(a), int(b)) for a, b in stored]
        else:
            ranges = self._chunk_ranges(plan, budget, warnings,
                                        report)
            manifest["ranges"] = [[a, b] for a, b in ranges]
        report["total"] = len(ranges)
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self._save_manifest(checkpoint_dir, manifest)
        chunks = []
        peak_rss = 0
        for index, (start, end) in enumerate(ranges):
            if hasattr(ctx, "check_cancelled"):
                ctx.check_cancelled()
            clip_ids = [plan["segments"][i].get("clip_id")
                        for i in range(start, end)]
            chunk_dur = sum(plan["segments"][i]["duration_s"]
                            for i in range(start, end))
            video_name = f"seg-{index:04d}.{preset.container}"
            audio_name = f"seg-{index:04d}.wav"
            video_path = checkpoint_dir / video_name
            audio_path = checkpoint_dir / audio_name
            # Reprise après resserrement du budget : les frontières
            # de chunks peuvent bouger, retrouver le segment par ses
            # clip_ids exacts (pas seulement par index).
            entry = next(
                (e for e in (manifest.get("segments") or {}).values()
                 if isinstance(e, dict)
                 and e.get("clip_ids") == clip_ids), None)
            if entry and entry.get("video_name"):
                video_path = checkpoint_dir / entry["video_name"]
                audio_path = checkpoint_dir / entry["audio_name"]
            reused = bool(
                entry and entry.get("clip_ids") == clip_ids
                and video_path.is_file() and audio_path.is_file()
                and _sha256_file(video_path)
                == entry.get("video_sha256")
                and _sha256_file(audio_path)
                == entry.get("audio_sha256"))
            if reused:
                report["reused_from_checkpoint"] += 1
                ctx.progress(
                    0.05 + 0.65 * (index + 1) / len(ranges),
                    f"Segment {index + 1}/{len(ranges)} réutilisé "
                    "du checkpoint (hash vérifié).")
            else:
                sub_boundaries = (
                    (plan.get("boundaries") or [])
                    [start:end - 1])
                first = next(
                    (plan["segments"][i] for i in range(start, end)
                     if plan["segments"][i].get("file")), None)
                sub_plan = {
                    "segments": plan["segments"][start:end],
                    "audio_extras": [],
                    "duration_s": chunk_dur,
                    "boundaries": sub_boundaries,
                    "transitions": [],
                    "first_video_file": (
                        str(first["file"]) if first else None),
                }
                tmp_video = f".seg-{index:04d}.tmp.{preset.container}"
                _v, _a, peak = self._render_pass1(
                    ctx, sub_plan, preset, width, height, fps,
                    crf_used, False, work, chunk_dur, warnings,
                    titles=False, budget=budget,
                    progress_base=0.05 + 0.65 * index / len(ranges),
                    progress_span=0.65 / len(ranges),
                    video_name=tmp_video,
                    audio_name=f".seg-{index:04d}.tmp.wav",
                    color_depth=color_depth)
                peak_rss = max(peak_rss, peak)
                os.replace(work / tmp_video, video_path)
                os.replace(work / f".seg-{index:04d}.tmp.wav",
                           audio_path)
                manifest.setdefault("segments", {})[str(index)] = {
                    "clip_ids": clip_ids,
                    "video_name": video_name,
                    "audio_name": audio_name,
                    "duration_s": round(chunk_dur, 6),
                    "video_sha256": _sha256_file(video_path),
                    "audio_sha256": _sha256_file(audio_path),
                    "video_bytes": video_path.stat().st_size,
                }
                self._save_manifest(checkpoint_dir, manifest)
                report["rendered"] += 1
            chunks.append((video_path, audio_path, chunk_dur))
        ctx.progress(0.72, "Assemblage des segments checkpointés…")
        video_tmp, audio_tmp, peak = self._assemble_segmented(
            ctx, plan, preset, width, height, fps, crf_used, burn,
            titles, work, duration_s, warnings, budget, chunks,
            color_depth=color_depth, watermark=watermark)
        return video_tmp, audio_tmp, max(peak_rss, peak)

    def _assemble_segmented(self, ctx, plan, preset, width, height,
                            fps, crf_used, burn, titles, work,
                            duration_s, warnings, budget, chunks,
                           color_depth=None, watermark=False):
        def concat_copy(paths, out_name, audio=False):
            list_file = work / f"{out_name}.txt"
            list_file.write_text(
                "".join(f"file '{str(p).replace(chr(39), chr(39)+chr(92)+chr(39)+chr(39))}'\n"
                        for p in paths), encoding="utf-8")
            args = ["-f", "concat", "-safe", "0",
                    "-protocol_whitelist", "file",
                    "-i", str(list_file), "-c", "copy",
                    str(work / out_name)]
            return self._run_ffmpeg(
                args, work=work, duration_s=duration_s, timeout=1800,
                cancelled=lambda: ctx.cancelled,
                on_progress=lambda f: None,
                watch=(work / out_name,))
        joined_video_name = f"joined.{preset.container}"
        peak = concat_copy([c[0] for c in chunks], joined_video_name)
        peak_a = concat_copy([c[1] for c in chunks], "joined.wav",
                             audio=True)
        peak = max(peak, peak_a)
        joined_video = work / joined_video_name
        joined_audio = work / "joined.wav"
        extras = [seg for seg in plan["audio_extras"]
                  if seg["has_audio"]]
        for seg in plan["audio_extras"]:
            if not seg["has_audio"]:
                warnings.append(
                    f"Clip audio {seg['clip_id']} sans piste audio : "
                    "ignoré dans le mix.")
        if not burn and not titles and not watermark and not extras:
            return joined_video, joined_audio, peak
        if burn or titles or watermark:
            warnings.append(
                "Mode segments : sous-titres/titres incrustés à "
                "l'assemblage, vidéo ré-encodée une fois de plus "
                "(qualité CRF identique, temps supplémentaire).")
        queue = ["-threads", str(budget.decoder_threads)]
        inputs = [*queue, "-protocol_whitelist", "file",
                  "-i", str(joined_video),
                  *queue, "-protocol_whitelist", "file",
                  "-i", str(joined_audio)]
        filters, labels = [], ["[1:a]"]
        input_index = 2
        for m, seg in enumerate(extras):
            source_dur = seg.get("source_duration_s") or (
                seg["duration_s"] * float(seg["speed"]))
            inputs += [*queue, "-ss", f"{seg['source_in_s']:.3f}",
                       "-t", f"{source_dur:.3f}",
                       "-protocol_whitelist", "file",
                       "-i", str(seg["file"])]
            delay_ms = int(round(seg["start_s"] * 1000))
            chain = self._audio_chain(seg, seg["duration_s"])
            chain += [f"adelay={delay_ms}|{delay_ms}", "apad",
                      f"atrim=0:{duration_s:.3f}",
                      "asetpts=PTS-STARTPTS"]
            filters.extend(self._audio_filters(
                seg, seg["duration_s"], f"{input_index}:a",
                f"ax{m}", chain))
            labels.append(f"[ax{m}]")
            input_index += 1
        # Deux formes distinctes, ne pas confondre (bug FFmpeg 234) :
        # dans filter_complex, l'entrée se référence "[0:v]" ; le
        # -map d'un flux d'entrée prend "0:v" sans crochets (les
        # crochets -map ne valent que pour les labels produits par
        # le graphe). Réutiliser "0:v" dans le filtre titres donnait
        # "0:vass=titles.ass…" invalide dès que les titres étaient
        # assemblés sans captions brûlées (le label "[vcap]" des
        # captions masquait le bug, et le repli sans captions après
        # échec subtitles retombait dessus).
        video_filter_label = "[0:v]"
        if burn:
            filters.append(f"[0:v]subtitles={burn}:charenc=UTF-8"
                           "[vcap]")
            video_filter_label = "[vcap]"
        if titles:
            filters.append(
                f"{video_filter_label}ass=titles.ass[vout]")
            video_filter_label = "[vout]"
        if watermark:
            filters.append(
                f"{video_filter_label}ass=watermark.ass[vwm]")
            video_filter_label = "[vwm]"
        video_label = (video_filter_label
                       if burn or titles or watermark else "0:v")
        audio_label = "1:a"
        if len(labels) > 1:
            filters.append(
                "".join(labels)
                + f"amix=inputs={len(labels)}:duration=first"
                  ":normalize=0,alimiter=limit=0.95[aout]")
            audio_label = "[aout]"
        video_tmp = work / f"video.{preset.container}"
        audio_tmp = work / "mix.wav"
        head = [*inputs, "-filter_threads",
                str(budget.filter_threads),
                "-filter_complex_threads", str(budget.filter_threads)]
        if filters:
            head += ["-filter_complex", ";".join(filters)]
        head += ["-map", video_label, "-threads",
                 str(budget.threads),
                 "-max_muxing_queue_size",
                 str(budget.max_muxing_queue_size)]
        fps_str = f"{fps.numerator}/{fps.denominator}"
        # Ré-encodage d'assemblage (burn/titres) en passes=2 :
        # même deux passes x264 réel que la passe principale ;
        # en copie de flux, les segments sont déjà deux-passes.
        reencode = bool(burn or titles or watermark)
        two_pass = reencode and getattr(preset, "passes", 1) == 2
        passlog = work / "x264-passlog-assemble"

        def build(pass_number):
            args = list(head)
            if not reencode:
                args += ["-c:v", "copy"]
            else:
                args += self._video_encoder_args(
                    preset, crf_used, fps, budget, width, height,
                    pass_number=pass_number,
                    passlog=passlog if pass_number else None,
                    color_depth=color_depth)
            if pass_number == 1:
                args += ["-r", fps_str, "-an", "-f", "null",
                         str(work / "x264-pass1-assemble.null"),
                         "-map", audio_label, "-vn",
                         "-c:a", "pcm_s16le", "-ar", "48000",
                         "-ac", "2",
                         str(work / "x264-pass1-assemble.wav")]
            else:
                args += ["-r", fps_str, "-an", str(video_tmp),
                         "-map", audio_label, "-vn",
                         "-c:a", "pcm_s16le",
                         "-ar", "48000", "-ac", "2",
                         str(audio_tmp)]
            return args

        try:
            if two_pass:
                peak = max(peak, self._run_ffmpeg(
                    build(1), work=work, duration_s=duration_s,
                    timeout=1800,
                    cancelled=lambda: ctx.cancelled,
                    on_progress=lambda f: ctx.progress(
                        0.72 + 0.025 * f,
                        "Assemblage x264 passe 1/2…"),
                    watch=()))
            peak = max(peak, self._run_ffmpeg(
                build(2 if two_pass else None), work=work,
                duration_s=duration_s, timeout=1800,
                cancelled=lambda: ctx.cancelled,
                on_progress=lambda f: ctx.progress(
                    0.72 + 0.05 * f, "Assemblage des segments…"),
                watch=(video_tmp, audio_tmp)))
        except JobError as exc:
            if not burn or getattr(exc, "failure", {}).get(
                    "cause") == "oom_killed":
                raise
            warnings.append(
                "Sous-titres non incrustés (filtre subtitles en échec) "
                ": sidecar SRT fourni à la place.")
            return self._assemble_segmented(
                ctx, plan, preset, width, height, fps, crf_used,
                False, titles, work, duration_s, warnings, budget,
                chunks, color_depth=color_depth)
        return video_tmp, audio_tmp, peak

    @classmethod
    def _video_encoder_args(cls, preset, crf_used, fps, budget,
                            width, height, pass_number=None,
                            passlog=None,
                            color_depth=None) -> list[str]:
        """Arguments encodeur vidéo fermés par codec du preset.

        vbr (défaut) : h264 = historique (CRF + plafond VBV) ;
        prores_422_hq = intra ; vp9/vp8 (vague 13, WebM) = libvpx
        au débit plafond du preset, deadline good/cpu-used 4.
        cbr (vague 14) : débit constant strict — b:v=minrate=
        maxrate=débit cible, bufsize = 1 s de débit, x264
        nal-hrd=cbr (filler, débit mesuré ffprobe proche cible
        même sur image fixe) ; pas de CRF. passes=2 (cbr+h264
        seulement) : -pass 1|2 + passlog confiné au dossier de
        travail du rendu, jamais un chemin libre. Aucun codec
        libre, aucun encodeur matériel branché."""
        if preset.video_codec == "prores_422_hq":
            return ["-c:v", "prores_ks", "-profile:v", "3",
                    "-pix_fmt", "yuv422p10le"]
        cap = cls._bitrate_cap_mbps(preset, width, height)
        cbr = getattr(preset, "bitrate_mode", "vbr") == "cbr"
        if preset.video_codec == "hevc":
            # Lot36 (865) : HEVC libx265, HDR10/HLG Main10 10 bits.
            hdr_mode = getattr(preset, "hdr_mode", "off")
            hdr = hdr_mode != "off"
            transfer = ("smpte2084" if hdr_mode == "hdr10"
                        else "arib-std-b67" if hdr_mode == "hlg"
                        else "bt709")
            args = ["-c:v", "libx265",
                    "-profile:v", "main10" if hdr else "main",
                    "-preset", "medium",
                    "-pix_fmt",
                    "yuv420p10le" if hdr else "yuv420p",
                    "-g", str(max(1, int(round(float(fps) * 2))))]
            if cap and cbr:
                args += ["-b:v", f"{cap:.3f}M",
                         "-minrate", f"{cap:.3f}M",
                         "-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap:.3f}M"]
            elif cap:
                args += ["-b:v", f"{cap:.3f}M",
                         "-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
            else:
                args += ["-crf", "20"]
            if hdr:
                x265 = [
                    "repeat-headers=1",
                    "colorprim=bt2020",
                    f"transfer={transfer}",
                    "colormatrix=bt2020nc",
                ]
                if hdr_mode == "hdr10":
                    # Mastering display P3-D65 / 1000 nits (valeurs
                    # x265 en unités 0.00002 / 0.0001 cd/m2).
                    x265 += [
                        "hdr10=1", "hdr10-opt=1",
                        "master-display="
                        "G(13250,34500)B(7500,3000)R(34000,16000)"
                        "WP(15635,16450)L(10000000,50)",
                        f"max-cll={getattr(preset, 'max_cll_nits', 1000)},"
                        f"{getattr(preset, 'max_fall_nits', 400)}",
                    ]
                args += ["-x265-params", ":".join(x265),
                         "-color_primaries", "bt2020",
                         "-color_trc", transfer,
                         "-colorspace", "bt2020nc"]
            if preset.container in ("mp4", "mov"):
                args += ["-tag:v", "hvc1"]
            return args
        if preset.video_codec in ("vp9", "vp8"):
            encoder = ("libvpx-vp9" if preset.video_codec == "vp9"
                       else "libvpx")
            args = ["-c:v", encoder]
            if preset.video_codec == "vp9" and color_depth == 10:
                args += ["-profile:v", "2"]
            args += ["-pix_fmt",
                     pix_fmt_for(preset.video_codec, color_depth),
                    "-deadline", "good", "-cpu-used", "4",
                    "-g", str(max(1, int(round(float(fps) * 2))))]
            if cap and cbr:
                args += ["-b:v", f"{cap:.3f}M",
                         "-minrate", f"{cap:.3f}M",
                         "-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap:.3f}M"]
            elif cap:
                args += ["-b:v", f"{cap:.3f}M",
                         "-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
            return args
        # Lot wave45 (moteur séparé FFmpeg) : qualité VBR bornée
        # + plafond du preset, encodeurs fermés, jamais libres.
        if preset.video_codec == "hevc":  # 772
            args = ["-c:v", "libx265", "-preset", "veryfast",
                    "-crf", "24", "-pix_fmt", "yuv420p",
                    "-g", str(max(1, int(round(float(fps) * 2))))]
            if preset.container == "mp4":
                args += ["-tag:v", "hvc1"]
            if cap:
                args += ["-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
            return args
        if preset.video_codec == "av1":  # 773
            args = ["-c:v", "libsvtav1", "-preset", "8",
                    "-crf", "30", "-pix_fmt", "yuv420p",
                    "-g", str(max(1, int(round(float(fps) * 2))))]
            if cap:
                args += ["-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
            return args
        if preset.video_codec == "theora":  # 797 (conteneur ogg)
            args = ["-c:v", "libtheora", "-q:v", "7",
                    "-pix_fmt", "yuv420p",
                    "-g", str(max(1, int(round(float(fps) * 2))))]
            if cap:
                args += ["-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
            return args
        if preset.video_codec == "mjpeg":
            return ["-c:v", "mjpeg", "-q:v", "3",
                    "-pix_fmt", "yuvj420p"]
        if preset.video_codec in ("dnxhd", "dnxhr"):
            profile = ("dnxhd" if preset.video_codec == "dnxhd"
                       else "dnxhr_hq")
            args = ["-c:v", "dnxhd", "-profile:v", profile,
                    "-pix_fmt", "yuv422p"]
            if preset.video_codec == "dnxhd":
                args += ["-b:v", f"{cap or 120:.0f}M"]
            return args
        if preset.video_codec in ("mpeg2", "mpeg4"):
            encoder = ("mpeg2video" if preset.video_codec == "mpeg2"
                       else "mpeg4")
            args = ["-c:v", encoder, "-pix_fmt", "yuv420p",
                    "-g", str(max(1, int(round(float(fps) * 2))))]
            if cap:
                args += ["-b:v", f"{cap:.3f}M",
                         "-maxrate", f"{cap:.3f}M",
                         "-bufsize", f"{cap * 2:.3f}M"]
            return args
        x264_preset = ("veryfast"
                       if preset.id == "yourcut-apercu-rapide"
                       else "medium")
        args = ["-c:v", "libx264", "-profile:v",
                "high10" if color_depth == 10 else "high",
                "-preset", x264_preset]
        if not cbr:
            args += ["-crf", str(crf_used)]
        args += ["-pix_fmt",
                 pix_fmt_for(preset.video_codec, color_depth),
                 "-g", str(max(1, int(round(float(fps) * 2))))]
        x264opts = []
        if budget:
            x264opts.append(f"rc-lookahead={budget.rc_lookahead}")
        if cbr and cap:
            args += ["-b:v", f"{cap:.3f}M",
                     "-minrate", f"{cap:.3f}M",
                     "-maxrate", f"{cap:.3f}M",
                     "-bufsize", f"{cap:.3f}M"]
            x264opts.append("nal-hrd=cbr")
        elif cap:
            args += ["-maxrate", f"{cap:.3f}M",
                     "-bufsize", f"{cap * 2:.3f}M"]
        if x264opts:
            args += ["-x264opts", ":".join(x264opts)]
        if pass_number in (1, 2):
            args += ["-pass", str(pass_number),
                     "-passlogfile", str(passlog)]
        return args

    @staticmethod
    def _bitrate_cap_mbps(preset, width, height) -> Optional[float]:
        if not preset.video_bitrate_mbps:
            return None
        if preset.width and preset.height:
            ratio = (width * height) / (preset.width * preset.height)
            return max(0.5, preset.video_bitrate_mbps * min(1.0, ratio))
        return preset.video_bitrate_mbps

    @staticmethod
    def _video_effects(segment, width, height, fps=Fraction(30),
                       instance: str = "kf0",
                       overlay: bool = False) -> list[str]:
        # overlay=True (calque V2+, wave09) : opacity = alpha du
        # calque, chroma/matte = alpha sans prémultiplication
        # noire, scale_position révèle du transparent (PiP).
        chain: list[str] = []
        dur = segment["duration_s"]
        keyframes = segment.get("keyframes") or {}
        for kind, intensity, params in segment["effects"]:
            if kind == "zoom" and "scale" in keyframes:
                continue
            if kind == "rotation" and "rotation" in keyframes:
                continue
            if kind == "fade_in":
                chain.append(f"fade=t=in:st=0:d={min(dur / 2, 0.2 + intensity * 1.8):.3f}")
            elif kind == "fade_out":
                fade_dur = min(dur / 2, 0.2 + intensity * 1.8)
                chain.append(f"fade=t=out:st={max(0.0, dur - fade_dur):.3f}"
                             f":d={fade_dur:.3f}")
            elif kind == "blur":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.append(
                    f"gblur=sigma={max(0.01, resolved['radius']):.2f}")
            elif kind == "brightness_contrast":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.append(
                    f"eq=brightness={resolved['brightness']:.4f}"
                    f":contrast={1.0 + resolved['contrast']:.4f}")
            elif kind == "saturation":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]
                        or k in _EFFECT_PARAM_ALIASES.get(kind, {})})
                chain.append(
                    "eq=saturation="
                    f"{resolved['saturation_amount']:.4f}")
            elif kind == "crop":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]
                        or k in _EFFECT_PARAM_ALIASES.get(kind, {})})
                keep_w = 1.0 - resolved["crop_left"] \
                    - resolved["crop_right"]
                keep_h = 1.0 - resolved["crop_top"] \
                    - resolved["crop_bottom"]
                # max(2,...) : un crop extrême sur petit canvas ne
                # doit pas produire une taille 0 rejetée par FFmpeg.
                chain.append(
                    f"crop=w='max(2,trunc(iw*{keep_w:.6f}/2)*2)'"
                    f":h='max(2,trunc(ih*{keep_h:.6f}/2)*2)'"
                    f":x='min(iw*{resolved['crop_left']:.6f},iw-2)'"
                    f":y='min(ih*{resolved['crop_top']:.6f},ih-2)',"
                    f"scale={width}:{height}")
            elif kind == "scale_position":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]
                        or k in _EFFECT_PARAM_ALIASES.get(kind, {})})
                factor = resolved["scale_factor"]
                scaled_w = max(2, int(width * factor) // 2 * 2)
                scaled_h = max(2, int(height * factor) // 2 * 2)
                pos_x = resolved["pos_x"] * width
                pos_y = resolved["pos_y"] * height
                # 209 Ancrage personnalisé (lot wave07) : le point
                # anchor_x/y de l'image mise à l'échelle s'aligne
                # sur le même point du canvas (+ pos_x/y) ; défaut
                # 0,5/0,5 = centré historique inchangé.
                anchor_x = resolved.get("anchor_x", 0.5)
                anchor_y = resolved.get("anchor_y", 0.5)
                if factor <= 1.0:
                    pad_color = "black@0" if overlay else "black"
                    if overlay:
                        chain.append("format=rgba")
                    chain.append(
                        f"scale={scaled_w}:{scaled_h},"
                        f"pad={width}:{height}"
                        f":x='max(0,min(ow-iw,"
                        f"(ow-iw)*{anchor_x:.4f}+{pos_x:.2f}))'"
                        f":y='max(0,min(oh-ih,"
                        f"(oh-ih)*{anchor_y:.4f}+{pos_y:.2f}))'"
                        f":color={pad_color}")
                else:
                    # Image agrandie : déplacer l'image vers la
                    # droite = fenêtre de crop vers la gauche ;
                    # l'ancrage choisit la fenêtre (0 = bord
                    # gauche/haut de la source visible).
                    chain.append(
                        f"scale={scaled_w}:{scaled_h},"
                        f"crop={width}:{height}"
                        f":x='max(0,min(iw-ow,"
                        f"(iw-ow)*{anchor_x:.4f}-{pos_x:.2f}))'"
                        f":y='max(0,min(ih-oh,"
                        f"(ih-oh)*{anchor_y:.4f}-{pos_y:.2f}))'")
                # Lot wave07 : déformation/perspective/correction/
                # 3D/pivot/fusion/PIP/écran partagé (neutres = []).
                chain.extend(_transform_filters(
                    resolved, width, height))
            elif kind == "opacity":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]
                        or k in _EFFECT_PARAM_ALIASES.get(kind, {})})
                amount = resolved["opacity_amount"]
                if overlay:
                    # Wave09 : alpha du calque composité.
                    chain.append(
                        "format=rgba,"
                        f"colorchannelmixer=aa={amount:.4f}")
                else:
                    # Base V1 : opacité sur fond noir (gain RGB,
                    # même sémantique que la keyframe opacity).
                    chain.append(
                        f"colorchannelmixer=rr={amount:.4f}"
                        f":gg={amount:.4f}:bb={amount:.4f}")
            elif kind == "chroma_key":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                key_hex = {"green": "0x00FF00", "blue": "0x0000FF",
                           "magenta": "0xFF00FF"}[
                               resolved["chroma_color"]]
                # Clé -> transparent ; calque overlay = alpha
                # composité sur la base, base = prémultiplié noir.
                chain.append(
                    f"format=rgba,chromakey={key_hex}"
                    f":{resolved['similarity']:.4f}"
                    f":{resolved['blend']:.4f}"
                    + ("" if overlay else
                       ",premultiply_dynamic=inplace=1"))
            elif kind == "zoom":
                zoom = 1 + 0.5 * intensity
                chain.append(
                    f"scale={int(width * zoom) // 2 * 2}:"
                    f"{int(height * zoom) // 2 * 2},crop={width}:{height}")
            elif kind == "color":
                # Paramètres fins étendus (vague2 agent-09) ;
                # sans eux resolve rend le défaut legacy intensity
                # (saturation 1+intensity, contraste 1+0,2*intensity),
                # rendu identique à l'ancien eq couplé.
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.extend(_color_filters(resolved))
            elif kind == "punch_zoom":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in ("peak_pct", "decay", "preset")})
                chain.extend(_punch_filters(resolved, width, height))
            elif kind == "shake":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in ("amplitude_px", "frequency_hz",
                                 "decay", "seed", "preset")})
                chain.extend(_shake_filters(resolved, width, height))
            elif kind == "rotation":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                angle = resolved["angle_deg"]
                chain.append(
                    f"scale={int(width * 1.14) // 2 * 2}:"
                    f"{int(height * 1.14) // 2 * 2},"
                    f"rotate=a='{angle * math.pi / 180:.6f}"
                    f"*exp(-t*{resolved['decay']:.4f})'"
                    f":ow={int(width * 1.14) // 2 * 2}"
                    f":oh={int(height * 1.14) // 2 * 2}"
                    f":fillcolor=black,crop={width}:{height}")
            elif kind == "flash":
                # Amplitude proportionnelle à intensity (lot B) :
                # 0,5 = 0,22 historique, 0 = aucun flash, 1 = 0,44.
                chain.append(
                    f"eq=brightness='{0.44 * intensity:.4f}"
                    "*exp(-t*18)':eval=frame")
            elif kind == "whip":
                # Offset + flou proportionnels à intensity (lot B),
                # overscan dimensionné pour que la fenêtre reste
                # dans l'image (0,5 ≈ rendu historique).
                overscan = 1.0 + 0.24 * intensity
                offset = width * 0.10 * intensity
                chain.append(
                    f"scale={int(width * overscan) // 2 * 2}:"
                    f"{int(height * overscan) // 2 * 2},"
                    f"crop={width}:{height}"
                    f":x='(iw-ow)/2+{offset:.2f}*exp(-t*12)'"
                    ":y='(ih-oh)/2',"
                    f"gblur=sigma={max(0.01, 10.0 * intensity):.2f}")
            elif kind == "flip_horizontal":
                chain.append("hflip")
            elif kind == "flip_vertical":
                chain.append("vflip")
            elif kind == "sharpen":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.append(
                    "unsharp=5:5:"
                    f"{resolved['sharpen_amount']:.4f}:5:5:0")
            elif kind == "vignette":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                # strength 0..1 -> angle 0..1,2 rad (coins de plus
                # en plus assombris) ; 0 = filtre neutre explicite.
                angle = 1.2 * resolved["vignette_strength"]
                chain.append(f"vignette=angle={angle:.4f}")
            elif kind == "text_center":
                text = params.get("text", "")
                if text:
                    safe = text.replace("\\", "").replace("'", "")
                    # expansion=none : % littéral (%% rejeté par
                    # drawtext) et aucune expansion %{...} injectable.
                    safe = safe.replace(":", "\\:")
                    opacity = min(1.0, max(0.15, params.get(
                        "opacity", 0.78)))
                    size = int(min(180, max(36, params.get(
                        "font_size", 92))))
                    chain.append(
                        f"drawtext=text='{safe}':expansion=none"
                        f":fontsize={size}"
                        f":fontcolor=white@{opacity:.2f}"
                        ":borderw=3:bordercolor=black@0.35"
                        ":box=1:boxcolor=black@0.38:boxborderw=34"
                        ":x='(w-text_w)/2':y='(h-text_h)*0.46'")
            elif kind == "subject_track":
                # Recentrage sujet calculé en passe tracking
                # (_track_segments) ; sans offsets = refus, jamais
                # un centre silencieux présenté comme tracking.
                tracking = segment.get("tracking")
                if not tracking:
                    raise ValueError(
                        "subject_track sans passe tracking "
                        "(seed_box manquant ou clip non suivi)")
                chain.append(_track_crop(
                    tracking["offsets"], width, height,
                    tracking["overscan"]))
            elif kind in ("stabilize_advanced", "matte_person",
                          "matte_object"):
                # 686 : passe 2 sur transforms de la passe 1 ;
                # sans passe detect = refus, jamais un no-op.
                # 319/320 détourage : clé chroma -> alpha +
                # despill (+ feather alpha). Overlay = alpha
                # composité ; base = prémultiplié sur noir.
                stab = segment.get("stabilization")
                if kind == "stabilize_advanced" and not stab:
                    raise ValueError(
                        "stabilize_advanced sans passe "
                        "vidstabdetect (moteur absent ou clip "
                        "hors bornes), refus honnête")
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                if kind == "stabilize_advanced":
                    chain.extend(_stabilize_filters(
                        resolved, stab["transforms"]))
                else:
                    matte = _matte_chain(
                        kind, resolved,
                        label_suffix=f"{instance}_{len(chain)}")
                    if not overlay:
                        matte.append(
                            "premultiply_dynamic=inplace=1")
                    chain.extend(matte)
            elif kind in ("rolling_shutter_repair",
                          "lens_distortion_correct",
                          "lens_profile_correct", "lens_defisheye",
                          "subject_reposition"):
                # Lot wave2 x04 (224/225/226/227/232) : filtres
                # optique/sujet construits depuis les paramètres
                # bornés résolus, jamais d'expression libre.
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.extend(_optics_filters(
                    kind, resolved, width, height))
            elif kind == "depth_blur":
                # 243 : appliqué en pré-passe (_depth_blur_segments)
                # sur le fichier intermédiaire ; sans pré-passe =
                # refus, jamais un no-op présenté comme flou.
                if not segment.get("depth_blur_applied"):
                    raise ValueError(
                        "depth_blur sans pré-passe carte de "
                        "profondeur, refus honnête")
                continue
            elif kind in ("element_3d", "camera_track",
                          "precompose", "layer_blend"):
                # 333/334 : overlay PNG en passe 1 ; 322/323
                # group_opacity et 329 blend appliqués au
                # compositing du calque, pas dans cette chaîne.
                continue
            elif kind == "shape_morph":
                # 339 : overlay PNG en passe 1 (après cette chaîne),
                # jamais un no-op ici sans la passe overlay.
                continue
            # velocity_curve / reframe_fill : traités dans la chaîne de base.
        # Keyframes zoom -> rotation -> opacité, après les effets
        # statiques (voir keyframe_render pour la sémantique).
        chain.extend(keyframe_filters(keyframes, width, height, dur,
                                      fps, instance))
        return chain

    @staticmethod
    def _audio_filters(segment, dur, label_in, label_out,
                       tail_chain) -> list[str]:
        """Chaîne audio complète ; velocity = graphe segmenté."""
        velocity = next((pr for k, _i, pr in segment["effects"]
                         if k == "velocity_curve"), None)
        if velocity:
            return _velocity_audio_graph(
                velocity, dur, label_in, label_out, tail_chain)
        return [f"[{label_in}]" + ",".join(tail_chain)
                + f"[{label_out}]"]

    @staticmethod
    def _audio_chain(segment, dur: float) -> list[str]:
        chain = ["asetpts=PTS-STARTPTS"]
        if segment.get("reversed"):
            chain.append("areverse")
        # Velocity : le graphe segmenté porte le tempo, pas atempo
        # constant (sinon audio désynchronisé de la vidéo rampée).
        if any(k == "velocity_curve" for k, _i, _p
               in segment["effects"]):
            speed = 1.0
        else:
            speed = float(segment["speed"])
        remaining = speed
        while remaining > 2.0:
            chain.append("atempo=2.0")
            remaining /= 2.0
        while remaining < 0.5:
            chain.append("atempo=0.5")
            remaining /= 0.5
        if abs(remaining - 1.0) > 1e-6:
            chain.append(f"atempo={remaining:.6f}")
        # Lot wave32 (519) : correction de tonalité — asetrate
        # décale la hauteur, atempo inverse conserve la durée
        # (formants décalés, déclaré ; pas d'ARA).
        pitch_cents = segment.get("pitch_cents") or 0
        if pitch_cents:
            ratio = 2.0 ** (float(pitch_cents) / 1200.0)
            chain += [f"asetrate={int(round(48000 * ratio))}",
                      "aresample=48000",
                      f"atempo={1.0 / ratio:.6f}"]
        # Lot wave32 (538) : synchronisation musique — tempo
        # cible/source dans le créneau du clip (apad/atrim final
        # borne la durée ; offset = silence de tête déclaré).
        tempo_milli = segment.get("music_tempo_milli")
        if tempo_milli:
            chain.append(f"atempo={tempo_milli / 1000.0:.6f}")
        offset_ms = segment.get("music_offset_ms") or 0
        if offset_ms:
            chain.append(f"adelay={int(offset_ms)}|{int(offset_ms)}")
        chain += ["aresample=48000", "aformat=sample_fmts=fltp"
                  ":channel_layouts=stereo"]
        if segment["gain_db"]:
            chain.append(f"volume={segment['gain_db']:.2f}dB")
        # Loudness par clip (lot B) avant gain/fades posés : une
        # passe loudnorm, puis retour 48 kHz stéréo (loudnorm sort
        # en 192 kHz, le concat exige un format uniforme).
        for kind, intensity, params in segment["effects"]:
            if kind == "loudness_normalize":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.append(
                    f"loudnorm=I={resolved['target_lufs']:.2f}"
                    ":TP=-1.5:LRA=11")
                chain += ["aresample=48000",
                          "aformat=sample_fmts=fltp"
                          ":channel_layouts=stereo"]
        for kind, intensity, params in segment["effects"]:
            fade_dur = min(dur / 2, 0.2 + intensity * 1.8)
            if kind == "fade_in":
                chain.append(f"afade=t=in:st=0:d={fade_dur:.3f}")
            elif kind == "fade_out":
                chain.append(
                    f"afade=t=out:st={max(0.0, dur - fade_dur):.3f}"
                    f":d={fade_dur:.3f}")
            elif kind == "audio_gain":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]})
                chain.append(
                    f"volume={resolved['gain_db']:.2f}dB")
            elif kind == "audio_fade":
                resolved = _resolve_effect_params(
                    kind, intensity, {
                        k: v for k, v in params.items()
                        if k in _EFFECT_PARAM_SPECS[kind]
                        or k in _EFFECT_PARAM_ALIASES.get(kind, {})})
                fade_in_s = min(dur, resolved["fade_in_ms"] / 1000.0)
                fade_out_s = min(dur, resolved["fade_out_ms"] / 1000.0)
                if fade_in_s > 0:
                    chain.append(
                        f"afade=t=in:st=0:d={fade_in_s:.3f}")
                if fade_out_s > 0:
                    chain.append(
                        "afade=t=out:"
                        f"st={max(0.0, dur - fade_out_s):.3f}"
                        f":d={fade_out_s:.3f}")
        chain += ["apad", f"atrim=0:{dur:.3f}", "asetpts=PTS-STARTPTS"]
        return chain

    def _measure_loudness(self, path: Path) -> Optional[dict]:
        proc = self._run_simple(self.ffmpeg, [
            "-hide_banner", "-nostdin", "-protocol_whitelist", "file",
            "-i", str(path), "-vn", "-map", "0:a:0",
            "-af", "loudnorm=print_format=json", "-f", "null", "-"])
        match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}",
                          proc.stderr.decode("utf-8", "replace"), re.S)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except ValueError:
            return None

    def _loudnorm_filter(self, preset, audio_tmp):
        if preset.loudness_lufs is None:
            return None, []
        measured = self._measure_loudness(audio_tmp)
        if measured is None:
            return (f"loudnorm=I={preset.loudness_lufs}"
                    f":TP={preset.true_peak_dbtp}:LRA=11",
                    ["Loudness du mix non mesurable : loudnorm "
                     "une passe appliqué."])
        try:
            integrated = float(measured["input_i"])
        except (KeyError, ValueError):
            integrated = float("-inf")
        if not math.isfinite(integrated) or integrated <= -70:
            return None, ["Mix silencieux : normalisation loudness "
                          "impossible, QA le signalera."]
        return (
            f"loudnorm=I={preset.loudness_lufs}"
            f":TP={preset.true_peak_dbtp}:LRA=11"
            f":measured_I={measured['input_i']}"
            f":measured_TP={measured['input_tp']}"
            f":measured_LRA={measured['input_lra']}"
            f":measured_thresh={measured['input_thresh']}"
            f":offset={measured['target_offset']}:linear=true"), []

    def _apply_ranges(self, ctx, preset, video_tmp, audio_tmp,
                      ranges, work, fps, crf_used, width, height,
                      budget, color_depth):
        """872/873 : extrait les zones demandées (trim+concat v/a).

        La passe timeline complète a déjà eu lieu (titres/captions
        incrustés aux bons temps) ; la sortie ne contient que les
        zones, concaténées dans l'ordre, ré-encodée au même codec /
        même profondeur. Limite déclarée dans le résultat : le
        calcul n'est pas partiel, seule la sortie l'est."""
        filters = []
        v_labels, a_labels = [], []
        for index, zone in enumerate(ranges):
            filters.append(
                f"[0:v]trim=start={zone['start_s']:.3f}"
                f":end={zone['end_s']:.3f},"
                f"setpts=PTS-STARTPTS[v{index}]")
            filters.append(
                f"[1:a]atrim=start={zone['start_s']:.3f}"
                f":end={zone['end_s']:.3f},"
                f"asetpts=PTS-STARTPTS[a{index}]")
            v_labels.append(f"[v{index}]")
            a_labels.append(f"[a{index}]")
        if len(ranges) == 1:
            filters.append("[v0]null[vout]")
            filters.append("[a0]anull[aout]")
        else:
            joined = "".join(
                f"{v}{a}" for v, a in zip(v_labels, a_labels))
            filters.append(
                f"{joined}concat=n={len(ranges)}:v=1:a=1"
                "[vout][aout]")
        out_video = work / f"ranges-video.{preset.container}"
        out_audio = work / "ranges-mix.wav"
        fps_str = f"{fps.numerator}/{fps.denominator}"
        args = ["-protocol_whitelist", "file", "-i", str(video_tmp),
                "-protocol_whitelist", "file", "-i", str(audio_tmp),
                "-filter_complex", ";".join(filters),
                "-map", "[vout]"]
        args += self._video_encoder_args(
            preset, crf_used, fps, budget, width, height,
            color_depth=color_depth)
        args += ["-r", fps_str, "-an", str(out_video),
                 "-map", "[aout]", "-vn", "-c:a", "pcm_s16le",
                 "-ar", "48000", "-ac", "2", str(out_audio)]
        total = sum(z["end_s"] - z["start_s"] for z in ranges)
        self._run_ffmpeg(
            args, work=work, duration_s=total, timeout=1800,
            cancelled=lambda: ctx.cancelled,
            on_progress=lambda f: ctx.progress(
                0.76 + 0.02 * f, "Extraction des zones demandées…"),
            watch=(out_video, out_audio))
        return out_video, out_audio

    def _mux(self, ctx, preset, video_tmp, audio_tmp, loudnorm_filter,
             muxed, work, duration_s, budget=None,
             output_metadata=None, delivery=None,
             subtitle_file=None, chapters=()) -> None:
        args = (["-threads", str(budget.threads)] if budget else [])
        args += ["-protocol_whitelist", "file", "-i", str(video_tmp),
                 "-protocol_whitelist", "file", "-i", str(audio_tmp)]
        next_input = 2
        if subtitle_file is not None:
            args += ["-protocol_whitelist", "file", "-i",
                     str(subtitle_file)]
            subtitle_input = next_input
            next_input += 1
        chapters_input = None
        if chapters:
            meta = work / "chapters.ffmeta"
            lines = [";FFMETADATA1"]
            ordered = sorted(chapters)
            for i, (start_s, title) in enumerate(ordered):
                end_s = (ordered[i + 1][0]
                         if i + 1 < len(ordered) else duration_s)
                safe = str(title).replace("\\", "").replace(
                    "=", "").replace(";", "").replace("#", "")[:80]
                lines += ["[CHAPTER]", "TIMEBASE=1/1000",
                          f"START={int(start_s * 1000)}",
                          f"END={int(end_s * 1000)}",
                          f"title={safe}"]
            meta.write_text("\n".join(lines) + "\n",
                            encoding="utf-8")
            args += ["-protocol_whitelist", "file", "-i", str(meta)]
            chapters_input = next_input
            next_input += 1
        args += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
        if preset.video_codec == "hevc" \
                and preset.container == "mp4":  # 772 : tag hvc1
            args += ["-tag:v", "hvc1"]
        if subtitle_file is not None:
            codec = {"mp4": "mov_text", "mov": "mov_text",
                     "mkv": "srt", "webm": "webvtt"}.get(
                         preset.container, "mov_text")
            args += ["-map", f"{subtitle_input}:s:0",
                     "-c:s", codec,
                     "-metadata:s:s:0", "language=fra"]
        if loudnorm_filter:
            args += ["-af", loudnorm_filter]
        if preset.audio_codec in ("pcm_s16le", "pcm_s24le"):
            args += ["-c:a", preset.audio_codec]
        elif preset.audio_codec == "opus":  # 798
            args += ["-c:a", "libopus",
                     "-b:a", f"{preset.audio_bitrate_kbps or 128}k"]
        elif preset.audio_codec == "vorbis":  # 797
            args += ["-c:a", "libvorbis",
                     "-b:a", f"{preset.audio_bitrate_kbps or 128}k"]
        elif preset.audio_codec == "mp3":
            args += ["-c:a", "libmp3lame",
                     "-b:a", f"{preset.audio_bitrate_kbps or 192}k"]
        elif preset.audio_codec == "eac3":
            args += ["-c:a", "eac3",
                     "-b:a", f"{preset.audio_bitrate_kbps or 192}k"]
        elif preset.audio_codec == "ac3":  # 800, stéréo 48 kHz
            args += ["-c:a", "ac3",
                     "-b:a", f"{preset.audio_bitrate_kbps or 192}k"]
        elif preset.audio_codec == "vorbis":
            args += ["-c:a", "libvorbis",
                     "-b:a", f"{preset.audio_bitrate_kbps or 160}k"]
        else:
            args += ["-c:a", "aac",
                     "-b:a", f"{preset.audio_bitrate_kbps or 192}k"]
        # Opus/AC-3 : 48 kHz imposé (798/800), jamais hérité faux.
        sample_rate = (48000 if preset.audio_codec
                       in ("opus", "ac3")
                       else preset.audio_sample_rate_hz)
        # 866 : aucune métadonnée source recopiée (-map_metadata
        # -1), puis seules les clés allowlist approuvées ;
        # chapitres marqueurs si demandés, sinon -1.
        args += ["-ar", str(sample_rate), "-ac", "2",
                 "-map_metadata", "-1"]
        if chapters_input is not None:
            args += ["-map_chapters", str(chapters_input)]
        else:
            args += ["-map_chapters", "-1"]
        for key in OUTPUT_METADATA_KEYS:
            if output_metadata and key in output_metadata:
                args += ["-metadata",
                         f"{key}={output_metadata[key]}"]
        if preset.container == "mp4":
            args += ["-movflags", "+faststart"]
        if delivery and delivery["kind"] == "broadcast":
            args += ["-timecode", delivery["timecode_start"]]
        args.append(str(muxed))
        self._run_ffmpeg(
            args, work=work, duration_s=duration_s, timeout=900,
            cancelled=lambda: ctx.cancelled,
            on_progress=lambda f: ctx.progress(
                0.84 + 0.06 * f, "Mux final + normalisation…"),
            watch=(muxed,))

    def _mux_audio_only(self, ctx, audio_format, audio_tmp,
                        loudnorm_filter, muxed, work,
                        duration_s) -> None:
        """Export audio seule (836) : mix timeline encodé
        mp3/wav/ogg(vorbis 797)/flac/m4a, aucune vidéo."""
        codec = {"mp3": ["-c:a", "libmp3lame", "-b:a", "192k"],
                 "wav": ["-c:a", "pcm_s16le"],
                 "ogg": ["-c:a", "libvorbis", "-b:a", "160k"],
                 "flac": ["-c:a", "flac"],
                 "m4a": ["-c:a", "aac", "-b:a", "192k"]}[audio_format]
        args = ["-protocol_whitelist", "file", "-i", str(audio_tmp),
                "-vn", "-map", "0:a:0"]
        if loudnorm_filter:
            args += ["-af", loudnorm_filter]
        args += [*codec, "-ar", "48000", "-ac", "2",
                 "-map_metadata", "-1", str(muxed)]
        self._run_ffmpeg(
            args, work=work, duration_s=duration_s, timeout=900,
            cancelled=lambda: ctx.cancelled,
            on_progress=lambda f: ctx.progress(
                0.84 + 0.06 * f, "Export audio seule…"),
            watch=(muxed,))

    def _qa_audio_only(self, path: Path, expected_duration_s):
        probe_data = self._probe(path)
        streams = probe_data.get("streams") or []
        audio = next((st for st in streams
                      if st.get("codec_type") == "audio"), None)
        video = next((st for st in streams
                      if st.get("codec_type") == "video"), None)
        duration = float((probe_data.get("format") or {}).get(
            "duration") or 0)
        structural = []
        if audio is None or video is not None:
            structural.append("Export audio seule : flux vidéo "
                              "présent ou audio absent")
        if abs(duration - expected_duration_s) > 0.5:
            structural.append(
                f"Durée {duration:.2f}s contre "
                f"{expected_duration_s:.2f}s")
        decode = self._run_simple(self.ffmpeg, [
            "-v", "error", "-protocol_whitelist", "file",
            "-i", str(path), "-f", "null", "-"])
        if decode.returncode != 0:
            structural.append("Décodage complet en échec")
        measured = self._measure_loudness(path) if audio else None
        return {
            "status": "fail" if structural else "pass",
            "checks": [{"code": "audio_only",
                        "severity": "fail" if structural else "ok",
                        "detail_fr": "Audio seule, aucun flux vidéo"}],
            "loudness": {
                "integrated_lufs": (
                    round(float(measured["input_i"]), 2)
                    if measured else None),
                "true_peak_dbtp": (
                    round(float(measured["input_tp"]), 2)
                    if measured else None),
                "target_lufs": None, "suggested_gain_db": None},
            "bitrate": {"overall_kbps": round(
                path.stat().st_size * 8 / duration / 1000, 1)
                if duration else 0,
                "video_kbps": None, "audio_kbps": None,
                "cap_mbps": None, "within_cap": None,
                "bitrate_mode": "vbr", "passes": 1,
                "target_video_kbps": None, "deviation_pct": None},
            "probe": {"duration_s": round(duration, 3),
                      "width": None, "height": None,
                      "video_codec": None,
                      "audio_codec": audio.get("codec_name")
                      if audio else None,
                      "sample_rate": 48000, "channels": 2},
            "frames": {},
            "file_sha256": "sha256:" + _sha256_file(path),
            "structural_fail": structural,
        }

    # -- QA -------------------------------------------------------------------

    def _qa(self, path: Path, preset, width, height, fps,
            expected_duration_s: float, work: Path,
            color_depth=None, output_metadata=None) -> dict:
        checks: list[dict] = []
        structural: list[str] = []

        def check(code, severity, detail):
            checks.append({"code": code, "severity": severity,
                           "detail_fr": detail})
            if severity == "fail" and code in (
                    "dimensions", "video_codec", "audio_codec",
                    "decode", "duration", "hdr", "color_depth",
                    "output_metadata"):
                structural.append(detail)

        probe_data = self._probe(path)
        streams = probe_data.get("streams") or []
        video = next((s for s in streams
                      if s.get("codec_type") == "video"), None)
        audio = next((s for s in streams
                      if s.get("codec_type") == "audio"), None)
        fmt = probe_data.get("format") or {}
        duration = float(fmt.get("duration") or 0)
        size = path.stat().st_size
        probe = {
            "duration_s": round(duration, 3),
            "width": video.get("width") if video else None,
            "height": video.get("height") if video else None,
            "video_codec": video.get("codec_name") if video else None,
            "audio_codec": audio.get("codec_name") if audio else None,
            "sample_rate": (int(audio["sample_rate"])
                            if audio and str(audio.get(
                                "sample_rate", "")).isdigit() else None),
            "channels": audio.get("channels") if audio else None,
            # Lot36 (865) : tags couleur relus pour QA HDR.
            "pix_fmt": video.get("pix_fmt") if video else None,
            "profile": video.get("profile") if video else None,
            "color_space": video.get("color_space")
            if video else None,
            "color_transfer": video.get("color_transfer")
            if video else None,
            "color_primaries": video.get("color_primaries")
            if video else None,
            "format_tags": {
                str(k).lower(): v for k, v in
                (fmt.get("tags") or {}).items()
                if str(k).lower() in OUTPUT_METADATA_KEYS},
            "color_range": video.get("color_range") if video else None,
            "color_space": video.get("color_space") if video else None,
            "color_transfer": (video.get("color_transfer")
                               if video else None),
            "color_primaries": (video.get("color_primaries")
                                if video else None),
        }
        if not video or (video.get("width"), video.get("height")) \
                != (width, height):
            check("dimensions", "fail",
                  f"Dimensions {probe['width']}x{probe['height']} "
                  f"contre {width}x{height} demandées")
        else:
            check("dimensions", "ok", f"Dimensions {width}x{height}")
        expected_codec = {"prores_422_hq": "prores",
                          "dnxhr_hqx": "dnxhd",
                          "dnxhr": "dnxhd",
                          "mpeg2": "mpeg2video",
                          "hevc_main10": "hevc"}.get(
            preset.video_codec, preset.video_codec)
        if probe["video_codec"] != expected_codec:
            check("video_codec", "fail",
                  f"Codec vidéo {probe['video_codec']} contre "
                  f"{expected_codec}")
        # Lot36 (865) : QA tags HDR relus, échec structurel si le
        # fichier livré n'est pas réellement 10 bits BT.2020 PQ/HLG.
        hdr_mode = getattr(preset, "hdr_mode", "off")
        if hdr_mode != "off":
            want_transfer = ("smpte2084" if hdr_mode == "hdr10"
                             else "arib-std-b67")
            hdr_ok = (
                probe["pix_fmt"] == "yuv420p10le"
                and probe["color_primaries"] == "bt2020"
                and probe["color_transfer"] == want_transfer
                and probe["color_space"] == "bt2020nc")
            check("hdr", "ok" if hdr_ok else "fail",
                  f"HDR {hdr_mode} : pix_fmt={probe['pix_fmt']}, "
                  f"primaires={probe['color_primaries']}, "
                  f"transfert={probe['color_transfer']}, "
                  f"matrice={probe['color_space']} "
                  f"(attendu yuv420p10le/bt2020/{want_transfer}/"
                  "bt2020nc)")
        # Lot wave45 : codec audio relu ffprobe (ac3/vorbis/opus…),
        # échec structurel si différent du preset demandé.
        expected_audio = {"pcm_s16le": "pcm_s16le",
                          "pcm_s24le": "pcm_s24le"}.get(
                              preset.audio_codec, preset.audio_codec)
        if probe["audio_codec"] != expected_audio:
            check("audio_codec", "fail",
                  f"Codec audio {probe['audio_codec']} contre "
                  f"{expected_audio}")
        else:
            check("audio_codec", "ok",
                  f"Codec audio {expected_audio}")
        expected_pix = pix_fmt_for(preset.video_codec, color_depth)
        if color_depth is not None \
                and probe["pix_fmt"] != expected_pix:
            check("color_depth", "fail",
                  f"pix_fmt {probe['pix_fmt']} contre "
                  f"{expected_pix} (color_depth={color_depth})")
        elif color_depth is not None:
            check("color_depth", "ok",
                  f"Profondeur {color_depth} bits prouvée "
                  f"ffprobe pix_fmt={probe['pix_fmt']}")
        if output_metadata:
            mismatched = [
                k for k, v in output_metadata.items()
                if probe["format_tags"].get(k) != v]
            if mismatched:
                check("output_metadata", "fail",
                      "Métadonnées de sortie absentes/divergentes "
                      "ffprobe : " + ", ".join(mismatched))
            else:
                check("output_metadata", "ok",
                      "Métadonnées allowlist relues ffprobe : "
                      + ", ".join(sorted(output_metadata)))
        if abs(duration - expected_duration_s) > 0.5:
            check("duration", "fail",
                  f"Durée {duration:.2f}s contre "
                  f"{expected_duration_s:.2f}s de timeline")
        elif abs(duration - expected_duration_s) > 0.15:
            check("duration", "warn",
                  f"Durée {duration:.2f}s contre "
                  f"{expected_duration_s:.2f}s de timeline")
        else:
            check("duration", "ok", f"Durée {duration:.2f}s")
        decode = self._run_simple(self.ffmpeg, [
            "-v", "error", "-protocol_whitelist", "file",
            "-i", str(path), "-f", "null", "-"])
        if decode.returncode != 0:
            check("decode", "fail", "Décodage complet en échec")
        else:
            check("decode", "ok", "Décodage complet sans erreur")
        # Débit réel contre plafond du preset.
        overall_kbps = (size * 8 / duration / 1000) if duration else 0
        def stream_kbps(stream):
            try:
                return round(int(stream["bit_rate"]) / 1000, 1)
            except (KeyError, TypeError, ValueError):
                return None
        cap_mbps = self._bitrate_cap_mbps(preset, width, height)
        bitrate = {
            "overall_kbps": round(overall_kbps, 1),
            "video_kbps": stream_kbps(video) if video else None,
            "audio_kbps": stream_kbps(audio) if audio else None,
            "cap_mbps": round(cap_mbps, 3) if cap_mbps else None,
            "within_cap": None,
            "bitrate_mode": getattr(preset, "bitrate_mode", "vbr"),
            "passes": getattr(preset, "passes", 1),
            "target_video_kbps": (
                round(cap_mbps * 1000, 1) if cap_mbps else None),
            "deviation_pct": None,
        }
        if getattr(preset, "bitrate_mode", "vbr") == "cbr" \
                and cap_mbps and bitrate["video_kbps"]:
            bitrate["deviation_pct"] = round(
                (bitrate["video_kbps"] - cap_mbps * 1000)
                / (cap_mbps * 1000) * 100, 2)
        if cap_mbps and bitrate["video_kbps"] is not None:
            within = bitrate["video_kbps"] <= cap_mbps * 1000 * 1.15
            bitrate["within_cap"] = within
            check("bitrate", "ok" if within else "warn",
                  f"Débit vidéo {bitrate['video_kbps']:.0f} kb/s, "
                  f"global {overall_kbps:.0f} kb/s, plafond "
                  f"{cap_mbps:.1f} Mb/s")
        else:
            check("bitrate", "ok",
                  f"Débit global {overall_kbps:.0f} kb/s "
                  "(pas de plafond pour ce preset)")
        # Loudness mesurée sur le fichier livré.
        loudness = {"integrated_lufs": None, "true_peak_dbtp": None,
                    "target_lufs": preset.loudness_lufs,
                    "suggested_gain_db": None}
        if audio:
            measured = self._measure_loudness(path)
            if measured:
                integrated = float(measured["input_i"])
                true_peak = float(measured["input_tp"])
                loudness["integrated_lufs"] = (
                    round(integrated, 2) if math.isfinite(integrated)
                    else None)
                loudness["true_peak_dbtp"] = (
                    round(true_peak, 2) if math.isfinite(true_peak)
                    else None)
                if preset.loudness_lufs is not None \
                        and math.isfinite(integrated):
                    loudness["suggested_gain_db"] = round(
                        preset.loudness_lufs - integrated, 2)
                    diff = abs(integrated - preset.loudness_lufs)
                    check("loudness",
                          "ok" if diff <= 1 else "warn",
                          f"{integrated:.1f} LUFS contre cible "
                          f"{preset.loudness_lufs} LUFS"
                          + ("" if diff <= 1 else
                             f", correction proposée "
                             f"{preset.loudness_lufs - integrated:+.1f} dB"))
                elif not math.isfinite(integrated):
                    check("loudness", "warn",
                          "Piste audio silencieuse (loudness -inf)")
                else:
                    check("loudness", "ok",
                          f"{integrated:.1f} LUFS mesurés "
                          "(preset sans cible)")
                if math.isfinite(true_peak) and true_peak > -0.3:
                    check("true_peak", "warn",
                          f"True peak {true_peak:.1f} dBTP proche de 0")
        else:
            check("audio_missing", "warn", "Aucune piste audio livrée")
        # Noir / silence longs.
        black = self._run_simple(self.ffmpeg, [
            "-protocol_whitelist", "file", "-i", str(path),
            "-vf", "blackdetect=d=2:pix_th=0.1", "-an",
            "-f", "null", "-"])
        stderr = black.stderr.decode("utf-8", "replace")
        for start, end in zip(
                re.findall(r"black_start:([\d.]+)", stderr),
                re.findall(r"black_end:([\d.]+)", stderr)):
            check("black_interval", "warn",
                  f"Plan noir de {float(end) - float(start):.1f}s "
                  f"à {float(start):.1f}s (intentionnel ?)")
        frames = {}
        for label, fraction in (("start", 0.02), ("middle", 0.5),
                                ("end", 0.98)):
            frame = work / f"qa-{label}.jpg"
            at = max(0.0, duration * fraction - 0.05)
            proc = self._run_simple(self.ffmpeg, [
                "-v", "error", "-y", "-protocol_whitelist", "file",
                "-ss", f"{at:.3f}", "-i", str(path),
                "-frames:v", "1", "-q:v", "4", str(frame)])
            if proc.returncode == 0 and frame.is_file() \
                    and frame.stat().st_size:
                frames[label] = {"at_s": round(at, 3),
                                 "sha256": "sha256:"
                                 + _sha256_file(frame),
                                 "bytes": frame.stat().st_size}
        check("frames", "ok" if len(frames) == 3 else "warn",
              f"Images début/milieu/fin extraites : {len(frames)}/3")
        worst = max(({"ok": 0, "warn": 1, "fail": 2}[c["severity"]]
                     for c in checks), default=0)
        return {
            "status": {0: "pass", 1: "warn", 2: "fail"}[worst],
            "checks": checks, "loudness": loudness, "bitrate": bitrate,
            "probe": probe, "frames": frames,
            "file_sha256": "sha256:" + _sha256_file(path),
            "structural_fail": structural,
        }

    def _before_after(self, bundle_dir, plan, rendered, width,
                      warnings):
        before = plan.get("first_video_file")
        if before is None:
            warnings.append("Aperçu avant/après impossible : aucun "
                            "asset vidéo source.")
            return None
        out_dir = bundle_dir / "previews" / "before-after"
        try:
            previews = Previews(str(out_dir), ffmpeg=self.ffmpeg,
                                ffprobe=self.ffprobe)
            duration_s = plan["duration_s"]
            bundle = previews.before_after_pairs(
                str(before), str(rendered),
                moments=[
                    {"at_s": 0.0, "reason": "début"},
                    {"at_s": duration_s / 2, "reason": "milieu"},
                    {"at_s": duration_s * 0.95, "reason": "fin"},
                ],
                max_pairs=3, width=min(540, width))
            result = bundle.to_public_dict()
            result["before_definition_fr"] = (
                "Avant = premier asset vidéo source, après = rendu "
                "livré, mêmes instants (recadrage/étalonnage visibles).")
            return result
        except (PreviewError, OSError) as exc:
            warnings.append(
                f"Aperçu avant/après en échec ({type(exc).__name__}) : "
                "rendu livré sans aperçu, QA images début/milieu/fin "
                "fournie à la place.")
            return None


    def _international_versions(self, ctx, bundle_dir, doc, delivery,
                                muxed, work, render_id, duration_s,
                                preset) -> list[dict]:
        """1150 : versions par locale construites dans le dossier de
        travail (publication seulement après QA du master).

        Sous-titres : asset SRT du bundle parsé/validé (cues, bornes)
        puis sidecar nommé par locale. Doublage : vidéo copiée +
        audio de doublage calé sur la durée, stem M&E transcodé PCM
        WAV ; hashes de chaque fichier livré.
        """
        versions = []
        for entry in delivery["locales"]:
            locale = entry["locale"]
            version: dict[str, Any] = {"locale": locale, "_files": []}
            if entry.get("captions_asset_id"):
                _asset, path = self._asset_file(
                    bundle_dir, doc, entry["captions_asset_id"])
                try:
                    text = path.read_text(encoding="utf-8-sig")
                except (OSError, UnicodeDecodeError) as exc:
                    raise _err("invalid_argument",
                               f"Version {locale} : sous-titres "
                               f"illisibles UTF-8 ({exc})") from None
                cues = re.findall(
                    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*"
                    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})", text)
                if not cues:
                    raise _err("invalid_argument",
                               f"Version {locale} : aucune cue SRT "
                               "valide dans l'asset sous-titres")
                for cue in cues:
                    start = (int(cue[0]) * 3600 + int(cue[1]) * 60
                             + int(cue[2]) + int(cue[3]) / 1000)
                    end = (int(cue[4]) * 3600 + int(cue[5]) * 60
                           + int(cue[6]) + int(cue[7]) / 1000)
                    if not 0 <= start < end:
                        raise _err("invalid_argument",
                                   f"Version {locale} : cue SRT "
                                   "bornes invalides")
                name = f"{render_id}_{locale}.srt"
                out = work / name
                _atomic_write(out, text.encode("utf-8"))
                version["captions"] = {
                    "artifact_id": f"{render_id}_{locale}_captions",
                    "format": "srt", "cue_count": len(cues),
                    "sha256": "sha256:" + _sha256_file(out),
                    "bytes": out.stat().st_size}
                version["_files"].append(
                    {"name": name, "work_path": out})
            if entry.get("dub_asset_id"):
                _a, dub_path = self._asset_file(
                    bundle_dir, doc, entry["dub_asset_id"])
                _b, me_path = self._asset_file(
                    bundle_dir, doc, entry["me_stem_asset_id"])
                for label, candidate in (("doublage", dub_path),
                                         ("stem M&E", me_path)):
                    try:
                        probed = _probe_media(candidate)
                    except Exception as exc:
                        raise _err("invalid_argument",
                                   f"Version {locale} : {label} "
                                   f"illisible ({exc})") from None
                    if not any(st.get("codec_type") == "audio"
                               for st in probed.get("streams") or []):
                        raise _err("invalid_argument",
                                   f"Version {locale} : {label} "
                                   "sans piste audio")
                name = f"{render_id}_{locale}.{preset.container}"
                out = work / name
                audio_codec = ("pcm_s24le" if preset.container
                               in ("mov", "mxf") else "aac")
                args = ["-protocol_whitelist", "file", "-i",
                        str(muxed), "-protocol_whitelist", "file",
                        "-i", str(dub_path), "-map", "0:v:0",
                        "-map", "1:a:0", "-c:v", "copy",
                        "-af", f"apad,atrim=0:{duration_s:.3f},"
                               "asetpts=PTS-STARTPTS",
                        "-c:a", audio_codec]
                if audio_codec == "aac":
                    args += ["-b:a", "192k"]
                args += ["-ar", "48000", "-ac", "2",
                         "-t", f"{duration_s:.3f}"]
                if preset.container == "mp4":
                    args += ["-movflags", "+faststart"]
                args.append(str(out))
                self._run_ffmpeg(
                    args, work=work, duration_s=duration_s,
                    timeout=900, cancelled=lambda: ctx.cancelled,
                    on_progress=lambda f: None, watch=(out,))
                version["dub"] = {
                    "artifact_id": f"{render_id}_{locale}",
                    "container": preset.container,
                    "audio_codec": audio_codec,
                    "sha256": "sha256:" + _sha256_file(out),
                    "bytes": out.stat().st_size}
                version["_files"].append(
                    {"name": name, "work_path": out})
                me_name = f"{render_id}_{locale}_me.wav"
                me_out = work / me_name
                self._run_ffmpeg(
                    ["-protocol_whitelist", "file", "-i",
                     str(me_path), "-map", "0:a:0",
                     "-af", f"apad,atrim=0:{duration_s:.3f},"
                            "asetpts=PTS-STARTPTS",
                     "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
                     "-t", f"{duration_s:.3f}", str(me_out)],
                    work=work, duration_s=duration_s, timeout=900,
                    cancelled=lambda: ctx.cancelled,
                    on_progress=lambda f: None, watch=(me_out,))
                version["me_stem"] = {
                    "artifact_id": f"{render_id}_{locale}_me",
                    "format": "wav", "audio_codec": "pcm_s24le",
                    "sha256": "sha256:" + _sha256_file(me_out),
                    "bytes": me_out.stat().st_size}
                version["_files"].append(
                    {"name": me_name, "work_path": me_out})
            versions.append(version)
        return versions

    @staticmethod
    def _write_metadata(bundle_dir, render_id, result, final) -> None:
        """Métadonnées internes du bundle + rapport QA relu par qa_report.

        Le nom de fichier relatif reste dans le bundle (jamais dans le
        résultat MCP) : c'est la correspondance id -> fichier pour
        l'interface YourCut locale.
        """
        exports_dir = bundle_dir / "exports"
        metadata = {**result, "file_name": final.name}
        _atomic_write(exports_dir / f"{render_id}.json",
                      (json.dumps(metadata, ensure_ascii=False,
                                  indent=2) + "\n").encode("utf-8"))
        qa_dir = bundle_dir / "previews" / "qa"
        report = {
            "id": "qa_" + render_id.removeprefix("render_"),
            "render_id": render_id,
            "project_id": result["project_id"],
            "preset_id": result["preset_id"],
            "status": result["qa"]["status"],
            "checks": result["qa"]["checks"],
            "loudness": result["qa"]["loudness"],
            "bitrate": result["qa"]["bitrate"],
            "probe": result["qa"]["probe"],
            "frames": result["qa"]["frames"],
            "file_sha256": result["qa"]["file_sha256"],
            "unverified": result["unverified"],
        }
        _atomic_write(qa_dir / f"{render_id}.json",
                      (json.dumps(report, ensure_ascii=False,
                                  indent=2) + "\n").encode("utf-8"))

    # -- export d'échange ------------------------------------------------------

    def _export_embedded_subtitles(self, clean, bundle_dir, doc,
                                   timeline, clips, cues,
                                   warnings) -> dict:
        """Lot wave32 (590) : MP4 rendu + piste mov_text intégrée.

        Rendu timeline réel (preset aperçu rapide), mux SRT ->
        mov_text sans ré-encodage vidéo/audio, vérification
        ffprobe de la piste sous-titres avant publication.
        """
        if not cues:
            raise _err("export_not_available",
                       "Aucun sous-titre dans le projet : export "
                       "mp4_subtitles impossible, rien écrit.")
        if not shutil.which(self.ffmpeg) \
                or not shutil.which(self.ffprobe):
            raise _err("engine_unavailable",
                       "ffmpeg/ffprobe absents : sous-titres "
                       "intégrés impossibles, rien écrit.")

        class _Ctx:
            job_id = "job_wave32_embedded"
            cancelled = False

            def progress(self, _fraction, _message):
                pass

        rendered = self.render(_Ctx(), {
            "project_id": clean["project_id"],
            "preset_id": "yourcut-apercu-rapide",
            "timeline_id": clean.get("timeline_id"),
            "include_before_after": False,
            "expected_revision": clean["expected_revision"]})
        render_id = rendered["artifact"]["render_id"]
        source = bundle_dir / "exports" / f"{render_id}.mp4"
        if not source.is_file():
            raise _err("export_not_available",
                       "Rendu source introuvable pour le mux "
                       "mov_text, rien publié.")
        exports_dir = bundle_dir / "exports"
        digest_seed = hashlib.sha256(json.dumps(
            {**clean, "render": rendered["artifact"]["sha256"],
             "cues": [[c["start_s"], c["end_s"], c["text"]]
                      for c in cues]},
            sort_keys=True).encode()).hexdigest()
        export_id = "exp_" + digest_seed[:24]
        final = exports_dir / f"{export_id}.mp4"
        language = "fra"
        for cue in cues:
            lang = (cue.get("style") or {}).get("language")
            if lang in ("fr", "en"):
                language = "fra" if lang == "fr" else "eng"
                break
        with tempfile.TemporaryDirectory(
                dir=exports_dir) as tmp:
            srt_path = Path(tmp) / "captions.srt"
            srt_path.write_text(_srt_content(cues),
                                encoding="utf-8")
            tmp_out = Path(tmp) / "embedded.mp4"
            proc = subprocess.run(
                [self.ffmpeg, "-y", "-v", "error", "-nostdin",
                 "-protocol_whitelist", "file",
                 "-i", str(source), "-i", str(srt_path),
                 "-map", "0:v:0", "-map", "0:a?", "-map", "1:0",
                 "-c:v", "copy", "-c:a", "copy",
                 "-c:s", "mov_text",
                 "-metadata:s:s:0", f"language={language}",
                 "-metadata:s:s:0", "title=YourCut subtitles",
                 "-movflags", "+faststart", str(tmp_out)],
                capture_output=True, text=True, timeout=600)
            if proc.returncode != 0 or not tmp_out.is_file():
                raise _err(
                    "export_failed",
                    "Mux mov_text en échec : "
                    + (proc.stderr or "")[-400:])
            probe = subprocess.run(
                [self.ffprobe, "-v", "error", "-show_streams",
                 "-of", "json", str(tmp_out)],
                capture_output=True, text=True, timeout=60)
            try:
                streams = json.loads(probe.stdout).get(
                    "streams") or []
            except ValueError:
                streams = []
            subtitle_streams = [
                st for st in streams
                if st.get("codec_type") == "subtitle"]
            if not subtitle_streams or \
                    subtitle_streams[0].get("codec_name") \
                    != "mov_text":
                raise _err(
                    "export_failed",
                    "Piste mov_text non prouvée par ffprobe : "
                    "export refusé plutôt que faux intégré.")
            data = tmp_out.read_bytes()
            _atomic_write(final, data)
        digest = hashlib.sha256(data).hexdigest()
        result = {
            "project_id": clean["project_id"],
            "timeline_id": timeline.get("id"),
            "revision": doc.get("revision"),
            "format": "mp4_subtitles",
            "artifact": {
                "artifact_id": export_id, "export_id": export_id,
                "format": "mp4_subtitles",
                "sha256": "sha256:" + digest,
                "bytes": len(data)},
            "subtitle_codec": "mov_text",
            "subtitle_language": language,
            "subtitle_streams": len(subtitle_streams),
            "render_id": render_id,
            "loss_report": [{
                "code": "embedded_subtitles",
                "severity": "info",
                "detail_fr":
                    f"{len(cues)} cues intégrées en piste "
                    "mov_text (style ASS non transporté par "
                    "mov_text, texte et timings oui) ; rendu "
                    "aperçu rapide, pas un master."}],
            "has_losses": False,
            "cue_count": len(cues),
            "clip_count": len(clips),
            "warnings": warnings,
            "unverified": [
                "Lecture de la piste mov_text dans un lecteur "
                "tiers non prouvée ici (ffprobe oui)"],
        }
        _atomic_write(exports_dir / f"{export_id}.json",
                      (json.dumps({**result,
                                   "file_name": final.name},
                                  ensure_ascii=False, indent=2)
                       + "\n").encode("utf-8"))
        return result

    def export(self, params: Mapping[str, Any]) -> dict:
        clean = validate_export_params(params)
        bundle_dir, doc = self._find_bundle(clean["project_id"])
        self._check_revision(doc, clean["expected_revision"])
        timeline = self._timeline(doc, clean.get("timeline_id"))
        clips = self._clips(timeline, doc)
        cues, warnings = self._cues(doc)
        fmt = clean["format"]
        if fmt == "mp4_subtitles":
            return self._export_embedded_subtitles(
                clean, bundle_dir, doc, timeline, clips, cues,
                warnings)
        if fmt in ("aaf", "project"):
            # Lot 14 : 843 AAF (CFB) / 845 projet complet (ZIP),
            # contenu binaire, limites dans le rapport.
            from yourcut.mcp.export_lot14 import (
                aaf_cfb_bytes, project_zip_bytes)
            if fmt == "aaf":
                normalized = dict(timeline)
                normalized["clips"] = clips
                assets = {a.get("id"): a
                          for a in doc.get("assets") or []
                          if isinstance(a, dict)}
                content = aaf_cfb_bytes(
                    normalized, assets, clean["project_id"],
                    doc.get("revision"))
                report = [{
                    "code": "aaf_cfb_container",
                    "severity": "warning",
                    "detail_fr": "Conteneur CFB (Header-2/"
                                 "timeline/manifest) ; modèle "
                                 "d'objets AAF Edit Protocol "
                                 "non produit (FilmCraft Rust "
                                 "non branché), ouverture "
                                 "Avid/Premiere non prouvée."}]
                ext = "aaf"
            else:
                content, report = project_zip_bytes(bundle_dir,
                                                    doc)
                ext = "zip"
        elif fmt in ("srt", "vtt", "ass"):
            if not cues:
                raise _err("export_not_available",
                           "Aucun sous-titre dans le projet : export "
                           f"{fmt.upper()} impossible, rien écrit.")
            # ASS (vague 12) transporte le style fermé des cues ;
            # SRT/VTT restent texte seul, dit dans le rapport.
            content = (_srt_content(cues) if fmt == "srt"
                       else _vtt_content(cues) if fmt == "vtt"
                       else _ass_content(cues))
            report = [{"code": "captions_only", "severity": "info",
                       "detail_fr": f"{len(cues)} cues exportées ; "
                                    "timeline/clips non transportés "
                                    f"par {fmt.upper()}."}]
            ext = fmt
        else:
            normalized = dict(timeline)
            normalized["clips"] = clips
            assets = {a.get("id"): a for a in doc.get("assets") or []
                      if isinstance(a, dict)}
            settings = doc.get("settings") or {}
            fps = self._fps({}, settings)
            caption_tracks = [t for t in doc.get("captions") or []
                              if isinstance(t, dict)]
            try:
                outcome = export_interchange(
                    fmt, normalized, assets=assets, fps=fps,
                    captions=caption_tracks)
            except InterchangeError as exc:
                raise _err(exc.code, str(exc)) from exc
            content = outcome.content
            report = [{"code": entry.code, "severity": entry.severity,
                       "detail_fr": entry.message,
                       "clip_id": entry.clip_id, "track": entry.track}
                      for entry in outcome.report]
            ext = {"otio": "otio", "edl": "edl",
                   "fcpxml": "fcpxml"}[fmt]
        data = (content if isinstance(content, bytes)
                else content.encode("utf-8"))
        digest = hashlib.sha256(data).hexdigest()
        export_id = "exp_" + hashlib.sha256(json.dumps(
            {**clean, "sha256": digest}, sort_keys=True).encode()
        ).hexdigest()[:24]
        exports_dir = bundle_dir / "exports"
        final = exports_dir / f"{export_id}.{ext}"
        replayed_file = final.is_file() \
            and _sha256_file(final) == digest
        if not replayed_file:
            _atomic_write(final, data)
        result = {
            "project_id": clean["project_id"],
            "timeline_id": timeline.get("id"),
            "revision": doc.get("revision"),
            "format": fmt,
            "artifact": {
                "artifact_id": export_id, "export_id": export_id,
                "format": fmt, "sha256": "sha256:" + digest,
                "bytes": len(data),
            },
            "loss_report": report,
            "has_losses": any(e["severity"] == "loss" for e in report),
            "cue_count": len(cues),
            "clip_count": len(clips),
            "warnings": warnings,
            "unverified": [
                "Ouverture dans le logiciel cible (Premiere/Resolve/"
                "Final Cut) non prouvée ici",
                "Round-trip import de ce fichier non prouvé",
            ],
        }
        if clean.get("handoff_target"):
            result["handoff"] = self._handoff_manifest(
                bundle_dir, doc, timeline, clips, clean, result)
        if clean.get("consolidate_media"):
            # Lot36 (846) : paquet consolidé local réimportable.
            result["consolidated"] = self._consolidate_media(
                bundle_dir, doc, timeline, clips, clean, export_id)
        _atomic_write(exports_dir / f"{export_id}.json",
                      (json.dumps({**result, "file_name": final.name},
                                  ensure_ascii=False, indent=2)
                       + "\n").encode("utf-8"))
        return result

    def _consolidate_media(self, bundle_dir, doc, timeline, clips,
                           clean, export_id) -> dict:
        """Lot36 (846) : médias consolidés, paquet local réimportable.

        Pour chaque asset utilisé par la timeline : plages source
        réellement utilisées (source_in + durée×vitesse) élargies
        des handles, chevauchements fusionnés, extraction ffmpeg
        ré-encodée (trim exact à l'image, pas de copie keyframe
        approximative), ZIP ``exports/<export_id>-consolidated.zip``
        contenant ``media/…``, un ``yourcut.json`` relinké (nouveaux
        assets par plage, clips repointés, source_in recalculé) et
        ``consolidation-manifest.json`` (hash par fichier). Les
        assets non utilisés sont exclus (dit dans le manifeste) ;
        images copiées telles quelles ; aucun envoi externe.
        """
        handle_s = clean.get("handle_ms", 500) / 1000.0
        # Plages par asset.
        ranges_by_asset: dict[str, list[list[float]]] = {}
        clip_range: dict[str, tuple[str, float, float]] = {}
        for clip in clips:
            asset_id = clip.get("asset")
            if not asset_id:
                continue
            speed_raw = clip.get("speed", 1)
            if isinstance(speed_raw, dict):
                speed = float(speed_raw["num"]) / float(
                    speed_raw["den"])
            elif isinstance(speed_raw, (int, float)) \
                    and not isinstance(speed_raw, bool):
                speed = float(speed_raw)
            else:
                raise _err("invalid_bundle",
                           f"Clip {clip.get('id')} : speed invalide.")
            src_in = clip.get("source_in_ticks", 0) \
                / TICKS_PER_SECOND
            src_dur = clip["duration_ticks"] / TICKS_PER_SECOND \
                * speed
            clip_range[str(clip.get("id"))] = (
                str(asset_id), src_in, src_in + src_dur)
            ranges_by_asset.setdefault(str(asset_id), []).append(
                [max(0.0, src_in - handle_s),
                 src_in + src_dur + handle_s])
        if not ranges_by_asset:
            raise _err("consolidate_not_available",
                       "Aucun clip avec asset : rien à consolider.")
        exports_dir = bundle_dir / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        work = exports_dir / f".tmp-consolidated-{export_id}"
        if work.exists():
            shutil.rmtree(work)
        (work / "media").mkdir(parents=True)
        manifest_assets = []
        new_assets = []
        # (asset_id, range_start, range_end) -> nouvel asset id
        range_asset: dict[tuple, str] = {}
        try:
            for asset_id in sorted(ranges_by_asset):
                asset, path = self._asset_file(
                    bundle_dir, doc, asset_id)
                probe = self._probe(path)
                streams = probe.get("streams") or []
                has_video = any(s.get("codec_type") == "video"
                                for s in streams)
                has_audio = any(s.get("codec_type") == "audio"
                                for s in streams)
                duration = float(
                    (probe.get("format") or {}).get("duration") or 0)
                merged: list[list[float]] = []
                for start, end in sorted(ranges_by_asset[asset_id]):
                    end = min(end, duration) if duration else end
                    if merged and start <= merged[-1][1] + 0.001:
                        merged[-1][1] = max(merged[-1][1], end)
                    else:
                        merged.append([start, end])
                kind = asset.get("kind") or (
                    "video" if has_video else "audio")
                for index, (start, end) in enumerate(merged):
                    new_id = f"{asset_id}__c{index}"
                    range_asset[(asset_id, start, end)] = new_id
                    if kind == "image" or (
                            has_video and duration <= 0.05):
                        ext = path.suffix.lower().lstrip(".") or "png"
                        rel = f"media/{new_id}.{ext}"
                        shutil.copyfile(path, work / rel)
                        out_dur = duration
                    elif has_video:
                        rel = f"media/{new_id}.mp4"
                        args = [
                            "-v", "error", "-y",
                            "-protocol_whitelist", "file",
                            "-ss", f"{start:.3f}",
                            "-i", str(path),
                            "-t", f"{max(0.04, end - start):.3f}",
                            "-map", "0:v:0"]
                        if has_audio:
                            args += ["-map", "0:a:0?"]
                        args += ["-c:v", "libx264", "-preset",
                                 "veryfast", "-crf", "18",
                                 "-pix_fmt", "yuv420p"]
                        if has_audio:
                            args += ["-c:a", "aac", "-b:a", "192k"]
                        args.append(str(work / rel))
                        proc = self._run_simple(self.ffmpeg, args)
                        if proc.returncode != 0:
                            raise _err(
                                "consolidate_failed",
                                f"Extraction consolidée échouée "
                                f"pour {asset_id} plage {index}.")
                        out_dur = end - start
                    else:
                        rel = f"media/{new_id}.m4a"
                        proc = self._run_simple(self.ffmpeg, [
                            "-v", "error", "-y",
                            "-protocol_whitelist", "file",
                            "-ss", f"{start:.3f}",
                            "-i", str(path),
                            "-t", f"{max(0.04, end - start):.3f}",
                            "-map", "0:a:0", "-c:a", "aac",
                            "-b:a", "192k", str(work / rel)])
                        if proc.returncode != 0:
                            raise _err(
                                "consolidate_failed",
                                f"Extraction consolidée échouée "
                                f"pour {asset_id} plage {index}.")
                        out_dur = end - start
                    produced = work / rel
                    digest = _sha256_file(produced)
                    entry = {
                        "source_asset_id": asset_id,
                        "consolidated_asset_id": new_id,
                        "file": rel,
                        "source_range_s": [round(start, 3),
                                           round(end, 3)],
                        "duration_s": round(out_dur, 3),
                        "sha256": "sha256:" + digest,
                        "bytes": produced.stat().st_size,
                        "kind": kind,
                    }
                    manifest_assets.append(entry)
                    new_assets.append({
                        "id": new_id, "kind": kind,
                        "created_month": asset.get(
                            "created_month", "2026-12"),
                        "sha256": digest, "paths": [rel],
                        **({"rights": asset["rights"]}
                           if asset.get("rights") else {}),
                    })
            # Document relinké : clips repointés sur la plage qui
            # contient leur source, source_in recalculé.
            new_doc = copy.deepcopy(doc)
            new_doc["assets"] = new_assets
            for tl in new_doc.get("timelines") or []:
                if not isinstance(tl, dict) \
                        or tl.get("id") != timeline.get("id"):
                    continue
                for clip in tl.get("clips") or []:
                    if not isinstance(clip, dict):
                        continue
                    info = clip_range.get(str(clip.get("id")))
                    if not info:
                        continue
                    asset_id, src_in, _src_end = info
                    for (aid, start, end), new_id in \
                            range_asset.items():
                        if aid == asset_id \
                                and start - 0.001 <= src_in < end:
                            clip["asset"] = new_id
                            if "asset_id" in clip:
                                clip["asset_id"] = new_id
                            clip["source_in_ticks"] = int(round(
                                (src_in - start)
                                * TICKS_PER_SECOND))
                            break
            used_ids = set(ranges_by_asset)
            excluded = [a.get("id") for a in doc.get("assets") or []
                        if isinstance(a, dict)
                        and a.get("id") not in used_ids]
            manifest = {
                "schema": "yourcut.consolidated-media/v1",
                "project_id": clean["project_id"],
                "timeline_id": timeline.get("id"),
                "handle_ms": clean.get("handle_ms", 500),
                "assets": manifest_assets,
                "excluded_unused_asset_ids": excluded,
                "relink_fr": "Décompresser, ouvrir yourcut.json : "
                             "clips repointés sur media/ consolidé, "
                             "source_in recalculé (handles inclus).",
                "limits_fr": [
                    "Trim ré-encodé h264/aac (pas de copie "
                    "bit-exacte des originaux)",
                    "Effets/transitions restent dans yourcut.json, "
                    "non appliqués aux médias consolidés",
                    "Assets non utilisés par cette timeline exclus",
                ],
            }
            (work / "yourcut.json").write_text(
                json.dumps(new_doc, ensure_ascii=False, indent=2),
                encoding="utf-8")
            (work / "consolidation-manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8")
            package_name = f"{export_id}-consolidated.zip"
            package_path = exports_dir / package_name
            tmp_package = work / "package.zip"
            stamp = zipfile.ZipInfo(
                "x", date_time=(1980, 1, 1, 0, 0, 0))
            with zipfile.ZipFile(tmp_package, "w",
                                 zipfile.ZIP_STORED) as archive:
                for file_path in sorted(work.rglob("*")):
                    if file_path.is_file() \
                            and file_path != tmp_package:
                        info = zipfile.ZipInfo(
                            str(file_path.relative_to(work)),
                            date_time=stamp.date_time)
                        info.compress_type = zipfile.ZIP_STORED
                        info.external_attr = 0o600 << 16
                        archive.writestr(
                            info, file_path.read_bytes())
            os.replace(tmp_package, package_path)
            return {
                "package_id": export_id + "-consolidated",
                "format": "zip",
                "sha256": "sha256:" + _sha256_file(package_path),
                "bytes": package_path.stat().st_size,
                "handle_ms": clean.get("handle_ms", 500),
                "asset_count": len(manifest_assets),
                "assets": manifest_assets,
                "excluded_unused_asset_ids": excluded,
                "reimportable": True,
                "limits_fr": manifest["limits_fr"],
            }
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @staticmethod
    def _handoff_manifest(bundle_dir, doc, timeline, clips,
                          clean, result) -> dict:
        """Manifeste de remise local (1294/1296/1297).

        Écrit exports/<export_id>-handoff-<target>.json : pistes,
        clips audio/vidéo, gains, format d'échange, rapport de
        pertes repris, cible d'ouverture manuelle. Stems WAV non
        générés ici (dit), ouverture dans Audition/Fusion/Fairlight
        non prouvée (licence/logiciel de l'utilisateur), aucun
        envoi externe.
        """
        target = clean["handoff_target"]
        tracks: dict = {}
        for clip in clips:
            track = str(clip.get("track") or "?")
            entry = tracks.setdefault(track, {
                "track": track,
                "kind": "audio" if track[:1].upper() == "A"
                else "video",
                "clips": []})
            entry["clips"].append({
                "clip_id": clip.get("id"),
                "asset_id": clip.get("asset"),
                "start_ticks": clip.get("start_ticks"),
                "duration_ticks": clip.get("duration_ticks"),
                "gain_db": clip.get("gain_db", 0)})
        manifest = {
            "schema": "yourcut.handoff.v1", "target": target,
            "project_id": clean["project_id"],
            "timeline_id": timeline.get("id"),
            "exchange_format": clean["format"],
            "exchange_artifact_id": result["artifact"]["export_id"],
            "exchange_sha256": result["artifact"]["sha256"],
            "tracks": [tracks[k] for k in sorted(tracks)],
            "audio_sample_rate_target_hz": 48000
            if target in ("audition", "fairlight") else None,
            "stems_generated": False,
            "loss_report": result["loss_report"],
            "open_instructions_fr": {
                "audition": "Ouvrir le fichier d'échange dans "
                            "Adobe Audition (licence utilisateur) "
                            "puis relier les médias du bundle.",
                "fusion": "Importer le fichier d'échange dans "
                          "DaVinci Resolve/Fusion puis relier "
                          "les médias du bundle.",
                "fairlight": "Importer le fichier d'échange dans "
                             "DaVinci Resolve (page Fairlight) "
                             "puis relier les médias du bundle.",
            }[target],
            "unverified": [
                "Ouverture réelle dans le logiciel cible non "
                "prouvée ici",
                "Stems WAV 48 kHz non générés par cette remise",
                "Round-trip retour non prouvé"],
        }
        data = (json.dumps(manifest, ensure_ascii=False, indent=2)
                + "\n").encode("utf-8")
        handoff_id = (result["artifact"]["export_id"]
                      + f"-handoff-{target}")
        _atomic_write(bundle_dir / "exports" / f"{handoff_id}.json",
                      data)
        return {"target": target, "handoff_id": handoff_id,
                "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "tracks": manifest["tracks"],
                "audio_sample_rate_target_hz":
                    manifest["audio_sample_rate_target_hz"],
                "stems_generated": False,
                "loss_report": result["loss_report"],
                "open_instructions_fr":
                    manifest["open_instructions_fr"],
                "unverified": manifest["unverified"]}


def _sanitize_cue_text(text: str) -> str:
    """Texte de cue sûr pour SRT/VTT : pas d'override ASS, pas de
    faux marqueur de timing, lignes bornées."""
    cleaned = re.sub(r"\{[^}]*\}", "", text)
    cleaned = cleaned.replace("-->", "->").replace("\r", " ")
    lines = [line.strip() for line in cleaned.split("\n")
             if line.strip()][:4]
    return "\n".join(lines) or "…"


def _timestamp(seconds: float, *, comma: bool) -> str:
    total_ms = int(round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    sep = "," if comma else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def _cue_display_text(cue: dict) -> str:
    """Texte affiché d'une cue (vague 13, gestion des lignes).

    Sans ``rewrap`` : texte sanitisé historique (4 lignes max).
    Avec ``rewrap=true`` : mots redécoupés en au plus
    ``max_lines`` lignes (défaut 2, borné 1-4) équilibrées en
    longueur ; aucun mot perdu, texte stocké inchangé. Un mot
    plus long que la cible reste entier sur sa ligne."""
    style = cue.get("style") or {}
    if not style.get("rewrap"):
        return _sanitize_cue_text(cue["text"])
    max_lines = style.get("max_lines", 2)
    if isinstance(max_lines, bool) or not isinstance(max_lines, int) \
            or not 1 <= max_lines <= 4:
        max_lines = 2
    words = _sanitize_cue_text(cue["text"]).replace("\n", " ").split()
    if not words:
        return "…"
    if max_lines == 1:
        return " ".join(words)
    total = sum(len(w) for w in words) + len(words) - 1
    target = -(-total // max_lines)
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        # Nouvelle ligne si elle rapproche de la cible et qu'il
        # reste des lignes ; la dernière ligne prend le reste.
        if current and len(lines) < max_lines - 1 and \
                abs(len(candidate) - target) > \
                abs(len(current) - target):
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return "\n".join(lines[:max_lines]) if len(lines) <= max_lines \
        else "\n".join(lines[:max_lines - 1]
                        + [" ".join(lines[max_lines - 1:])])


def _srt_content(cues: list[dict]) -> str:
    blocks = []
    for index, cue in enumerate(cues, 1):
        blocks.append(
            f"{index}\n{_timestamp(cue['start_s'], comma=True)} --> "
            f"{_timestamp(cue['end_s'], comma=True)}\n"
            f"{_cue_display_text(cue)}\n")
    return "\n".join(blocks)


# Style sous-titres vague 12 : familles génériques -> polices
# réelles résolues par fontconfig/libass sur la machine de rendu ;
# couleurs nommées fermées -> BGR ASS (&HAABBGGRR).
_CAPTION_FONTS = {"sans": "DejaVu Sans", "serif": "DejaVu Serif",
                  "mono": "DejaVu Sans Mono"}
_CAPTION_COLOR_HEX = {
    "white": "FFFFFF", "black": "000000", "yellow": "FFFF00",
    "cyan": "00FFFF", "green": "00FF00", "red": "FF0000",
    "blue": "0000FF", "magenta": "FF00FF"}
_CAPTION_ALIGNMENT = {"bottom": 2, "center": 5, "top": 8}


def _ass_color(name: str) -> str:
    rgb = _CAPTION_COLOR_HEX[name]
    return f"&H00{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}"


def _ass_content(cues: list[dict], width: int = 1920,
                 height: int = 1080) -> str:
    """ASS avec un style par combinaison de style de cue (vague 12).

    Défauts = rendu historique approché (sans 48, blanc, contour
    noir, bas centré) ; chaque champ de style fermé de la cue
    remplace le défaut correspondant. ``style_preset`` fermé (L9)
    pose les défauts de ``caption_preset_style`` (source unique
    partagée avec le burn-in engines/captions) et tout champ
    explicite écrase le défaut correspondant ; shorts-quantum
    force majuscules + ancre 71,5 % (position ignoré). Texte
    sanitisé comme SRT (aucun override {..} injectable)."""
    from yourcut.engines.captions.engine import caption_preset_style
    styles: dict[tuple, str] = {}
    events = []
    for cue in cues:
        style = cue.get("style") or {}
        preset_name = style.get("style_preset")
        preset = (caption_preset_style(preset_name, width, height)
                  if preset_name in ("shorts-quantum", "broadcast")
                  else None)
        family = style.get("font_family")
        font_name = (_CAPTION_FONTS[family] if family in _CAPTION_FONTS
                     else preset["font_name"] if preset
                     else _CAPTION_FONTS["sans"])
        # Défense en profondeur : _cues borne déjà 12..200, mais
        # une taille brute ne doit jamais s'injecter dans la
        # ligne Style ASS (repli preset/défaut, comme les couleurs).
        size = style.get("font_size_px")
        if isinstance(size, bool) or not isinstance(size, int) \
                or not 12 <= size <= 200:
            size = preset["font_size"] if preset else 48
        color = style.get("text_color", "white")
        if color not in _CAPTION_COLOR_HEX:
            color = "white"
        background = style.get("background_color", "none")
        if background not in ("none", "black", "white"):
            background = "none"
        if preset_name == "shorts-quantum":
            alignment, margin_v = preset["alignment"], preset["margin_v"]
        elif "position" in style \
                and style["position"] in _CAPTION_ALIGNMENT:
            alignment = _CAPTION_ALIGNMENT[style["position"]]
            margin_v = preset["margin_v"] if preset else 40
        elif preset:
            alignment, margin_v = preset["alignment"], preset["margin_v"]
        else:
            alignment, margin_v = _CAPTION_ALIGNMENT["bottom"], 40
        outline = preset["outline"] if preset else 2
        shadow = preset["shadow"] if preset else 0
        margin_lr = preset["margin_lr"] if preset else 40
        bold = -1 if preset else 0
        karaoke = bool(style.get("caption_karaoke"))
        key = (font_name, size, color, background, alignment,
               margin_v, outline, shadow, margin_lr, bold,
               bool(preset), karaoke)
        if key not in styles:
            styles[key] = f"YC{len(styles)}"
        text = _cue_display_text(cue).replace("\n", "\\N")
        prefix = ""
        if preset:
            prefix = preset["pos"]
            if preset["uppercase"]:
                text = text.upper()
        # Lot wave32 (577) : animation de sous-titre en tags ASS
        # construits par le moteur (aucun tag libre).
        animation = style.get("caption_animation", "none")
        anim_prefix = {
            "fade": "{\\fad(150,150)}",
            "pop": "{\\fscx60\\fscy60\\t(0,180,\\fscx100\\fscy100)}",
            "rise": "{\\fad(120,0)\\fscy70\\t(0,220,\\fscy100)}",
        }.get(animation, "")
        plain = text.replace("\\N", " ")
        if karaoke:
            # 579 : remplissage karaoké mot à mot (\\kf en
            # centisecondes, timings proportionnels déclarés).
            from yourcut.core.wave32 import word_timings
            parts = []
            for word, w_start, w_end in word_timings(
                    plain, cue["start_s"], cue["end_s"]):
                centis = max(1, int(round((w_end - w_start) * 100)))
                parts.append(f"{{\\kf{centis}}}{word} ")
            events.append(
                f"Dialogue: 0,{_ass_timestamp(cue['start_s'])},"
                f"{_ass_timestamp(cue['end_s'])},{styles[key]},,0,0,0,,"
                f"{prefix}{anim_prefix}{''.join(parts).strip()}")
        elif style.get("caption_dynamic"):
            # 576 : sous-titre dynamique — un événement par mot,
            # mot courant surligné, reste en couleur de base.
            from yourcut.core.wave32 import word_timings
            timings = word_timings(plain, cue["start_s"],
                                   cue["end_s"])
            highlight = "yellow" if color != "yellow" else "cyan"
            for index, (word, w_start, w_end) in enumerate(timings):
                rendered = []
                for other_index, (other, _s, _e) in enumerate(
                        timings):
                    if other_index == index:
                        rendered.append(
                            "{\\c" + _ass_color(highlight)
                            + "\\b1}" + other
                            + "{\\c" + _ass_color(color) + "\\b0}")
                    else:
                        rendered.append(other)
                events.append(
                    f"Dialogue: 0,{_ass_timestamp(w_start)},"
                    f"{_ass_timestamp(w_end)},{styles[key]},,0,0,0,,"
                    f"{prefix}{anim_prefix}{' '.join(rendered)}")
            if not timings:
                events.append(
                    f"Dialogue: 0,{_ass_timestamp(cue['start_s'])},"
                    f"{_ass_timestamp(cue['end_s'])},{styles[key]},,0,0,0,,"
                    f"{prefix}{anim_prefix}{text}")
        else:
            events.append(
                f"Dialogue: 0,{_ass_timestamp(cue['start_s'])},"
                f"{_ass_timestamp(cue['end_s'])},{styles[key]},,0,0,0,,"
                f"{prefix}{anim_prefix}{text}")
    lines = [
        "[Script Info]", "Title: YourCut captions",
        "ScriptType: v4.00+", f"PlayResX: {width}",
        f"PlayResY: {height}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding",
    ]
    for (font_name, size, color, background, alignment, margin_v,
         outline, shadow, margin_lr, bold, has_preset,
         karaoke), name in styles.items():
        # background none = contour (BorderStyle 1) ; sinon fond
        # plein opaque (BorderStyle 3, BackColour = fond).
        if background == "none":
            border_style = 1
            back = "&H00000000" if has_preset else "&H80000000"
            outline_color = _ass_color(
                "white" if color == "black" else "black")
        else:
            border_style, back = 3, _ass_color(background)
            outline_color = back
        # Karaoké : primaire = couleur chantée (remplie),
        # secondaire = couleur non encore chantée (blanc/gris).
        secondary = (_ass_color("white") if karaoke
                     and color != "white" else
                     "&H00B0B0B0" if karaoke else
                     "&H000000FF" if has_preset
                     else _ass_color(color))
        lines.append(
            f"Style: {name},{font_name},{size},"
            f"{_ass_color(color)},{secondary},"
            f"{outline_color},{back},{bold},0,0,0,100,100,0,0,"
            f"{border_style},{outline},{shadow},{alignment},"
            f"{margin_lr},{margin_lr},{margin_v},1")
    lines += ["", "[Events]",
              "Format: Layer, Start, End, Style, Name, MarginL, "
              "MarginR, MarginV, Effect, Text", *events, ""]
    return "\n".join(lines)

def _ass_timestamp(seconds: float) -> str:
    total_cs = int(round(seconds * 100))
    hours, rem = divmod(total_cs, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _vtt_content(cues: list[dict]) -> str:
    blocks = ["WEBVTT\n"]
    for cue in cues:
        blocks.append(
            f"{_timestamp(cue['start_s'], comma=False)} --> "
            f"{_timestamp(cue['end_s'], comma=False)}\n"
            f"{_cue_display_text(cue)}\n")
    return "\n".join(blocks)


def register_render_job(manager: Any, root: str | Path) -> RenderEngine:
    """Enregistre le kind ``render`` (approbation renforcée).

    ``job_start`` direct est refusé par le manager pour ce kind ;
    seul ``render_create`` approuvé passe par ``start_approved``.
    """
    engine = RenderEngine(root)
    manager.register("render", engine.render,
                     approval_level="enhanced",
                     validate=validate_render_params)
    return engine
