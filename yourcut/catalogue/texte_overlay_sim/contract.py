"""Contrat pur « titre / texte overlay » (simulation) — YourCut AI by Quantum.

Aucune I/O, aucun chemin, aucun moteur, aucune police chargée : ce module
valide un overlay texte borné (titre, texte, lower-third) avant tout
branchement rendu. Garanties du contrat :

- texte **borné** par type (lignes, caractères/ligne, total), **NFC**
  obligatoire, **anti-injection** : contrôles, contrôles bidi, caractères
  de balisage (``<>{}\\```) et ``-->`` refusés — un overlay ne peut pas
  injecter de balise ASS/HTML/SVG ni masquer son sens par bidi ;
- **zone sûre** par format (portrait Shorts aligné captions : haut 8 %,
  bas 75 %, côtés 16 % ; paysage/carré : 5 %) — la boîte entière y tient ;
- **débordement refusé, jamais silencieux** : l'encre estimée (par classe
  de caractère, gras et contour inclus) doit tenir dans la boîte ; aucun
  rétrécissement auto, aucune troncature, aucune ellipse n'existe ici ;
- **contraste mesuré** WCAG : fond composite (alpha) sur le pire cas vidéo
  noir *et* blanc, minimum retenu, seuil 4,5:1 pour tous les types
  (l'exception « grand texte » 3:1 n'est volontairement pas prise) ;
- **police à licence déclarée** : identifiant SPDX dans une liste
  permissive, famille cohérente style/déclaration, déclarant et source
  bornés ; licence inconnue/propriétaire refusée. La déclaration n'est
  pas vérifiée à l'extérieur (signalé, jamais passé sous silence).
"""
from __future__ import annotations

import math
import re
import unicodedata

SCHEMA = "yourcut.texte-overlay-sim/1"

# Formats seuls admis (bornés, pas de dimensions libres).
FRAMES = {(1920, 1080), (1080, 1920), (1080, 1080)}

# Bornes par type : (lignes max, caractères/ligne max, total max,
# taille police min/max en px à hauteur de référence, durée min ms).
KIND_LIMITS = {
    "title":       {"max_lines": 2, "max_line_chars": 42, "max_chars": 80,
                    "font_min": 40, "font_max": 120, "min_ms": 1_200},
    "body":        {"max_lines": 6, "max_line_chars": 64, "max_chars": 320,
                    "font_min": 24, "font_max": 64, "min_ms": 2_000},
    "lower_third": {"max_lines": 2, "max_line_chars": 48, "max_chars": 96,
                    "font_min": 28, "font_max": 72, "min_ms": 1_500},
}
MAX_DURATION_MS = 30_000
MAX_CPS = 17.0                 # lecture : au-delà, durée refusée (voir bas)
CONTRAST_MIN = 4.5             # WCAG AA, tous types (pas d'exception 3:1)
LINE_HEIGHT = 1.25
PADDING_PX = 16                # marge interne boîte, chaque côté

ALLOWED_LICENCES = {"OFL-1.1", "Apache-2.0", "MIT", "CC0-1.0", "Ubuntu-font-1.0"}
# Familles connues : une déclaration contradictoire est refusée. Une
# famille inconnue est admise si déclarée, mais signalée non vérifiée.
KNOWN_FONT_LICENCES = {
    "Inter": "OFL-1.1", "Roboto": "Apache-2.0", "Open Sans": "OFL-1.1",
    "Montserrat": "OFL-1.1",
    "Liberation Sans": "OFL-1.1", "Ubuntu": "Ubuntu-font-1.0",
    # DejaVu Sans volontairement absent : sa licence (type Bitstream
    # Vera) n'est pas OFL ; la déclarer OFL serait faux.
}

_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_FAMILY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
# Contrôles C0/C1, DEL, bidi (embeddings/overrides/isolates, marques),
# zero-width space, BOM, et balisage ASS/HTML/SVG/markdown-code.
_FORBIDDEN = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e"
    r"\u2066-\u2069\ufeff<>{}\\`]"
)

