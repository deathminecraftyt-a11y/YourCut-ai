"""Outils de lecture YourCut (``yourcut.*``, scope ``quantum:yourcut:read``).

Lot 2 de ``docs/taches20/t16-a.md`` / tableau de
``docs/audit-craft/etape8-mcp-scopes-guide.md`` §2 : les 14 outils de
lecture, sur un **bundle local** uniquement.

Bundle local attendu (modèle ``docs/audit-craft/etape7-modele-json.md``) :

.. code-block:: text

    <racine>/                      dossier passé à ReadTools
      mon-projet.yourcut/
        yourcut.json               document maître (format yourcut.project)
        documents/  media/         jamais exposés par chemin à l'appelant
        history/                   journal append-only (.json / .jsonl)
        previews/                  aperçus, planches-contact, waveforms, QA
          qa/*.json                rapports QA stockés (optionnel)
          waveform*.json           peaks stockés (optionnel)
        catalogs/                  catalogues du bundle (optionnel)
          effects.json  transitions.json

La racine peut aussi être directement un bundle (``yourcut.json`` à la
racine) ou contenir des dossiers projet sans suffixe ``.yourcut``.

Règles (spec étape 8) :

- **Lecture seule réelle** : aucun outil n'écrit, ne rend, n'exécute de
  commande. Un aperçu/waveform/QA absent donne une erreur honnête
  (``preview_unavailable``…), jamais une donnée inventée. Seule exception
  documentée : ``qa_report`` sans rapport stocké calcule des contrôles
  d'intégrité du bundle, étiquetés ``source="bundle_checks"`` avec la
  liste ``unverified`` explicite.
- **Aucun chemin libre** : ni en entrée (schémas typés fermés, pas de
  champ ``path``/``command``), ni en sortie (les clés de chemin/secret
  sont retirées récursivement ; médias et aperçus par identifiant).
- **Pagination** convention Quantum MCP : ``limit`` + ``total``
  (+ ``truncated``), sans offset/cursor — sauf ``timeline_get`` :
  ``offset`` + ``next_offset`` par section, car une relecture de
  montage tronquée à 200 sans suite possible rend l'IA aveugle.
- Temps en **ticks entiers** (254 016 000 000/s), comme les Craft.
- Annotations MCP exactes du tableau : ``readOnlyHint=true``,
  ``destructiveHint=false``, ``idempotentHint=true``,
  ``openWorldHint=false`` pour les 14 outils.

Bibliothèque standard uniquement. Aucun commit de données : ce module
ne connaît ni compte, ni réseau ; le branchement MCP (scopes, guide,
allowlist) est le lot serveur décrit dans t16-a.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "TICKS_PER_SECOND",
    "SCOPE_READ",
    "READ_ANNOTATIONS",
    "ReadToolError",
    "ReadTools",
    "TOOL_SPECS",
    "tool_specs",
    "asset_display_name",
    "asset_imported_at",
    "asset_orientation",
    "asset_metadata", "asset_media_tiers",
    "asset_organization",
    "parse_iso_datetime",
]

TICKS_PER_SECOND = 254_016_000_000
SCOPE_READ = "quantum:yourcut:read"

READ_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
# Clés jamais renvoyées à l'appelant : chemins locaux et secrets.
_STRIPPED_KEYS = {
    "path", "paths", "absolute_path", "file_path", "filepath", "local_path",
    "saved_media_paths", "url", "signed_url",
    "api_key", "apikey", "token", "secret", "password", "credential",
    "credentials", "private_key",
}
_HASH_MAX_BYTES = 64 * 1024 * 1024  # au-delà, hash non recalculé (lecture)
_PREVIEW_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp",
}


class ReadToolError(Exception):
    """Erreur typée d'un outil de lecture (code stable, message FR)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message}}


# --------------------------------------------------------------------------
# Validation d'arguments (schémas fermés, aucun champ libre)
# --------------------------------------------------------------------------

def _invalid(message: str) -> ReadToolError:
    return ReadToolError("invalid_argument", message)


def _check_args(args: dict[str, Any], allowed: set[str], tool: str) -> None:
    if not isinstance(args, dict):
        raise _invalid(f"{tool} : arguments objet JSON attendus.")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise _invalid(
            f"{tool} : argument(s) non autorisé(s) : {', '.join(unknown)}.")


