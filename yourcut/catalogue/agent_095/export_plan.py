"""Agent 95 — métadonnées, espaces colorimétriques, HDR, exports (828-836).

Logique pure de planification/validation, aucun encodage ici : les moteurs
séparés existants (FFmpeg/MLT en processus enfant, FilmCraft) exécutent.
Skills appliqués :
- vibe-coding-security-audit : métadonnées supprimées par défaut
  (``-map_metadata -1`` côté moteur), allowlist stricte à l'écriture,
  jamais de GPS/appareil/secret, aucun chemin/URL/argument libre,
  validation serveur (ici : avant tout appel moteur), erreurs génériques.
- design-premium : feedback immédiat + annulation, progression honnête
  annulable, pires moments conçus (quota/taille GIF, erreur, vide),
  reduced-motion, une seule famille d'icônes, micro-textes humains.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "FEATURES", "ExportError", "sanitize_metadata", "validate_colorspace",
    "hdr_plan", "export_plan", "validate_output_name", "validate_asset_id",
]

FEATURES = {
    828: {"name": "Gestion des métadonnées.", "status": "codee_non_prouvee",
          "ai_tool": "yourcut.media.metadata.manage", "engine": "ffmpeg_separe+ffprobe"},
    829: {"name": "Gestion des espaces colorimétriques.", "status": "codee_non_prouvee",
          "ai_tool": "yourcut.color.colorspace.manage", "engine": "filmcraft_color"},
    830: {"name": "Gestion des fichiers HDR.", "status": "codee_non_prouvee",
          "ai_tool": "yourcut.color.hdr.manage", "engine": "filmcraft_color"},
    831: {"name": "Exportation MP4.", "status": "moteur_separe",
          "ai_tool": "yourcut.export.mp4", "engine": "ffmpeg_separe|mlt_separe"},
    832: {"name": "Exportation MOV.", "status": "a_creer",
          "ai_tool": "yourcut.export.mov", "engine": "a_creer_ffmpeg_prores"},
    833: {"name": "Exportation MKV.", "status": "moteur_separe",
          "ai_tool": "yourcut.export.mkv", "engine": "ffmpeg_separe"},
    834: {"name": "Exportation WebM.", "status": "moteur_separe",
          "ai_tool": "yourcut.export.webm", "engine": "mlt_separe"},
    835: {"name": "Exportation GIF.", "status": "a_creer",
          "ai_tool": "yourcut.export.gif", "engine": "a_creer_ffmpeg_palette"},
    836: {"name": "Exportation audio seule.", "status": "moteur_separe",
          "ai_tool": "yourcut.export.audio_only", "engine": "ffmpeg_separe|mlt_separe"},
}


class ExportError(ValueError):
    """Refus typé, message humain (design-premium règle 7), sans détail interne."""


# --- 828 métadonnées -------------------------------------------------------
_SAFE_KEYS = {"title", "artist", "album", "comment", "copyright", "genre",
              "language", "description"}
_FORBIDDEN_SUBSTR = ("gps", "location", "latitude", "longitude", "device",
                     "serial", "token", "password", "secret", "key", "imei",
                     "uuid", "path", "url", "encoder", "creation_time")
_MAX_VALUE = 300


def sanitize_metadata(metadata, mode="strip"):
    """strip (défaut, vie privée) | keep_safe | write (allowlist seulement).

    Retourne (retenues, supprimées triées). Toute clé sensible fournie en
    mode write est refusée plutôt que silencieusement gardée.
    """
    if mode not in ("strip", "keep_safe", "write"):
        raise ExportError("Mode métadonnées inconnu : strip, keep_safe ou write.")
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise ExportError("Métadonnées invalides : objet attendu.")
    kept, removed = {}, []
    for raw_key, value in metadata.items():
        key = str(raw_key).strip().lower()
        if mode == "strip":
            removed.append(key)
            continue
        if any(s in key for s in _FORBIDDEN_SUBSTR) or key not in _SAFE_KEYS:
            if mode == "write":
                raise ExportError(
                    f"Métadonnée refusée : « {key} » n'est pas dans la liste "
                    "autorisée (vie privée : GPS, appareil et secrets exclus).")
            removed.append(key)
            continue
        if not isinstance(value, str) or not value.strip():
            raise ExportError(f"Métadonnée « {key} » : texte non vide attendu.")
        if len(value) > _MAX_VALUE or any(ord(c) < 32 for c in value):
            raise ExportError(
                f"Métadonnée « {key} » trop longue ou avec caractères de contrôle.")
        kept[key] = value.strip()
    return kept, sorted(removed)


# --- 829 espaces colorimétriques -------------------------------------------
_COLORSPACES = {
    # id: (primaries, transfer, matrix, range, min_bit_depth)
    "rec709": ("bt709", "bt709", "bt709", "limited", 8),
    "srgb": ("bt709", "iec61966-2-1", "rgb", "full", 8),
    "rec601": ("smpte170m", "bt601", "smpte170m", "limited", 8),
    "p3_d65": ("smpte432", "bt709", "bt709", "limited", 10),
    "rec2020_sdr": ("bt2020", "bt2020-10", "bt2020nc", "limited", 10),
    "rec2020_pq": ("bt2020", "smpte2084", "bt2020nc", "limited", 10),
    "rec2020_hlg": ("bt2020", "arib-std-b67", "bt2020nc", "limited", 10),
}


def validate_colorspace(colorspace, bit_depth=8):
    if colorspace not in _COLORSPACES:
        raise ExportError(
            "Espace colorimétrique inconnu. Choix : " + ", ".join(sorted(_COLORSPACES)) + ".")
    if not isinstance(bit_depth, int) or isinstance(bit_depth, bool) or bit_depth not in (8, 10, 12):
        raise ExportError("Profondeur de bits : 8, 10 ou 12.")
    primaries, transfer, matrix, rng, min_depth = _COLORSPACES[colorspace]
    if bit_depth < min_depth:
        raise ExportError(
            f"{colorspace} exige au moins {min_depth} bits (reçu {bit_depth}) : "
            "évite les bandes de couleur, choisis 10 bits ou Rec.709.")
    return {"id": colorspace, "primaries": primaries, "transfer": transfer,
            "matrix": matrix, "range": rng, "bit_depth": bit_depth,
            "hdr": transfer in ("smpte2084", "arib-std-b67"),
            "qa_tags": {"color_primaries": primaries, "color_trc": transfer,
                        "color_space": matrix, "color_range": rng}}


# --- 830 HDR ----------------------------------------------------------------
def hdr_plan(colorspace="rec2020_pq", bit_depth=10, container="mp4",
             mastering_max_nits=None, max_cll=None, max_fall=None):
    cs = validate_colorspace(colorspace, bit_depth)
    if not cs["hdr"]:
        raise ExportError("HDR exige PQ (HDR10) ou HLG : choisis rec2020_pq ou rec2020_hlg.")
    if container not in ("mp4", "mov", "mkv", "webm"):
        raise ExportError("Conteneur HDR : mp4, mov, mkv ou webm (jamais GIF/audio).")
    for label, v, hi in (("mastering_max_nits", mastering_max_nits, 10000),
                         ("max_cll", max_cll, 10000), ("max_fall", max_fall, 10000)):
        if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool)
                              or not 0 < v <= hi):
            raise ExportError(f"{label} : entre 0 et {hi} cd/m², ou absent si inconnu.")
    if max_cll is not None and max_fall is not None and max_fall > max_cll:
        raise ExportError("MaxFALL ne peut pas dépasser MaxCLL.")
    warnings = []
    if mastering_max_nits is None and max_cll is None:
        warnings.append("Aucune luminance maîtrisée : tone mapping sur valeur par défaut, "
                        "aperçu SDR à vérifier avant livraison.")
    return {"colorspace": cs, "container": container,
            "static_metadata": {"mastering_max_nits": mastering_max_nits,
                                "max_cll": max_cll, "max_fall": max_fall},
            "tone_map_preview_required": True, "warnings": warnings,
            "qa": ["ffprobe: transfer/primaries/matrix", "mdcv/clli ou Colour MKV présents",
                   "aperçu tone-mappé vérifié"]}


# --- 831-836 exports ---------------------------------------------------------
_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,79}$")
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} \
    | {f"LPT{i}" for i in range(1, 10)}

# Catalogue fermé : conteneur -> (codecs vidéo, codecs audio, moteur, preset)
_CONTAINERS = {
    "mp4": ({"h264", "hevc", "av1"}, {"aac", "mp3"}, "ffmpeg_separe", "youtube-1080p"),
    "mov": ({"prores_422_hq", "prores_4444", "hevc"}, {"pcm_s24le", "aac"},
            "a_creer_ffmpeg_prores", "yourcut-master-prores"),
    "mkv": ({"av1", "hevc", "h264"}, {"opus", "aac", "flac"}, "ffmpeg_separe", "av1-libre"),
    "webm": ({"vp9", "av1"}, {"opus"}, "mlt_separe", "webm-vp9"),
    "gif": ({"gif"}, set(), "a_creer_ffmpeg_palette", None),
    "wav": (set(), {"pcm_s16le", "pcm_s24le"}, "ffmpeg_separe", "audio-wav"),
    "mp3": (set(), {"mp3"}, "a_creer_ffmpeg_audio", None),
    "m4a": (set(), {"aac"}, "a_creer_ffmpeg_audio", None),
    "flac": (set(), {"flac"}, "a_creer_ffmpeg_audio", None),
    "opus": (set(), {"opus"}, "a_creer_ffmpeg_audio", None),
}
_AUDIO_ONLY = {"wav", "mp3", "m4a", "flac", "opus"}


def validate_asset_id(asset_id):
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id) \
            or "://" in asset_id or "/" in asset_id or "\\" in asset_id:
        raise ExportError("Asset invalide : identifiant opaque attendu, aucun chemin ni URL.")
    return asset_id


def validate_output_name(name, container):
    if not isinstance(name, str) or "/" in name or "\\" in name or ".." in name \
            or not _NAME_RE.match(name.strip()):
        raise ExportError("Nom de sortie invalide : nom simple, sans dossier ni « .. ».")
    stem = name.strip()
    if stem.rsplit(".", 1)[0].upper() in _RESERVED:
        raise ExportError("Nom de sortie réservé par Windows : choisis-en un autre.")
    ext = "." + container
    if not stem.lower().endswith(ext):
        stem += ext
    return stem


def export_plan(container, asset_id, output_name, video_codec=None, audio_codec=None,
                width=1920, height=1080, fps=30, duration_s=None,
                colorspace="rec709", bit_depth=8, metadata=None,
                metadata_mode="strip", loop=None):
    """Plan fermé et déterministe ; aucun argument moteur libre n'en sort."""
    if container not in _CONTAINERS:
        raise ExportError("Format inconnu. Choix : " + ", ".join(sorted(_CONTAINERS)) + ".")
    validate_asset_id(asset_id)
    out = validate_output_name(output_name, container)
    vcodecs, acodecs, engine, preset = _CONTAINERS[container]
    audio_only = container in _AUDIO_ONLY
    if audio_only and video_codec is not None:
        raise ExportError("Export audio seule : aucun codec vidéo.")
    if container == "gif" and audio_codec is not None:
        raise ExportError("GIF sans son : retire le codec audio.")
    video_codec = video_codec or (sorted(vcodecs)[0] if vcodecs else None)
    audio_codec = audio_codec or (sorted(acodecs)[0] if acodecs and container != "gif" else None)
    if vcodecs and video_codec not in vcodecs:
        raise ExportError(f"Codec vidéo incompatible avec {container} : {sorted(vcodecs)}.")
    if acodecs and container != "gif" and audio_codec not in acodecs:
        raise ExportError(f"Codec audio incompatible avec {container} : {sorted(acodecs)}.")
    for label, v, lo, hi in (("largeur", width, 16, 7680), ("hauteur", height, 16, 4320),
                             ("fps", fps, 1, 120)):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            raise ExportError(f"{label} hors limites ({lo}–{hi}).")
    warnings = []
    if container == "gif":
        if fps > 30 or width > 960 or (duration_s is not None and duration_s > 30):
            raise ExportError(
                "GIF trop lourd : max 960 px, 30 fps, 30 s — sinon le fichier "
                "explose. Réduis ou exporte en MP4/WebM.")
        if loop is None:
            loop = 0  # boucle infinie, choix explicite dans le plan
        warnings.append("Palette 256 couleurs en 2 passes ; aperçu taille avant envoi.")
    elif loop is not None:
        raise ExportError("Boucle : seulement pour GIF.")
    cs = None if audio_only else validate_colorspace(colorspace, bit_depth)
    if cs and cs["hdr"]:
        hdr_plan(colorspace, bit_depth, container)  # cohérence HDR/conteneur
    kept, removed = sanitize_metadata(metadata, metadata_mode)
    if removed:
        warnings.append(f"{len(removed)} métadonnée(s) retirée(s) : {', '.join(removed)}.")
    return {
        "container": container, "asset_id": asset_id, "output_name": out,
        "engine": engine, "preset_id": preset, "audio_only": audio_only,
        "video_codec": video_codec, "audio_codec": audio_codec,
        "width": None if audio_only else width,
        "height": None if audio_only else height,
        "fps": None if audio_only else fps, "duration_s": duration_s,
        "loop": loop, "colorspace": cs,
        "metadata_kept": kept, "metadata_removed": removed,
        "approval": "required", "warnings": warnings,
        # design-premium : feedback, annulation, pires moments, reduced-motion
        "ui": {"feedback": "immediate_pressed_state", "progress": "honest_percent",
               "cancellable": True, "undo": "delete_output_snackbar",
               "error_message": "human_fr_no_stacktrace",
               "reduced_motion": "fade_only", "icon_family": "single",
               "touch_target_dp": 48},
        "qa": ["ffprobe conteneur/codecs/durée", "métadonnées = plan (strip par défaut)",
               "tags couleur = plan" if cs else "aucune piste vidéo",
               "hash SHA-256 de la sortie"],
    }
