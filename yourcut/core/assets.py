"""Registre d'assets YourCut : ``asset_id`` opaque, aucun chemin libre.

Conception : ``docs/taches20/t19-a.md`` §1 (confinement, couche IA).
Skill ``vibe-coding-security-audit`` : points 4 (aucun chemin/secret dans
les réponses et erreurs), 10 (autorisation par ressource / IDOR),
13 (validation des entrées), 15 (uploads vérifiés type + taille),
21 (erreurs génériques côté IA).

Principes, fail closed :

- La seule porte d'entrée de fichiers est :meth:`AssetRegistry.import_asset`,
  appelée par le noyau après approbation explicite (utilisateur via
  sélecteur, ou plan approuvé nommant le hash exact). L'IA ne désigne
  jamais un chemin : elle ne reçoit qu'un ``asset_id`` opaque
  (``asset_`` + 192 bits aléatoires, non devinable ;
  préfixe aligné sur ``bundle.py``) et des métadonnées.
- Le type est sondé **par contenu** (magic bytes / structure texte),
  jamais par extension ni par le nom d'origine. Exécutables et archives
  sont rejetés quelle que soit l'extension. Liste blanche par ``kind``.
- Copie par hash dans ``<racine>/assets/<sha256>.<ext canonique>`` :
  le nom d'origine n'est jamais un chemin, l'écriture est atomique
  (temporaire + lien dur, jamais d'écrasement), le hash est revérifié
  à chaque résolution.
- Limites de taille par ``kind`` (contrôlées avant et pendant la copie,
  donc un fichier qui grossit pendant l'import est aussi borné), quota
  optionnel par projet.
- Aucun chemin n'est exposé : ni dans :class:`Asset`, ni dans
  ``to_public_dict()``, ni dans les messages d'erreur, ni même dans le
  fichier registre (qui ne stocke que le nom ``<sha256>.<ext>``).
  :meth:`AssetRegistry.resolve_for_engine` est **interne au noyau** :
  son résultat ne doit jamais être sérialisé vers l'IA/MCP.
- Un ``asset_id`` d'un autre projet, forgé ou révoqué est refusé avec
  la même erreur générique (pas d'énumération).

Non implémenté ici, volontairement : le stockage ``referenced``
(référence externe sans copie, t19-a §1.3) et le sondage profond
ffprobe (codec/durée) — la copie par hash est le seul mode, et le
magic-bytes est la barrière d'import ; ffprobe reste la couche moteur.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import secrets
import stat
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

try:
    from .journal import JournalError, file_lock
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        from journal import JournalError, file_lock  # type: ignore
    except ImportError:
        import importlib.util as _ilu
        import sys as _sys
        _spec = _ilu.spec_from_file_location(
            "_yourcut_core_journal",
            Path(__file__).resolve().parent / "journal.py")
        _journal = _ilu.module_from_spec(_spec)
        _sys.modules.setdefault(_spec.name, _journal)
        _spec.loader.exec_module(_journal)
        JournalError, file_lock = _journal.JournalError, _journal.file_lock

try:
    from . import durability
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        import durability  # type: ignore
    except ImportError:
        import importlib.util as _ilu_d
        import sys as _sys_d
        _spec_d = _ilu_d.spec_from_file_location(
            "_yourcut_core_durability",
            Path(__file__).resolve().parent / "durability.py")
        durability = _ilu_d.module_from_spec(_spec_d)
        _sys_d.modules.setdefault(_spec_d.name, durability)
        _spec_d.loader.exec_module(durability)

try:
    from .rights import RightsError, validate_rights
except ImportError:  # module chargé par fichier / top-level (tests)
    import importlib.util as _ilu_r
    import sys as _sys_r
    _spec_r = _ilu_r.spec_from_file_location(
        "_yourcut_core_rights",
        Path(__file__).resolve().parent / "rights.py")
    _rights = _ilu_r.module_from_spec(_spec_r)
    _sys_r.modules.setdefault(_spec_r.name, _rights)
    _spec_r.loader.exec_module(_rights)
    RightsError, validate_rights = _rights.RightsError, _rights.validate_rights

try:
    from .captions_import import (
        CaptionsImportError, parse_ass, parse_transcript)
except ImportError:  # module chargé par fichier / top-level (tests)
    import importlib.util as _ilu_c
    import sys as _sys_c
    _spec_c = _ilu_c.spec_from_file_location(
        "_yourcut_core_captions_import",
        Path(__file__).resolve().parent / "captions_import.py")
    _captions_import = _ilu_c.module_from_spec(_spec_c)
    _sys_c.modules.setdefault(_spec_c.name, _captions_import)
    _spec_c.loader.exec_module(_captions_import)
    CaptionsImportError = _captions_import.CaptionsImportError
    parse_ass = _captions_import.parse_ass
    parse_transcript = _captions_import.parse_transcript

__all__ = [
    "Asset",
    "AssetError",
    "AssetRegistry",
    "ImportApproval",
    "KINDS",
    "DEFAULT_LIMITS",
    "sniff_content",
    "SniffedType",
]

KINDS = ("video", "audio", "image", "captions", "lut", "preset",
         "template", "project", "lottie", "font", "model_3d",
         "plugin")

# Limites par défaut (octets). Surchargeables à la construction, mais
# jamais au-delà du plafond dur : une config piégée ne peut pas ouvrir
# un import illimité.
_MIB = 1024 * 1024
DEFAULT_LIMITS = {
    "video": 2048 * _MIB,
    "audio": 512 * _MIB,
    "image": 64 * _MIB,
    "captions": 10 * _MIB,
    "lut": 16 * _MIB,
    "preset": 5 * _MIB,
    "template": 16 * _MIB,
    "project": 64 * _MIB,
    "lottie": 64 * _MIB,
    # Lot 29 id 61 : police utilisateur (kind registre "font",
    # kind bundle "police").
    "font": 32 * _MIB,
    # Lot wave2-z06 id 65 : modèle 3D obj/gltf/glb/stl parsé
    # localement (core.model3d), aucun moteur externe.
    "model_3d": 256 * _MIB,
    # Lot wave2-z14 ids 62/290/291 : manifeste plugin déclaratif
    # JSON fermé (jamais de binaire .vst/.ofx/.aex).
    "plugin": 1 * _MIB,
}
_HARD_CAP = 8 * 1024 * _MIB
_SAMPLE_BYTES = 64 * 1024
_CHUNK = _MIB

_ASSET_ID_RE = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")
_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_STORED_NAME_RE = re.compile(r"^([0-9a-f]{64})\.([a-z0-9]{2,6})$")
_PLAN_RE = re.compile(r"^ai-plan:[0-9a-f]{64}$")
_FORMAT_EXTS = {
    "mp4": {"mp4"}, "mov": {"mov"}, "m4a": {"m4a"}, "avif": {"avif"},
    "heic": {"heic"}, "wav": {"wav"}, "avi": {"avi"}, "webp": {"webp"},
    "matroska": {"mkv", "mka"}, "ogg": {"ogg"}, "flac": {"flac"},
    "mp3": {"mp3"}, "aac": {"aac"}, "png": {"png"}, "jpeg": {"jpg"},
    "gif": {"gif"}, "tiff": {"tif"}, "bmp": {"bmp"}, "webvtt": {"vtt"},
    # Lot wave2-x09 (786/790/791) : APNG animé + OpenEXR image.
    "apng": {"png"}, "exr": {"exr"},
    "srt": {"srt"}, "cube": {"cube"}, "json": {"json"}, "psd": {"psd"},
    "svg": {"svg"}, "lottie-json": {"json"},
    "dotlottie": {"lottie"},
    # Lot parité 58/59 : ASS + transcription horodatée (texte/JSON),
    # kind registre "captions" comme SRT/WebVTT.
    "ass": {"ass"}, "transcript-txt": {"txt"},
    "transcript-json": {"json"},
    # Lot 29 ids 51/61 : Illustrator (.ai PDF) + polices.
    "illustrator": {"ai"}, "ttf": {"ttf"}, "otf": {"otf"},
    "woff": {"woff"}, "woff2": {"woff2"},
    "obj": {"obj"}, "gltf": {"gltf"}, "glb": {"glb"},
    "stl": {"stl"},
}


class AssetError(ValueError):
    """Refus générique : ``code`` stable, message sans chemin ni nom."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _err(code: str, message: str) -> AssetError:
    return AssetError(code, message)


# ---------------------------------------------------------------------------
# Sondage par contenu (magic bytes)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SniffedType:
    format: str                 # ex. "mp4", "png", "webvtt", "json"
    ext: str                    # extension canonique, jamais celle d'origine
    kinds: frozenset            # kinds compatibles avec ce contenu
    mime: str


# Contenus toujours refusés, quelle que soit l'extension déclarée.
_EXECUTABLE_MAGICS = (
    b"MZ",                      # PE/Windows
    b"\x7fELF",                 # ELF
    b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",   # Mach-O 32
    b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",   # Mach-O 64
    b"\xca\xfe\xba\xbe",        # Mach-O universel / Java class
    b"#!",                      # script
    b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08",  # zip (bombe/traversal)
    b"\x1f\x8b",                # gzip
    b"Rar!\x1a\x07",            # rar
    b"7z\xbc\xaf\x27\x1c",      # 7z
    b"\xfd7zXZ\x00",            # xz
    b"BZh",                     # bzip2
)

