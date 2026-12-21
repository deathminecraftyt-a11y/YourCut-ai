"""Contrat pur « captions burn-in » (simulation) — YourCut AI by Quantum.

Aucune I/O, aucun chemin, aucun moteur : ce module valide une piste de
captions **mot à mot** (sortie normalisée type faster-whisper), la zone
sûre Shorts 1080×1920, et un style Quantum dont le contraste est
**mesuré** (WCAG, pire cas de fond vidéo noir/blanc). Les formats
SRT/ASS vivent dans ``formats.py``, le job idempotent à aperçu
obligatoire dans ``jobs.py``.

Décisions de contrat (documentées dans
``docs/catalogue/captions-burnin-sim.md``) :

- temps en millisecondes entières **multiples de 10 ms** : l'ASS ne
  porte que des centisecondes, la quantification explicite est ce qui
  rend l'aller-retour SRT/ASS sans perte ;
- mots d'un même cue **contigus** (``end == start`` suivant) : un trou
  est une frontière de cue ; le normaliseur amont étend la fin de mot ;
- début/fin de cue == début du premier mot / fin du dernier mot ;
- aucun caractère de contrôle, d'accolade, d'antislash ni ``-->`` dans
  un mot : pas d'injection de balise ASS/SRT possible ;
- le texte est déjà dans la casse affichée (pas de transformation
  silencieuse, qui casserait l'aller-retour).
"""
from __future__ import annotations

import math
import re
import unicodedata

SCHEMA = "yourcut.captions-burnin-sim/1"

FRAME_W, FRAME_H = 1080, 1920          # Shorts vertical, seul format du sim
TIME_QUANTUM_MS = 10                   # résolution ASS (centiseconde)
MAX_CUES = 600
MAX_WORDS_PER_CUE = 4
MAX_WORD_CHARS = 32
MAX_CUE_CHARS = 48
MAX_CUE_MS = 4_000
MIN_WORD_MS = 80                       # en dessous : illisible au pop
MAX_TRACK_END_MS = 180_000             # Shorts ≤ 3 min
LONG_FOR_SHORTS_MS = 60_000            # au-delà : signalé, pas refusé
MAX_CPS = 21.0                         # caractères/seconde : signalé

# Zone sûre Shorts (alignée P0 captions/voix + skill captions).
SAFE_TOP_PX = math.ceil(0.08 * FRAME_H)        # haut ≥ 8 %  -> 154
SAFE_BOTTOM_PX = int(0.75 * FRAME_H)           # bas ≤ 75 %  -> 1440
SAFE_SIDE_PX = math.ceil(0.16 * FRAME_W)       # côtés ≥ 16 % -> 173
MAX_INK_PX = int(0.68 * FRAME_W)               # encre ≤ 68 % -> 734
FONT_MIN_PX, FONT_MAX_PX = 44, 64              # 3,2 % de 1920 ≈ 61
POP_PEAK_MAX = 1.10
CONTRAST_MIN = 4.5                             # WCAG AA texte

