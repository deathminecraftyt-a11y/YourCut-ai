"""SRT / ASS aller-retour du contrat captions burn-in (simulation).

Sans perte, précisément :

- **ASS** : piste mot à mot (``\\k`` centisecondes), style complet,
  langue/direction (commentaires ``; YourCut-*`` du fichier) — le
  fichier seul suffit à reconstruire piste + style à l'identique.
  Karaoké libass : ``PrimaryColour`` = mot chanté/actif
  (``highlight_color``), ``SecondaryColour`` = mot à venir
  (``text_color``), plaque opaque-box = ``BackColour``.
- **SRT karaoké** (défaut) : balises ``{\\kNN}`` par mot, timings et
  texte exacts ; la langue n'existe pas en SRT, elle est fournie au
  parseur (signalé ``language_not_carried_by_srt``), le style non plus
  (``style_not_carried_by_srt``).
- **SRT plain** (``preserve_words=False``) : lisible partout mais
  **perte déclarée** des timings mot à mot
  (``word_timings_dropped``) — jamais silencieux.

Le parseur est strict : indices, sommes de durées, sections et
PlayRes vérifiés ; toute incohérence = refus codé, pas de réparation.
"""
from __future__ import annotations

import re

from .contract import (FRAME_H, FRAME_W, SCHEMA, ContractError,
                       direction_for, require_valid_style,
                       require_valid_track)

_SRT_TIME = re.compile(
    r"^(\d{2,}):(\d{2}):(\d{2}),(\d{3}) --> (\d{2,}):(\d{2}):(\d{2}),(\d{3})$")
_ASS_TIME = re.compile(r"^(\d+):(\d{2}):(\d{2})\.(\d{2})$")
_K_TAG = re.compile(r"\{\\k(\d+)\}([^{}]*)")
_ASS_COLOR = re.compile(r"^&H([0-9A-Fa-f]{8})$")


def _srt_ts(ms: int) -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{milli:03d}"


def _ass_ts(ms: int) -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, centi = divmod(rem, 1000)
    return f"{h}:{m:02d}:{s:02d}.{centi // 10:02d}"


def _parse_ass_ts(value: str) -> int:
    m = _ASS_TIME.match(value.strip())
    if not m:
        raise ContractError("ass_time_invalid", "timestamp ASS invalide")
    h, mi, s, c = (int(g) for g in m.groups())
    if mi > 59 or s > 59:
        raise ContractError("ass_time_invalid", "timestamp ASS invalide")
    return ((h * 60 + mi) * 60 + s) * 1000 + c * 10


def _karaoke_text(cue) -> str:
    parts = []
    for i, w in enumerate(cue["words"]):
        cs = (w["end_ms"] - w["start_ms"]) // 10
        sep = " " if i < len(cue["words"]) - 1 else ""
        parts.append(f"{{\\k{cs}}}{w['text']}{sep}")
    return "".join(parts)


def _parse_karaoke(text: str, cue_start: int, cue_end: int):
    """-> liste de mots ou None si texte plain (sans balises)."""
    if "{\\k" not in text:
        if "{" in text or "}" in text:
            raise ContractError("karaoke_tag_malformed", "balise mal formée")
        return None
    words, pos, cursor = [], 0, cue_start
    for m in _K_TAG.finditer(text):
        if m.start() != pos:
            raise ContractError("karaoke_tag_malformed", "texte hors balise")
        pos = m.end()
        token = m.group(2)
        stripped = token.strip()
        if not stripped or " " in stripped:
            raise ContractError("karaoke_word_invalid", "mot karaoké invalide")
        dur = int(m.group(1)) * 10
        words.append({"text": stripped, "start_ms": cursor,
                      "end_ms": cursor + dur})
        cursor += dur
    if pos != len(text) or not words:
        raise ContractError("karaoke_tag_malformed", "balise mal formée")
    if cursor != cue_end:
        raise ContractError("karaoke_duration_mismatch",
                            "somme des durées mot != durée du cue")
    return words


# --- SRT ---------------------------------------------------------------------