_FTYP_VIDEO = {b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6",
               b"avc1", b"mp41", b"mp42", b"dash", b"M4V ", b"3gp4",
               b"3gp5", b"3gpp"}
_FTYP_AUDIO = {b"M4A ", b"M4B ", b"M4P "}
_FTYP_IMAGE = {b"avif": ("avif", "image/avif"),
               b"avis": ("avif", "image/avif"),
               b"heic": ("heic", "image/heic"),
               b"heix": ("heic", "image/heic"),
               b"mif1": ("heic", "image/heic")}


def sniff_content(sample: bytes) -> SniffedType | None:
    """Type d'après le contenu seul. ``None`` = hors liste blanche."""
    s = sample
    if len(s) < 4:
        return None
    # dotLottie (L18) : seul zip admis, et seulement si l'echantillon
    # nomme manifest.json + animations/*.json ; la validation complete
    # du fichier entier (central directory, bornes, JSON Lottie de
    # chaque animation) tranche a l'import, jamais le seul sniff.
    if s.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        if b"manifest.json" in s and b"animations/" in s:
            return SniffedType("dotlottie", "lottie",
                               frozenset({"lottie"}),
                               "application/vnd.dotlottie+zip")
        return None
    for magic in _EXECUTABLE_MAGICS:
        if s.startswith(magic):
            return None
    if len(s) >= 262 and s[257:262] == b"ustar":      # tar
        return None

    # --- conteneurs ISO-BMFF (mp4/mov/m4a/avif/heic) ---
    if len(s) >= 12 and s[4:8] == b"ftyp":
        brand = s[8:12]
        if brand in _FTYP_VIDEO:
            return SniffedType("mp4", "mp4", frozenset({"video"}), "video/mp4")
        if brand == b"qt  ":
            return SniffedType("mov", "mov", frozenset({"video"}),
                               "video/quicktime")
        if brand in _FTYP_AUDIO:
            return SniffedType("m4a", "m4a", frozenset({"audio"}), "audio/mp4")
        if brand in _FTYP_IMAGE:
            fmt, mime = _FTYP_IMAGE[brand]
            return SniffedType(fmt, fmt, frozenset({"image"}), mime)
        return None                                    # marque inconnue

    # --- RIFF (wav/avi/webp) ---
    if len(s) >= 12 and s[:4] == b"RIFF":
        tag = s[8:12]
        if tag == b"WAVE":
            return SniffedType("wav", "wav", frozenset({"audio"}), "audio/wav")
        if tag == b"AVI ":
            return SniffedType("avi", "avi", frozenset({"video"}),
                               "video/x-msvideo")
        if tag == b"WEBP":
            return SniffedType("webp", "webp", frozenset({"image"}),
                               "image/webp")
        return None

    if s.startswith(b"\x1a\x45\xdf\xa3"):              # EBML Matroska/WebM
        return SniffedType("matroska", "mkv",
                           frozenset({"video", "audio"}), "video/x-matroska")
    if s.startswith(b"OggS"):
        return SniffedType("ogg", "ogg", frozenset({"audio", "video"}),
                           "audio/ogg")
    if s.startswith(b"fLaC"):
        return SniffedType("flac", "flac", frozenset({"audio"}), "audio/flac")
    if s.startswith(b"ID3") or (len(s) >= 3 and s[0] == 0xFF
                                 and (s[1] & 0xE0) == 0xE0
                                 and (s[1] & 0x06) != 0):
        # ID3 ou trame MPEG audio (sync + layer non réservé) ; ADTS AAC a
        # layer == 0, distingué ci-dessous.
        if s.startswith(b"ID3") or (s[1] & 0x06) != 0:
            return SniffedType("mp3", "mp3", frozenset({"audio"}), "audio/mpeg")
    if len(s) >= 3 and s[0] == 0xFF and (s[1] & 0xF0) == 0xF0 \
            and (s[1] & 0x06) == 0:
        return SniffedType("aac", "aac", frozenset({"audio"}), "audio/aac")

    # --- images ---
    if s.startswith(b"\x89PNG\r\n\x1a\n"):
        # Lot wave2-x09 (786) : APNG = chunk acTL avant le premier
        # IDAT (parcours borné des chunks de l'échantillon, longueurs
        # jamais crues pour allouer). acTL après IDAT = PNG fixe.
        pos = 8
        while pos + 8 <= len(s):
            length = int.from_bytes(s[pos:pos + 4], "big")
            chunk = s[pos + 4:pos + 8]
            if chunk == b"acTL":
                return SniffedType("apng", "png",
                                   frozenset({"image"}), "image/apng")
            if chunk in (b"IDAT", b"IEND") or length > len(s):
                break
            pos += 12 + length
        return SniffedType("png", "png", frozenset({"image"}), "image/png")
    # Lot wave2-x09 (790/791) : OpenEXR, magic 76 2f 31 01.
    if s.startswith(b"\x76\x2f\x31\x01"):
        return SniffedType("exr", "exr", frozenset({"image"}),
                           "image/x-exr")
    if s.startswith(b"\xff\xd8\xff"):
        return SniffedType("jpeg", "jpg", frozenset({"image"}), "image/jpeg")
    if s.startswith((b"GIF87a", b"GIF89a")):
        return SniffedType("gif", "gif", frozenset({"image"}), "image/gif")
    if s.startswith((b"II*\x00", b"MM\x00*")):
        return SniffedType("tiff", "tif", frozenset({"image"}), "image/tiff")
    if s.startswith(b"BM") and len(s) >= 14 and s[6:10] == b"\x00" * 4:
        return SniffedType("bmp", "bmp", frozenset({"image"}), "image/bmp")
    # Illustrator (lot 29, id 51) : .ai moderne = PDF avec marque
    # Illustrator dans l'échantillon. PDF générique sans marque =
    # refusé (non promis) ; EPS/PostScript jamais accepté (aucune
    # exécution PostScript, voir _validate_binary_payload).
    if s.startswith(b"%PDF-"):
        if b"Illustrator" in s:
            return SniffedType("illustrator", "ai",
                               frozenset({"image"}),
                               "application/vnd.adobe.illustrator")
        return None
    if s.startswith(b"%!PS"):
        return None
    # Polices (lot 29, id 61) : magics sfnt/WOFF, validation
    # complète des tables à l'import.
    if s[:4] in (b"\x00\x01\x00\x00", b"true", b"ttcf"):
        return SniffedType("ttf", "ttf", frozenset({"font"}),
                           "font/ttf")
    if s.startswith(b"OTTO"):
        return SniffedType("otf", "otf", frozenset({"font"}),
                           "font/otf")
    if s.startswith(b"wOFF"):
        return SniffedType("woff", "woff", frozenset({"font"}),
                           "font/woff")
    if s.startswith(b"wOF2"):
        return SniffedType("woff2", "woff2", frozenset({"font"}),
                           "font/woff2")

    # PSD (vague 15) : signature 8BPS, version 1, 6 octets réservés
    # nuls, canaux 1..56, dimensions bornées, profondeur 1/8/16/32,
    # mode couleur connu — en-tête validé, jamais la seule signature.
    # Composite aplati seulement (décodeur ffmpeg psd) ; les calques
    # séparés ne sont pas promis.
    if s.startswith(b"8BPS") and len(s) >= 26:
        version = int.from_bytes(s[4:6], "big")
        channels = int.from_bytes(s[12:14], "big")
        height = int.from_bytes(s[14:18], "big")
        width = int.from_bytes(s[18:22], "big")
        depth = int.from_bytes(s[22:24], "big")
        mode = int.from_bytes(s[24:26], "big")
        if (version == 1 and s[6:12] == b"\x00" * 6
                and 1 <= channels <= 56
                and 1 <= height <= 30000 and 1 <= width <= 30000
                and depth in (1, 8, 16, 32)
                and mode in (0, 1, 2, 3, 4, 7, 8, 9)):
            return SniffedType("psd", "psd", frozenset({"image"}),
                               "image/vnd.adobe.photoshop")
        return None

    # --- modèle 3D (id 65) : GLB magic, sinon sondage texte/
    # binaire borné ; validation complète à l'import.
    from yourcut.core.model3d import sniff_model3d
    model_fmt = sniff_model3d(s)
    if model_fmt is not None:
        mime = {"obj": "model/obj", "gltf": "model/gltf+json",
                "glb": "model/gltf-binary",
                "stl": "model/stl"}[model_fmt]
        return SniffedType(model_fmt, model_fmt,
                           frozenset({"model_3d"}), mime)
    # --- texte structuré (captions / LUT / JSON) ---
    return _sniff_text(s)


_SRT_TIMING = re.compile(
    r"\d{1,2}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,.]\d{3}")
_CUBE_HEAD = re.compile(r"^\s*(TITLE\b|LUT_[13]D_SIZE\b|DOMAIN_MIN\b)",
                        re.MULTILINE)
# ASS (id 58) : en-tête Script Info + type v4 ou section styles/events
# dans l'échantillon ; la validation complète (core.captions_import)
# exige ensuite [Events]/Format/Dialogue sur le fichier entier.
_ASS_HEAD = re.compile(
    r"\[Script Info\][\s\S]{0,8192}?"
    r"(ScriptType:\s*v4\.00|\[V4\+? Styles\]|\[Events\])",
    re.IGNORECASE)
