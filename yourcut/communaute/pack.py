#!/usr/bin/env python3
"""Format déclaratif des ajouts communautaires YourCut (v1).

Un « pack » communautaire est un document JSON de paramètres validés :
effet visuel/audio, preset, template, transition ou LUT. Il ne contient
JAMAIS de code exécutable, d'URL, de chemin de fichier ni de plugin :
seules des valeurs numériques bornées, des énumérations fermées, des
couleurs hexadécimales et des booléens, dans une liste blanche par type.
Toute clé inconnue fait échouer la validation (échec fermé).
"""
from __future__ import annotations

import hashlib
import json
import math
import re

SCHEMA = "yourcut-community-pack/1"

KINDS_FR = {
    "visual_effect": "Effet visuel",
    "audio_effect": "Effet audio",
    "preset": "Preset",
    "template": "Template",
    "transition": "Transition",
    "lut": "LUT",
}

LICENSES = ("CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT", "Apache-2.0")

# Spécification des paramètres par type :
#   ("number", min, max) | ("enum", (valeurs...)) | ("color",) | ("boolean",)
_NUM = lambda lo, hi: ("number", lo, hi)  # noqa: E731
PARAM_SPECS: dict[str, dict[str, tuple]] = {
    "visual_effect": {
        "blur_px": _NUM(0, 100), "saturation": _NUM(0, 3),
        "contrast": _NUM(0, 3), "brightness": _NUM(-1, 1),
        "hue_deg": _NUM(-180, 180), "vignette": _NUM(0, 1),
        "grain": _NUM(0, 1), "sharpen": _NUM(0, 2),
        "opacity": _NUM(0, 1),
        "blend_mode": ("enum", ("normal", "screen", "multiply", "overlay", "soft_light")),
    },
    "audio_effect": {
        "gain_db": _NUM(-24, 24), "lowpass_hz": _NUM(20, 20000),
        "highpass_hz": _NUM(20, 20000), "reverb_mix": _NUM(0, 1),
        "delay_ms": _NUM(0, 2000), "delay_mix": _NUM(0, 1),
        "compressor_threshold_db": _NUM(-60, 0),
        "compressor_ratio": _NUM(1, 20),
        "eq_bass_db": _NUM(-15, 15), "eq_mid_db": _NUM(-15, 15),
        "eq_treble_db": _NUM(-15, 15),
    },
    "preset": {
        "saturation": _NUM(0, 3), "contrast": _NUM(0, 3),
        "brightness": _NUM(-1, 1), "temperature_k": _NUM(2000, 12000),
        "tint": _NUM(-100, 100), "vignette": _NUM(0, 1),
        "grain": _NUM(0, 1), "gain_db": _NUM(-24, 24),
        "blur_px": _NUM(0, 100), "hue_deg": _NUM(-180, 180),
    },
    "template": {
        "font_size_px": _NUM(12, 200), "font_weight": _NUM(100, 900),
        "text_color": ("color",), "background_color": ("color",),
        "corner_radius_px": _NUM(0, 64), "padding_px": _NUM(0, 128),
        "duration_s": _NUM(0.1, 30),
        "animation": ("enum", ("none", "fade", "slide_up", "slide_down", "pop")),
        "position": ("enum", ("top", "center", "bottom", "bottom_left", "bottom_right")),
        "uppercase": ("boolean",),
    },
    "transition": {
        "duration_s": _NUM(0.1, 5), "blur_px": _NUM(0, 100),
        "zoom_from": _NUM(0.5, 2), "zoom_to": _NUM(0.5, 2),
        "fade_audio": ("boolean",),
        "easing": ("enum", ("linear", "ease_in", "ease_out", "ease_in_out", "spring")),
        "direction": ("enum", ("left", "right", "up", "down", "none")),
        "kind_transition": ("enum", ("crossfade", "slide", "zoom", "wipe", "blur")),
    },
    "lut": {
        "intensity": _NUM(0, 1),
        "lift_r": _NUM(-0.5, 0.5), "lift_g": _NUM(-0.5, 0.5), "lift_b": _NUM(-0.5, 0.5),
        "gamma_r": _NUM(0.2, 3), "gamma_g": _NUM(0.2, 3), "gamma_b": _NUM(0.2, 3),
        "gain_r": _NUM(0, 2), "gain_g": _NUM(0, 2), "gain_b": _NUM(0, 2),
        "saturation": _NUM(0, 3), "temperature_k": _NUM(2000, 12000),
    },
}

TOP_KEYS = {"schema", "id", "version", "kind", "title", "description",
            "author", "license", "rights_declared", "tags", "params"}
AUTHOR_KEYS = {"name", "id"}

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

FORBIDDEN_KEYS = {
    "script", "code", "exec", "command", "cmd", "shell", "url", "href",
    "src", "path", "file", "plugin", "wasm", "html", "js", "python",
    "eval", "import", "binary", "executable", "download",
}
_FORBIDDEN_TEXT = ("http://", "https://", "javascript:", "<script", "../", "..\\", "data:")

MAX_PACK_BYTES = 64 * 1024
MAX_PARAMS = 32
MAX_TAGS = 12


class PackError(ValueError):
    """Pack invalide : rien n'est publié ni installé."""