_FIELDS = {"schema", "kind", "frame", "lines", "box", "style",
           "font_licence", "timing"}
_FRAME_FIELDS = {"width", "height"}
_BOX_FIELDS = {"x_px", "y_px", "width_px", "height_px"}
_STYLE_FIELDS = {"font_family", "font_size_px", "bold", "text_color",
                 "background_color", "background_alpha_pct",
                 "outline_color", "outline_px", "alignment"}
_LICENCE_FIELDS = {"family", "licence_id", "declared_by", "source_ref"}
_TIMING_FIELDS = {"start_ms", "end_ms"}


class ContractError(ValueError):
    """Refus fail-closed : porte la liste exacte des codes d'erreur."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def safe_zone(width: int, height: int) -> dict:
    """Zone sûre en px : {left, top, right, bottom} (bornes inclusives
    pour left/top, exclusives pour right/bottom)."""
    if height > width:  # portrait Shorts, aligné captions burn-in
        return {"left": math.ceil(0.16 * width),
                "top": math.ceil(0.08 * height),
                "right": width - math.ceil(0.16 * width),
                "bottom": int(0.75 * height)}
    return {"left": math.ceil(0.05 * width), "top": math.ceil(0.05 * height),
            "right": width - math.ceil(0.05 * width),
            "bottom": height - math.ceil(0.05 * height)}


def _char_factor(ch: str) -> float:
    """Largeur d'encre estimée en fraction de la taille de police.
    Estimation conservative par classe — pas une métrique de police
    réelle (non vérifié sur rendu, voir doc)."""
    if ch == " ":
        return 0.30
    if ch in "iljtfI.,:;!'|":
        return 0.32
    if ch in "mwMW@%":
        return 0.95
    if ch.isupper() or ch.isdigit():
        return 0.68
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1.0
    return 0.55


def estimate_line_ink_px(line: str, font_size_px: int, bold: bool,
                         outline_px: int) -> int:
    factor = 1.06 if bold else 1.0
    ink = sum(_char_factor(c) for c in line) * font_size_px * factor
    return math.ceil(ink) + 2 * outline_px


def _luminance(rgb) -> float:
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _rgb(hex_color: str):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def measured_contrast(text_color: str, background_color: str,
                      background_alpha_pct: int) -> float:
    """Contraste WCAG mesuré, pire cas réel : le fond semi-transparent
    composité sur une vidéo quelconque peut atteindre toute luminance
    entre le composite sur noir et celui sur blanc (continuité des
    gris). Si la luminance du texte tombe dans cet intervalle, un fond
    vidéo existe qui l'égale : contraste 1,0. Sinon, l'extrême le plus
    proche donne le pire ratio. Le contour n'est pas compté."""
    alpha = background_alpha_pct / 100.0
    bg = _rgb(background_color)
    l_text = _luminance(_rgb(text_color))
    lums = []
    for under in ((0, 0, 0), (255, 255, 255)):
        comp = tuple(round(alpha * b + (1 - alpha) * u)
                     for b, u in zip(bg, under))
        lums.append(_luminance(comp))
    lo_bg, hi_bg = min(lums), max(lums)
    if lo_bg <= l_text <= hi_bg:
        return 1.0
    nearest = hi_bg if l_text > hi_bg else lo_bg
    hi, lo = max(l_text, nearest), min(l_text, nearest)
    return round((hi + 0.05) / (lo + 0.05), 3)


def _check_text(value, errors, code_prefix, max_chars):
    """Texte borné NFC anti-injection. Retourne le texte ou None."""
    if not isinstance(value, str):
        errors.append(f"{code_prefix}_not_str")
        return None
    if not value or value != value.strip() or "  " in value:
        errors.append(f"{code_prefix}_empty_or_untrimmed")
        return None
    if len(value) > max_chars:
        errors.append(f"{code_prefix}_too_long")
        return None
    if unicodedata.normalize("NFC", value) != value:
        errors.append(f"{code_prefix}_not_nfc")
        return None
    if _FORBIDDEN.search(value) or "-->" in value:
        errors.append(f"{code_prefix}_forbidden_chars")
        return None
    return value