# Transcription horodatée texte (id 59) : première ligne non vide
# horodatée ([HH:MM:SS.mmm] ou HH:MM:SS,mmm) ; le parse complet exige
# ensuite que TOUTES les lignes le soient, en ordre croissant.
_TRANSCRIPT_LINE = re.compile(
    r"^(?:\[\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\]"
    r"|\d{1,2}:\d{2}:\d{2}(?:[.,]\d{1,3})?)\s*(?:[-–—:]\s*)?\S")
# Transcription JSON (id 59) : clé words/segments/cues + timings dans
# l'échantillon ; sinon le JSON générique preset/template/project.
_TRANSCRIPT_JSON_KEYS = re.compile(
    r'"(words|segments|cues)"\s*:\s*\[', re.IGNORECASE)


def _decode_text(sample: bytes) -> str | None:
    """UTF-8 strict sans NUL ni contrôles (hors \\t\\r\\n), sinon None."""
    if b"\x00" in sample:
        return None
    # L'échantillon peut couper un caractère multi-octet en fin : on
    # tolère uniquement cette troncature, pas un UTF-8 invalide.
    try:
        text = sample.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = sample[:-3].decode("utf-8")
        except UnicodeDecodeError:
            return None
    if any(ord(c) < 0x20 and c not in "\t\r\n" for c in text):
        return None
    return text


def _sniff_text(sample: bytes) -> SniffedType | None:
    text = _decode_text(sample)
    if text is None:
        return None
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("WEBVTT"):
        return SniffedType("webvtt", "vtt", frozenset({"captions"}),
                           "text/vtt")
    if _SRT_TIMING.search(text):
        return SniffedType("srt", "srt", frozenset({"captions"}),
                           "application/x-subrip")
    if _ASS_HEAD.search(text):
        return SniffedType("ass", "ass", frozenset({"captions"}),
                           "text/x-ssa")
    first_lines = [ln.strip() for ln in stripped.split("\n")
                   if ln.strip()][:3]
    if first_lines and all(_TRANSCRIPT_LINE.match(ln)
                           for ln in first_lines):
        return SniffedType("transcript-txt", "txt",
                           frozenset({"captions"}), "text/plain")
    if _CUBE_HEAD.search(text):
        return SniffedType("cube", "cube", frozenset({"lut"}),
                           "application/x-cube-lut")
    if stripped[:1] == "{" and all(
            _LOTTIE_KEY_RES[key].search(text)
            for key in ("v", "fr", "ip", "op", "w", "h", "layers")):
        # Lottie JSON (L18) : cles d'en-tete v/fr/ip/op/w/h/layers
        # ensemble dans l'echantillon ; validation complete a l'import.
        return SniffedType("lottie-json", "json",
                           frozenset({"lottie"}), "application/json")
    if stripped[:1] == "{" and _TRANSCRIPT_JSON_KEYS.search(text) \
            and '"start' in text and '"text"' in text:
        # Transcription JSON horodatée (id 59) : kind captions seul,
        # jamais preset/template/project ; parse complet à l'import.
        return SniffedType("transcript-json", "json",
                           frozenset({"captions"}), "application/json")
    if stripped[:1] in ("{", "["):
        # JSON : preset/template/project indiscernables par le contenu,
        # le kind déclaré tranchera ; le parse complet est fait à l'import.
        return SniffedType("json", "json",
                           frozenset({"preset", "template", "project", "plugin"}),
                           "application/json")
    # SVG (vague 16) : racine <svg> dans l'échantillon (prolog XML et
    # commentaires tolérés avant) ; la validation complète fermée
    # (script/href externe/DOCTYPE refusés) est faite à l'import sur
    # le fichier entier, jamais sur le seul échantillon.
    if stripped.startswith("<") and _SVG_ROOT_RE.search(text):
        return SniffedType("svg", "svg", frozenset({"image"}),
                           "image/svg+xml")
    return None


_SVG_ROOT_RE = re.compile(r"<svg[\s>]", re.IGNORECASE)
# Éléments SVG actifs/externes : refusés, jamais nettoyés en silence.
_SVG_FORBIDDEN_TAGS = frozenset({
    "script", "foreignobject", "iframe", "object", "embed", "link",
    "animate", "animatetransform", "animatemotion", "set", "mpath",
    "handler", "listener", "audio", "video",
})
_SVG_DIM_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(px)?\s*$", re.IGNORECASE)


def _svg_dimension(value: str | None) -> float | None:
    if value is None:
        return None
    m = _SVG_DIM_RE.match(value)
    return float(m.group(1)) if m else None


def _validate_svg_payload(text: str) -> bool:
    """SVG sûr fermé : XML bien formé, racine svg bornée, aucun
    script/événement/ressource externe. Le rasteriseur (ffmpeg
    librsvg) ne doit jamais recevoir de quoi exécuter ou fetcher."""
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        return False
    try:
        import xml.etree.ElementTree as _et
        root = _et.fromstring(text.lstrip("\ufeff"))
    except Exception:
        return False
    if root.tag.rsplit("}", 1)[-1].lower() != "svg":
        return False
    width = _svg_dimension(root.get("width"))
    height = _svg_dimension(root.get("height"))
    if width is None or height is None:
        viewbox = (root.get("viewBox") or "").replace(",", " ").split()
        if len(viewbox) != 4:
            return False
        try:
            width, height = float(viewbox[2]), float(viewbox[3])
        except ValueError:
            return False
    if not (1 <= width <= 30000 and 1 <= height <= 30000):
        return False
    count = 0
    for elem in root.iter():
        count += 1
        if count > 10000:
            return False
        tag = elem.tag.rsplit("}", 1)[-1].lower()
        if tag in _SVG_FORBIDDEN_TAGS:
            return False
        for attr, value in elem.attrib.items():
            name = attr.rsplit("}", 1)[-1].lower()
            val = value.strip().lower()
            if name.startswith("on"):
                return False
            if name in ("href", "src"):
                # Références internes seulement (#id), jamais réseau,
                # data:, file: ou javascript:.
                if not val.startswith("#"):
                    return False
            if "javascript:" in val or "data:" in val:
                return False
            if "url(" in val and not re.search(r"url\(\s*#", val):
                return False
        if tag == "style":
            css = (elem.text or "").lower()
            if ("url(" in css or "@import" in css
                    or "expression(" in css or "javascript:" in css):
                return False
    return True


_LOTTIE_KEY_RES = {
    key: re.compile(r'"' + key + r'"\s*:')
    for key in ("v", "fr", "ip", "op", "w", "h", "layers")}


def _is_finite_number(value: object) -> bool:
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value == value and abs(value) != float("inf"))


def _validate_lottie_document(doc: object) -> bool:
    """Document Lottie borne : en-tete reel, jamais un JSON quelconque."""
    if not isinstance(doc, dict):
        return False
    if not isinstance(doc.get("v"), str) or not doc["v"]:
        return False
    for key in ("fr", "ip", "op", "w", "h"):
        if not _is_finite_number(doc.get(key)):
            return False
    if not (0 < doc["fr"] <= 240 and 0 <= doc["ip"] < doc["op"]
            and 1 <= doc["w"] <= 16384 and 1 <= doc["h"] <= 16384):
        return False
    layers = doc.get("layers")
    if not isinstance(layers, list) or len(layers) > 10000:
        return False
    if not all(isinstance(layer, dict) for layer in layers):
        return False
    assets = doc.get("assets", [])
    return isinstance(assets, list) and len(assets) <= 10000


def _validate_lottie_json_payload(data: bytes) -> bool:
    text = _decode_text(data)
    if text is None:
        return False
    try:
        return _validate_lottie_document(
            json.loads(text.lstrip("\ufeff")))
    except (ValueError, RecursionError):
        return False


def _validate_dotlottie_payload(data: bytes) -> bool:
    """dotLottie ferme : manifest + animations Lottie, bornes zip.

    Refuse traversal, entrees executables, ratio de decompression
    absurde et toute animation qui n'est pas un document Lottie.
    """
    import io
    import zipfile
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except Exception:
        return False
    if not infos or len(infos) > 512:
        return False
    total = 0
    names = set()
    for info in infos:
        name = info.filename
        if (not name or name.startswith(("/", "\\"))
                or ".." in name.split("/") or "\\" in name
                or name in names):
            return False
        names.add(name)
        total += info.file_size
        if info.file_size > 256 * _MIB or total > 256 * _MIB:
            return False
        if (info.compress_size > 0
                and info.file_size > 100 * info.compress_size
                and info.file_size > _MIB):
            return False
    if "manifest.json" not in names:
        return False
    animations = [n for n in names
                  if n.startswith("animations/") and n.endswith(".json")
                  and "/" not in n[len("animations/"):]]
    if not animations:
        return False
    try:
        manifest = json.loads(archive.read("manifest.json"))
        if not isinstance(manifest, dict):
            return False
        for name in animations:
            if not _validate_lottie_document(
                    json.loads(archive.read(name))):
                return False
    except Exception:
        return False
    return True


