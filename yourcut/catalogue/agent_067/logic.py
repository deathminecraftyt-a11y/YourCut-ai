"""Agent 67 pure logic (stdlib): subtitle style/position/lines/limits/
duration/linguistic checks + SRT/VTT/ASS export. No shell, no paths:
callers pass cues and receive strings; asset_id handling stays in kernel."""
from __future__ import annotations
import re

FONTS = {"inter-bold", "inter-semibold", "arial-black", "system-sans"}
ANCHORS = {"top", "middle", "bottom"}

def validate_style(font_id, size_pct_height, color="#FFFFFF", outline="#000000"):
    if font_id not in FONTS:
        raise ValueError(f"font_id inconnu: {font_id!r} (catalogue fermé)")
    if not (1.0 <= float(size_pct_height) <= 10.0):
        raise ValueError("size_pct_height hors [1,10]")
    for c in (color, outline):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", c or ""):
            raise ValueError(f"couleur invalide: {c!r}")
    return {"font_id": font_id, "size_pct_height": float(size_pct_height),
            "color": color.upper(), "outline": outline.upper()}

def validate_position(anchor, x_pct=50.0, y_pct=71.5, safe=None):
    if anchor not in ANCHORS:
        raise ValueError(f"anchor invalide: {anchor!r}")
    if not (0 <= x_pct <= 100 and 0 <= y_pct <= 100):
        raise ValueError("position hors [0,100]%")
    s = safe or {"top": 8.0, "bottom": 75.0, "left": 5.0, "right": 84.0}
    warnings = []
    if y_pct < s["top"] or y_pct > s["bottom"]:
        warnings.append("y hors zone sûre verticale")
    if x_pct < s["left"] or x_pct > s["right"]:
        warnings.append("x hors zone sûre horizontale")
    return {"anchor": anchor, "x_pct": float(x_pct), "y_pct": float(y_pct),
            "safe": not warnings, "warnings": warnings}

def wrap_lines(text, max_chars_per_line=42, max_lines=2):
    if max_chars_per_line < 5 or max_lines < 1:
        raise ValueError("limites de lignes invalides")
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= max_chars_per_line or not cur:
            cur = cand
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return {"lines": lines, "overflow": len(lines) > max_lines,
            "long_words": [w for w in words if len(w) > max_chars_per_line]}

def check_char_limits(cues, max_chars_per_line=42, max_lines=2, max_total=84):
    out = []
    for c in cues:
        w = wrap_lines(c["text"], max_chars_per_line, max_lines)
        issues = []
        if w["overflow"]: issues.append("trop de lignes")
        if len(c["text"]) > max_total: issues.append("texte trop long")
        if w["long_words"]: issues.append(f"mots trop longs: {w['long_words']}")
        out.append({"id": c.get("id"), "chars": len(c["text"]),
                    "lines": w["lines"], "issues": issues})
    return out

def check_durations(cues, min_s=0.8, max_s=7.0, max_cps=20.0, min_gap_s=0.08):
    out, prev_end = [], None
    for c in cues:
        dur = c["end_s"] - c["start_s"]; issues = []
        if dur <= 0: issues.append("durée <= 0")
        elif dur < min_s: issues.append("trop court")
        elif dur > max_s: issues.append("trop long")
        cps = len(c["text"]) / dur if dur > 0 else float("inf")
        if cps > max_cps: issues.append(f"CPS {cps:.1f} > {max_cps}")
        if prev_end is not None and c["start_s"] - prev_end < min_gap_s:
            issues.append("chevauchement/écart insuffisant")
        prev_end = c["end_s"]
        out.append({"id": c.get("id"), "duration_s": round(dur, 3),
                    "cps": round(cps, 2) if dur > 0 else None, "issues": issues})
    return out

_GLUE_END = {"de", "à", "le", "la", "les", "et", "avec", "dans", "pour", "que"}

def linguistic_errors(cues, dictionary=None):
    """Heuristics only (no external engine): repeated word, glue ending,
    double space/punctuation, unbalanced quotes, unknown word if a
    dictionary (licensed, supplied by caller) is provided."""
    dic = {d.lower() for d in dictionary} if dictionary else None
    out = []
    for c in cues:
        text, issues = str(c["text"]), []
        toks = re.findall(r"[A-Za-zÀ-ÿ']+", text)
        low = [t.lower() for t in toks]
        for a, b in zip(low, low[1:]):
            if a == b: issues.append(f"mot répété: {a}")
        if low and low[-1] in _GLUE_END and not text.rstrip().endswith((".", "!", "?", ",")):
            issues.append(f"fin sur mot de liaison: {low[-1]}")
        if "  " in text: issues.append("double espace")
        if re.search(r"([.!?,;:])\1", text): issues.append("ponctuation doublée")
        if text.count('"') % 2: issues.append("guillemets non fermés")
        if dic:
            unk = sorted({t for t in low if t not in dic})
            if unk: issues.append(f"mots inconnus du dictionnaire: {unk}")
        out.append({"id": c.get("id"), "issues": issues})
    return out

def _ts(seconds, sep=",", centis=False):
    if seconds < 0: raise ValueError("temps négatif")
    total_ms = int(round(seconds * 1000))
    h, ms = divmod(total_ms, 3600000); m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    if centis:
        return f"{h}:{m:02d}:{s:02d}.{ms // 10:02d}"
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"

def _clean(text):
    text = re.sub(r"\{[^}]*\}", "", str(text))
    return " ".join(text.split()).replace("-->", "->")

def export_srt(cues):
    return "\n".join(f"{i}\n{_ts(c['start_s'])} --> {_ts(c['end_s'])}\n{_clean(c['text'])}\n"
                     for i, c in enumerate(cues, 1))

def export_vtt(cues, position=None):
    lines = ["WEBVTT\n"]
    for c in cues:
        settings = ""
        if position:
            settings = f" line:{position['y_pct']:.0f}% align:middle"
        lines.append(f"{_ts(c['start_s'], '.')} --> {_ts(c['end_s'], '.')}{settings}\n{_clean(c['text'])}\n")
    return "\n".join(lines)

def _ass_color(hex_color):
    r, g, b = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    return f"&H00{b}{g}{r}".upper()

def export_ass(cues, style=None, position=None, width=1080, height=1920):
    st = validate_style(**style) if style else validate_style("inter-bold", 3.2)
    pos = validate_position(**position) if position else validate_position("bottom")
    align = {"bottom": 2, "middle": 5, "top": 8}[pos["anchor"]]
    font_name = {"inter-bold": "Inter Bold", "inter-semibold": "Inter SemiBold",
                 "arial-black": "Arial Black", "system-sans": "Sans"}[st["font_id"]]
    size = max(1, int(round(height * st["size_pct_height"] / 100)))
    head = ("[Script Info]\nTitle: YourCut AI by Quantum\nScriptType: v4.00+\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, "
            "Bold, Outline, Alignment, MarginL, MarginR, MarginV\n"
            f"Style: Default,{font_name},{size},{_ass_color(st['color'])},"
            f"{_ass_color(st['outline'])},-1,2,{align},40,40,40\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    events = []
    for c in cues:
        text = _clean(c["text"]).replace(",", "\\,")
        events.append(f"Dialogue: 0,{_ts(c['start_s'], centis=True)},"
                      f"{_ts(c['end_s'], centis=True)},Default,,0,0,0,,{text}")
    return head + "\n".join(events) + "\n"