def validate_overlay(payload) -> dict:
    """Rapport {ok, errors[], flags[], stats{}} — erreurs = refus
    fail-closed, flags = signalements jamais silencieux."""
    errors: list[str] = []
    flags: list[str] = []
    stats: dict = {}

    if not isinstance(payload, dict):
        return {"ok": False, "errors": ["payload_not_object"],
                "flags": [], "stats": {}}
    if set(payload) - _FIELDS:
        errors.append("unknown_fields")
    if _FIELDS - set(payload):
        errors.append("missing_fields")
    if payload.get("schema") != SCHEMA:
        errors.append("schema_mismatch")

    kind = payload.get("kind")
    if kind not in KIND_LIMITS:
        errors.append("kind_unknown")
        kind = None
    limits = KIND_LIMITS.get(kind, {})

    # --- cadre ---
    frame = payload.get("frame")
    width = height = None
    if not isinstance(frame, dict) or set(frame) != _FRAME_FIELDS:
        errors.append("frame_fields_invalid")
    elif not (_is_int(frame["width"]) and _is_int(frame["height"])):
        errors.append("frame_not_int_px")
    elif (frame["width"], frame["height"]) not in FRAMES:
        errors.append("frame_not_allowed")
    else:
        width, height = frame["width"], frame["height"]
        stats["safe_zone"] = safe_zone(width, height)

    # --- texte borné ---
    lines = payload.get("lines")
    clean_lines: list[str] = []
    if not isinstance(lines, list) or not lines:
        errors.append("lines_missing_or_empty")
    elif kind is not None:
        if len(lines) > limits["max_lines"]:
            errors.append("too_many_lines")
        for line in lines:
            checked = _check_text(line, errors, "line",
                                  limits["max_line_chars"])
            if checked is not None:
                clean_lines.append(checked)
        total = sum(len(l) for l in clean_lines)
        stats["total_chars"] = total
        stats["line_count"] = len(lines)
        if total > limits["max_chars"]:
            errors.append("text_total_too_long")
        joined = "".join(clean_lines)
        if re.search(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]", joined):
            flags.append("rtl_text_direction_unverified")
        if any(ord(c) >= 0x1F000 for c in joined):
            flags.append("emoji_ink_estimate_unverified")

    # --- style ---
    style = payload.get("style")
    font_size = outline_px = None
    bold = False
    if not isinstance(style, dict) or set(style) != _STYLE_FIELDS:
        errors.append("style_fields_invalid")
        style = {}
    family = style.get("font_family")
    if not isinstance(family, str) or not _FAMILY.match(family):
        errors.append("font_family_invalid")
        family = None
    font_size = style.get("font_size_px")
    if not _is_int(font_size):
        errors.append("font_size_not_int_px")
        font_size = None
    elif kind is not None and not (limits["font_min"] <= font_size
                                   <= limits["font_max"]):
        errors.append("font_size_out_of_bounds")
    if not isinstance(style.get("bold"), bool):
        errors.append("bold_not_bool")
    else:
        bold = style["bold"]
    for key in ("text_color", "background_color", "outline_color"):
        if not isinstance(style.get(key), str) or not _COLOR.match(style[key]):
            errors.append(f"{key}_invalid")
    alpha = style.get("background_alpha_pct")
    if not _is_int(alpha) or not (0 <= alpha <= 100):
        errors.append("background_alpha_out_of_bounds")
        alpha = None
    outline_px = style.get("outline_px")
    if not _is_int(outline_px) or not (0 <= outline_px <= 8):
        errors.append("outline_px_out_of_bounds")
        outline_px = None
    if style.get("alignment") not in ("left", "center", "right"):
        errors.append("alignment_unknown")

    # --- contraste mesuré (refus si insuffisant) ---
    if (_COLOR.match(style.get("text_color") or "")
            and _COLOR.match(style.get("background_color") or "")
            and alpha is not None):
        ratio = measured_contrast(style["text_color"],
                                  style["background_color"], alpha)
        stats["contrast_measured"] = ratio
        stats["contrast_min"] = CONTRAST_MIN
        if ratio < CONTRAST_MIN:
            errors.append("contrast_insufficient_measured")

    # --- police : licence déclarée obligatoire ---
    licence = payload.get("font_licence")
    if not isinstance(licence, dict) or set(licence) != _LICENCE_FIELDS:
        errors.append("font_licence_missing_or_invalid")
    else:
        if licence.get("family") != family:
            errors.append("font_licence_family_mismatch")
        licence_id = licence.get("licence_id")
        if licence_id not in ALLOWED_LICENCES:
            errors.append("font_licence_not_allowed")
        elif family in KNOWN_FONT_LICENCES \
                and KNOWN_FONT_LICENCES[family] != licence_id:
            errors.append("font_licence_contradicts_known_family")
        _check_text(licence.get("declared_by"), errors, "declared_by", 80)
        _check_text(licence.get("source_ref"), errors, "source_ref", 200)
        flags.append("font_licence_declared_not_verified_externally")
        if family is not None and family not in KNOWN_FONT_LICENCES:
            flags.append("font_family_unknown_licence_unchecked")

    # --- boîte : zone sûre + débordement refusé ---
    box = payload.get("box")
    if not isinstance(box, dict) or set(box) != _BOX_FIELDS:
        errors.append("box_fields_invalid")
    elif not all(_is_int(box[k]) for k in _BOX_FIELDS):
        errors.append("box_not_int_px")
    elif box["width_px"] <= 0 or box["height_px"] <= 0 \
            or box["x_px"] < 0 or box["y_px"] < 0:
        errors.append("box_geometry_invalid")
    else:
        if width is not None:
            zone = stats["safe_zone"]
            if (box["x_px"] < zone["left"] or box["y_px"] < zone["top"]
                    or box["x_px"] + box["width_px"] > zone["right"]
                    or box["y_px"] + box["height_px"] > zone["bottom"]):
                errors.append("box_outside_safe_zone")
        if clean_lines and font_size is not None and outline_px is not None:
            ink = [estimate_line_ink_px(l, font_size, bold, outline_px)
                   for l in clean_lines]
            needed_w = max(ink) + 2 * PADDING_PX
            needed_h = math.ceil(len(clean_lines) * font_size
                                 * LINE_HEIGHT) + 2 * PADDING_PX
            stats["ink_px_per_line"] = ink
            stats["needed_box_px"] = {"width": needed_w, "height": needed_h}
            if needed_w > box["width_px"] or needed_h > box["height_px"]:
                # Jamais de rétrécissement/troncature silencieux : refus.
                errors.append("text_overflow_box_no_silent_shrink")

    # --- timing : durée lisible, bornée ---
    timing = payload.get("timing")
    if not isinstance(timing, dict) or set(timing) != _TIMING_FIELDS:
        errors.append("timing_fields_invalid")
    elif not (_is_int(timing["start_ms"]) and _is_int(timing["end_ms"])):
        errors.append("timing_not_int_ms")
    else:
        start, end = timing["start_ms"], timing["end_ms"]
        duration = end - start
        stats["duration_ms"] = duration
        if start < 0 or duration <= 0:
            errors.append("timing_invalid_range")
        elif duration > MAX_DURATION_MS:
            errors.append("duration_too_long")
        elif kind is not None:
            reading_ms = math.ceil(
                stats.get("total_chars", 0) / MAX_CPS * 1000)
            needed_ms = max(limits["min_ms"], reading_ms)
            stats["needed_duration_ms"] = needed_ms
            if duration < needed_ms:
                errors.append("duration_too_short_to_read")

    return {"ok": not errors, "errors": errors, "flags": flags,
            "stats": stats}


def require_valid_overlay(payload) -> dict:
    report = validate_overlay(payload)
    if not report["ok"]:
        raise ContractError(report["errors"])
    return report