def _validate_illustrator_payload(data: bytes) -> bool:
    """Illustrator .ai (PDF) borné : marque, pages, EOF, zéro JS.

    Aucune exécution PostScript/EPS (refusé au sniff) et aucune
    action JavaScript PDF : un .ai actif est refusé, pas nettoyé.
    """
    if not data.startswith(b"%PDF-") or b"Illustrator" not in data:
        return False
    if b"%%EOF" not in data[-4096:]:
        return False
    if not (b"/Type /Page" in data or b"/Type/Page" in data
            or b"/Pages" in data):
        return False
    if b"/MediaBox" not in data and b"/CropBox" not in data:
        return False
    for marker in (b"/JavaScript", b"/JS ", b"/JS/", b"/OpenAction",
                   b"/AA ", b"/EmbeddedFile", b"/Launch"):
        if marker in data:
            return False
    return True


def _validate_font_payload(fmt: str, data: bytes) -> bool:
    """Police sfnt/WOFF bornée : en-tête + tables dans le fichier."""
    if fmt in ("ttf", "otf"):
        if len(data) < 12:
            return False
        if data[:4] == b"ttcf":
            # Collection : premier offset de police borné.
            if len(data) < 16:
                return False
            offset = int.from_bytes(data[12:16], "big")
            if offset + 12 > len(data):
                return False
            data = data[offset:]
            if len(data) < 12:
                return False
        num_tables = int.from_bytes(data[4:6], "big")
        if not 1 <= num_tables <= 200:
            return False
        if 12 + 16 * num_tables > len(data):
            return False
        tags = set()
        for i in range(num_tables):
            rec = data[12 + 16 * i:12 + 16 * (i + 1)]
            tag = rec[:4]
            try:
                tag_text = tag.decode("ascii")
            except UnicodeDecodeError:
                return False
            offset = int.from_bytes(rec[8:12], "big")
            length = int.from_bytes(rec[12:16], "big")
            if offset > len(data) or length > len(data) - offset:
                return False
            tags.add(tag_text)
        # Tables indispensables d'une police utilisable.
        return ({"head", "maxp", "name", "cmap"} <= tags
                and bool(tags & {"glyf", "CFF ", "CFF2"}))
    if fmt == "woff":
        if len(data) < 44:
            return False
        length = int.from_bytes(data[8:12], "big")
        num_tables = int.from_bytes(data[12:14], "big")
        return (length == len(data) and 1 <= num_tables <= 200
                and 44 + 20 * num_tables <= len(data))
    if fmt == "woff2":
        if len(data) < 48:
            return False
        length = int.from_bytes(data[8:12], "big")
        num_tables = int.from_bytes(data[12:14], "big")
        return length == len(data) and 1 <= num_tables <= 200
    return False


def _validate_binary_payload(fmt: str, data: bytes) -> bool:
    if fmt in ("obj", "gltf", "glb", "stl"):
        from yourcut.core.model3d import Model3dError, parse_model3d
        try:
            parse_model3d(data, fmt)
            return True
        except Model3dError:
            return False
    if fmt == "illustrator":
        return _validate_illustrator_payload(data)
    if fmt in ("ttf", "otf", "woff", "woff2"):
        return _validate_font_payload(fmt, data)
    return False


def _validate_text_payload(fmt: str, data: bytes) -> bool:
    """Validation du fichier entier pour les formats texte (bornés)."""
    if fmt == "dotlottie":
        # wave3-lot19 1321 : zip binaire, jamais décodé en texte
        # (sinon tout dépôt .lottie était refusé à tort).
        return _validate_dotlottie_payload(data)
    text = _decode_text(data)
    if text is None:
        return False
    if fmt == "json":
        try:
            return isinstance(json.loads(text.lstrip("\ufeff")), dict)
        except (ValueError, RecursionError):
            return False
    if fmt == "webvtt":
        return text.lstrip("\ufeff \t\r\n").startswith("WEBVTT")
    if fmt == "srt":
        return bool(_SRT_TIMING.search(text))
    if fmt in ("ass", "transcript-txt", "transcript-json"):
        # Parse complet borné (ids 58/59) : un en-tête plausible ne
        # suffit pas, les cues doivent être réelles et horodatées.
        try:
            if fmt == "ass":
                parse_ass(text)
            else:
                parse_transcript(text)
        except CaptionsImportError:
            return False
        return True
    if fmt == "cube":
        return bool(_CUBE_HEAD.search(text))
    if fmt == "svg":
        return _validate_svg_payload(text)
    if fmt == "lottie-json":
        return _validate_lottie_json_payload(data)
    if fmt == "dotlottie":
        return _validate_dotlottie_payload(data)
    return False


# ---------------------------------------------------------------------------
# Approbation et asset public
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ImportApproval:
    """Preuve d'approbation d'import. Un booléen ne suffit pas.

    ``approved_by`` vaut ``"user"`` (sélecteur de fichier) ou
    ``"ai-plan:<sha256 du plan approuvé>"``. ``expected_sha256`` lie
    l'approbation au contenu exact approuvé : tout écart refuse.
    """
    approved_by: str
    expected_sha256: str | None = None
    licence: str | None = None
    # Preuve de licence par asset (§2) : source/URL/auteur/licence/
    # crédit/date, validée par core.rights, persistée au registre.
    rights: dict | None = None

    def __post_init__(self):
        if self.approved_by != "user" and not _PLAN_RE.match(
                self.approved_by or ""):
            raise _err("not_approved", "import non approuvé")
        if self.expected_sha256 is not None and not _SHA256_RE.match(
                self.expected_sha256):
            raise _err("not_approved", "import non approuvé")
        if self.licence is not None and (
                not isinstance(self.licence, str)
                or len(self.licence) > 200
                or any(ord(c) < 0x20 for c in self.licence)):
            raise _err("not_approved", "import non approuvé")
        if self.rights is not None:
            try:
                object.__setattr__(self, "rights",
                                   validate_rights(self.rights))
            except RightsError as exc:
                raise _err(exc.code, str(exc)) from None
            if self.licence is None:
                object.__setattr__(self, "licence",
                                   self.rights["licence"])

    @classmethod
    def by_user(cls, licence: str | None = None,
                rights: dict | None = None) -> "ImportApproval":
        return cls("user", licence=licence, rights=rights)

    @classmethod
    def by_plan(cls, plan_hash: str, expected_sha256: str,
                licence: str | None = None,
                rights: dict | None = None) -> "ImportApproval":
        if not _SHA256_RE.match(plan_hash or ""):
            raise _err("not_approved", "import non approuvé")
        return cls(f"ai-plan:{plan_hash}",
                   expected_sha256=expected_sha256, licence=licence,
                   rights=rights)



# --- Probe / waveform persistés au registre (L14, agent-19 §4.3) -------
# Même discipline anti-injection que ``rights`` : clés en liste blanche,
# chaînes bornées sans chemin ni contrôle, nombres finis bornés. Un
# registre trafiqué ne réinjecte ni chemin ni charge utile dans les
# sorties publiques. Bornes larges mais finies (panoramas, DSD, etc.) :
# elles bornent l'injection, elles ne jugent pas le média.
_PROBE_STR_FIELDS = {
    "probe_status": {"measured", "unavailable"},
    "probe_error": {"ffprobe_absent", "ffprobe_timeout", "ffprobe_echec",
                    "aucun_flux", "decodage_invalide", "decodage_tronque",
                    "flux_requis_absent"},
    "probe_source": {"ffprobe_deposit", "ffprobe_import",
                     "illustrator_deposit", "illustrator_import"},
    "orientation": {"portrait", "landscape", "square"},
    "decode_status": {"verified", "unavailable", "timeout", "failed"},
    "decode_error": {"ffmpeg_absent", "ffmpeg_timeout",
                     "decodeur_absent", "decodage_tronque",
                     "decodage_echec"},
    "waveform_status": {"generated", "absent", "unavailable",
                        "truncated_1h", "failed"},
}
_PROBE_CODEC_FIELDS = {"container", "video_codec", "audio_codec"}
_PROBE_BOOL_FIELDS = {"has_video", "has_audio", "animated",
                      "audio_stream", "video_stream_ignored"}
_PROBE_INT_BOUNDS = {
    "width": 1_000_000, "height": 1_000_000,
    "display_width": 1_000_000, "display_height": 1_000_000,
    "rotation_degrees": 359, "frame_count": 10 ** 12,
    "frame_count_declared": 10 ** 12, "audio_frame_count": 10 ** 12,
    "audio_frame_count_declared": 10 ** 12,
    "channels": 256, "sample_rate": 3_072_000,
}
_PROBE_FLOAT_BOUNDS = {
    "duration_s": 100_000_000.0, "audio_duration_s": 100_000_000.0,
    "audio_decoded_duration_s": 100_000_000.0, "fps": 1000.0,
}
_CODEC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_,.\-]{0,127}$")