def export_srt(track, preserve_words: bool = True) -> dict:
    require_valid_track(track)
    blocks = []
    for i, cue in enumerate(track["cues"], 1):
        text = _karaoke_text(cue) if preserve_words else \
            " ".join(w["text"] for w in cue["words"])
        blocks.append(f"{i}\n{_srt_ts(cue['start_ms'])} --> "
                      f"{_srt_ts(cue['end_ms'])}\n{text}\n")
    flags = ["language_not_carried_by_srt", "style_not_carried_by_srt"]
    if not preserve_words:
        flags.append("word_timings_dropped")
    return {"content": "\n".join(blocks), "flags": sorted(flags)}


def parse_srt(content: str, language: str) -> dict:
    """-> {track, flags}. SRT plain : cues sans mots + flag de perte."""
    if not isinstance(content, str) or not content.strip():
        raise ContractError("srt_empty", "SRT vide")
    blocks = re.split(r"\n\s*\n", content.lstrip("\ufeff").strip().replace("\r\n", "\n"))
    cues, plain = [], False
    for i, block in enumerate(blocks, 1):
        lines = block.split("\n")
        if len(lines) != 3 or lines[0].strip() != str(i):
            raise ContractError("srt_block_malformed", "bloc SRT mal formé")
        m = _SRT_TIME.match(lines[1].strip())
        if not m:
            raise ContractError("srt_time_invalid", "timestamp SRT invalide")
        g = [int(x) for x in m.groups()]
        if g[1] > 59 or g[2] > 59 or g[5] > 59 or g[6] > 59:
            raise ContractError("srt_time_invalid", "timestamp SRT invalide")
        start = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        end = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        words = _parse_karaoke(lines[2].strip(), start, end)
        if words is None:
            plain = True
            cues.append({"start_ms": start, "end_ms": end,
                         "text": lines[2].strip(), "words": None})
        else:
            cues.append({"start_ms": start, "end_ms": end, "words": words})
    flags = ["language_supplied_by_caller", "style_not_carried_by_srt"]
    if plain:
        flags.append("word_timings_absent")
        return {"track": None, "cues": cues, "flags": sorted(flags)}
    track = {"schema": SCHEMA, "language": language,
             "direction": direction_for(language),
             "frame": {"width": FRAME_W, "height": FRAME_H}, "cues": cues}
    require_valid_track(track)
    return {"track": track, "flags": sorted(flags)}


# --- ASS ---------------------------------------------------------------------

def _ass_color(hex_color: str, alpha_pct: int = 100) -> str:
    r, g, b = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    alpha = round((100 - alpha_pct) * 255 / 100)
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _parse_ass_color(value: str):
    m = _ASS_COLOR.match(value.strip())
    if not m:
        raise ContractError("ass_color_invalid", "couleur ASS invalide")
    a, b, g, r = (m.group(1)[i:i + 2] for i in (0, 2, 4, 6))
    alpha_pct = 100 - round(int(a, 16) * 100 / 255)
    return f"#{r}{g}{b}".upper(), alpha_pct


_STYLE_FORMAT = ("Format: Name, Fontname, Fontsize, PrimaryColour, "
                 "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
                 "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
                 "BorderStyle, Outline, Shadow, Alignment, MarginL, "
                 "MarginR, MarginV, Encoding")
_EVENT_FORMAT = ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
                 "MarginV, Effect, Text")


def export_ass(track, style) -> dict:
    require_valid_style(style)
    require_valid_track(track, style)
    lines = [
        "[Script Info]",
        f"; YourCut-Schema: {SCHEMA}",
        f"; YourCut-Language: {track['language']}",
        f"; YourCut-Direction: {track['direction']}",
        f"; YourCut-Uppercase: {str(style['uppercase']).lower()}",
        f"; YourCut-Pop-Peak: {style['pop_peak']}",
        "ScriptType: v4.00+",
        f"PlayResX: {FRAME_W}",
        f"PlayResY: {FRAME_H}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        _STYLE_FORMAT,
        "Style: QuantumCaptions,{fam},{size},{prim},{sec},{outl},{back},"
        "{bold},0,0,0,100,100,0,0,3,{outline},0,2,{ml},{mr},{mv},1".format(
            fam=style["font_family"], size=style["font_size_px"],
            prim=_ass_color(style["highlight_color"]),
            sec=_ass_color(style["text_color"]),
            outl=_ass_color(style["outline_color"]),
            back=_ass_color(style["plate_color"], style["plate_alpha_pct"]),
            bold=-1 if style["bold"] else 0,
            outline=style["outline_px"], ml=style["margin_l_px"],
            mr=style["margin_r_px"], mv=style["margin_v_px"]),
        "",
        "[Events]",
        _EVENT_FORMAT,
    ]
    for cue in track["cues"]:
        lines.append(
            f"Dialogue: 0,{_ass_ts(cue['start_ms'])},{_ass_ts(cue['end_ms'])},"
            f"QuantumCaptions,,0,0,0,,{_karaoke_text(cue)}")
    return {"content": "\n".join(lines) + "\n", "flags": []}