RTL_LANGUAGES = {"ar", "ckb", "dv", "fa", "he", "ps", "sd", "ur", "yi"}
_LANGUAGE = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_FORBIDDEN_WORD = re.compile(r"[\s{}\\\x00-\x1f\x7f]")
_RTL_SCRIPT = re.compile(r"[\u0590-\u05ff\u0600-\u06ff\u0750-\u077f"
                         r"\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
_LATIN_SCRIPT = re.compile(r"[A-Za-z\u00c0-\u024f]")

_TRACK_FIELDS = {"schema", "language", "direction", "frame", "cues"}
_CUE_FIELDS = {"start_ms", "end_ms", "words"}
_WORD_FIELDS = {"text", "start_ms", "end_ms"}
_STYLE_FIELDS = {
    "font_family", "font_size_px", "bold", "uppercase", "text_color",
    "highlight_color", "plate_color", "plate_alpha_pct", "outline_color",
    "outline_px", "margin_l_px", "margin_r_px", "margin_v_px", "pop_peak",
}

DEFAULT_STYLE = {
    "font_family": "Inter",
    "font_size_px": 61,
    "bold": True,
    "uppercase": True,
    "text_color": "#FFFFFF",
    "highlight_color": "#DBEAFE",   # bleu Quantum très clair (mot actif)
    "plate_color": "#1D4ED8",       # bleu royal Quantum
    "plate_alpha_pct": 92,
    "outline_color": "#0B1F4B",
    "outline_px": 3,
    "margin_l_px": SAFE_SIDE_PX,
    "margin_r_px": SAFE_SIDE_PX,
    "margin_v_px": 500,             # bas du texte à 1420 px ≤ 1440
    "pop_peak": 1.06,
}


class ContractError(ValueError):
    """Refus bloquant. ``code`` stable, jamais d'écho du texte fautif."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def direction_for(language: str) -> str:
    return "rtl" if language.split("-")[0] in RTL_LANGUAGES else "ltr"


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_track(track, style=None) -> dict:
    """Rapport {ok, errors[], flags[], stats} — collecte, ne lève pas.

    ``errors`` = refus (fail-closed au job) ; ``flags`` = signalements
    explicites (RTL, CPS, casse…) jamais silencieux.
    """
    errors, flags = [], []

    def err(code, cue=None, word=None):
        e = {"code": code}
        if cue is not None:
            e["cue_index"] = cue
        if word is not None:
            e["word_index"] = word
        errors.append(e)

    if not isinstance(track, dict):
        return {"ok": False, "errors": [{"code": "track_not_object"}],
                "flags": [], "stats": {}}
    if set(track) - _TRACK_FIELDS:
        err("unknown_field")
    if track.get("schema") != SCHEMA:
        err("schema_mismatch")
    language = track.get("language")
    if not isinstance(language, str) or not _LANGUAGE.match(language):
        err("language_invalid")
        language = None
    direction = direction_for(language) if language else None
    if language and track.get("direction") != direction:
        err("direction_mismatch_or_missing")
    if direction == "rtl":
        flags += ["rtl_language", "rtl_requires_bidi_shaping",
                  "ass_rtl_rendering_unverified"]
    frame = track.get("frame")
    if frame != {"width": FRAME_W, "height": FRAME_H}:
        err("frame_not_shorts_1080x1920")

    cues = track.get("cues")
    if not isinstance(cues, list) or not cues:
        err("cues_missing")
        cues = []
    if len(cues) > MAX_CUES:
        err("too_many_cues")

    total_words, prev_cue_end, max_cps = 0, None, 0.0
    for ci, cue in enumerate(cues):
        if not isinstance(cue, dict) or set(cue) - _CUE_FIELDS:
            err("cue_malformed", ci)
            continue
        start, end, words = cue.get("start_ms"), cue.get("end_ms"), cue.get("words")
        if not (_is_int(start) and _is_int(end)):
            err("cue_time_not_int_ms", ci)
            continue
        if start % TIME_QUANTUM_MS or end % TIME_QUANTUM_MS:
            err("time_not_quantized_10ms", ci)
        if start < 0 or end <= start:
            err("cue_time_not_positive", ci)
        if end - start > MAX_CUE_MS:
            err("cue_too_long", ci)
        if prev_cue_end is not None and start < prev_cue_end:
            err("cue_overlap_or_unordered", ci)
        prev_cue_end = max(prev_cue_end or 0, end)
        if not isinstance(words, list) or not words:
            err("cue_words_missing", ci)
            continue
        if len(words) > MAX_WORDS_PER_CUE:
            err("too_many_words_per_cue", ci)
        texts, prev_word_end = [], None
        for wi, word in enumerate(words):
            if not isinstance(word, dict) or set(word) - _WORD_FIELDS:
                err("word_malformed", ci, wi)
                continue
            text, ws, we = word.get("text"), word.get("start_ms"), word.get("end_ms")
            if not isinstance(text, str) or not text or text != text.strip():
                err("word_text_empty", ci, wi)
                continue
            if len(text) > MAX_WORD_CHARS:
                err("word_too_long", ci, wi)
            if _FORBIDDEN_WORD.search(text) or "-->" in text:
                err("word_forbidden_chars", ci, wi)
            if text != unicodedata.normalize("NFC", text):
                err("word_text_not_nfc", ci, wi)
            texts.append(text)
            if not (_is_int(ws) and _is_int(we)):
                err("word_time_not_int_ms", ci, wi)
                continue
            if ws % TIME_QUANTUM_MS or we % TIME_QUANTUM_MS:
                err("time_not_quantized_10ms", ci, wi)
            if we <= ws:
                err("word_time_not_positive", ci, wi)
            elif we - ws < MIN_WORD_MS:
                err("word_too_short", ci, wi)
            if prev_word_end is not None:
                if ws < prev_word_end:
                    err("word_overlap_or_unordered", ci, wi)
                elif ws > prev_word_end:
                    err("word_gap_in_cue_split_cue", ci, wi)
            prev_word_end = we
            total_words += 1
        if words and isinstance(words[0], dict) and isinstance(words[-1], dict):
            if words[0].get("start_ms") != start or words[-1].get("end_ms") != end:
                err("cue_bounds_not_word_bounds", ci)
        joined = " ".join(texts)
        if len(joined) > MAX_CUE_CHARS:
            err("cue_text_too_long", ci)
        if end > start:
            cps = len(joined) / ((end - start) / 1000)
            max_cps = max(max_cps, cps)
            if cps > MAX_CPS:
                flags.append("high_cps")
        if _RTL_SCRIPT.search(joined) and _LATIN_SCRIPT.search(joined):
            flags.append("mixed_direction_text")
        elif _RTL_SCRIPT.search(joined) and direction == "ltr":
            flags.append("script_language_mismatch")
        elif direction == "rtl" and joined and not _RTL_SCRIPT.search(joined):
            flags.append("script_language_mismatch")
        if style and style.get("uppercase") and joined != joined.upper():
            flags.append("text_not_uppercase")
        if style and not errors:
            if not isinstance(style, dict) or set(style) != _STYLE_FIELDS:
                err("style_invalid_for_layout", ci)
            else:
                try:
                    layout_cue(joined, style)
                except ContractError as exc:
                    err(exc.code, ci)
    if cues and isinstance(cues[-1], dict) and _is_int(cues[-1].get("end_ms")):
        last_end = cues[-1]["end_ms"]
        if last_end > MAX_TRACK_END_MS:
            err("track_exceeds_shorts_180s")
        elif last_end > LONG_FOR_SHORTS_MS:
            flags.append("long_for_shorts_over_60s")
    flags = sorted(set(flags))
    return {
        "ok": not errors,
        "errors": errors,
        "flags": flags,
        "direction": direction,
        "stats": {"cues": len(cues), "words": total_words,
                  "max_cps": round(max_cps, 2)},
    }


def require_valid_track(track, style=None) -> dict:
    report = validate_track(track, style)
    if not report["ok"]:
        first = report["errors"][0]["code"]
        raise ContractError(first, f"piste refusée : {first} "
                            f"({len(report['errors'])} erreur(s))")
    return report


# --- Style Quantum + contraste mesuré ---------------------------------------

def _rgb(color: str):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _luminance(rgb) -> float:
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg_rgb) -> float:
    lf, lb = _luminance(_rgb(fg)), _luminance(bg_rgb)
    hi, lo = max(lf, lb), min(lf, lb)
    return (hi + 0.05) / (lo + 0.05)


def measured_contrast(style) -> dict:
    """Contraste texte/surlignage sur la plaque, pire cas fond vidéo
    noir et blanc (la plaque est translucide : on compose)."""
    plate, alpha = _rgb(style["plate_color"]), style["plate_alpha_pct"] / 100
    out = {}
    for name in ("text_color", "highlight_color"):
        ratios = {}
        for bg_name, bg in (("over_black", (0, 0, 0)),
                            ("over_white", (255, 255, 255))):
            comp = tuple(round(alpha * p + (1 - alpha) * q)
                         for p, q in zip(plate, bg))
            ratios[bg_name] = round(contrast_ratio(style[name], comp), 2)
        ratios["worst"] = min(ratios.values())
        out[name] = ratios
    out["min_required"] = CONTRAST_MIN
    out["ok"] = all(out[n]["worst"] >= CONTRAST_MIN
                    for n in ("text_color", "highlight_color"))
    return out


def validate_style(style) -> dict:
    """Rapport style : zone sûre (marges/taille) + contraste mesuré."""
    errors = []
    if not isinstance(style, dict) or set(style) != _STYLE_FIELDS:
        return {"ok": False, "errors": [{"code": "style_fields_mismatch"}],
                "contrast": None}
    fam = style["font_family"]
    if not isinstance(fam, str) or not fam or any(c in fam for c in ",\n\r{}"):
        errors.append({"code": "font_family_invalid"})
    for name in ("text_color", "highlight_color", "plate_color", "outline_color"):
        if not isinstance(style[name], str) or not _COLOR.match(style[name]) \
                or style[name] != style[name].upper():  # forme canonique
            errors.append({"code": "color_invalid", "field": name})
    if not _is_int(style["font_size_px"]) or not (
            FONT_MIN_PX <= style["font_size_px"] <= FONT_MAX_PX):
        errors.append({"code": "font_size_out_of_bounds"})
    if not _is_int(style["plate_alpha_pct"]) or not (
            50 <= style["plate_alpha_pct"] <= 100):
        errors.append({"code": "plate_alpha_out_of_bounds"})
    if not _is_int(style["outline_px"]) or not (0 <= style["outline_px"] <= 8):
        errors.append({"code": "outline_out_of_bounds"})
    for name in ("margin_l_px", "margin_r_px"):
        if not _is_int(style[name]) or style[name] < SAFE_SIDE_PX:
            errors.append({"code": "margin_side_below_safe_zone", "field": name})
    if _is_int(style["margin_l_px"]) and _is_int(style["margin_r_px"]) and \
            FRAME_W - style["margin_l_px"] - style["margin_r_px"] < 200:
        errors.append({"code": "margins_leave_no_room"})
    mv = style["margin_v_px"]
    if not _is_int(mv) or FRAME_H - mv > SAFE_BOTTOM_PX:
        errors.append({"code": "margin_v_below_safe_zone"})
    elif _is_int(style["font_size_px"]) and \
            FRAME_H - mv - round(style["font_size_px"] * 1.2) < SAFE_TOP_PX:
        errors.append({"code": "margin_v_above_safe_zone"})
    pop = style["pop_peak"]
    if isinstance(pop, bool) or not isinstance(pop, (int, float)) or \
            not (1.0 <= pop <= POP_PEAK_MAX):
        errors.append({"code": "pop_peak_out_of_bounds"})
    for name in ("bold", "uppercase"):
        if not isinstance(style[name], bool):
            errors.append({"code": "style_flag_not_bool", "field": name})
    contrast = None
    if not errors:
        contrast = measured_contrast(style)
        if not contrast["ok"]:
            errors.append({"code": "contrast_below_wcag_aa"})
    return {"ok": not errors, "errors": errors, "contrast": contrast}


def require_valid_style(style) -> dict:
    report = validate_style(style)
    if not report["ok"]:
        first = report["errors"][0]["code"]
        raise ContractError(first, f"style refusé : {first}")
    return report


# --- Géométrie zone sûre (estimation d'encre, métriques réelles = moteur) ---

_NARROW = set("iIlj.,'!|:;()[]")
_WIDE = set("MW@%")


def estimate_ink_px(text: str, style) -> float:
    """Largeur d'encre estimée au pic du pop, contour inclus.

    Heuristique par classe de caractère — les vraies métriques de
    police restent à prouver sur le rendu réel (non vérifié ici)."""
    em = 0.0
    for ch in text:
        if ch == " ":
            em += 0.32
        elif ch in _NARROW:
            em += 0.34
        elif ch in _WIDE:
            em += 0.94
        elif ch.isdigit():
            em += 0.62
        elif ch.isupper():
            em += 0.72
        else:
            em += 0.58
    width = em * style["font_size_px"] * (1.04 if style["bold"] else 1.0)
    return (width + 2 * style["outline_px"]) * style["pop_peak"]


def layout_cue(text: str, style) -> dict:
    """Boîte du cue centré ; refuse si elle sort de la zone sûre."""
    ink = estimate_ink_px(text, style)
    room = min(MAX_INK_PX,
               FRAME_W - style["margin_l_px"] - style["margin_r_px"])
    if ink > room:
        raise ContractError(
            "caption_too_wide_resplit",
            "caption trop large pour la zone sûre : re-découper, "
            "ne pas rapetisser sous le plancher de lisibilité")
    height = round(style["font_size_px"] * 1.2)
    bottom = FRAME_H - style["margin_v_px"]
    box = {"x_px": round((FRAME_W - ink) / 2), "y_px": bottom - height,
           "width_px": round(ink), "height_px": height,
           "bottom_px": bottom, "ink_estimate_px": round(ink, 1),
           "room_px": room}
    if box["x_px"] < SAFE_SIDE_PX or box["y_px"] < SAFE_TOP_PX or \
            bottom > SAFE_BOTTOM_PX:
        raise ContractError("caption_outside_safe_zone",
                            "boîte hors zone sûre Shorts")
    return box