def _validate_frame_rate_record(value) -> dict:
    """Lot36 (825) : verdict VFR/CFR persisté, schéma fermé borné."""
    if not isinstance(value, dict):
        raise ValueError
    allowed = {"avg_frame_rate", "r_frame_rate", "verdict",
               "sampled_packets", "method_fr", "pts_delta_s",
               "measured_median_fps", "normalization_plan", "error"}
    if not set(value) <= allowed or "verdict" not in value:
        raise ValueError
    out = {}
    for key in ("avg_frame_rate", "r_frame_rate",
                "measured_median_fps"):
        if key in value:
            item = value[key]
            if item is not None and (
                    isinstance(item, bool)
                    or not isinstance(item, (int, float))
                    or not math.isfinite(item)
                    or not 0 <= item <= 1000):
                raise ValueError
            out[key] = float(item) if item is not None else None
    if value["verdict"] not in ("vfr", "cfr", "unknown"):
        raise ValueError
    out["verdict"] = value["verdict"]
    sampled = value.get("sampled_packets", 0)
    if type(sampled) is not int or not 0 <= sampled <= 5000:
        raise ValueError
    out["sampled_packets"] = sampled
    for key in ("method_fr", "error"):
        if key in value:
            item = value[key]
            if not isinstance(item, str) or len(item) > 300 \
                    or any(ord(c) < 32 for c in item):
                raise ValueError
            out[key] = item
    if "pts_delta_s" in value:
        delta = value["pts_delta_s"]
        if not isinstance(delta, dict) or set(delta) != {
                "min", "median", "max", "distinct_rounded_ms",
                "spread_ratio"}:
            raise ValueError
        clean_delta = {}
        for key in ("min", "median", "max", "spread_ratio"):
            item = delta[key]
            if isinstance(item, bool) or not isinstance(
                    item, (int, float)) or not math.isfinite(item) \
                    or not 0 <= item <= 100000:
                raise ValueError
            clean_delta[key] = float(item)
        distinct = delta["distinct_rounded_ms"]
        if not isinstance(distinct, list) or len(distinct) > 12 \
                or any(isinstance(x, bool)
                       or not isinstance(x, (int, float))
                       or not math.isfinite(x)
                       or not 0 <= x <= 100000 for x in distinct):
            raise ValueError
        clean_delta["distinct_rounded_ms"] = [
            float(x) for x in distinct]
        out["pts_delta_s"] = clean_delta
    if "normalization_plan" in value:
        plan = value["normalization_plan"]
        if not isinstance(plan, dict) or set(plan) != {
                "needed", "target_cfr_fps", "via_fr"}:
            raise ValueError
        if not isinstance(plan["needed"], bool) \
                or type(plan["target_cfr_fps"]) is not int \
                or not 1 <= plan["target_cfr_fps"] <= 1000 \
                or not isinstance(plan["via_fr"], str) \
                or len(plan["via_fr"]) > 300 \
                or any(ord(c) < 32 for c in plan["via_fr"]):
            raise ValueError
        out["normalization_plan"] = dict(plan)
    return out


def _validate_probe_record(probe) -> dict:
    """Copie nettoyée du probe, ou ``ValueError`` (registre corrompu)."""
    if not isinstance(probe, dict) or not probe:
        raise ValueError
    allowed = (set(_PROBE_STR_FIELDS) | _PROBE_CODEC_FIELDS
               | _PROBE_BOOL_FIELDS | set(_PROBE_INT_BOUNDS)
               | set(_PROBE_FLOAT_BOUNDS)
               | {"dominant_color", "frame_rate"})
    if not set(probe) <= allowed or "probe_status" not in probe:
        raise ValueError
    out = {}
    for key, value in probe.items():
        if key == "frame_rate":
            value = _validate_frame_rate_record(value)
        elif key in _PROBE_STR_FIELDS:
            if value not in _PROBE_STR_FIELDS[key]:
                raise ValueError
        elif key in _PROBE_CODEC_FIELDS:
            if not isinstance(value, str) or not _CODEC_RE.match(value):
                raise ValueError
        elif key in _PROBE_BOOL_FIELDS:
            if not isinstance(value, bool):
                raise ValueError
        elif key in _PROBE_INT_BOUNDS:
            if type(value) is not int \
                    or not 0 <= value <= _PROBE_INT_BOUNDS[key]:
                raise ValueError
        elif key == "dominant_color":
            # Id 91 : couleur dominante mesurée, forme fermée stricte.
            if not isinstance(value, dict) \
                    or set(value) != {"hex", "r", "g", "b", "share"} \
                    or not isinstance(value["hex"], str) \
                    or not re.fullmatch(r"#[0-9A-F]{6}", value["hex"]) \
                    or any(type(value[k]) is not int
                           or not 0 <= value[k] <= 255
                           for k in ("r", "g", "b")) \
                    or value["hex"] != "#{:02X}{:02X}{:02X}".format(
                        value["r"], value["g"], value["b"]) \
                    or isinstance(value["share"], bool) \
                    or not isinstance(value["share"], (int, float)) \
                    or not math.isfinite(value["share"]) \
                    or not 0 < value["share"] <= 1:
                raise ValueError
            value = {**value, "share": float(value["share"])}
        else:  # flottants bornés, finis
            if isinstance(value, bool) \
                    or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) \
                    or not 0 <= value <= _PROBE_FLOAT_BOUNDS[key]:
                raise ValueError
            value = float(value)
        out[key] = value
    # Cohérence minimale : mesuré sans erreur, indisponible avec motif.
    if out["probe_status"] == "measured" and "probe_error" in out:
        raise ValueError
    if out["probe_status"] == "unavailable" and "probe_error" not in out:
        raise ValueError
    return out


def _validate_waveform_record(waveform) -> dict:
    """Copie nettoyée ``{peaks, source}``, ou ``ValueError``."""
    if not isinstance(waveform, dict) \
            or set(waveform) != {"peaks", "source"}:
        raise ValueError
    if waveform["source"] not in ("generated_at_deposit",
                                  "generated_at_import"):
        raise ValueError
    peaks = waveform["peaks"]
    if not isinstance(peaks, list) or not 0 < len(peaks) <= 1000:
        raise ValueError
    clean = []
    for value in peaks:
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError
        clean.append(float(value))
    return {"peaks": clean, "source": waveform["source"]}


@dataclass(frozen=True)
class Asset:
    """Vue publique d'un asset : métadonnées seulement, jamais de chemin."""
    asset_id: str
    project_id: str
    display_name: str
    kind: str
    format: str
    sha256: str
    size: int
    imported_by: str
    imported_at: str
    licence: str | None = None
    storage: str = "copied"
    revoked: bool = False
    # Son seul, image interdite (P1-7) : kind "audio" même depuis un
    # conteneur mp4 ; le verrou de piste vit dans core.audio_only.
    audio_only: bool = False
    # Preuve de licence (§2) ou None (asset utilisateur sans source).
    rights: dict | None = None
    # Probe ffprobe + décodage vérifiés dès le dépôt (L14) et waveform
    # générée, persistés au registre ; None = asset antérieur au lot
    # ou kind non média (texte/lut), jamais une valeur inventée.
    probe: dict | None = None
    waveform: dict | None = None

    def to_public_dict(self) -> dict:
        """Sérialisable vers l'IA/MCP : aucun chemin, aucune racine."""
        return {
            "asset_id": self.asset_id,
            "project_id": self.project_id,
            "display_name": self.display_name,
            "kind": self.kind,
            "format": self.format,
            "sha256": self.sha256,
            "size": self.size,
            "imported_by": self.imported_by,
            "imported_at": self.imported_at,
            "licence": self.licence,
            "storage": self.storage,
            "revoked": self.revoked,
            "audio_only": self.audio_only,
            "rights": dict(self.rights) if self.rights else None,
            "probe": copy.deepcopy(self.probe) if self.probe else None,
            "waveform": copy.deepcopy(self.waveform)
                        if self.waveform else None,
        }


def _clean_display_name(name: str | None, fallback: str) -> str:
    """Nom d'affichage seul : basename, sans contrôle, borné. Jamais un chemin."""
    if not isinstance(name, str):
        return fallback
    base = re.split(r"[/\\]", name)[-1]
    base = "".join(c for c in base if ord(c) >= 0x20 and c != "\x7f").strip()
    base = base.lstrip(".")[:120].strip()
    return base or fallback


def _validate_project_id(project_id) -> str:
    if not isinstance(project_id, str) or not _PROJECT_ID_RE.match(project_id):
        raise _err("invalid_id", "identifiant invalide")
    return project_id


def _validate_asset_id(asset_id) -> str:
    if not isinstance(asset_id, str) or not _ASSET_ID_RE.match(asset_id):
        raise _err("invalid_id", "identifiant invalide")
    return asset_id


# ---------------------------------------------------------------------------
# Registre
# ---------------------------------------------------------------------------