def parse_ass(content: str) -> dict:
    """-> {track, style, flags} reconstruits du seul fichier."""
    if not isinstance(content, str) or not content.strip():
        raise ContractError("ass_empty", "ASS vide")
    meta, style_line, dialogues = {}, None, []
    section = None
    for raw in content.lstrip("\ufeff").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("; YourCut-"):
            key, _, value = line[len("; YourCut-"):].partition(":")
            meta[key.strip()] = value.strip()
        elif line.startswith("[") and line.endswith("]"):
            section = line
        elif line.startswith("PlayResX:") or line.startswith("PlayResY:"):
            meta[line.split(":")[0]] = line.split(":")[1].strip()
        elif section == "[V4+ Styles]" and line.startswith("Style:"):
            if style_line is not None:
                raise ContractError("ass_multiple_styles",
                                    "un seul style dans le contrat")
            style_line = line[len("Style:"):].strip()
        elif section == "[Events]" and line.startswith("Dialogue:"):
            dialogues.append(line[len("Dialogue:"):].strip())
    if meta.get("Schema") != SCHEMA:
        raise ContractError("ass_schema_missing", "schéma YourCut absent")
    if meta.get("PlayResX") != str(FRAME_W) or \
            meta.get("PlayResY") != str(FRAME_H):
        raise ContractError("ass_playres_not_shorts",
                            "PlayRes != 1080x1920")
    language = meta.get("Language", "")
    if meta.get("Direction") != direction_for(language or "fr"):
        raise ContractError("ass_direction_mismatch", "direction incohérente")
    if style_line is None or not dialogues:
        raise ContractError("ass_incomplete", "style ou dialogues absents")
    fields = [f.strip() for f in style_line.split(",")]
    if len(fields) != 23 or fields[0] != "QuantumCaptions":
        raise ContractError("ass_style_malformed", "ligne Style mal formée")
    try:
        highlight, _ = _parse_ass_color(fields[3])
        text_color, _ = _parse_ass_color(fields[4])
        outline_color, _ = _parse_ass_color(fields[5])
        plate_color, plate_alpha = _parse_ass_color(fields[6])
        style = {
            "font_family": fields[1],
            "font_size_px": int(fields[2]),
            "bold": fields[7] == "-1",
            "uppercase": meta.get("Uppercase") == "true",
            "text_color": text_color,
            "highlight_color": highlight,
            "plate_color": plate_color,
            "plate_alpha_pct": plate_alpha,
            "outline_color": outline_color,
            "outline_px": int(fields[16]),
            "margin_l_px": int(fields[19]),
            "margin_r_px": int(fields[20]),
            "margin_v_px": int(fields[21]),
            "pop_peak": float(meta.get("Pop-Peak", "nan")),
        }
        if fields[15] != "3" or fields[18] != "2":
            raise ContractError("ass_style_malformed",
                                "BorderStyle/Alignment hors contrat")
    except ValueError:
        raise ContractError("ass_style_malformed", "ligne Style mal formée")
    require_valid_style(style)
    cues = []
    for d in dialogues:
        parts = d.split(",", 9)
        if len(parts) != 10 or parts[3].strip() != "QuantumCaptions":
            raise ContractError("ass_dialogue_malformed", "Dialogue mal formé")
        start, end = _parse_ass_ts(parts[1]), _parse_ass_ts(parts[2])
        words = _parse_karaoke(parts[9].strip(), start, end)
        if words is None:
            raise ContractError("ass_word_timings_absent",
                                "Dialogue sans karaoké mot à mot")
        cues.append({"start_ms": start, "end_ms": end, "words": words})
    track = {"schema": SCHEMA, "language": language,
             "direction": meta["Direction"],
             "frame": {"width": FRAME_W, "height": FRAME_H}, "cues": cues}
    require_valid_track(track, style)
    return {"track": track, "style": style, "flags": []}