def _check_text(value, field: str, lo: int, hi: int) -> str:
    if not isinstance(value, str) or not (lo <= len(value.strip()) <= hi):
        raise PackError(f"{field}: texte de {lo} à {hi} caractères requis")
    if any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise PackError(f"{field}: caractères de contrôle interdits")
    low = value.lower()
    for bad in _FORBIDDEN_TEXT:
        if bad in low:
            raise PackError(f"{field}: contenu interdit ({bad!r}) — déclaratif uniquement")
    return value.strip()


def _scan_forbidden(obj, where: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in FORBIDDEN_KEYS:
                raise PackError(f"clé interdite {k!r} ({where or 'racine'}) : pas de code/URL/chemin")
            _scan_forbidden(v, f"{where}.{k}" if where else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _scan_forbidden(v, f"{where}[{i}]")


def validate_pack(pack) -> dict:
    """Valide un pack et renvoie une copie normalisée. Échec fermé."""
    if not isinstance(pack, dict):
        raise PackError("pack: objet JSON requis")
    raw = json.dumps(pack, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_PACK_BYTES:
        raise PackError(f"pack: plus de {MAX_PACK_BYTES} octets")
    _scan_forbidden(pack)
    unknown = set(pack) - TOP_KEYS
    if unknown:
        raise PackError(f"clés inconnues: {sorted(unknown)}")
    missing = TOP_KEYS - set(pack)
    if missing:
        raise PackError(f"clés manquantes: {sorted(missing)}")
    if pack["schema"] != SCHEMA:
        raise PackError(f"schema: {SCHEMA!r} requis")
    if not isinstance(pack["id"], str) or not _SLUG.match(pack["id"]):
        raise PackError("id: slug [a-z0-9-] de 3 à 64 caractères")
    if not isinstance(pack["version"], str) or not _SEMVER.match(pack["version"]):
        raise PackError("version: semver X.Y.Z requis")
    kind = pack["kind"]
    if kind not in PARAM_SPECS:
        raise PackError(f"kind: un de {sorted(PARAM_SPECS)}")
    title = _check_text(pack["title"], "title", 3, 80)
    description = _check_text(pack["description"], "description", 10, 500)

    author = pack["author"]
    if not isinstance(author, dict) or not set(author) <= AUTHOR_KEYS or "name" not in author:
        raise PackError("author: {name, id?} requis")
    author_name = _check_text(author["name"], "author.name", 2, 60)
    author_id = author.get("id", "")
    if author_id and (not isinstance(author_id, str) or not _SLUG.match(author_id)):
        raise PackError("author.id: slug [a-z0-9-]")

    if pack["license"] not in LICENSES:
        raise PackError(f"license: une de {list(LICENSES)}")
    if pack["rights_declared"] is not True:
        raise PackError("rights_declared: l'auteur doit déclarer détenir les droits (true)")

    tags = pack["tags"]
    if not isinstance(tags, list) or len(tags) > MAX_TAGS:
        raise PackError(f"tags: liste de {MAX_TAGS} maximum")
    clean_tags = []
    for t in tags:
        if not isinstance(t, str) or not _TAG.match(t):
            raise PackError(f"tag invalide: {t!r} ([a-z0-9-], 32 max)")
        if t not in clean_tags:
            clean_tags.append(t)

    params = pack["params"]
    if not isinstance(params, dict) or not (1 <= len(params) <= MAX_PARAMS):
        raise PackError(f"params: 1 à {MAX_PARAMS} paramètres requis")
    specs = PARAM_SPECS[kind]
    clean_params: dict = {}
    for name, value in params.items():
        if name not in specs:
            raise PackError(f"paramètre inconnu pour {kind}: {name!r} "
                            f"(autorisés: {sorted(specs)})")
        spec = specs[name]
        if spec[0] == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value):
                raise PackError(f"params.{name}: nombre fini requis")
            if not (spec[1] <= value <= spec[2]):
                raise PackError(f"params.{name}: {value} hors [{spec[1]}, {spec[2]}]")
            clean_params[name] = value
        elif spec[0] == "enum":
            if value not in spec[1]:
                raise PackError(f"params.{name}: un de {list(spec[1])}")
            clean_params[name] = value
        elif spec[0] == "color":
            if not isinstance(value, str) or not _COLOR.match(value):
                raise PackError(f"params.{name}: couleur #RRGGBB requise")
            clean_params[name] = value.upper()
        elif spec[0] == "boolean":
            if not isinstance(value, bool):
                raise PackError(f"params.{name}: booléen requis")
            clean_params[name] = value

    out = {
        "schema": SCHEMA, "id": pack["id"], "version": pack["version"],
        "kind": kind, "title": title, "description": description,
        "author": {"name": author_name, **({"id": author_id} if author_id else {})},
        "license": pack["license"], "rights_declared": True,
        "tags": clean_tags, "params": clean_params,
    }
    return out


def canonical_bytes(pack: dict) -> bytes:
    return json.dumps(pack, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def pack_hash(pack: dict) -> str:
    return hashlib.sha256(canonical_bytes(validate_pack(pack))).hexdigest()


def version_key(version: str) -> tuple[int, int, int]:
    return tuple(int(p) for p in version.split("."))  # type: ignore[return-value]