class AssetRegistry:
    """Registre local du noyau, un par racine ``<projet>.yourcut/``.

    ``root`` est connu du seul noyau ; il n'apparaît dans aucune sortie.
    """

    def __init__(self, root, *, limits: dict | None = None,
                 max_total_bytes_per_project: int | None = None):
        self._root = Path(root)
        self._assets_dir = self._root / "assets"
        self._registry_file = self._root / "registry.json"
        self._limits = dict(DEFAULT_LIMITS)
        for kind, value in (limits or {}).items():
            if kind not in DEFAULT_LIMITS or type(value) is not int \
                    or not 0 < value <= _HARD_CAP:
                raise _err("invalid_limit", "limite invalide")
            self._limits[kind] = value
        if max_total_bytes_per_project is not None and (
                type(max_total_bytes_per_project) is not int
                or max_total_bytes_per_project <= 0):
            raise _err("invalid_limit", "limite invalide")
        self._quota = max_total_bytes_per_project
        self._lock = threading.RLock()
        self._lock_file = self._root / ".registry.lock"
        self._records: dict[str, dict] = {}
        self._seen_registry = False
        if self._root.is_symlink():
            raise _err("registry_corrupt", "registre illisible")
        self._check_no_migration()
        try:
            durability.ensure_dir(self._root)
            self._check_assets_dir(create=True)
        except AssetError:
            raise
        except OSError:
            raise _err("registry_corrupt", "registre illisible") from None
        self._chmod_quiet(self._root, 0o700)
        self._chmod_quiet(self._assets_dir, 0o700)
        with self._locked():
            pass  # charge (et valide) le registre sous verrou

    def __repr__(self) -> str:                     # jamais la racine
        return f"AssetRegistry(assets={len(self._records)})"

    def _check_assets_dir(self, *, create: bool = False) -> None:
        """Racine et dossier assets interne : jamais de lien à traverser."""
        if self._root.is_symlink() or self._assets_dir.is_symlink():
            raise _err("registry_corrupt", "registre illisible")
        if create:
            durability.ensure_dir(self._assets_dir)
        if self._assets_dir.is_symlink() or not self._assets_dir.is_dir():
            raise _err("registry_corrupt", "registre illisible")

    def _check_no_migration(self) -> None:
        """Importer pendant l'échange de bundle d'une migration
        perdrait l'asset dans l'ancien bundle : refus fail-closed."""
        name = self._root.absolute().name
        for suffix in (".migration.json", ".migration.lock"):
            sibling = self._root.parent / f".{name}{suffix}"
            if sibling.is_symlink() or sibling.exists():
                raise _err("registry_corrupt", "registre illisible")

    @contextmanager
    def _locked(self):
        """Verrou thread + inter-processus, registre relu à chaque accès.

        Sans cela, deux registres (deux processus) sur la même racine se
        perdaient mutuellement leurs imports (dernier save gagne)."""
        with self._lock:
            self._check_no_migration()
            try:
                with file_lock(self._lock_file):
                    self._check_assets_dir()
                    self._load()
                    self._sweep_orphans_locked()
                    yield
            except JournalError:
                raise _err("registry_corrupt", "registre illisible") from None

    # -- persistance ------------------------------------------------------
    @staticmethod
    def _chmod_quiet(path: Path, mode: int) -> None:
        try:
            os.chmod(path, mode)
        except OSError:
            return                                  # ex. système sans POSIX
        # Mode confirmé durablement : un 0700 redevenu 0755 après
        # coupure exposerait le registre. Échec E/S = erreur typée.
        try:
            durability.fsync_dir(path)
        except OSError as exc:
            raise _err("registry_corrupt", "registre illisible") from exc

    def _fsync_assets_dir(self) -> None:
        """Confirme l'entrée publiée dans ``assets/`` (link/dédup).

        Sans ce fsync, le registre (fsyncé, lui) peut survivre à une
        coupure en référençant un asset dont l'entrée a disparu.
        """
        try:
            durability.fsync_dir(self._assets_dir)
        except OSError as exc:
            raise _err("registry_corrupt", "registre illisible") from exc

    def _load(self) -> None:
        if self._registry_file.is_symlink():
            raise _err("registry_corrupt", "registre illisible")
        if not self._registry_file.exists():
            if self._seen_registry or self._records:
                # Registre disparu après avoir existé : fail-closed,
                # ne pas ressusciter un registre vide par-dessus.
                raise _err("registry_corrupt", "registre illisible")
            self._records = {}
            return
        try:
            info = os.lstat(self._registry_file)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 64 * _MIB:
                raise ValueError
            fd = os.open(self._registry_file,
                         os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
            try:
                raw = b""
                while True:
                    chunk = os.read(fd, 1024 * 1024)
                    if not chunk:
                        break
                    raw += chunk
            finally:
                os.close(fd)
            def _no_duplicates(pairs):
                obj = {}
                for key, value in pairs:
                    if key in obj:
                        raise ValueError
                    obj[key] = value
                return obj

            data = json.loads(raw.decode("utf-8"),
                              object_pairs_hook=_no_duplicates)
            records: dict[str, dict] = {}
            if not isinstance(data, dict) or data.get("version") != 1 \
                    or not isinstance(data.get("assets"), list):
                raise ValueError
            by_stored: dict[str, dict] = {}
            for rec in data["assets"]:
                self._validate_record(rec)
                if rec["asset_id"] in records:
                    raise ValueError
                # Même fichier stocké = mêmes sha/taille/format, sinon un
                # registre trafiqué sous-déclare la taille et contourne
                # le quota.
                prior = by_stored.setdefault(rec["stored_name"], rec)
                if (prior["sha256"], prior["size"], prior["format"]) != \
                        (rec["sha256"], rec["size"], rec["format"]):
                    raise ValueError
                records[rec["asset_id"]] = rec
        except AssetError:
            raise
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Fail closed : un registre illisible ne rouvre aucun accès.
            raise _err("registry_corrupt", "registre illisible") from None
        self._records = records
        self._seen_registry = True

    @staticmethod
    def _validate_record(rec) -> None:
        if not isinstance(rec, dict):
            raise ValueError
        _validate_asset_id(rec["asset_id"])
        _validate_project_id(rec["project_id"])
        if rec["kind"] not in KINDS or rec["storage"] != "copied":
            raise ValueError
        if not _SHA256_RE.match(rec["sha256"]):
            raise ValueError
        m = _STORED_NAME_RE.match(rec["stored_name"])
        if not m or m.group(1) != rec["sha256"]:
            raise ValueError
        if type(rec["size"]) is not int or not 0 < rec["size"] <= _HARD_CAP:
            raise ValueError
        if not isinstance(rec["revoked"], bool):
            raise ValueError
        for field in ("display_name", "format", "imported_by", "imported_at"):
            if not isinstance(rec[field], str) or not rec[field]:
                raise ValueError
        # Un registre piégé ne doit pas réinjecter chemin/contrôle/secret
        # dans les sorties publiques ni être réécrit tel quel.
        _base = {"asset_id", "project_id", "display_name", "kind",
                 "format", "sha256", "size", "stored_name",
                 "imported_by", "imported_at", "licence", "storage",
                 "revoked"}
        # Sous-ensembles fermés : audio_only/rights (anciens) et
        # probe/waveform (L14) seulement quand attachés ; les anciens
        # registres et les records texte/lut restent lisibles tels quels.
        # Sens unique assumé : un ancien binaire rejettera un registre
        # enrichi (registry_corrupt), à noter en notes de version.
        if not _base <= set(rec) <= _base | {"audio_only", "rights",
                                             "probe", "waveform"}:
            raise ValueError
        for _field, _validator in (
                ("probe", _validate_probe_record),
                ("waveform", _validate_waveform_record)):
            if _field in rec and rec[_field] is not None:
                if rec["kind"] not in ("video", "audio", "image") \
                        or _validator(rec[_field]) != rec[_field]:
                    raise ValueError
        if "rights" in rec and rec["rights"] is not None:
            # Preuve relue = preuve revalidée : un registre trafiqué
            # ne réinjecte ni URL piégée ni crédit de contrôle.
            try:
                if validate_rights(rec["rights"]) != rec["rights"]:
                    raise ValueError
            except RightsError:
                raise ValueError from None
        # audio_only (P1-7) : booléen strict, kind audio obligatoire ;
        # absence = ancien registre, vaut False, jamais déduit.
        if "audio_only" in rec and (
                not isinstance(rec["audio_only"], bool)
                or (rec["audio_only"] and rec["kind"] != "audio")):
            raise ValueError
        name = rec["display_name"]
        if len(name) > 120 or "/" in name or "\\" in name or any(
                ord(c) < 0x20 or ord(c) == 0x7F for c in name):
            raise ValueError
        if rec["format"] not in _FORMAT_EXTS \
                or m.group(2) not in _FORMAT_EXTS[rec["format"]]:
            raise ValueError
        if rec["imported_by"] != "user" and not _PLAN_RE.match(
                rec["imported_by"]):
            raise ValueError
        if len(rec["imported_at"]) > 64:
            raise ValueError
        if rec.get("licence") is not None and (
                not isinstance(rec["licence"], str)
                or len(rec["licence"]) > 200
                or any(ord(c) < 0x20 for c in rec["licence"])):
            raise ValueError

    def _sweep_orphans_locked(self) -> None:
        """Récupération après crash (kill -9 : aucun ``finally``).

        Sous le verrou registre, tout import en cours est impossible :
        un temporaire ``.tmp-*`` (copie interrompue, bornée par la limite
        du kind) ou ``.registry-*`` (save interrompu) est orphelin.
        Un fichier stocké non référencé est un import tué entre
        publication et enregistrement : supprimé seulement si un
        registre existe (sinon il peut être la seule trace d'assets
        dont le registre a disparu — on le conserve et le quota le
        compte, voir ``_orphan_disk_bytes_locked``). Sans balayage,
        N crashs accumulent N temporaires/orphelins hors quota."""
        referenced = {rec["stored_name"] for rec in self._records.values()}
        swept = False
        try:
            entries = list(self._assets_dir.iterdir())
        except OSError:
            entries = []
        for entry in entries:
            if entry.is_symlink() or not entry.is_file():
                continue
            if entry.name.startswith(".tmp-") or (
                    self._seen_registry
                    and _STORED_NAME_RE.match(entry.name)
                    and entry.name not in referenced):
                try:
                    entry.unlink()
                    swept = True
                except OSError:
                    pass
        if swept:
            # Au mieux : un orphelin ressuscité sera rebalayé/compté.
            try:
                durability.fsync_dir(self._assets_dir)
            except OSError:
                pass
        swept = False
        try:
            root_entries = list(self._root.iterdir())
        except OSError:
            root_entries = []
        for entry in root_entries:
            if entry.name.startswith(".registry-") \
                    and not entry.is_symlink() and entry.is_file():
                try:
                    entry.unlink()
                    swept = True
                except OSError:
                    pass
        if swept:
            try:
                durability.fsync_dir(self._root)
            except OSError:
                pass

    def _orphan_disk_bytes_locked(self, exclude_name=None,
                                  exclude_stem=None,
                                  exclude_tmp=None) -> int:
        """Octets disque non référencés (temporaires et fichiers stockés
        orphelins non balayés, ex. pas encore de registre) : ils
        comptent dans le quota, sinon des crashs répétés remplissent
        le disque en contournant la borne."""
        referenced = {rec["stored_name"] for rec in self._records.values()}
        total = 0
        try:
            entries = list(self._assets_dir.iterdir())
        except OSError:
            return 0
        for entry in entries:
            if entry.is_symlink() or not entry.is_file() \
                    or entry.name in referenced \
                    or entry.name in (exclude_name, exclude_tmp) \
                    or (exclude_stem
                        and entry.name.startswith(exclude_stem + ".")):
                continue
            if entry.name.startswith(".tmp-") \
                    or _STORED_NAME_RE.match(entry.name):
                try:
                    total += entry.stat().st_size
                except OSError:
                    pass
        return total

    def _save_locked(self) -> None:
        if self._registry_file.is_symlink():
            raise _err("registry_corrupt", "registre illisible")
        payload = json.dumps(
            {"version": 1, "assets": list(self._records.values())},
            ensure_ascii=False, sort_keys=True).encode("utf-8")
        fd, tmp = tempfile.mkstemp(dir=self._root, prefix=".registry-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                # chmod AVANT fsync : le mode fait partie de ce que
                # le fsync confirme, pas un changement après coup.
                os.chmod(tmp, 0o600)
                durability.fsync_fd(fh.fileno())
            if self._registry_file.is_symlink():
                raise _err("registry_corrupt", "registre illisible")
            os.replace(tmp, self._registry_file)
            self._seen_registry = True
            # Entrée du registre + entrée de la racine dans son
            # parent ; échec E/S = erreur, jamais succès silencieux
            # (le nouveau registre est visible, durabilité inconnue).
            try:
                durability.fsync_chain(self._root, stop=self._root.parent)
            except OSError as exc:
                raise _err("registry_corrupt",
                           "registre illisible") from exc
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- import -----------------------------------------------------------
    def import_asset(self, source, *, project_id: str,
                     approval: ImportApproval, kind: str | None = None,
                     display_name: str | None = None,
                     audio_only: bool = False) -> Asset:
        """Importe un fichier approuvé, copié par hash. Noyau seulement.

        ``source`` est le chemin choisi par l'utilisateur (ou nommé par
        le plan approuvé) : il n'est ni stocké ni renvoyé. ``kind``
        déclaré, s'il est fourni, doit concorder avec le contenu sondé ;
        pour le JSON il est obligatoire (preset/template/project).
        ``audio_only=True`` (P1-7) : import explicite « son seul,
        image interdite » depuis un conteneur audio/vidéo (mp4…) —
        kind résolu ``audio``, flag porté par l'asset ; le verrou de
        piste (A1 obligatoire) est appliqué par core.audio_only.
        """
        if not isinstance(approval, ImportApproval):
            raise _err("not_approved", "import non approuvé")
        _validate_project_id(project_id)
        if kind is not None and kind not in KINDS:
            raise _err("kind_mismatch", "type non autorisé")
        if not isinstance(audio_only, bool) or (
                audio_only and kind not in (None, "audio")):
            raise _err("kind_mismatch", "type non autorisé")
        with self._locked():
            return self._import_locked(source, project_id, approval,
                                       kind, display_name, audio_only)

    def _import_locked(self, source, project_id, approval, kind,
                       display_name, audio_only=False) -> Asset:
        src = Path(source)
        # Jamais réimporter le registre ni un asset déjà copié.
        try:
            if src.resolve().is_relative_to(self._root.resolve()):
                raise _err("unsupported_type", "type non autorisé")
        except (OSError, RuntimeError):
            raise _err("unsupported_type", "type non autorisé") from None

        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) \
            | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        try:
            fd = os.open(src, flags)
        except OSError:
            # Lien symbolique, absent, illisible : même erreur générique,
            # aucun chemin dans le message.
            raise _err("unreadable", "fichier illisible") from None
        tmp_path = None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise _err("not_regular_file", "fichier non autorisé")
            if info.st_size == 0:
                raise _err("empty", "fichier vide")
            with os.fdopen(fd, "rb") as fh:
                fd = None
                sample = fh.read(_SAMPLE_BYTES)
                sniffed = sniff_content(sample)
                if sniffed is None:
                    raise _err("unsupported_type", "type non autorisé")
                if audio_only:
                    # Conteneur audio ou vidéo uniquement : une image
                    # ou un texte n'a pas de son à isoler.
                    if not sniffed.kinds & {"audio", "video"}:
                        raise _err("kind_mismatch", "type non autorisé")
                    resolved_kind = "audio"
                else:
                    resolved_kind = self._resolve_kind(sniffed, kind)
                # Un mp4 son-seul garde la limite vidéo du conteneur.
                limit = self._limits[
                    "video" if audio_only and "video" in sniffed.kinds
                    else resolved_kind]
                if info.st_size > limit:
                    raise _err("too_large", "fichier trop volumineux")
                if approval.expected_sha256 is not None and not any(
                        r["project_id"] == project_id
                        and r["sha256"] == approval.expected_sha256
                        for r in self._records.values()):
                    # Hash approuvé connu et contenu nouveau : refuser
                    # avant de copier des gigaoctets en temporaire.
                    self._check_quota_locked(
                        project_id, info.st_size,
                        exclude_stem=approval.expected_sha256)
                digest, size, tmp_path = self._copy_to_temp(
                    fh, sample, limit)
            if approval.expected_sha256 is not None \
                    and digest != approval.expected_sha256:
                raise _err("hash_mismatch", "contenu différent de l'approuvé")
            if sniffed.format in ("json", "webvtt", "srt", "cube",
                                  "svg", "lottie-json", "dotlottie",
                                  "ass", "transcript-txt",
                                  "transcript-json"):
                if not _validate_text_payload(
                        sniffed.format, Path(tmp_path).read_bytes()):
                    raise _err("unsupported_type", "type non autorisé")
            if sniffed.format in ("illustrator", "ttf", "otf",
                                  "woff", "woff2", "obj", "gltf",
                                  "glb", "stl"):
                if not _validate_binary_payload(
                        sniffed.format, Path(tmp_path).read_bytes()):
                    raise _err("unsupported_type", "type non autorisé")
            # Dédup avant quota : réimporter l'existant ne consomme rien.
            for rec in self._records.values():
                if rec["project_id"] == project_id \
                        and rec["sha256"] == digest \
                        and rec["kind"] == resolved_kind \
                        and bool(rec.get("audio_only")) is audio_only \
                        and not rec["revoked"]:
                    # Dédup : confirmer entrées asset + registre
                    # avant de rapporter l'asset comme acquis.
                    self._fsync_assets_dir()
                    return self._refresh_rights_locked(rec, approval)
            ext = sniffed.ext
            if sniffed.format == "matroska" and resolved_kind == "audio":
                ext = "mka"
            stored_name = f"{digest}.{ext}"
            # Le temporaire courant est l'entrant lui-même, pas un orphelin.
            self._check_quota_locked(
                project_id, size, stored_name,
                exclude_tmp=Path(tmp_path).name)
            self._publish_temp(tmp_path, stored_name, digest)
            tmp_path = None
            return self._register_locked(
                project_id, approval, resolved_kind, sniffed, digest, size,
                stored_name, audio_only,
                _clean_display_name(
                    display_name if display_name is not None else src.name,
                    f"asset.{ext}"))
        finally:
            if fd is not None:
                os.close(fd)
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def _resolve_kind(sniffed: SniffedType, kind: str | None) -> str:
        if kind is not None:
            if kind not in sniffed.kinds:
                raise _err("kind_mismatch", "type non autorisé")
            return kind
        if len(sniffed.kinds) == 1:
            return next(iter(sniffed.kinds))
        raise _err("kind_mismatch", "type ambigu, kind requis")

    def _quota_used_locked(self, project_id: str) -> dict:
        """Octets disque du projet par fichier stocké unique.

        Révoquer ne supprime pas le fichier (partageable par hash) :
        les révoqués comptent donc toujours, sinon import/révocation en
        boucle remplirait le disque sous le quota. Le même fichier
        stocké référencé plusieurs fois ne compte qu'une fois."""
        used: dict[str, int] = {}
        for rec in self._records.values():
            if rec["project_id"] == project_id:
                used[rec["stored_name"]] = max(
                    used.get(rec["stored_name"], 0), rec["size"])
        return used

    def _check_quota_locked(self, project_id: str, incoming: int,
                            stored_name: str | None = None,
                            exclude_stem: str | None = None,
                            exclude_tmp: str | None = None) -> None:
        if self._quota is None:
            return
        used = self._quota_used_locked(project_id)
        effective = 0 if stored_name in used else incoming
        orphans = self._orphan_disk_bytes_locked(
            stored_name, exclude_stem, exclude_tmp)
        if sum(used.values()) + orphans + effective > self._quota:
            raise _err("quota_exceeded", "quota du projet dépassé")

    def _copy_to_temp(self, fh, sample: bytes, limit: int):
        """Copie en flux vers un temporaire du dossier assets, hash+borne."""
        hasher = hashlib.sha256()
        total = 0
        fd, tmp = tempfile.mkstemp(dir=self._assets_dir, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as out:
                chunk = sample
                while chunk:
                    total += len(chunk)
                    if total > limit:      # fichier qui grossit pendant
                        raise _err("too_large", "fichier trop volumineux")
                    hasher.update(chunk)
                    out.write(chunk)
                    chunk = fh.read(_CHUNK)
                out.flush()
                os.chmod(tmp, 0o600)   # avant fsync, cf. registre
                durability.fsync_fd(out.fileno())
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return hasher.hexdigest(), total, tmp

    def _publish_temp(self, tmp_path: str, stored_name: str,
                      digest: str) -> None:
        """Publie sans jamais écraser : lien dur atomique ou dédup vérifiée."""
        self._check_assets_dir()
        final = self._assets_dir / stored_name
        if final.is_symlink():
            raise _err("hash_mismatch", "contenu altéré")
        try:
            os.link(tmp_path, final)
        except FileExistsError:
            # Même nom = même hash annoncé : revérifier le contenu réel,
            # un fichier remplacé/piégé ne doit pas être adopté en silence.
            if self._hash_stored(final) != digest:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise _err("hash_mismatch", "contenu altéré") from None
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        # Publication (link ou dédup préexistante) confirmée dans le
        # dossier AVANT l'enregistrement au registre : l'ordre
        # inverse laisserait un registre durable pointant dans le vide.
        self._fsync_assets_dir()

    @staticmethod
    def _hash_stored(path: Path) -> str | None:
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                return None                 # lien symbolique refusé
            fd = os.open(path, os.O_RDONLY
                         | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    return None
                hasher = hashlib.sha256()
                while True:
                    chunk = os.read(fd, _CHUNK)
                    if not chunk:
                        break
                    hasher.update(chunk)
                return hasher.hexdigest()
            finally:
                os.close(fd)
        except OSError:
            return None

    def _register_locked(self, project_id, approval, kind, sniffed, digest,
                         size, stored_name, audio_only,
                         display_name) -> Asset:
        for rec in self._records.values():          # dédup même projet
            if rec["project_id"] == project_id and rec["sha256"] == digest \
                    and rec["kind"] == kind \
                    and bool(rec.get("audio_only")) is audio_only \
                    and not rec["revoked"]:
                return self._refresh_rights_locked(rec, approval)
        # Premier caractère alphanumérique obligatoire : le
        # validateur bundle (core.bundle._ID_RE) refuse asset_-… /
        # asset__…, ce qui bloquait tout save_bundle ultérieur.
        token = secrets.token_urlsafe(24)
        while not token[0].isalnum():
            token = secrets.token_urlsafe(24)
        rec = {
            "asset_id": "asset_" + token,
            "project_id": project_id,
            "display_name": display_name,
            "kind": kind,
            "format": sniffed.format,
            "sha256": digest,
            "size": size,
            "stored_name": stored_name,
            "imported_by": approval.approved_by,
            "imported_at": datetime.now(timezone.utc).isoformat(),
            "licence": approval.licence,
            "storage": "copied",
            "revoked": False,
            "audio_only": audio_only,
            "rights": dict(approval.rights) if approval.rights else None,
        }
        self._records[rec["asset_id"]] = rec
        try:
            self._save_locked()
        except BaseException:
            del self._records[rec["asset_id"]]      # rollback mémoire
            raise _err("registry_corrupt", "registre illisible") from None
        return self._to_asset(rec)

    def _refresh_rights_locked(self, rec: dict, approval) -> Asset:
        """Réimport du même contenu avec une preuve : la preuve la
        plus récente remplace l'ancienne (jamais de preuve périmée
        conservée en silence) ; sans preuve, l'existante est gardée."""
        if approval.rights and rec.get("rights") != approval.rights:
            previous = rec.get("rights")
            previous_licence = rec.get("licence")
            rec["rights"] = dict(approval.rights)
            rec["licence"] = approval.licence
            try:
                self._save_locked()
            except BaseException:
                rec["rights"] = previous
                rec["licence"] = previous_licence
                raise _err("registry_corrupt",
                           "registre illisible") from None
        return self._to_asset(rec)

    def attach_probe(self, asset_id: str, *, project_id: str,
                     probe: dict,
                     waveform: dict | None = None) -> Asset:
        """Persiste probe (+ waveform) mesurés sur le fichier confiné.

        Validés fermés avant écriture (anti-injection registre),
        sauvegarde sous verrou + rollback mémoire en cas d'échec, sur
        le modèle de ``_refresh_rights_locked``. ``waveform=None``
        retire toute waveform antérieure : jamais de peaks périmés
        appariés à un probe frais.
        """
        try:
            clean_probe = _validate_probe_record(probe)
            clean_waveform = (_validate_waveform_record(waveform)
                              if waveform is not None else None)
        except ValueError:
            raise _err("invalid_probe", "probe invalide") from None
        with self._locked():
            rec = self._lookup_locked(asset_id, project_id)
            if rec["revoked"]:
                raise _err("revoked", "asset révoqué")
            if rec["kind"] not in ("video", "audio", "image"):
                raise _err("invalid_probe", "probe invalide")
            previous = {k: rec.get(k) for k in ("probe", "waveform")}
            present = {k: k in rec for k in ("probe", "waveform")}
            rec["probe"] = clean_probe
            if clean_waveform is None:
                rec.pop("waveform", None)
            else:
                rec["waveform"] = clean_waveform
            try:
                self._save_locked()
            except BaseException:
                for key in ("probe", "waveform"):
                    if present[key]:
                        rec[key] = previous[key]
                    else:
                        rec.pop(key, None)
                raise _err("registry_corrupt",
                           "registre illisible") from None
            return self._to_asset(rec)

    # -- consultation / résolution ---------------------------------------
    @staticmethod
    def _to_asset(rec: dict) -> Asset:
        return Asset(
            asset_id=rec["asset_id"], project_id=rec["project_id"],
            display_name=rec["display_name"], kind=rec["kind"],
            format=rec["format"], sha256=rec["sha256"], size=rec["size"],
            imported_by=rec["imported_by"], imported_at=rec["imported_at"],
            licence=rec["licence"], storage=rec["storage"],
            revoked=rec["revoked"],
            audio_only=bool(rec.get("audio_only")),
            rights=dict(rec["rights"]) if rec.get("rights") else None,
            probe=copy.deepcopy(rec["probe"]) if rec.get("probe")
                  else None,
            waveform=copy.deepcopy(rec["waveform"])
                     if rec.get("waveform") else None)

    def _lookup_locked(self, asset_id, project_id) -> dict:
        _validate_asset_id(asset_id)
        _validate_project_id(project_id)
        rec = self._records.get(asset_id)
        # Forgé, d'un autre projet (IDOR) ou inconnu : même refus.
        if rec is None or rec["project_id"] != project_id:
            raise _err("not_found", "asset introuvable")
        return rec

    def get(self, asset_id: str, *, project_id: str) -> Asset:
        with self._locked():
            return self._to_asset(self._lookup_locked(asset_id, project_id))

    def list_assets(self, *, project_id: str,
                    include_revoked: bool = False) -> tuple[Asset, ...]:
        _validate_project_id(project_id)
        with self._locked():
            return tuple(self._to_asset(r) for r in self._records.values()
                         if r["project_id"] == project_id
                         and (include_revoked or not r["revoked"]))

    def revoke(self, asset_id: str, *, project_id: str) -> Asset:
        """Révoque l'accès ; le fichier copié n'est pas supprimé (il peut
        être partagé par hash avec un autre projet)."""
        with self._locked():
            rec = self._lookup_locked(asset_id, project_id)
            rec["revoked"] = True
            try:
                self._save_locked()
            except BaseException:
                rec["revoked"] = False
                raise _err("registry_corrupt", "registre illisible") from None
            return self._to_asset(rec)

    def resolve_for_engine(self, asset_id: str, *, project_id: str) -> Path:
        """INTERNE noyau→moteur : chemin résolu, hash revérifié.

        Ne jamais sérialiser ce résultat vers l'IA/MCP (t19-a §1).
        Refuse révoqué, autre projet, lien symbolique et hash divergent
        (fichier remplacé après import).
        """
        with self._locked():
            rec = self._lookup_locked(asset_id, project_id)
            if rec["revoked"]:
                raise _err("revoked", "asset révoqué")
            path = self._assets_dir / rec["stored_name"]
            try:
                info = os.lstat(path)
            except OSError:
                raise _err("not_found", "asset introuvable") from None
            if not stat.S_ISREG(info.st_mode) or info.st_size != rec["size"] \
                    or info.st_nlink > 1 \
                    or self._hash_stored(path) != rec["sha256"]:
                raise _err("hash_mismatch", "contenu altéré")
            return path