def _req_id(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not _ID_RE.match(value) or ".." in value:
        raise _invalid(f"{key} : identifiant stable attendu.")
    return value


def _opt_id(args: dict[str, Any], key: str) -> str | None:
    if args.get(key) is None:
        return None
    return _req_id(args, key)


def _limit(args: dict[str, Any], default: int = 50, maximum: int = 200) -> int:
    value = args.get("limit", default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid("limit : entier attendu.")
    if not 1 <= value <= maximum:
        raise _invalid(f"limit : entre 1 et {maximum}.")
    return value


def _offset(args: dict[str, Any]) -> int:
    value = args.get("offset", 0)
    if isinstance(value, bool) or not isinstance(value, int) \
            or value < 0:
        raise _invalid("offset : entier >= 0 attendu.")
    return value


def _opt_ticks(args: dict[str, Any], key: str) -> int | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _invalid(f"{key} : ticks entiers >= 0 attendus.")
    return value


def _opt_bool(args: dict[str, Any], key: str, default: bool = False) -> bool:
    value = args.get(key, default)
    if not isinstance(value, bool):
        raise _invalid(f"{key} : booléen attendu.")
    return value


def _opt_str(args: dict[str, Any], key: str, max_len: int = 64) -> str | None:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > max_len:
        raise _invalid(f"{key} : chaîne courte attendue.")
    return value


def _page(items: list[Any], limit: int,
          offset: int | None = None) -> tuple[list[Any], dict[str, Any]]:
    # ``offset=None`` (défaut) : outil sans pagination par offset, meta
    # historique inchangée — ne pas annoncer un ``next_offset`` que
    # l'outil refuserait ensuite. Seul ``timeline_get`` pagine.
    start = offset or 0
    page = items[start:start + limit]
    truncated = start + len(page) < len(items)
    meta: dict[str, Any] = {
        "total": len(items),
        "limit": limit,
        "truncated": truncated,
    }
    if offset is not None:
        meta["offset"] = offset
        meta["next_offset"] = offset + limit if truncated else None
    return page, meta


def _sanitize(value: Any) -> Any:
    """Copie profonde sans chemins locaux ni secrets (récursif)."""
    if isinstance(value, dict):
        return {
            k: _sanitize(v) for k, v in value.items()
            if k.lower() not in _STRIPPED_KEYS
        }
    if isinstance(value, list):
        return [_sanitize(v) for v in value]
    return copy.deepcopy(value)


def _as_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


# -- médias : nom/date/orientation/organisation (lots 2026-12-27) ----------
# Forme persistée par yourcut.media_organize dans asset["organization"] :
# folder (str|null), collections/tags (listes de str), favorite (bool),
# note (str), rating (0..5), custom_order (int|null). Lecture défensive :
# un bundle édité à la main ne doit ni planter ni fuiter.

def _fold(value: str) -> str:
    """Minuscules sans accents, pour la recherche par nom."""
    nfkd = unicodedata.normalize("NFKD", value)
    return "".join(c for c in nfkd
                   if not unicodedata.combining(c)).casefold()


def asset_display_name(asset: dict[str, Any]) -> str:
    for key in ("display_name", "name"):
        value = asset.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:200]
    # Jamais le chemin (ni même le nom de fichier du bundle) :
    # sans display_name persisté à l'import, repli sur l'id.
    return str(asset.get("id") or "")


def asset_imported_at(asset: dict[str, Any]) -> str | None:
    for value in (asset.get("imported_at"), asset.get("created_at"),
                  (asset.get("rights") or {}).get("imported_at")
                  if isinstance(asset.get("rights"), dict) else None):
        if isinstance(value, str) and value:
            return value
    return None


def parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def asset_orientation(asset: dict[str, Any]) -> str | None:
    probe = asset.get("probe") if isinstance(asset.get("probe"), dict) \
        else {}
    stored = probe.get("orientation")
    if stored in ("portrait", "landscape", "square"):
        return stored
    width, height = probe.get("width"), probe.get("height")
    if isinstance(width, (int, float)) and isinstance(height, (int, float)) \
            and width > 0 and height > 0:
        if width == height:
            return "square"
        return "landscape" if width > height else "portrait"
    return None


def asset_organization(asset: dict[str, Any]) -> dict[str, Any]:
    raw = asset.get("organization") \
        if isinstance(asset.get("organization"), dict) else {}

    def _str_list(key: str) -> list[str]:
        value = raw.get(key)
        if not isinstance(value, list):
            return []
        return [v.strip()[:80] for v in value
                if isinstance(v, str) and v.strip()][:50]

    folder = raw.get("folder")
    note = raw.get("note")
    rating = raw.get("rating")
    order = raw.get("custom_order")
    return {
        "folder": folder.strip()[:120]
                  if isinstance(folder, str) and folder.strip() else None,
        "collections": _str_list("collections"),
        "tags": _str_list("tags"),
        "favorite": raw.get("favorite") is True,
        "note": note[:2000] if isinstance(note, str) else "",
        "rating": rating if isinstance(rating, int)
                  and not isinstance(rating, bool)
                  and 0 <= rating <= 5 else 0,
        "custom_order": order if isinstance(order, int)
                        and not isinstance(order, bool) else None,
    }


# Métadonnées production (1142) / éditoriales (1144) persistées par
# yourcut.media_organize dans asset["metadata"], palier hires (1139)
# dans asset["media_tiers"]["hires_asset_id"]. Lecture défensive,
# schéma fermé : un bundle édité à la main ne fuit pas de champs.
_METADATA_FIELDS = {
    "production": ("production_title", "client", "director",
                   "shoot_date", "location", "rights"),
    "editorial": ("scene", "shot", "description", "log_note"),
}


def asset_metadata(asset: dict[str, Any]) -> dict[str, Any]:
    raw = asset.get("metadata") \
        if isinstance(asset.get("metadata"), dict) else {}
    out: dict[str, Any] = {}
    for kind, fields in _METADATA_FIELDS.items():
        section = raw.get(kind) if isinstance(raw.get(kind), dict) \
            else {}
        cleaned = {k: section[k].strip()[:500] for k in fields
                   if isinstance(section.get(k), str)
                   and section[k].strip()}
        if kind == "editorial":
            take = section.get("take")
            if isinstance(take, int) and not isinstance(take, bool) \
                    and take >= 0:
                cleaned["take"] = take
            keywords = section.get("keywords")
            if isinstance(keywords, list):
                cleaned["keywords"] = [
                    v.strip()[:80] for v in keywords
                    if isinstance(v, str) and v.strip()][:50]
        out[kind] = cleaned
    return out


def asset_media_tiers(asset: dict[str, Any]) -> dict[str, Any]:
    raw = asset.get("media_tiers") \
        if isinstance(asset.get("media_tiers"), dict) else {}
    hires = raw.get("hires_asset_id")
    return {"hires_asset_id": hires if isinstance(hires, str)
            and hires else None}


def _sha256_file(path: Path) -> str | None:
    try:
        if path.stat().st_size > _HASH_MAX_BYTES:
            return None
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


# --------------------------------------------------------------------------
# Catalogues par défaut (sémantique YourCut ; un bundle peut les remplacer
# via catalogs/effects.json / catalogs/transitions.json)
# --------------------------------------------------------------------------

def _param(name: str, kind: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "type": kind, **extra}


_FINE_PARAMS = {
    "shake": [_param("preset", "enum", values=[
                  "nlox_shake_medium", "nlox_shake_small"]),
              _param("amplitude_px", "number", min=0.5, max=120),
              _param("frequency_hz", "number", min=1, max=30),
              _param("decay", "number", min=0, max=30),
              _param("seed", "integer", min=0, max=999999)],
    "punch_zoom": [_param("preset", "enum", values=[
                       "nlox_punch_drop", "nlox_punch_small"]),
                   _param("peak_pct", "number", min=0.5, max=150),
                   _param("decay", "number", min=0.5, max=30)],
    "velocity_curve": [_param("preset", "enum",
                              values=["nlox_velocity_u"]),
                       _param("speed_from", "number",
                              min=0.125, max=4),
                       _param("speed_to", "number", min=0.125, max=4),
                       _param("speed_mid", "number",
                              min=0.125, max=4),
                       _param("curve", "enum", values=[
                           "linear", "u", "ease_in", "ease_out",
                           "ease_in_out"])],
    "reframe_fill": [_param("preset", "enum",
                            values=["nlox_reframe_blur"]),
                     _param("reframe_mode", "enum",
                            values=["fill", "blur_fill"]),
                     _param("bg_style", "enum",
                            values=["cover", "mirror"]),
                     _param("blur_sigma", "number", min=1, max=100),
                     _param("focal_x", "number", min=0, max=1),
                     _param("focal_y", "number", min=0, max=1)],
    # Lot B EffectCraft P0 (2026-12-23) : alignés sur
    # core.operations.EFFECT_PARAM_SPECS (source de vérité pose).
    "blur": [_param("radius", "number", min=0, max=50)],
    "rotation": [_param("angle_deg", "number", min=-15, max=15),
                 _param("decay", "number", min=0, max=30)],
    "subject_track": [_param("seed_x", "number", min=0, max=1),
                      _param("seed_y", "number", min=0, max=1),
                      _param("seed_w", "number", min=0.01, max=1),
                      _param("seed_h", "number", min=0.01, max=1)],
    "brightness_contrast": [
        _param("brightness", "number", min=-1, max=1),
        _param("contrast", "number", min=-1, max=1)],
    "saturation": [_param("saturation_amount", "number",
                          min=0, max=3)],
    "crop": [_param("crop_left", "number", min=0, max=0.9),
             _param("crop_top", "number", min=0, max=0.9),
             _param("crop_right", "number", min=0, max=0.9),
             _param("crop_bottom", "number", min=0, max=0.9)],
    "scale_position": [_param("scale_factor", "number",
                              min=0.05, max=4),
                       _param("pos_x", "number", min=-1, max=1),
                       _param("pos_y", "number", min=-1, max=1)]
                      # Lot wave07 : transformation 209-221.
                      + [_param(k, "number", min=0, max=1) for k in (
                          "anchor_x", "anchor_y", "pivot_x",
                          "pivot_y", "warp_strength",
                          "blend_opacity")]
                      + [_param("transform_rotation_deg", "number",
                                min=-180, max=180),
                         _param("warp_mode", "enum", values=[
                             "off", "twirl", "wave", "lens",
                             "bulge"]),
                         _param("perspective_h", "number",
                                min=-1, max=1),
                         _param("perspective_v", "number",
                                min=-1, max=1),
                         _param("perspective_correct_h", "number",
                                min=-1, max=1),
                         _param("perspective_correct_v", "number",
                                min=-1, max=1),
                         _param("rotate_3d_x_deg", "number",
                                min=-60, max=60),
                         _param("rotate_3d_y_deg", "number",
                                min=-60, max=60),
                         _param("blend_mode", "enum", values=[
                             "off", "multiply", "screen",
                             "overlay", "softlight", "darken",
                             "lighten", "difference", "exclusion",
                             "add", "subtract"]),
                         _param("pip_scale", "number", min=0,
                                max=0.9),
                         _param("pip_corner", "enum", values=[
                             "top_left", "top_right",
                             "bottom_left", "bottom_right"]),
                         _param("pip_margin", "number", min=0,
                                max=0.25),
                         _param("split_mode", "enum", values=[
                             "off", "vertical", "horizontal"]),
                         _param("split_ratio", "number", min=0.1,
                                max=0.9)],
    "stabilize_advanced": [
        _param("stabilize_smoothing", "number", min=0, max=100),
        _param("stabilize_shakiness", "number", min=1, max=10),
        _param("stabilize_accuracy", "number", min=1, max=15),
        _param("stabilize_zoom_pct", "number", min=-10, max=20),
        _param("stabilize_crop_mode", "enum",
               values=["black", "keep"])],
    "opacity": [_param("opacity_amount", "number", min=0, max=1)],
    "chroma_key": [_param("similarity", "number", min=0.01, max=1),
                   _param("blend", "number", min=0, max=1),
                   _param("chroma_color", "enum",
                          values=["green", "blue", "magenta"])],
    "audio_gain": [_param("gain_db", "number", min=-60, max=12)],
    "audio_fade": [_param("fade_in_ms", "integer", min=0, max=60000),
                   _param("fade_out_ms", "integer", min=0,
                          max=60000)],
    "loudness_normalize": [_param("target_lufs", "number",
                                  min=-40, max=-6)],
    # Vague 12 : alignés sur EFFECT_PARAM_SPECS.
    "sharpen": [_param("sharpen_amount", "number", min=0, max=2)],
    "vignette": [_param("vignette_strength", "number",
                        min=0, max=1)],
    # 339 shape_morph (option B, kind de effect_add existant).
    "shape_morph": [
        _param("shape_path_from", "string"),
        _param("shape_path_to", "string"),
        _param("shape_fill", "string"),
        _param("shape_easing", "enum", values=[
            "ease_in_out", "ease_in", "ease_out", "hold"]),
        _param("shape_opacity", "number", min=0, max=1)],
    # Lot wave09 compositing.
    "matte_person": [
        _param("matte_color", "enum",
               values=["green", "blue", "magenta"]),
        _param("matte_similarity", "number", min=0.01, max=1),
        _param("matte_blend", "number", min=0, max=1),
        _param("matte_feather", "number", min=0, max=1)],
    "matte_object": [
        _param("matte_color", "enum",
               values=["green", "blue", "magenta"]),
        _param("matte_similarity", "number", min=0.01, max=1),
        _param("matte_blend", "number", min=0, max=1),
        _param("matte_feather", "number", min=0, max=1)],
    "element_3d": [
        _param("element_shape", "enum",
               values=["cube", "pyramid"]),
        _param("element_size", "number", min=0.05, max=1),
        _param("element_color", "string"),
        _param("element_turns", "number", min=0, max=4),
        _param("element_x", "number", min=0, max=1),
        _param("element_y", "number", min=0, max=1)],
    "camera_track": [_param("seed_x", "number", min=0, max=1),
                     _param("seed_y", "number", min=0, max=1),
                     _param("seed_w", "number", min=0.01, max=1),
                     _param("seed_h", "number", min=0.01, max=1)],
    "precompose": [_param("group_opacity", "number",
                          min=0, max=1)],
    "layer_blend": [
        _param("blend_mode", "enum", values=[
            "normal", "screen", "multiply", "overlay",
            "addition"]),
        _param("blend_opacity", "number", min=0, max=1)],
    # Lot wave2 x04 : alignés sur EFFECT_PARAM_SPECS.
    "rolling_shutter_repair": [
        _param("rs_skew_px", "number", min=-64, max=64),
        _param("rs_estimate_auto", "boolean")],
    "lens_distortion_correct": [
        _param("lens_k1", "number", min=-0.5, max=0.5),
        _param("lens_k2", "number", min=-0.5, max=0.5),
        _param("lens_cx", "number", min=0, max=1),
        _param("lens_cy", "number", min=0, max=1)],
    "lens_profile_correct": [
        _param("lens_profile", "enum", values=[
            "wide_action", "smartphone_wide",
            "standard_zoom_wide", "tele_mild"]),
        _param("lens_profile_strength", "number", min=0, max=1)],
    "lens_defisheye": [
        _param("fisheye_strength", "number", min=0, max=1)],
    "subject_reposition": [
        _param("seed_x", "number", min=0, max=1),
        _param("seed_y", "number", min=0, max=1),
        _param("seed_w", "number", min=0.01, max=1),
        _param("seed_h", "number", min=0.01, max=1),
        _param("reposition_zoom", "number", min=1, max=3),
        _param("subject_detect_auto", "boolean")],
    "depth_blur": [
        _param("depth_asset_id", "string"),
        _param("depth_focus", "number", min=0, max=1),
        _param("depth_range", "number", min=0.05, max=1),
        _param("depth_max_sigma", "number", min=0.5, max=30)],
    # Vague2 agent-09 : couleur timeline étendue (color_update).
    "color": [_param("brightness", "number", min=-1, max=1),
              _param("contrast", "number", min=-1, max=1),
              _param("saturation_amount", "number", min=0, max=3),
              _param("temperature", "number", min=-1, max=1),
              _param("tint", "number", min=-1, max=1),
              _param("gamma", "number", min=0.1, max=3),
              _param("vibrance", "number", min=-1, max=1),
              _param("shadows", "number", min=-1, max=1),
              _param("midtones", "number", min=-1, max=1),
              _param("highlights", "number", min=-1, max=1)]
             + [_param(k, "number", min=-1, max=1) for k in (
                 "wheel_shadows_red", "wheel_shadows_green",
                 "wheel_shadows_blue", "wheel_midtones_red",
                 "wheel_midtones_green", "wheel_midtones_blue",
                 "wheel_highlights_red", "wheel_highlights_green",
                 "wheel_highlights_blue", "selective_cyan",
                 "selective_magenta", "selective_yellow",
                 "selective_black")]
             + [_param("selective_range", "enum", values=[
                 "reds", "yellows", "greens", "cyans", "blues",
                 "magentas", "whites", "neutrals", "blacks"])]
             + [_param(k, "number", min=-1, max=1) for k in (
                 "hsl_hue_shift", "hsl_saturation_shift",
                 "hsl_intensity_shift", "luma_shift")]
             + [_param(k, "number", min=0, max=1) for k in (
                 "luma_min", "luma_max")]
             + [_param(k, "enum", values=[
                 "reds", "yellows", "greens", "cyans", "blues",
                 "magentas"]) for k in (
                 "hsl_range", "isolate_range")]
             + [_param("skin_strength", "number", min=0, max=1),
                _param("skin_warmth", "number", min=-1, max=1),
                _param("chroma_denoise", "number", min=0, max=1),
                _param("temporal_denoise", "number", min=0, max=1),
                _param("selective_sharpen", "number", min=0, max=1),
                _param("sharpen_range", "enum", values=[
                    "reds", "yellows", "greens", "cyans", "blues",
                    "magentas"]),
                _param("tone_map", "enum", values=[
                    "reinhard", "hable", "mobius"]),
                _param("tone_map_strength", "number", min=0, max=1),
                _param("color_mask_mode", "enum", values=[
                    "off", "white_black", "color_gray"]),
                _param("color_mask_range", "enum", values=[
                    "reds", "yellows", "greens", "cyans", "blues",
                    "magentas"]),
                _param("color_space_convert", "enum", values=[
                    "off", "bt601_to_bt709", "bt709_to_bt2020",
                    "bt2020_to_bt709"]),
                _param("hdr_delivery", "enum", values=[
                    "off", "pq", "hlg"]),
                _param("sdr_delivery", "enum", values=[
                    "off", "from_pq", "from_hlg"]),
                _param("film_look", "enum", values=[
                    "off", "warm_stock", "cool_stock",
                    "noir_stock"]),
                _param("film_grain_strength", "number",
                       min=0, max=1),
                _param("film_grain_mode", "enum", values=[
                    "mono", "color"]),
                _param("film_flicker_strength", "number",
                       min=0, max=1),
                _param("light_leak_strength", "number",
                       min=0, max=1),
                _param("light_leak_side", "enum", values=[
                    "left", "right", "top"]),
                _param("halation_strength", "number",
                       min=0, max=1),
                _param("bloom_strength", "number",
                       min=0, max=1),
                _param("vignette_strength", "number",
                       min=0, max=1),
                _param("camera_pan_strength", "number",
                       min=-1, max=1),
                _param("camera_tilt_strength", "number",
                       min=-1, max=1),
                _param("dolly_zoom_strength", "number",
                       min=0, max=1),
                _param("hyperlapse_strength", "number",
                       min=0, max=1),
                _param("motion_deblur_strength", "number",
                       min=0, max=1),
                _param("lens_simulation_strength", "number",
                       min=0, max=1),
                _param("camera_lens_profile", "enum", values=[
                    "wide_24", "standard_50", "tele_135",
                    "anamorphic"]),
                _param("distortion_strength", "number",
                       min=-1, max=1),
                _param("chromatic_aberration_strength", "number",
                       min=0, max=1),
                _param("effect_glow_strength", "number",
                       min=0, max=1),
                _param("pixelate_strength", "number",
                       min=0, max=1),
                _param("mosaic_strength", "number",
                       min=0, max=1),
                _param("directional_blur_strength", "number",
                       min=0, max=1),
                _param("directional_blur_angle_deg", "number",
                       min=0, max=90),
                _param("radial_blur_strength", "number",
                       min=0, max=1),
                _param("video_denoise_strength", "number",
                       min=0, max=1),
                _param("digital_noise_strength", "number",
                       min=0, max=1),
                _param("motion_blur_strength", "number",
                       min=0, max=1),
                _param("lens_flare_strength", "number",
                       min=0, max=1),
                _param("glitch_strength", "number",
                       min=0, max=1),
                _param("vhs_strength", "number",
                       min=0, max=1),
                _param("visual_echo_strength", "number",
                       min=0, max=1),
                _param("light_effects_strength", "number",
                       min=0, max=1),
                _param("particles_strength", "number",
                       min=0, max=1),
                _param("sparks_strength", "number",
                       min=0, max=1),
                _param("rain_strength", "number",
                       min=0, max=1),
                _param("snow_strength", "number",
                       min=0, max=1),
                _param("smoke_strength", "number",
                       min=0, max=1),
                _param("fire_strength", "number",
                       min=0, max=1),
                _param("fog_strength", "number",
                       min=0, max=1),
                _param("lightning_strength", "number",
                       min=0, max=1),
                _param("ripples_strength", "number",
                       min=0, max=1),
                _param("liquid_strength", "number",
                       min=0, max=1),
                _param("retro_strength", "number",
                       min=0, max=1),
                _param("face_warp_strength", "number",
                       min=0, max=1),
                _param("mirror_reflection_strength", "number",
                       min=0, max=1),
                _param("depth_strength", "number",
                       min=0, max=1),
                _param("camera_strength", "number",
                       min=0, max=1),
                _param("motion_effect_strength", "number",
                       min=0, max=1),
                _param("mask_circle_radius", "number",
                       min=0, max=1),
                _param("mask_ellipse_rx", "number",
                       min=0, max=1),
                _param("mask_ellipse_ry", "number",
                       min=0, max=1),
                _param("mask_polygon_radius", "number",
                       min=0, max=1),
                _param("mask_polygon_sides", "number",
                       min=0, max=1),
                _param("mask_bezier_strength", "number",
                       min=0, max=1),
                _param("mask_animated_strength", "number",
                       min=0, max=1),
                _param("mask_multi_radius", "number",
                       min=0, max=1),
                _param("mask_feather_strength", "number",
                       min=0, max=1),
                _param("mask_invert_strength", "number",
                       min=0, max=1),
                _param("effect_pack_strength", "number",
                       min=0, max=1),
                _param("mask_freehand_strength", "number",
                       min=0, max=1),
                _param("mask_track_strength", "number",
                       min=0, max=1),
                _param("mask_roto_strength", "number",
                       min=0, max=1),
                _param("luma_key_strength", "number",
                       min=0, max=1),
                _param("alpha_channel_strength", "number",
                       min=0, max=1),
                _param("composite_multilayer_strength", "number",
                       min=0, max=1),
                _param("precompose_strength", "number",
                       min=0, max=1),
                _param("nested_composition_strength", "number",
                       min=0, max=1),
                _param("layer_composite_strength", "number",
                       min=0, max=1),
                _param("video_merge_strength", "number",
                       min=0, max=1),
                _param("image_animation_strength", "number",
                       min=0, max=1),
                # Wave32 : nœuds couleur DAG, ACES, espace custom.
                _param("color_nodes", "string"),
                _param("aces_pipeline", "enum", values=[
                    "off", "aces_filmic", "aces_cg"]),
                _param("aces_strength", "number", min=0, max=1),
                _param("custom_space", "string"),
                # Wave12 : suivi de correction couleur (479).
                _param("track_correction_strength", "number",
                       min=0, max=1),
                _param("track_correction_radius", "number",
                       min=0.01, max=1),
                _param("track_correction_x_start", "number",
                       min=0, max=1),
                _param("track_correction_y_start", "number",
                       min=0, max=1),
                _param("track_correction_x_end", "number",
                       min=0, max=1),
                _param("track_correction_y_end", "number",
                       min=0, max=1),
                _param("track_correction_start_ms", "integer",
                       min=0, max=86400000),
                _param("track_correction_end_ms", "integer",
                       min=0, max=86400000)],
}

DEFAULT_EFFECT_CATALOG: list[dict[str, Any]] = [
    # Lot B EffectCraft P0 (2026-12-23) + vague 12 : les 26 entrées sont
    # TOUTES posables par plan IA (core.operations.EFFECT_KINDS,
    # yourcut.effect_add/effect_update) et rendues par le moteur
    # local FFmpeg (jobs_render). Avant : 9 annoncées mais refusées
    # à la pose, blur annonçait radius sans l'accepter, subject_track
    # sans seed posable. intensity 0..1 pilote chaque effet quand
    # aucun paramètre fin n'est fourni (défauts dans
    # core.operations.resolve_effect_params) ; flash/whip respectent
    # désormais intensity (amplitude/offset+flou proportionnels).
    *[{"id": kind, "name_fr": name, "category": category,
       "posable": True, "rendered": True,
       **({"note_fr": note} if note else {}),
       "params": [_param("intensity", "number", min=0, max=1,
                         default=0.5),
                  *_FINE_PARAMS.get(kind, [])]}
      for kind, name, category, note in (
          ("fade_in", "Fondu entrant", "montage_ia", None),
          ("fade_out", "Fondu sortant", "montage_ia", None),
          ("zoom", "Zoom", "montage_ia", None),
          ("color", "Couleur", "montage_ia",
           "intensity legacy ou paramètres fins : la liste "
           "exhaustive est dans params (couleur, roues, "
           "secondaire, film, masques, compositing). Les "
           "paramètres mask_*/composite_*/precompose_*/"
           "nested_*/layer_*/video_merge_*/image_animation_* "
           "sont des motifs geq déclarés sur un seul clip. "
           "Le compositing réel multi-pistes (wave09) passe par "
           "des clips V2/V3… superposés à V1 + kinds "
           "matte_person/matte_object/element_3d/camera_track/"
           "precompose/layer_blend. Pas de LUT timeline "
           "(yourcut.lut_apply = artefact)."),
          ("shake", "Shake sur accent", "montage_ia", None),
          ("punch_zoom", "Punch zoom", "montage_ia", None),
          ("rotation", "Rotation", "montage_ia", None),
          ("velocity_curve", "Velocity", "montage_ia", None),
          ("flash", "Flash", "montage_ia",
           "Amplitude proportionnelle à intensity (0 = aucun flash)."),
          ("whip", "Whip pan", "montage_ia",
           "Décalage et flou proportionnels à intensity."),
          ("reframe_fill", "Reframe plein cadre", "montage_ia",
           "blur_fill + bg_style mirror (reflet vertical, raccord "
           "continu) ou cover (fond zoomé, défaut)."),
          ("subject_track", "Tracking sujet", "montage_ia",
           "seed_x/y/w/h requis ensemble pour rendre ; sans seed "
           "le rendu refuse honnêtement (pas de modèle visage)."),
          ("blur", "Flou", "image",
           "radius (sigma) optionnel ; sinon 20 x intensity."),
          ("brightness_contrast", "Luminosité / contraste",
           "couleur", "intensity 0,5 = neutre."),
          ("saturation", "Saturation", "couleur",
           "saturation_amount 0 = niveaux de gris, 1 = neutre ; "
           "sinon 2 x intensity."),
          ("crop", "Recadrage", "image",
           "Fractions rognées par bord, recadré plein cadre ; "
           "gauche+droite et haut+bas < 1."),
          ("scale_position", "Échelle / position", "image",
           "scale_factor 0,05-4, pos_x/pos_y en fraction du "
           "canvas, fond noir révélé sur V1, PiP transparent "
           "composité sur V2+ (wave09). Lot wave07 : ancrage "
           "anchor_x/y, pivot + transform_rotation_deg, "
           "déformation warp_*, perspective perspective_h/v, "
           "correction perspective_correct_h/v manuelle, 3D "
           "rotate_3d_x/y_deg, fusion blend_mode (calque "
           "supérieur = copie miroir), PIP pip_* (même clip), "
           "écran partagé split_* (même clip des deux côtés)."),
          ("stabilize_advanced", "Stabilisation avancée",
           "montage_ia",
           "686 lot wave44 : vidstab deux passes "
           "(detect/transform) au rendu local, moteur séparé "
           "ffmpeg GPL ; smoothing/shakiness/accuracy/zoom_pct/"
           "crop_mode bornés, vitesse 1, effet vidéo en tête, "
           "clip ≤ 120 s sinon refus typé."),
          ("opacity", "Opacité", "image",
           "Sur V1 opacité sur fond noir ; sur V2+ alpha du "
           "calque composité sur la base (wave09)."),
          ("chroma_key", "Incrustation chroma", "image",
           "Couleur clé rendue transparente ; sur V2+ le fond "
           "V1 transparaît (wave09), sur V1 fond noir."),
          ("audio_gain", "Gain audio", "audio",
           "gain_db -60..+12 ; sinon ±12 dB selon intensity."),
          ("audio_fade", "Fondu audio", "audio",
           "fade_in_ms/fade_out_ms ; sinon intensity x 1 s."),
          ("loudness_normalize", "Normalisation loudness", "audio",
           "loudnorm une passe par clip vers target_lufs "
           "(défaut -14 à intensity 0,5)."),
          # Vague 12 : flip binaire (intensity ignorée, dit ici),
          # netteté unsharp, vignettage.
          ("flip_horizontal", "Retournement horizontal", "image",
           "Miroir gauche-droite (hflip) ; binaire, intensity "
           "ignorée."),
          ("flip_vertical", "Retournement vertical", "image",
           "Miroir haut-bas (vflip) ; binaire, intensity ignorée."),
          ("sharpen", "Netteté", "image",
           "unsharp luma ; sharpen_amount 0-2, sinon 2 x "
           "intensity."),
          ("vignette", "Vignettage", "image",
           "Coins assombris ; vignette_strength 0-1, sinon "
           "intensity."),
          # 339 : morph de formes via effect_add (option B).
          ("shape_morph", "Animation de formes", "image",
           "Morph entre shape_path_from et shape_path_to (paths "
           "bornés M/L/Z, coordonnées [0,1]) sur la durée du clip ; "
           "shape_fill #RRGGBB, shape_easing sans linéaire, "
           "shape_opacity 0-1 ; rastérisé en overlay au rendu "
           "local (≤3600 frames)."),
          # Lot wave09 compositing réel multi-pistes.
          ("matte_person", "Détourage personne", "compositing",
           "319 : clé chroma -> alpha + despill renforcé + "
           "feather d'alpha, clip V2+ sur fond V1 ; fond "
           "uniforme green/blue/magenta requis, aucun modèle "
           "SAM/segmentation (poids absents)."),
          ("matte_object", "Détourage objet", "compositing",
           "320 : clé chroma -> alpha + despill, similarité "
           "serrée par défaut ; fond uniforme requis, pas de "
           "SAM."),
          ("element_3d", "Élément 3D incrusté", "compositing",
           "333 : cube/pyramid procédural en rotation "
           "(perspective, faces ombrées, ombre portée) "
           "incrusté en overlay ; pas d'import glTF/OBJ."),
          ("camera_track", "Suivi caméra", "compositing",
           "334 : seed template suivi frame par frame (NCC), "
           "marqueur épinglé au point suivi ; translation 2D "
           "mesurée, pas de solve caméra 3D."),
          ("precompose", "Précomposition", "compositing",
           "322/323 : group_opacity appliquée au groupe "
           "precomp_id aplati (clip.add precomp_id/"
           "precomp_parent_id, imbrication ≤ 4)."),
          ("layer_blend", "Fusion de calque", "compositing",
           "329 : blend_mode normal/screen/multiply/overlay/"
           "addition + blend_opacity, clip V2+ fusionné à la "
           "base V1."),
          # Lot wave2 x04 optique/sujet.
          ("rolling_shutter_repair", "Obturateur roulant",
           "montage_ia",
           "224 : rs_skew_px -64..64 ou rs_estimate_auto "
           "(estimation locale par projection des gradients "
           "verticaux sur une frame), inclinaison haut-bas "
           "redressée par décalage horizontal par ligne (geq)."),
          ("lens_distortion_correct", "Distorsion optique",
           "montage_ia",
           "225 : lens_k1/k2 -0,5..0,5, centre lens_cx/cy, "
           "correction radiale lenscorrection au rendu."),
          ("lens_profile_correct", "Profil objectif",
           "montage_ia",
           "226 : lens_profile générique intégré "
           "(wide_action/smartphone_wide/standard_zoom_wide/"
           "tele_mild) + lens_profile_strength ; pas de base "
           "de profils constructeur."),
          ("lens_defisheye", "Correction fisheye", "montage_ia",
           "227 : fisheye_strength 0..1, modèle radial inverse "
           "(k1 = 0,6 x force) ; bords noirs possibles aux "
           "forces élevées."),
          ("subject_reposition", "Repositionnement sujet",
           "montage_ia",
           "232 : seed_x/y/w/h boîte sujet fournie ou "
           "subject_detect_auto (plus grande composante "
           "contrastée sur fond quasi uniforme, aucun modèle "
           "IA) + reposition_zoom 1..3, crop recentré sur le "
           "sujet puis plein cadre."),
          ("depth_blur", "Flou de profondeur", "montage_ia",
           "243 : depth_asset_id asset image du bundle "
           "portant la carte de profondeur (requis, confinement "
           "+ SHA-256 au rendu), depth_focus profondeur nette, "
           "depth_range écart de flou maximal, depth_max_sigma "
           "sigma max ; flou variable par niveaux gblur "
           "masqués par la carte (maskedmerge), carte fournie, "
           "aucune estimation IA de profondeur prétendue."))],
]


DEFAULT_TRANSITION_CATALOG: list[dict[str, Any]] = [
    {"id": "cut", "name_fr": "Coupe franche", "category": "base",
     "params": []},
    {"id": "crossfade", "name_fr": "Fondu enchaîné", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "fade_to_black", "name_fr": "Fondu au noir", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "fade_to_white", "name_fr": "Fondu au blanc", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0)]},
    {"id": "dip_to_color", "name_fr": "Fondu couleur", "category": "fondu",
     "params": [_param("duration_ticks", "integer", min=0),
                _param("color", "string", pattern="^#[0-9A-Fa-f]{6}$")]},
    {"id": "wipe", "name_fr": "Balayage", "category": "mouvement",
     "params": [_param("duration_ticks", "integer", min=0),
                _param("direction", "string",
                       enum=["left", "right", "up", "down"],
                       default="left")]},
    {"id": "slide", "name_fr": "Glissement", "category": "mouvement",
     "params": [_param("duration_ticks", "integer", min=0),
                _param("direction", "string",
                       enum=["left", "right", "up", "down"],
                       default="left")]},
    {"id": "zoom", "name_fr": "Zoom", "category": "mouvement",
     "params": [_param("duration_ticks", "integer", min=0)]},
]


# --------------------------------------------------------------------------
# Bundle local
# --------------------------------------------------------------------------

class _Bundle:
    """Un projet ``*.yourcut/`` lu depuis le disque (jamais écrit)."""

    def __init__(self, root: Path):
        self.root = root
        doc_path = root / "yourcut.json"
        try:
            raw = json.loads(doc_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ReadToolError(
                "invalid_bundle",
                f"Bundle illisible ({root.name}) : yourcut.json invalide.",
            ) from exc
        if not isinstance(raw, dict) or raw.get("format") != "yourcut.project":
            raise ReadToolError(
                "invalid_bundle",
                f"Bundle invalide ({root.name}) : format yourcut.project "
                "attendu.")
        self.doc: dict[str, Any] = raw
        project_id = raw.get("project_id")
        self.project_id = (
            project_id if isinstance(project_id, str) and _ID_RE.match(project_id)
            else root.name.removesuffix(".yourcut"))

    def section(self, name: str) -> list[dict[str, Any]]:
        return _as_list(self.doc.get(name))

    def inside(self, relative: Any) -> Path | None:
        """Résout un chemin relatif du bundle, confiné à sa racine.

        Refuse absolus, ``..`` et symlinks sortants. Le chemin résolu
        n'est jamais renvoyé à l'appelant (usage interne seulement).
        """
        if not isinstance(relative, str) or not relative:
            return None
        candidate = Path(relative)
        if candidate.is_absolute():
            return None
        try:
            resolved = (self.root / candidate).resolve()
            resolved.relative_to(self.root.resolve())
        except (OSError, ValueError, RuntimeError):
            return None
        return resolved

    def read_json_file(self, relative: str) -> Any | None:
        path = self.inside(relative)
        if path is None or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None


class ReadTools:
    """Les 14 outils de lecture sur une racine de bundles locale.

    ``root`` : dossier contenant des bundles ``*.yourcut/`` (ou un bundle
    unique). Racine absente → ``yourcut_not_linked`` honnête ; racine
    existante sans bundle → ``project_list`` répond liste vide
    (``total: 0``, vague 2), les autres outils gardent
    ``yourcut_not_linked``.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)

    # -- découverte ------------------------------------------------------

    def _bundle_dirs(self, *, allow_empty: bool = False) -> list[Path]:
        if not self.root.is_dir():
            raise ReadToolError(
                "yourcut_not_linked",
                "Aucun bundle YourCut lié : racine locale introuvable.")
        if (self.root / "yourcut.json").is_file():
            return [self.root]
        dirs = [
            child for child in sorted(self.root.iterdir(), key=lambda p: p.name)
            if child.is_dir() and (child / "yourcut.json").is_file()
            and not child.is_symlink()
        ]
        if not dirs and not allow_empty:
            raise ReadToolError(
                "yourcut_not_linked",
                "Aucun projet YourCut lié dans la racine locale.")
        return dirs

    def _bundles(self, *, allow_empty: bool = False) -> list[_Bundle]:
        return [_Bundle(d)
                for d in self._bundle_dirs(allow_empty=allow_empty)]

    def _project(self, project_id: str) -> _Bundle:
        for bundle in self._bundles():
            if bundle.project_id == project_id:
                return bundle
        raise ReadToolError(
            "project_not_found", f"Projet introuvable : {project_id}.")

    # -- résumés ---------------------------------------------------------

    @staticmethod
    def _project_summary(bundle: _Bundle) -> dict[str, Any]:
        doc = bundle.doc
        return {
            "project_id": bundle.project_id,
            "name": doc.get("name") or bundle.project_id,
            "schema_version": doc.get("schema_version"),
            "revision": doc.get("revision"),
            "settings": _sanitize(doc.get("settings") or {}),
            "counts": {
                "documents": len(bundle.section("documents")),
                "assets": len(bundle.section("assets")),
                "timelines": len(bundle.section("timelines")),
                "effects": len(bundle.section("effects")),
                "caption_tracks": len(bundle.section("captions")),
            },
        }

    # -- 1-2. projets ------------------------------------------------------

    def project_list(self, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = args or {}
        _check_args(args, {"limit"}, "yourcut.project_list")
        limit = _limit(args)
        # Racine existante sans bundle = zéro projet (liste vide),
        # pas « pas lié » ; racine absente = yourcut_not_linked.
        summaries = [self._project_summary(b)
                     for b in self._bundles(allow_empty=True)]
        page, meta = _page(summaries, limit)
        return {"projects": page, **meta}

    def project_get(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id"}, "yourcut.project_get")
        bundle = self._project(_req_id(args, "project_id"))
        summary = self._project_summary(bundle)
        summary["documents"] = _sanitize(bundle.section("documents"))
        summary["history_head"] = (bundle.doc.get("history") or {}).get("head")
        summary["generator"] = bundle.doc.get("generator")
        # Lot 39 : résumé stockage/production persisté (lecture).
        prod = bundle.doc.get("production")
        if isinstance(prod, dict):
            time_log = [e for e in prod.get("time_log") or []
                        if isinstance(e, dict)]
            summary["production"] = {
                "libraries": prod.get("libraries") or [],
                "volumes": prod.get("volumes") or [],
                "archived": prod.get("archived"),
                "reused_from": prod.get("reused_from"),
                "editing_minutes_total": sum(
                    float(e.get("minutes") or 0)
                    for e in time_log),
                "editing_sessions": len(time_log),
                "corrections": [
                    {"correction_id": c.get("correction_id"),
                     "kind": c.get("kind"),
                     "reverted": bool(c.get("reverted"))}
                    for c in prod.get("corrections") or []
                    if isinstance(c, dict)],
                "sync": prod.get("sync") or {},
            }
        return summary

    # -- 3. timeline -------------------------------------------------------

    def timeline_get(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "timeline_id", "limit", "offset"},
                    "yourcut.timeline_get")
        bundle = self._project(_req_id(args, "project_id"))
        timelines = bundle.section("timelines")
        if not timelines:
            raise ReadToolError(
                "timeline_not_found",
                f"Aucune timeline dans le projet {bundle.project_id}.")
        wanted = _opt_id(args, "timeline_id")
        timeline = next(
            (t for t in timelines if t.get("id") == wanted), None) \
            if wanted else timelines[0]
        if timeline is None:
            raise ReadToolError(
                "timeline_not_found", f"Timeline introuvable : {wanted}.")
        clips = _as_list(timeline.get("clips"))
        clips = sorted(
            clips,
            key=lambda c: (str(c.get("track", "")),
                           c.get("start_ticks") or 0,
                           str(c.get("id", ""))))
        duration = 0
        tracks: dict[str, int] = {}
        for clip in clips:
            start = clip.get("start_ticks") or 0
            end = start + (clip.get("duration_ticks") or 0)
            if isinstance(end, (int, float)):
                duration = max(duration, int(end))
            track = str(clip.get("track", "?"))
            tracks[track] = tracks.get(track, 0) + 1
        limit = _limit(args, default=100)
        offset = _offset(args)
        page, meta = _page(_sanitize(clips), limit, offset)
        # Relecture du montage complet (lot A FilmCraft P0) : sans les
        # sections transitions/effects/texts du bundle, l'IA pose une
        # transition ou un effet puis ne peut pas vérifier ce qu'elle a
        # fait sans rendre. Transitions et effets sont filtrés sur les
        # clips de CETTE timeline (une autre timeline ne fuit pas ; une
        # transition dont un seul côté est ici reste visible, c'est un
        # montage cassé à montrer, pas à cacher). Les textes n'ont pas
        # de timeline_id dans le modèle : section projet renvoyée telle
        # quelle. Même pagination ``limit``+``offset`` que les clips
        # (un seul offset partagé ; ``next_offset``/``truncated``
        # principaux restent actifs tant qu'UNE section est tronquée,
        # sinon suivre le curseur principal perdrait les effets/textes
        # au-delà du total clips ; les ``*_next_offset`` par section
        # restent informatifs ; vérifier ``revision`` entre pages),
        # totaux explicites par section, sanitisation incluse.
        clip_ids = {c.get("id") for c in clips}
        clip_start = {c.get("id"): c.get("start_ticks") or 0
                      for c in clips}
        referenced_fx = {
            fx_id for clip in clips
            for fx_id in (clip.get("effects") or [])
            if isinstance(fx_id, str)}
        transitions = sorted(
            (t for t in bundle.section("transitions")
             if t.get("from_clip") in clip_ids
             or t.get("to_clip") in clip_ids),
            key=lambda t: (clip_start.get(t.get("from_clip"), 0),
                           str(t.get("id", ""))))
        # Ordre des effets = ordre de lecture du montage : position du
        # clip porteur (piste, start, id), puis empilement ``order``
        # (absent/invalide = 500, comme le tri de rendu agent_loop),
        # puis id. Un effet référencé par un clip mais dont le champ
        # ``clip`` est absent/autre hérite du clip qui le référence.
        clip_by_id = {c.get("id"): c for c in clips}
        owner: dict[Any, dict[str, Any]] = {}
        for clip in clips:
            for fx_id in clip.get("effects") or []:
                if isinstance(fx_id, str):
                    owner.setdefault(fx_id, clip)

        def _effect_key(effect: dict[str, Any]) -> tuple:
            clip = clip_by_id.get(effect.get("clip")) \
                or owner.get(effect.get("id")) or {}
            order = effect.get("order")
            if isinstance(order, bool) or not isinstance(order, int):
                order = 500
            return (str(clip.get("track", "")),
                    clip.get("start_ticks") or 0,
                    str(clip.get("id", "")), order,
                    str(effect.get("id", "")))

        effects = sorted(
            (e for e in bundle.section("effects")
             if e.get("clip") in clip_ids
             or e.get("id") in referenced_fx),
            key=_effect_key)
        texts = sorted(
            bundle.section("texts"),
            key=lambda t: (str(t.get("track", "")),
                           t.get("start_ticks") or 0,
                           str(t.get("id", ""))))
        # La liste ``effects`` de chaque clip renvoyé suit le même
        # ordre de rendu (empilement, puis id) que la section effets :
        # un bundle legacy/édité à la main peut la stocker dans un
        # autre ordre, l'IA ne doit pas lire deux empilements. Les id
        # pendants (effet absent du bundle) restent visibles, en fin.
        stack = {e.get("id"): _effect_key(e)[3:] for e in effects}
        for clip in page:
            listed = clip.get("effects")
            if isinstance(listed, list):
                clip["effects"] = sorted(
                    listed,
                    key=lambda fid: (0, *stack[fid]) if fid in stack
                    else (1, 500, str(fid)))
        transitions_page, transitions_meta = _page(
            _sanitize(transitions), limit, offset)
        effects_page, effects_meta = _page(
            _sanitize(effects), limit, offset)
        texts_page, texts_meta = _page(_sanitize(texts), limit, offset)
        # Curseur principal = épuisement de TOUTES les sections
        # (``total`` reste le total clips ; totaux par section à côté).
        if (transitions_meta["truncated"] or effects_meta["truncated"]
                or texts_meta["truncated"]):
            meta["truncated"] = True
            meta["next_offset"] = offset + limit
        return {
            "project_id": bundle.project_id,
            "revision": bundle.doc.get("revision"),
            "timeline_id": timeline.get("id"),
            "name": timeline.get("name"),
            "duration_ticks": duration,
            "duration_s": duration / TICKS_PER_SECOND,
            "snap": _sanitize(timeline.get("snap"))
            if isinstance(timeline.get("snap"), dict)
            else {"enabled": False, "threshold_ms": 250},
            "tracks": [{
                "track": t, "clips": n,
                **{k: next((s.get(k, d) for s in
                            timeline.get("tracks") or []
                            if isinstance(s, dict)
                            and s.get("track") == t), d)
                   for k, d in (("locked", False),
                                ("sync_lock", False),
                                ("enabled", True),
                                ("muted", False), ("solo", False))},
            } for t, n in sorted(tracks.items())],
            "clips": page,
            "transitions": transitions_page,
            "transitions_total": transitions_meta["total"],
            "transitions_truncated": transitions_meta["truncated"],
            "transitions_next_offset": transitions_meta["next_offset"],
            "effects": effects_page,
            "effects_total": effects_meta["total"],
            "effects_truncated": effects_meta["truncated"],
            "effects_next_offset": effects_meta["next_offset"],
            "texts": texts_page,
            "texts_total": texts_meta["total"],
            "texts_truncated": texts_meta["truncated"],
            "texts_next_offset": texts_meta["next_offset"],
            # Lot timeline ops : état des pistes (verrouillée/
            # désactivée/masquée), marqueurs, réglages timeline
            # (magnétique, in/out, boucle, tête de lecture) et
            # sélection, relisibles après écriture MCP.
            "tracks_state": _sanitize(
                timeline.get("tracks_state") or []),
            "markers": _sanitize(timeline.get("markers") or []),
            "timeline_settings": _sanitize(
                timeline.get("timeline_settings") or {}),
            "selected_clip_ids": sorted(
                str(c.get("id")) for c in clips
                if c.get("selected") is True),
            # Lot wave2-x02 (131-133) : séquences du projet,
            # réglages propres relus (résolution + fps).
            "sequences": [{
                "id": seq.get("id"),
                "width": seq.get("width"),
                "height": seq.get("height"),
                "fps_num": (seq.get("fps") or {}).get("num"),
                "fps_den": (seq.get("fps") or {}).get("den"),
                "clips_total": len(seq.get("clips") or []),
            } for seq in bundle.doc.get("sequences") or []
                if isinstance(seq, dict)],
            # Lot wave2-x03 : vue timeline (zoom/défilements/fit/
            # miniatures 175-179) et clips composés (166) de cette
            # timeline, relisibles après écriture MCP.
            "view": _sanitize(timeline.get("view") or {}),
            "compounds": _sanitize([
                c for c in bundle.section("compounds")
                if c.get("parent_timeline_id") == timeline.get("id")]),
            **meta,
        }

    # -- 4-5. assets -------------------------------------------------------

    @staticmethod
    def _asset_online(bundle: _Bundle, asset: dict[str, Any]) -> bool:
        for relative in asset.get("paths") or []:
            path = bundle.inside(relative)
            if path is not None and path.is_file():
                return True
        return False

    def asset_list(self, args: dict[str, Any]) -> dict[str, Any]:
        """Médias du projet : recherche/tri/filtres (lots 2026-12-27).

        Recherche par nom (``query``, sans accents ni casse), par date
        d'import (``imported_after``/``imported_before`` ISO, bornes
        incluses), utilisés/inutilisés (``used``, référencé par un clip
        d'une timeline), hors ligne (``online``), orientation détectée,
        et filtres d'organisation posés par ``yourcut.media_organize``
        (dossier, collection, étiquette, favori, note d'étoiles min).
        Tris : nom, date, personnalisé, étoiles, type.
        """
        _check_args(args, {"project_id", "kind", "limit", "query",
                           "sort_by", "sort_order", "imported_after",
                           "imported_before", "used", "online",
                           "orientation", "folder", "collection", "tag",
                           "favorite", "min_rating",
                           "metadata_query", "dominant_color",
                           "color_tolerance", "shared_with",
                           "library_id", "volume_id", "local_search",
                           "media_preview"},
                    "yourcut.asset_list")
        bundle = self._project(_req_id(args, "project_id"))
        kind = _opt_str(args, "kind")
        query = _opt_str(args, "query", max_len=200)
        sort_by = _opt_str(args, "sort_by") or "name"
        if sort_by not in ("name", "date", "custom", "rating", "kind"):
            raise _invalid("sort_by : name|date|custom|rating|kind.")
        sort_order = _opt_str(args, "sort_order") or "asc"
        if sort_order not in ("asc", "desc"):
            raise _invalid("sort_order : asc|desc.")
        orientation = _opt_str(args, "orientation")
        if orientation is not None and orientation not in (
                "portrait", "landscape", "square"):
            raise _invalid(
                "orientation : portrait|landscape|square.")
        bounds: dict[str, datetime | None] = {}
        for key in ("imported_after", "imported_before"):
            raw = _opt_str(args, key, max_len=64)
            bounds[key] = parse_iso_datetime(raw) if raw else None
            if raw and bounds[key] is None:
                raise _invalid(f"{key} : date ISO attendue "
                               "(ex. 2026-12-01 ou "
                               "2026-12-01T10:00:00Z).")
        if bounds["imported_after"] and bounds["imported_before"] \
                and bounds["imported_after"] > bounds["imported_before"]:
            raise _invalid("imported_after doit être <= imported_before.")
        used_wanted = args.get("used")
        online_wanted = args.get("online")
        favorite_wanted = args.get("favorite")
        for key, value in (("used", used_wanted),
                           ("online", online_wanted),
                           ("favorite", favorite_wanted)):
            if value is not None and not isinstance(value, bool):
                raise _invalid(f"{key} : booléen attendu.")
        min_rating = args.get("min_rating")
        if min_rating is not None and (
                isinstance(min_rating, bool)
                or not isinstance(min_rating, int)
                or not 0 <= min_rating <= 5):
            raise _invalid("min_rating : entier de 0 à 5.")
        metadata_query = _opt_str(args, "metadata_query",
                                  max_len=200)
        # Id 91 : recherche par couleur dominante mesurée à l'import
        # (probe.dominant_color) ; lecture pure, aucune exécution.
        color_wanted = None
        raw_color = _opt_str(args, "dominant_color", max_len=16)
        if raw_color is not None:
            match = re.fullmatch(r"#([0-9A-Fa-f]{6})", raw_color)
            if match is None:
                raise _invalid(
                    "dominant_color : #RRGGBB attendu (ex. #1D4ED8).")
            hexpart = match.group(1)
            color_wanted = tuple(
                int(hexpart[i:i + 2], 16) for i in (0, 2, 4))
        color_tolerance = args.get("color_tolerance", 60)
        if isinstance(color_tolerance, bool) \
                or not isinstance(color_tolerance, int) \
                or not 0 <= color_tolerance <= 441:
            raise _invalid(
                "color_tolerance : entier de 0 à 441 (distance RGB).")
        folder = _opt_str(args, "folder", max_len=120)
        collection = _opt_str(args, "collection", max_len=80)
        tag = _opt_str(args, "tag", max_len=80)
        shared_with = _opt_str(args, "shared_with", max_len=128)
        library_id = _opt_str(args, "library_id", max_len=64)
        volume_id = _opt_str(args, "volume_id", max_len=64)
        # Lot wave2-y01 : recherches locales 92/93/94/95 sans moteur
        # externe (voir yourcut/core/local_media_search.py).
        local_search = None
        visual_reference_hist = None
        if args.get("local_search") is not None:
            from yourcut.core.local_media_search import (
                image_histogram, validate_local_search)
            try:
                local_search = validate_local_search(
                    args["local_search"])
            except ValueError as exc:
                raise _invalid(str(exc)) from None
            ref_id = local_search.get("visual_reference_asset_id")
            if ref_id is not None:
                ref_asset = next(
                    (a for a in bundle.section("assets")
                     if a.get("id") == ref_id), None)
                if ref_asset is None:
                    raise _invalid(
                        "local_search.visual_reference_asset_id : "
                        f"média introuvable : {ref_id}.")
                for relative in ref_asset.get("paths") or []:
                    ref_path = bundle.inside(relative)
                    if ref_path is not None and ref_path.is_file():
                        visual_reference_hist = image_histogram(
                            ref_path)
                        break
                if visual_reference_hist is None:
                    raise _invalid(
                        "local_search.visual_reference_asset_id : "
                        "image de référence non décodable localement "
                        "(fichier absent, trop grand ou non-image).")

        # Lot wave2-z01 : miniatures (77) + métadonnées mesurées
        # (79) sur demande, images décodées localement seulement.
        media_preview = None
        if args.get("media_preview") is not None:
            from yourcut.core.media_preview import (
                validate_media_preview)
            try:
                media_preview = validate_media_preview(
                    args["media_preview"])
            except ValueError as exc:
                raise _invalid(str(exc)) from None

        # Utilisation réelle : clips de toutes les timelines du projet.
        clip_count: dict[str, int] = {}
        for timeline in bundle.section("timelines"):
            for clip in _as_list(timeline.get("clips")):
                ref = clip.get("asset")
                if isinstance(ref, str):
                    clip_count[ref] = clip_count.get(ref, 0) + 1

        items = []
        counts = {"all": 0, "online": 0, "offline": 0,
                  "used": 0, "unused": 0}
        for asset in bundle.section("assets"):
            online = self._asset_online(bundle, asset)
            used = clip_count.get(str(asset.get("id")), 0) > 0
            counts["all"] += 1
            counts["online" if online else "offline"] += 1
            counts["used" if used else "unused"] += 1
            if kind and asset.get("kind") != kind:
                continue
            name = asset_display_name(asset)
            if query and _fold(query) not in _fold(name) \
                    and _fold(query) not in _fold(str(asset.get("id"))):
                continue
            imported_at = asset_imported_at(asset)
            if bounds["imported_after"] or bounds["imported_before"]:
                when = parse_iso_datetime(imported_at)
                if when is None:
                    continue
                if bounds["imported_after"] \
                        and when < bounds["imported_after"]:
                    continue
                if bounds["imported_before"] \
                        and when > bounds["imported_before"]:
                    continue
            if used_wanted is not None and used != used_wanted:
                continue
            if online_wanted is not None and online != online_wanted:
                continue
            asset_orient = asset_orientation(asset)
            if orientation and asset_orient != orientation:
                continue
            org = asset_organization(asset)
            if folder and _fold(org["folder"] or "") != _fold(folder):
                continue
            if collection and _fold(collection) not in {
                    _fold(c) for c in org["collections"]}:
                continue
            if tag and _fold(tag) not in {_fold(t) for t in org["tags"]}:
                continue
            # 92 : personne = étiquette manuelle consentie seulement.
            if local_search and "person" in local_search:
                from yourcut.core.local_media_search import (
                    person_tag_match)
                if not person_tag_match(org["tags"],
                                        local_search["person"]):
                    continue
            if favorite_wanted is not None \
                    and org["favorite"] != favorite_wanted:
                continue
            if min_rating is not None and org["rating"] < min_rating:
                continue
            meta = asset_metadata(asset)
            if metadata_query:
                haystack = " ".join(
                    str(v) for section in meta.values()
                    for v in section.values()
                    if not isinstance(v, list)) + " " + " ".join(
                    meta["editorial"].get("keywords") or [])
                if _fold(metadata_query) not in _fold(haystack):
                    continue
            dominant = None
            color_distance = None
            if color_wanted is not None:
                probe = asset.get("probe") \
                    if isinstance(asset.get("probe"), dict) else {}
                stored = probe.get("dominant_color")
                if not isinstance(stored, dict) or not all(
                        isinstance(stored.get(k), int)
                        and 0 <= stored[k] <= 255
                        for k in ("r", "g", "b")):
                    counts["color_unmeasured"] = \
                        counts.get("color_unmeasured", 0) + 1
                    continue
                dominant = {k: stored[k] for k in ("r", "g", "b")}
                dominant["hex"] = "#{:02X}{:02X}{:02X}".format(
                    dominant["r"], dominant["g"], dominant["b"])
                if isinstance(stored.get("share"), (int, float)):
                    dominant["share"] = stored["share"]
                color_distance = round(math.dist(
                    color_wanted,
                    (dominant["r"], dominant["g"], dominant["b"])), 2)
                if color_distance > color_tolerance:
                    continue
            # 93 : similarité visuelle locale mesurée (histogramme).
            visual_similarity = None
            if local_search and visual_reference_hist is not None:
                if asset.get("id") == local_search[
                        "visual_reference_asset_id"]:
                    continue
                from yourcut.core.local_media_search import (
                    histogram_similarity, image_histogram)
                hist = None
                for relative in asset.get("paths") or []:
                    cand = bundle.inside(relative)
                    if cand is not None and cand.is_file():
                        hist = image_histogram(cand)
                        break
                if hist is None:
                    counts["visual_unmeasured"] = \
                        counts.get("visual_unmeasured", 0) + 1
                    continue
                visual_similarity = histogram_similarity(
                    visual_reference_hist, hist)
                if visual_similarity < local_search.get(
                        "visual_min_similarity", 0.0):
                    continue
            storage = asset.get("storage") \
                if isinstance(asset.get("storage"), dict) else {}
            if shared_with and shared_with not in {
                    entry.get("member_id")
                    for entry in storage.get("shared_with") or []
                    if isinstance(entry, dict)}:
                continue
            if library_id and library_id not in (
                    storage.get("library_ids") or []):
                continue
            if volume_id and storage.get("volume_id") != volume_id:
                continue
            item = _sanitize({k: asset.get(k) for k in
                              ("id", "kind", "sha256", "probe", "rights",
                               "craft_refs", "audio_only")
                              if k in asset})
            item["display_name"] = name
            item["imported_at"] = imported_at
            item["orientation"] = asset_orient
            item["online"] = online
            item["used"] = used
            item["used_in_clips"] = clip_count.get(
                str(asset.get("id")), 0)
            item["organization"] = org
            item["metadata"] = meta
            item["media_tiers"] = asset_media_tiers(asset)
            if dominant is not None:
                item["dominant_color"] = dominant
                item["color_distance"] = color_distance
            if visual_similarity is not None:
                item["visual_similarity"] = visual_similarity
            item["storage"] = {
                "shared_with": storage.get("shared_with") or [],
                "visibility": storage.get("visibility")
                or "private",
                "library_ids": storage.get("library_ids") or [],
                "volume_id": storage.get("volume_id"),
                "primary_location": storage.get(
                    "primary_location"),
                "location_history_count": len(
                    storage.get("location_history") or []),
            }
            if media_preview is not None:
                from yourcut.core.media_preview import (
                    measure_image_preview, unavailable_preview)
                measured = None
                if asset.get("kind") == "image":
                    for relative in asset.get("paths") or []:
                        cand = bundle.inside(relative)
                        if cand is not None and cand.is_file() \
                                and not cand.is_symlink():
                            measured = measure_image_preview(
                                cand, media_preview)
                            break
                if measured is None:
                    reason = ("asset_offline" if not online else
                              "not_locally_decodable_image")
                    measured = unavailable_preview(
                        reason,
                        thumbnail=media_preview["thumbnail"],
                        metadata=media_preview["metadata"])
                item.update(measured)
            items.append(item)

        def _sort_key(item: dict[str, Any]) -> tuple:
            org = item["organization"]
            if sort_by == "date":
                when = parse_iso_datetime(item["imported_at"])
                # Sans date : toujours en fin, quel que soit l'ordre.
                return (when is None,
                        when.timestamp() if when else 0.0,
                        _fold(item["display_name"]))
            if sort_by == "custom":
                order = org["custom_order"]
                return (order is None, order if order is not None else 0,
                        _fold(item["display_name"]))
            if sort_by == "rating":
                return (org["rating"], _fold(item["display_name"]))
            if sort_by == "kind":
                return (str(item.get("kind") or ""),
                        _fold(item["display_name"]))
            return (_fold(item["display_name"]), str(item.get("id")))

        if local_search and visual_reference_hist is not None \
                and "sort_by" not in args:
            items.sort(key=lambda i: (-i["visual_similarity"],
                                      _fold(i["display_name"])))
        elif color_wanted is not None and "sort_by" not in args:
            items.sort(key=lambda i: (i["color_distance"],
                                      _fold(i["display_name"])))
        else:
            items.sort(key=_sort_key, reverse=sort_order == "desc")
        if sort_by in ("date", "custom") and sort_order == "desc":
            # Le tri inverse a mis les sans-date/sans-ordre en tête :
            # les remettre en fin (règle annoncée ci-dessus).
            missing = [i for i in items if _sort_key(i)[0]]
            items = [i for i in items if not _sort_key(i)[0]] + missing
        page, meta = _page(items, _limit(args))
        result = {"project_id": bundle.project_id, "assets": page,
                  "counts": counts, **meta}
        if local_search is not None:
            result["local_search"] = self._local_search_info(
                bundle, local_search)
        if media_preview is not None:
            result["media_preview"] = {
                "lot": "wave2-z01", "ids": [77, 79],
                "options": media_preview,
                "limite_fr": "Miniature et métadonnées mesurées "
                             "sur les images décodables localement "
                             "seulement (EXIF liste blanche, GPS "
                             "jamais renvoyé) ; vidéo/audio/hors "
                             "ligne = indisponible typé, aucun "
                             "décodage vidéo."}
        return result

    @staticmethod
    def _local_search_info(bundle: _Bundle,
                           local_search: dict[str, Any],
                           ) -> dict[str, Any]:
        """Rapport honnête wave2-y01 + hits 94 / coupures 95 mesurés."""
        info: dict[str, Any] = {"lot": "wave2-y01"}
        if "person" in local_search:
            info["person"] = {
                "id_matrice": 92, "query": local_search["person"],
                "basis": "manual_consented_tag",
                "tag_prefix": "personne:",
                "facial_recognition": False,
                "limite_fr": "Étiquettes manuelles consenties "
                             "seulement ; aucune détection ni "
                             "identification faciale."}
        if "visual_reference_asset_id" in local_search:
            info["visual"] = {
                "id_matrice": 93,
                "reference_asset_id":
                    local_search["visual_reference_asset_id"],
                "min_similarity": local_search.get(
                    "visual_min_similarity", 0.0),
                "method": "rgb_histogram_4x4x4",
                "semantic_ai_model": False,
                "limite_fr": "Similarité de palette mesurée sur "
                             "pixels décodés localement ; pas de "
                             "compréhension sémantique IA."}
        if "spoken_words" in local_search:
            from yourcut.core.local_media_search import spoken_hits
            info["spoken"] = {
                "id_matrice": 94,
                "query": local_search["spoken_words"],
                "basis": "existing_caption_cues",
                "hits": spoken_hits(bundle.section("captions"),
                                    local_search["spoken_words"],
                                    TICKS_PER_SECOND),
                "limite_fr": "Sous-titres existants seulement ; "
                             "aucune transcription audio."}
        if "scene_threshold" in local_search:
            from yourcut.core.local_media_search import scene_cuts
            previews_dir = bundle.inside("previews")
            frame_paths = []
            if previews_dir is not None and previews_dir.is_dir():
                for file in sorted(previews_dir.iterdir(),
                                   key=lambda p: p.name):
                    if file.is_symlink() or not file.is_file() \
                            or file.suffix.lower() \
                            not in _PREVIEW_SUFFIXES:
                        continue
                    try:
                        file.resolve().relative_to(
                            previews_dir.resolve())
                    except ValueError:
                        continue
                    frame_paths.append(file)
            measured = scene_cuts(
                frame_paths[:500], local_search["scene_threshold"])
            info["scene"] = {
                "id_matrice": 95,
                "threshold": local_search["scene_threshold"],
                "basis": "stored_preview_frames_diff",
                **measured,
                "limite_fr": "Coupures entre aperçus stockés "
                             "successifs ; aucun décodage vidéo, "
                             "cadence = celle des aperçus."}
        return info

    def asset_probe(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "asset_id"}, "yourcut.asset_probe")
        bundle = self._project(_req_id(args, "project_id"))
        asset_id = _req_id(args, "asset_id")
        asset = next((a for a in bundle.section("assets")
                      if a.get("id") == asset_id), None)
        if asset is None:
            raise ReadToolError(
                "asset_not_found", f"Asset introuvable : {asset_id}.")
        online_path = None
        for relative in asset.get("paths") or []:
            path = bundle.inside(relative)
            if path is not None and path.is_file():
                online_path = path
                break
        probe = asset.get("probe")
        result: dict[str, Any] = {
            "project_id": bundle.project_id,
            "asset_id": asset_id,
            "kind": asset.get("kind"),
            "audio_only": asset.get("audio_only") is True,
            "online": online_path is not None,
            "probe": _sanitize(probe) if isinstance(probe, dict) else None,
            "probe_status": "stored" if isinstance(probe, dict)
                            else "unavailable",
            "sha256": asset.get("sha256"),
            "size_bytes": online_path.stat().st_size if online_path else None,
            "hash_verified": None,
            "display_name": asset_display_name(asset),
            "imported_at": asset_imported_at(asset),
            # Orientation détectée (probe stocké, sinon dimensions).
            "orientation": asset_orientation(asset),
            "organization": asset_organization(asset),
            "metadata": asset_metadata(asset),
            "media_tiers": asset_media_tiers(asset),
            "storage": _sanitize(asset.get("storage") or {}),
        }
        if online_path is not None and isinstance(asset.get("sha256"), str):
            digest = _sha256_file(online_path)
            if digest is not None:
                result["hash_verified"] = (
                    digest == asset["sha256"].removeprefix("sha256:"))
        # L15 : consommation du mode proxy en lecture. source_used
        # dit honnêtement ce que la lecture sert ; l'export/rendu
        # ne suit jamais proxy_mode (toujours l'original).
        settings = bundle.doc.get("settings") \
            if isinstance(bundle.doc, dict) else None
        mode = settings.get("proxy_mode") \
            if isinstance(settings, dict) else None
        mode = mode if mode in ("proxy", "original", "hires") \
            else "original"
        proxy = asset.get("proxy") \
            if isinstance(asset.get("proxy"), dict) else None
        proxy_public = None
        used, reason = "original", None
        if proxy is not None:
            stale = proxy.get("source_sha256") != str(
                asset.get("sha256") or "").removeprefix("sha256:")
            proxy_path = bundle.inside(proxy.get("path")) \
                if isinstance(proxy.get("path"), str) \
                and proxy["path"].startswith("proxies/") else None
            online = proxy_path is not None \
                and proxy_path.is_file() \
                and _sha256_file(proxy_path) == proxy.get("sha256")
            proxy_public = {
                "preset": proxy.get("preset"),
                "width": proxy.get("width"),
                "height": proxy.get("height"),
                "sha256": proxy.get("sha256"),
                "stale": stale, "online": online}
            if mode == "proxy":
                if stale:
                    reason = "proxy_stale"
                elif not online:
                    reason = "proxy_offline"
                else:
                    used = "proxy"
        elif mode == "proxy":
            reason = "proxy_missing"
        # Palier hires (1139) : source servie = asset hires lié
        # s'il est en ligne, sinon original + raison typée.
        hires_id = asset_media_tiers(asset)["hires_asset_id"]
        hires_public = None
        if hires_id:
            target = next((a for a in bundle.section("assets")
                           if a.get("id") == hires_id), None)
            hires_online = target is not None and \
                self._asset_online(bundle, target)
            probe_h = target.get("probe") if target and isinstance(
                target.get("probe"), dict) else {}
            hires_public = {
                "asset_id": hires_id, "online": hires_online,
                "width": probe_h.get("width"),
                "height": probe_h.get("height"),
                "sha256": target.get("sha256") if target else None}
            if mode == "hires":
                if hires_online:
                    used, reason = "hires", None
                else:
                    reason = "hires_offline"
        elif mode == "hires":
            reason = "hires_missing"
        result["hires"] = hires_public
        result["proxy_mode"] = mode
        result["proxy"] = proxy_public
        result["source_used"] = used
        result["source_fallback_reason"] = reason
        return result

    # -- 6-7. catalogues ---------------------------------------------------

    def _catalog(self, args: dict[str, Any], tool: str, filename: str,
                 default: list[dict[str, Any]]) -> dict[str, Any]:
        _check_args(args, {"project_id", "category", "limit"}, tool)
        entries, source = default, "builtin"
        project_id = _opt_id(args, "project_id")
        if project_id:
            bundle = self._project(project_id)
            stored = bundle.read_json_file(f"catalogs/{filename}")
            stored_list = stored.get("entries") if isinstance(stored, dict) \
                else stored
            if isinstance(stored_list, list) and stored_list:
                entries = _as_list(stored_list)
                source = "bundle"
        category = _opt_str(args, "category")
        if category:
            entries = [e for e in entries if e.get("category") == category]
        page, meta = _page(_sanitize(entries), _limit(args, default=100))
        return {"source": source, "entries": page, **meta}

    def effect_catalog(self, args: dict[str, Any] | None = None) -> dict[str, Any]:
        result = self._catalog(args or {}, "yourcut.effect_catalog",
                               "effects.json", DEFAULT_EFFECT_CATALOG)
        # Honnêteté catalogue (lot B) : un bundle peut remplacer le
        # catalogue servi ; chaque entrée est annotée posable/rendue
        # selon la source unique core.operations.EFFECT_KINDS, pour
        # qu'une IA ne tente jamais un effet refusé à la pose sans
        # le savoir. Import local : évite tout cycle au chargement.
        from yourcut.core.operations import EFFECT_KINDS
        builtin = {e["id"]: e for e in DEFAULT_EFFECT_CATALOG}
        for entry in result.get("entries") or []:
            if isinstance(entry, dict):
                posable = entry.get("id") in EFFECT_KINDS
                entry["posable"] = posable
                if posable:
                    # Params/note du bundle jamais servis tels quels
                    # pour un effet posable : sinon un bundle peut
                    # annoncer des paramètres refusés à la pose
                    # (annoncé != utilisable). Nom/catégorie du
                    # bundle conservés, contrat = builtin.
                    entry["params"] = copy.deepcopy(
                        builtin[entry["id"]]["params"])
                    if "note_fr" in builtin[entry["id"]]:
                        entry["note_fr"] = builtin[entry["id"]][
                            "note_fr"]
                    else:
                        entry.pop("note_fr", None)
                # text_center : rendu legacy, volontairement non
                # créable (les titres passent par text.set).
                entry["rendered"] = posable \
                    or entry.get("id") == "text_center"
                if not posable:
                    entry["note_fr"] = (
                        "Non posable par yourcut.effect_add"
                        + (" (rendu legacy seulement)."
                           if entry["rendered"] else
                           " ni rendu localement : non disponible."))
        return result

    def transition_catalog(self, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._catalog(args or {}, "yourcut.transition_catalog",
                             "transitions.json", DEFAULT_TRANSITION_CATALOG)

    # -- 8. historique -------------------------------------------------------

    def history_list(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "limit"}, "yourcut.history_list")
        bundle = self._project(_req_id(args, "project_id"))
        history = bundle.doc.get("history") or {}
        operations: list[dict[str, Any]] = _as_list(history.get("operations"))
        seen = {op.get("id") for op in operations if op.get("id")}
        history_dir = bundle.inside("history")
        if history_dir is not None and history_dir.is_dir():
            for file in sorted(history_dir.iterdir(), key=lambda p: p.name):
                if file.is_symlink() or not file.is_file():
                    continue
                entries: list[Any] = []
                try:
                    if file.suffix == ".jsonl":
                        entries = [json.loads(line) for line in
                                   file.read_text(encoding="utf-8").splitlines()
                                   if line.strip()]
                    elif file.suffix == ".json":
                        data = json.loads(file.read_text(encoding="utf-8"))
                        entries = data if isinstance(data, list) else [data]
                except (OSError, ValueError):
                    continue  # entrée illisible ignorée, jamais inventée
                for entry in entries:
                    if isinstance(entry, dict) and entry.get("id") not in seen:
                        operations.append(entry)
                        if entry.get("id"):
                            seen.add(entry["id"])
        operations.sort(key=lambda op: (
            op.get("revision_after") or op.get("revision") or 0,
            str(op.get("created_at") or "")))
        page, meta = _page(_sanitize(operations),
                           _limit(args, default=50, maximum=500))
        return {"project_id": bundle.project_id,
                "head": history.get("head"),
                "operations": page, **meta}

    # -- 9. rendus -----------------------------------------------------------

    def render_status(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "render_id", "limit"},
                    "yourcut.render_status")
        bundle = self._project(_req_id(args, "project_id"))
        renders = (bundle.section("renders")
                   or bundle.section("render_jobs")
                   or _as_list((bundle.doc.get("render") or {}).get("jobs")))
        wanted = _opt_id(args, "render_id")
        if wanted:
            render = next((r for r in renders if r.get("id") == wanted), None)
            if render is None:
                raise ReadToolError(
                    "render_not_found", f"Rendu introuvable : {wanted}.")
            return {"project_id": bundle.project_id,
                    "render": _sanitize(render)}
        page, meta = _page(_sanitize(renders), _limit(args))
        return {"project_id": bundle.project_id,
                "status": "none" if not renders else "listed",
                "renders": page, **meta}

    # -- 10. QA ---------------------------------------------------------------

    def qa_report(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "render_id", "report_id"},
                    "yourcut.qa_report")
        bundle = self._project(_req_id(args, "project_id"))
        render_id = _opt_id(args, "render_id")
        report_id = _opt_id(args, "report_id")
        stored = bundle.section("qa_reports")
        qa_dir = bundle.inside("previews/qa")
        if qa_dir is not None and qa_dir.is_dir():
            for file in sorted(qa_dir.glob("*.json"), key=lambda p: p.name):
                if file.is_symlink():
                    continue
                data = bundle.read_json_file(f"previews/qa/{file.name}")
                if isinstance(data, dict):
                    stored.append(data)
        match = None
        for report in stored:
            if report_id and report.get("id") != report_id \
                    and report.get("report_id") != report_id:
                continue
            if render_id and report.get("render_id") != render_id \
                    and report.get("render_artifact") != render_id:
                continue
            match = report  # dernier correspondant = plus récent (trié)
        if match is not None:
            return {"project_id": bundle.project_id, "source": "stored",
                    "report": _sanitize(match)}
        if report_id or render_id:
            raise ReadToolError(
                "qa_unavailable",
                "Aucun rapport QA stocké pour cette demande.")
        return {"project_id": bundle.project_id, "source": "bundle_checks",
                "report": self._bundle_qa_checks(bundle)}

    def _bundle_qa_checks(self, bundle: _Bundle) -> dict[str, Any]:
        """Contrôles d'intégrité du bundle (pas une analyse de rendu)."""
        checks: list[dict[str, Any]] = []
        asset_ids = {a.get("id") for a in bundle.section("assets")}
        missing, offline = [], []
        for asset in bundle.section("assets"):
            if not self._asset_online(bundle, asset):
                offline.append(asset.get("id"))
        for timeline in bundle.section("timelines"):
            for clip in _as_list(timeline.get("clips")):
                if clip.get("asset") and clip["asset"] not in asset_ids:
                    missing.append(clip.get("id"))
                if (clip.get("duration_ticks") or 0) <= 0:
                    checks.append({
                        "code": "clip_duration_invalid", "severity": "warn",
                        "detail": f"Clip {clip.get('id')} sans durée positive."})
        if missing:
            checks.append({
                "code": "clip_asset_missing", "severity": "fail",
                "detail": f"Clips référençant un asset absent : {missing}."})
        if offline:
            checks.append({
                "code": "asset_offline", "severity": "warn",
                "detail": f"Assets hors ligne dans le bundle : {offline}."})
        for track in bundle.section("captions"):
            cues = sorted(_as_list(track.get("cues")),
                          key=lambda c: c.get("start_ticks") or 0)
            for prev, cue in zip(cues, cues[1:]):
                if (cue.get("start_ticks") or 0) < (prev.get("end_ticks") or 0):
                    checks.append({
                        "code": "caption_overlap", "severity": "warn",
                        "detail": f"Sous-titres chevauchants "
                                  f"({track.get('id')})."})
                    break
            for cue in cues:
                span = (cue.get("end_ticks") or 0) - (cue.get("start_ticks") or 0)
                text = str(cue.get("text") or "")
                if span > 0 and len(text) / (span / TICKS_PER_SECOND) > 20:
                    checks.append({
                        "code": "caption_reading_speed", "severity": "warn",
                        "detail": f"Sous-titre > 20 caractères/s "
                                  f"({cue.get('id')})."})
                    break
        # Garde QA audio-only (P1-7) : preuve de séparation V1/A1,
        # aucune frame d'un asset son-seul à l'écran.
        try:
            from .audio_only import audit_document as _ao_audit
        except ImportError:  # chargement top-level (tests)
            from audio_only import audit_document as _ao_audit  # type: ignore
        audio_only_audit = _ao_audit(bundle.doc)
        if audio_only_audit["audio_only_assets"]:
            checks.append({
                "code": "audio_only_separation",
                "severity": "ok" if audio_only_audit["ok"] else "fail",
                "detail": audio_only_audit["proof_fr"]})
        if not checks:
            checks.append({"code": "bundle_integrity", "severity": "ok",
                           "detail": "Aucun problème d'intégrité détecté."})
        status = "fail" if any(c["severity"] == "fail" for c in checks) else \
            "warn" if any(c["severity"] == "warn" for c in checks) else "pass"
        return {
            "status": status,
            "checks": checks,
            "audio_only": audio_only_audit,
            "unverified": [
                "Rendu réel non analysé (aucun rapport QA stocké)",
                "Loudness, plans noirs et silences non mesurés",
                "Visionnage complet humain",
            ],
        }

    # -- 11-12. aperçus (références seulement, jamais le média) -------------

    def _preview_refs(self, bundle: _Bundle) -> list[dict[str, Any]]:
        """Références d'aperçus stockés : index JSON + fichiers previews/.

        Sortie : identifiant d'artefact + hash + métadonnées. Jamais de
        chemin, jamais de contenu image (le rendu d'un aperçu manquant
        serait une écriture, hors périmètre lecture).
        """
        refs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in bundle.section("previews"):
            ref_id = entry.get("id") or entry.get("artifact_id") \
                or entry.get("ref")
            if not isinstance(ref_id, str) or ref_id in seen:
                continue
            seen.add(ref_id)
            raw_kind = entry.get("kind") or "frame"
            refs.append({
                "artifact_id": ref_id,
                "kind": "contact_sheet" if "contact" in str(raw_kind)
                        else "frame",
                "raw_kind": raw_kind,
                "timeline_id": entry.get("timeline_id"),
                "at_ticks": entry.get("at_ticks"),
                "sha256": entry.get("sha256"),
                "media_type": entry.get("media_type"),
                "width": entry.get("width"),
                "height": entry.get("height"),
                "size_bytes": entry.get("size_bytes"),
                "source": "index",
            })
        previews_dir = bundle.inside("previews")
        if previews_dir is not None and previews_dir.is_dir():
            for file in sorted(previews_dir.rglob("*"),
                               key=lambda p: str(p)):
                if file.is_symlink() or not file.is_file() \
                        or file.suffix.lower() not in _PREVIEW_SUFFIXES:
                    continue
                # Confinement : aucun lien sortant, même via sous-dossier.
                try:
                    file.resolve().relative_to(previews_dir.resolve())
                except ValueError:
                    continue
                stem = re.sub(r"[^A-Za-z0-9_.\-]", "_", file.stem)
                ref_id = f"preview_{stem}"
                if ref_id in seen:
                    continue
                seen.add(ref_id)
                lower = file.stem.lower()
                kind = "contact_sheet" if "contact" in lower else "frame"
                at_ticks = None
                # Borné : art_<hex> ne doit pas donner un at_ticks inventé.
                match = re.search(
                    r"(?:^|[_\-])(?:at|t)[_\-]?(\d+)(?:[_\-]|$)", lower)
                if match:
                    at_ticks = int(match.group(1))
                refs.append({
                    "artifact_id": ref_id,
                    "kind": kind,
                    "timeline_id": None,
                    "at_ticks": at_ticks,
                    "sha256": _sha256_file(file),
                    "media_type": _MEDIA_TYPES[file.suffix.lower()],
                    "width": None,
                    "height": None,
                    "size_bytes": file.stat().st_size,
                    "source": "file",
                })
        return refs

    def preview_frame(self, args: dict[str, Any]) -> dict[str, Any]:
        """Aperçu stocké + navigation image par image (105, wave2-z01).

        ``step`` (-100..100) avance/recule pas à pas depuis
        ``from_artifact_id`` (ou depuis l'aperçu choisi par
        ``at_ticks``/premier), borné aux extrémités avec
        ``applied_step``/``at_start``/``at_end`` honnêtes. Cadence =
        celle des aperçus stockés, aucun décodage vidéo en lecture.
        """
        _check_args(args, {"project_id", "timeline_id", "at_ticks",
                           "step", "from_artifact_id"},
                    "yourcut.preview_frame")
        bundle = self._project(_req_id(args, "project_id"))
        timeline_id = _opt_id(args, "timeline_id")
        at_ticks = _opt_ticks(args, "at_ticks")
        step = args.get("step", 0)
        if isinstance(step, bool) or not isinstance(step, int) \
                or not -100 <= step <= 100:
            raise _invalid("step : entier de -100 à 100.")
        from_id = _opt_id(args, "from_artifact_id")
        frames = [r for r in self._preview_refs(bundle)
                  if r["kind"] == "frame"
                  and (timeline_id is None
                       or r["timeline_id"] in (None, timeline_id))]
        if not frames:
            raise ReadToolError(
                "preview_unavailable",
                "Aucun aperçu stocké dans le bundle ; la lecture ne rend "
                "pas d'image.")
        # Ordre image par image : horodatés croissants, puis les
        # aperçus sans ticks (ordre stable par artifact_id).
        frames.sort(key=lambda r: (
            not isinstance(r["at_ticks"], int),
            r["at_ticks"] if isinstance(r["at_ticks"], int) else 0,
            str(r["artifact_id"])))
        if from_id is not None:
            index = next((i for i, r in enumerate(frames)
                          if r["artifact_id"] == from_id), None)
            if index is None:
                raise _invalid(
                    "from_artifact_id : aperçu stocké introuvable : "
                    f"{from_id}.")
        elif at_ticks is not None and any(
                isinstance(r["at_ticks"], int) for r in frames):
            index = min(
                (i for i, r in enumerate(frames)
                 if isinstance(r["at_ticks"], int)),
                key=lambda i: abs(frames[i]["at_ticks"] - at_ticks))
        else:
            index = 0
        target = min(max(index + step, 0), len(frames) - 1)
        chosen = frames[target]
        return {"project_id": bundle.project_id,
                "requested_at_ticks": at_ticks,
                "exact": at_ticks is None
                         or chosen["at_ticks"] == at_ticks,
                "preview": chosen,
                "frame_navigation": {
                    "id_matrice": 105, "lot": "wave2-z01",
                    "index": target, "total": len(frames),
                    "requested_step": step,
                    "applied_step": target - index,
                    "has_previous": target > 0,
                    "has_next": target < len(frames) - 1,
                    "previous_artifact_id":
                        frames[target - 1]["artifact_id"]
                        if target > 0 else None,
                    "next_artifact_id":
                        frames[target + 1]["artifact_id"]
                        if target < len(frames) - 1 else None,
                    "at_start": target == 0,
                    "at_end": target == len(frames) - 1,
                    "limite_fr": "Image par image sur les aperçus "
                                 "stockés ; cadence = celle des "
                                 "aperçus, aucun décodage vidéo."}}

    def preview_contact_sheet(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "timeline_id", "limit"},
                    "yourcut.preview_contact_sheet")
        bundle = self._project(_req_id(args, "project_id"))
        timeline_id = _opt_id(args, "timeline_id")
        refs = self._preview_refs(bundle)
        sheets = [r for r in refs if r["kind"] == "contact_sheet"
                  and (timeline_id is None
                       or r["timeline_id"] in (None, timeline_id))]
        frames = [r for r in refs if r["kind"] == "frame"]
        if not sheets and not frames:
            raise ReadToolError(
                "preview_unavailable",
                "Aucune planche-contact ni aperçu stocké dans le bundle.")
        page, meta = _page(frames, _limit(args, default=60, maximum=200))
        return {"project_id": bundle.project_id,
                "contact_sheet": sheets[-1] if sheets else None,
                "frames": page, **meta}

    # -- 13. forme d'onde -----------------------------------------------------

    def audio_waveform(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "asset_id", "timeline_id",
                           "buckets", "limit"},
                    "yourcut.audio_waveform")
        bundle = self._project(_req_id(args, "project_id"))
        asset_id = _opt_id(args, "asset_id")
        timeline_id = _opt_id(args, "timeline_id")
        buckets = args.get("buckets", 200)
        if isinstance(buckets, bool) or not isinstance(buckets, int) \
                or not 1 <= buckets <= 2000:
            raise _invalid("buckets : entier entre 1 et 2000.")
        limit = _limit(args, default=2000, maximum=2000)

        peaks: list[float] | None = None
        source = None
        # 1. waveform portée par l'asset / la timeline dans yourcut.json
        holders: list[dict[str, Any]] = []
        if asset_id:
            asset = next((a for a in bundle.section("assets")
                          if a.get("id") == asset_id), None)
            if asset is None:
                raise ReadToolError(
                    "asset_not_found", f"Asset introuvable : {asset_id}.")
            holders.append(asset)
        if timeline_id:
            timeline = next((t for t in bundle.section("timelines")
                             if t.get("id") == timeline_id), None)
            if timeline is None:
                raise ReadToolError(
                    "timeline_not_found",
                    f"Timeline introuvable : {timeline_id}.")
            holders.append(timeline)
        for holder in holders:
            waveform = holder.get("waveform")
            if isinstance(waveform, dict) and isinstance(
                    waveform.get("peaks"), list):
                peaks, source = waveform["peaks"], "index"
                break
        # 2. fichier previews/waveform*.json stocké
        if peaks is None:
            previews_dir = bundle.inside("previews")
            if previews_dir is not None and previews_dir.is_dir():
                for file in sorted(previews_dir.glob("waveform*.json"),
                                   key=lambda p: p.name):
                    if file.is_symlink():
                        continue
                    if asset_id and asset_id not in file.stem \
                            and file.stem != "waveform":
                        continue
                    data = bundle.read_json_file(f"previews/{file.name}")
                    raw = data.get("peaks") if isinstance(data, dict) else data
                    if isinstance(raw, list) and raw:
                        peaks, source = raw, "file"
                        break
        if not peaks:
            raise ReadToolError(
                "waveform_unavailable",
                "Aucune forme d'onde stockée dans le bundle ; la lecture "
                "ne décode pas l'audio.")
        values: list[float] = []
        for peak in peaks:
            if isinstance(peak, (int, float)) and not isinstance(peak, bool) \
                    and math.isfinite(peak):
                values.append(float(peak))
            elif isinstance(peak, dict):  # {min, max} -> amplitude
                lo, hi = peak.get("min"), peak.get("max")
                if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
                    values.append(max(abs(float(lo)), abs(float(hi))))
        if not values:
            raise ReadToolError(
                "waveform_unavailable", "Forme d'onde stockée illisible.")
        if len(values) > buckets:  # réduction par max absolu, déterministe
            step = len(values) / buckets
            values = [
                max(values[int(i * step):max(int((i + 1) * step),
                                             int(i * step) + 1)],
                    key=abs)
                for i in range(buckets)
            ]
        page, meta = _page(values, limit)
        return {"project_id": bundle.project_id, "asset_id": asset_id,
                "timeline_id": timeline_id, "source": source,
                "peaks": page, **meta}

    # -- 14. sous-titres -------------------------------------------------------

    def captions_get(self, args: dict[str, Any]) -> dict[str, Any]:
        _check_args(args, {"project_id", "track_id", "language",
                           "include_words", "limit"},
                    "yourcut.captions_get")
        bundle = self._project(_req_id(args, "project_id"))
        track_id = _opt_id(args, "track_id")
        language = _opt_str(args, "language", max_len=35)
        include_words = _opt_bool(args, "include_words")
        tracks = bundle.section("captions")
        if track_id:
            tracks = [t for t in tracks if t.get("id") == track_id]
        if language:
            tracks = [t for t in tracks if t.get("language") == language]
        if not tracks:
            raise ReadToolError(
                "captions_not_found",
                "Aucune piste de sous-titres correspondante dans le bundle.")
        limit = _limit(args, default=200, maximum=1000)
        out_tracks, total_cues = [], 0
        for track in tracks:
            cues = sorted(_as_list(track.get("cues")),
                          key=lambda c: c.get("start_ticks") or 0)
            total_cues += len(cues)
            clean_cues = []
            for cue in cues[:limit]:
                clean = {k: cue.get(k) for k in
                         ("id", "start_ticks", "end_ticks", "text")
                         if k in cue}
                # Style fermé relu tel quel (vague 12).
                if isinstance(cue.get("style"), dict) \
                        and cue["style"]:
                    clean["style"] = {
                        k: cue["style"][k] for k in
                        ("font_family", "font_size_px",
                         "text_color", "background_color",
                         "position", "max_lines", "rewrap",
                         "style_preset")
                        if k in cue["style"]}
                if include_words and isinstance(cue.get("words"), list):
                    clean["words"] = _sanitize(cue["words"])
                clean_cues.append(clean)
            out_tracks.append({
                "track_id": track.get("id"),
                "language": track.get("language"),
                "name": track.get("name"),
                "cues": clean_cues,
                "total": len(cues),
                "limit": limit,
                "truncated": len(cues) > limit,
            })
        return {"project_id": bundle.project_id, "tracks": out_tracks,
                "total": total_cues, "limit": limit,
                "truncated": any(t["truncated"] for t in out_tracks)}

    # -- dispatch ---------------------------------------------------------------

    def call(self, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Appelle un outil par son nom ``yourcut.*`` (args validés)."""
        handler = _HANDLERS.get(tool)
        if handler is None:
            raise ReadToolError("unknown_tool", f"Outil inconnu : {tool}.")
        return handler(self, args or {})


_HANDLERS: dict[str, Callable[[ReadTools, dict[str, Any]], dict[str, Any]]] = {
    "yourcut.project_list": ReadTools.project_list,
    "yourcut.project_get": ReadTools.project_get,
    "yourcut.timeline_get": ReadTools.timeline_get,
    "yourcut.asset_list": ReadTools.asset_list,
    "yourcut.asset_probe": ReadTools.asset_probe,
    "yourcut.effect_catalog": ReadTools.effect_catalog,
    "yourcut.transition_catalog": ReadTools.transition_catalog,
    "yourcut.history_list": ReadTools.history_list,
    "yourcut.render_status": ReadTools.render_status,
    "yourcut.qa_report": ReadTools.qa_report,
    "yourcut.preview_frame": ReadTools.preview_frame,
    "yourcut.preview_contact_sheet": ReadTools.preview_contact_sheet,
    "yourcut.audio_waveform": ReadTools.audio_waveform,
    "yourcut.captions_get": ReadTools.captions_get,
}


# --------------------------------------------------------------------------
# Spécifications MCP (inputSchema fermé typé, outputSchema, annotations)
# --------------------------------------------------------------------------

_ID_SCHEMA = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}


def _limit_schema(default: int, maximum: int) -> dict[str, Any]:
    return {"type": "integer", "minimum": 1, "maximum": maximum,
            "default": default}


def _input(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties,
            "required": required, "additionalProperties": False}


def _output(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": properties,
            "additionalProperties": True}


_PAGE_PROPS = {
    "total": {"type": "integer"}, "limit": {"type": "integer"},
    "truncated": {"type": "boolean"},
}
_PROJECT_PROPS = {"project_id": _ID_SCHEMA, **_PAGE_PROPS}


def _spec(name: str, description: str, input_schema: dict[str, Any],
          output_schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "scope": SCOPE_READ,
        "annotations": dict(READ_ANNOTATIONS),
        "inputSchema": input_schema,
        "outputSchema": output_schema,
    }


TOOL_SPECS: list[dict[str, Any]] = [
    _spec("yourcut.project_list",
          "Liste les projets YourCut liés (bundle local).",
          _input({"limit": _limit_schema(50, 200)}, []),
          _output({"projects": {"type": "array"}, **_PAGE_PROPS})),
    _spec("yourcut.project_get",
          "Détail d'un projet : réglages, documents, compteurs, révision.",
          _input({"project_id": _ID_SCHEMA}, ["project_id"]),
          _output({"project_id": _ID_SCHEMA, "name": {"type": "string"},
                   "revision": {"type": ["integer", "null"]},
                   "settings": {"type": "object"},
                   "documents": {"type": "array"},
                   "counts": {"type": "object"}})),
    _spec("yourcut.timeline_get",
          "Timeline d'un projet : pistes, clips en ticks, transitions, "
          "effets et textes du montage (relecture complète avant rendu), "
          "paginés par limit+offset (next_offset principal jusqu'à "
          "épuisement de toutes les sections, *_next_offset par "
          "section, vérifier revision entre pages), effets en ordre "
          "timeline puis "
          "empilement, totaux par section.",
          _input({"project_id": _ID_SCHEMA, "timeline_id": _ID_SCHEMA,
                  "limit": _limit_schema(100, 200),
                  "offset": {"type": "integer", "minimum": 0,
                             "default": 0}}, ["project_id"]),
          _output({**_PROJECT_PROPS,
                   "offset": {"type": "integer"},
                   "next_offset": {"type": ["integer", "null"]},
                   "timeline_id": _ID_SCHEMA,
                   "duration_ticks": {"type": "integer"},
                   "tracks": {"type": "array"},
                   "clips": {"type": "array"},
                   "transitions": {"type": "array"},
                   "transitions_total": {"type": "integer"},
                   "transitions_truncated": {"type": "boolean"},
                   "transitions_next_offset": {
                       "type": ["integer", "null"]},
                   "effects": {"type": "array"},
                   "effects_total": {"type": "integer"},
                   "effects_truncated": {"type": "boolean"},
                   "effects_next_offset": {"type": ["integer", "null"]},
                   "texts": {"type": "array"},
                   "texts_total": {"type": "integer"},
                   "texts_truncated": {"type": "boolean"},
                   "texts_next_offset": {"type": ["integer", "null"]},
                   "view": {"type": "object"},
                   "compounds": {"type": "array"}})),
    _spec("yourcut.asset_list",
          "Médias d'un projet (par asset_id, jamais par chemin) : "
          "recherche par nom et par date d'import, filtres utilisés/"
          "inutilisés, en ligne/hors ligne, orientation, dossier, "
          "collection, étiquette, favoris, étoiles, couleur "
          "dominante mesurée à l'import (dominant_color #RRGGBB + "
          "color_tolerance, triés par distance), métadonnées, "
          "partagés/bibliothèque/volume (lot 39) ; tris nom/date/"
          "personnalisé/étoiles/type. Chaque média renvoie nom, date, "
          "orientation détectée, utilisation réelle dans les clips "
          "et organisation (voir yourcut.media_organize). "
          "local_search (lot wave2-y01, sans moteur externe) : "
          "personne par étiquette manuelle consentie personne:<nom> "
          "(92, aucune reconnaissance faciale), contenu visuel par "
          "histogramme couleur mesuré sur pixels décodés (93, pas "
          "de modèle IA sémantique), mots prononcés dans les cues "
          "de sous-titres existantes (94), coupures de scène entre "
          "aperçus stockés successifs (95). "
          "media_preview (lot wave2-z01) : miniature PNG mesurée "
          "localement (77, hash + base64 borné) et métadonnées "
          "mesurées sur le fichier (79, EXIF liste blanche, GPS "
          "jamais renvoyé) pour les images en ligne ; "
          "indisponible typé sinon.",
          _input({
              "project_id": {**_ID_SCHEMA, "description":
                             "Identifiant du projet (project_list)."},
              "kind": {"type": "string", "maxLength": 64, "description":
                       "Type de média : video, audio, image…"},
              "query": {"type": "string", "maxLength": 200,
                        "description": "Recherche par nom (partielle, "
                                       "sans accents ni casse)."},
              "imported_after": {"type": "string", "maxLength": 64,
                                 "description": "Importés à partir de "
                                                "cette date ISO incluse "
                                                "(ex. 2026-12-01)."},
              "imported_before": {"type": "string", "maxLength": 64,
                                  "description": "Importés jusqu'à "
                                                 "cette date ISO incluse."},
              "used": {"type": "boolean", "description":
                       "true = utilisés dans un clip, false = "
                       "inutilisés."},
              "online": {"type": "boolean", "description":
                         "true = fichier présent, false = média "
                         "hors ligne (fichier absent)."},
              "orientation": {"enum": ["portrait", "landscape",
                                       "square"],
                              "description": "Orientation détectée "
                                             "du média."},
              "folder": {"type": "string", "maxLength": 120,
                         "description": "Dossier d'organisation exact."},
              "collection": {"type": "string", "maxLength": 80,
                             "description": "Collection contenant le "
                                            "média."},
              "tag": {"type": "string", "maxLength": 80,
                      "description": "Étiquette posée sur le média."},
              "favorite": {"type": "boolean", "description":
                           "true = favoris seulement."},
              "min_rating": {"type": "integer", "minimum": 0,
                             "maximum": 5, "description":
                             "Étoiles minimum (0 à 5)."},
              "metadata_query": {"type": "string", "maxLength": 200,
                                 "description":
                                 "Recherche dans les métadonnées "
                                 "de production/éditoriales "
                                 "(client, scène, plan, "
                                 "mots-clés…), sans accents ni "
                                 "casse."},
              "dominant_color": {
                  "type": "string", "pattern": "^#[0-9A-Fa-f]{6}$",
                  "description": "Recherche par couleur dominante "
                                 "mesurée à l'import (#RRGGBB) ; "
                                 "résultats triés par distance "
                                 "croissante, color_distance renvoyée."},
              "color_tolerance": {
                  "type": "integer", "minimum": 0, "maximum": 441,
                  "default": 60,
                  "description": "Distance RGB maximale acceptée "
                                 "pour dominant_color (défaut 60)."},
              "shared_with": {"type": "string", "maxLength": 128,
                              "description": "Lot 39 : médias "
                              "partagés avec ce membre."},
              "library_id": {"type": "string", "maxLength": 64,
                             "description": "Lot 39 : médias "
                             "de cette bibliothèque centralisée."},
              "volume_id": {"type": "string", "maxLength": 64,
                            "description": "Lot 39 : médias "
                            "sur ce volume de stockage."},
              "local_search": {
                  "type": "object", "additionalProperties": False,
                  "description": "Recherches locales wave2-y01 "
                                 "(92/93/94/95), objet fermé, au "
                                 "moins un critère ; hors bornes "
                                 "refusé invalid_argument.",
                  "properties": {
                      "person": {"type": "string", "maxLength": 80,
                                 "description": "92 : nom cherché "
                                 "dans les étiquettes manuelles "
                                 "consenties personne:<nom>."},
                      "visual_reference_asset_id": {
                          "type": "string", "maxLength": 128,
                          "description": "93 : média image de "
                          "référence ; similarité d'histogramme "
                          "couleur mesurée, tri décroissant."},
                      "visual_min_similarity": {
                          "type": "number", "minimum": 0,
                          "maximum": 1,
                          "description": "93 : similarité "
                          "minimale 0..1 (défaut 0)."},
                      "spoken_words": {
                          "type": "string", "maxLength": 200,
                          "description": "94 : mots cherchés "
                          "(tous, sans accents) dans les cues "
                          "de sous-titres existantes."},
                      "scene_threshold": {
                          "type": "number", "minimum": 0,
                          "maximum": 1,
                          "description": "95 : seuil 0..1 de "
                          "différence moyenne entre aperçus "
                          "stockés successifs."}}},
              "media_preview": {
                  "type": "object", "additionalProperties": False,
                  "description": "Miniatures (77) + métadonnées "
                                 "mesurées (79), lot wave2-z01, "
                                 "objet fermé ; hors bornes refusé "
                                 "invalid_argument.",
                  "properties": {
                      "thumbnail": {"type": "boolean",
                                    "default": True,
                                    "description": "77 : miniature "
                                    "PNG mesurée (hash, base64)."},
                      "thumbnail_max_px": {
                          "type": "integer", "minimum": 16,
                          "maximum": 256, "default": 128,
                          "description": "Côté max de la "
                                         "miniature (16..256)."},
                      "metadata": {"type": "boolean",
                                   "default": True,
                                   "description": "79 : métadonnées "
                                   "mesurées (format, EXIF liste "
                                   "blanche, sans GPS)."}}},
              "sort_by": {"enum": ["name", "date", "custom", "rating",
                                   "kind"], "default": "name",
                          "description": "Tri : nom, date d'import, "
                                         "ordre personnalisé, "
                                         "étoiles ou type."},
              "sort_order": {"enum": ["asc", "desc"], "default": "asc",
                             "description": "Sens du tri."},
              "limit": _limit_schema(50, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "assets": {"type": "array"},
                   "counts": {"type": "object"}})),
    _spec("yourcut.asset_probe",
          "Probe mesuré au dépôt (à l'import pour les assets "
          "antérieurs ; ffprobe : dimensions, fps, durée, "
          "codecs, canaux, rotation/orientation, frames, animé), "
          "présence locale et hash vérifié.",
          _input({"project_id": _ID_SCHEMA, "asset_id": _ID_SCHEMA},
                 ["project_id", "asset_id"]),
          _output({"project_id": _ID_SCHEMA, "asset_id": _ID_SCHEMA,
                   "online": {"type": "boolean"},
                   "probe": {"type": ["object", "null"]},
                   "probe_status": {"enum": ["stored", "unavailable"]},
                   "hash_verified": {"type": ["boolean", "null"]}})),
    _spec("yourcut.effect_catalog",
          "Catalogue des effets (bundle si présent, sinon intégré).",
          _input({"project_id": _ID_SCHEMA,
                  "category": {"type": "string", "maxLength": 64},
                  "limit": _limit_schema(100, 200)}, []),
          _output({"source": {"enum": ["builtin", "bundle"]},
                   "entries": {"type": "array"}, **_PAGE_PROPS})),
    _spec("yourcut.transition_catalog",
          "Catalogue des transitions (bundle si présent, sinon intégré).",
          _input({"project_id": _ID_SCHEMA,
                  "category": {"type": "string", "maxLength": 64},
                  "limit": _limit_schema(100, 200)}, []),
          _output({"source": {"enum": ["builtin", "bundle"]},
                   "entries": {"type": "array"}, **_PAGE_PROPS})),
    _spec("yourcut.history_list",
          "Journal d'opérations du projet (append-only, lecture).",
          _input({"project_id": _ID_SCHEMA,
                  "limit": _limit_schema(50, 500)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "operations": {"type": "array"}})),
    _spec("yourcut.render_status",
          "État des rendus connus du bundle (aucun rendu lancé).",
          _input({"project_id": _ID_SCHEMA, "render_id": _ID_SCHEMA,
                  "limit": _limit_schema(50, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "renders": {"type": "array"}})),
    _spec("yourcut.qa_report",
          "Rapport QA stocké, sinon contrôles d'intégrité du bundle "
          "étiquetés avec unverified explicite.",
          _input({"project_id": _ID_SCHEMA, "render_id": _ID_SCHEMA,
                  "report_id": _ID_SCHEMA}, ["project_id"]),
          _output({"project_id": _ID_SCHEMA,
                   "source": {"enum": ["stored", "bundle_checks"]},
                   "report": {"type": "object"}})),
    _spec("yourcut.preview_frame",
          "Référence (id + hash) de l'aperçu stocké le plus proche ; "
          "preview_unavailable si aucun, jamais de rendu en lecture. "
          "Image par image (105, lot wave2-z01) : step -100..100 "
          "depuis from_artifact_id, borné aux extrémités, "
          "frame_navigation index/total/précédent/suivant ; cadence "
          "= celle des aperçus stockés.",
          _input({"project_id": _ID_SCHEMA, "timeline_id": _ID_SCHEMA,
                  "at_ticks": {"type": "integer", "minimum": 0},
                  "step": {"type": "integer", "minimum": -100,
                           "maximum": 100, "default": 0,
                           "description": "105 : pas image par "
                                          "image (+ suivant, "
                                          "- précédent)."},
                  "from_artifact_id": {
                      **_ID_SCHEMA,
                      "description": "105 : aperçu de départ du "
                                     "pas (défaut : at_ticks ou "
                                     "premier)."}},
                 ["project_id"]),
          _output({"project_id": _ID_SCHEMA, "exact": {"type": "boolean"},
                   "preview": {"type": "object"},
                   "frame_navigation": {"type": "object"}})),
    _spec("yourcut.preview_contact_sheet",
          "Référence de planche-contact stockée et aperçus paginés.",
          _input({"project_id": _ID_SCHEMA, "timeline_id": _ID_SCHEMA,
                  "limit": _limit_schema(60, 200)}, ["project_id"]),
          _output({**_PROJECT_PROPS,
                   "contact_sheet": {"type": ["object", "null"]},
                   "frames": {"type": "array"}})),
    _spec("yourcut.audio_waveform",
          "Peaks de forme d'onde générés à l'import (décodage borné) "
          "ou stockés, réduits à buckets ; waveform_unavailable si "
          "aucun, jamais de décodage en lecture.",
          _input({"project_id": _ID_SCHEMA, "asset_id": _ID_SCHEMA,
                  "timeline_id": _ID_SCHEMA,
                  "buckets": {"type": "integer", "minimum": 1,
                              "maximum": 2000, "default": 200},
                  "limit": _limit_schema(2000, 2000)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "peaks": {"type": "array"}})),
    _spec("yourcut.captions_get",
          "Pistes de sous-titres et cues en ticks, paginés par piste.",
          _input({"project_id": _ID_SCHEMA, "track_id": _ID_SCHEMA,
                  "language": {"type": "string", "maxLength": 35},
                  "include_words": {"type": "boolean", "default": False},
                  "limit": _limit_schema(200, 1000)}, ["project_id"]),
          _output({**_PROJECT_PROPS, "tracks": {"type": "array"}})),
]


def tool_specs() -> list[dict[str, Any]]:
    """Copie profonde des 14 spécifications (annotations readOnly)."""
    return copy.deepcopy(TOOL_SPECS)
