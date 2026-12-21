"""Agent 66 — pure stdlib logic for subtitle presentation (ids 573-580).

No rendering, no shell, no network: transforms timed words/cues into typed
presentation plans an IA tool can propose and a renderer (FilmCraft/FFmpeg
separate engine) can execute after approval. asset_id/caption_id only.
"""
from __future__ import annotations
import re
from dataclasses import dataclass

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SENT_END = (".", "!", "?", "…")

def _check_word(w):
    if not isinstance(w.get("word"), str) or not w["word"].strip():
        raise ValueError("word: texte requis")
    if not (0 <= w["start_ms"] < w["end_ms"]):
        raise ValueError("word: 0 <= start_ms < end_ms requis")

def validate_color(c: str) -> str:
    if not isinstance(c, str) or not _HEX.match(c):
        raise ValueError(f"couleur hex #RRGGBB requise: {c!r}")
    return c.upper()

def manual_translation(cues, translations: dict):
    """573: apply human-provided translated text by caption_id, keep timings."""
    out = []
    for cue in cues:
        cid = cue["caption_id"]
        if cid in translations:
            text = translations[cid]
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"traduction vide pour {cid}")
            out.append({**cue, "text": text.strip(), "translated_manually": True})
        else:
            out.append({**cue, "translated_manually": False})
    unknown = set(translations) - {c["caption_id"] for c in cues}
    if unknown:
        raise ValueError(f"caption_id inconnus: {sorted(unknown)}")
    return out

def word_by_word(words):
    """574: one cue per word."""
    cues = []
    for i, w in enumerate(words):
        _check_word(w)
        cues.append({"caption_id": f"w{i+1}", "text": w["word"].strip(),
                     "start_ms": w["start_ms"], "end_ms": w["end_ms"], "mode": "word"})
    return cues

def by_phrase(words, max_words=12):
    """575: group until sentence end / max_words, never across a >600ms pause."""
    if max_words < 1: raise ValueError("max_words >= 1")
    cues, group = [], []
    def flush():
        if group:
            cues.append({"caption_id": f"p{len(cues)+1}",
                         "text": " ".join(w["word"].strip() for w in group),
                         "start_ms": group[0]["start_ms"], "end_ms": group[-1]["end_ms"],
                         "mode": "phrase"})
            group.clear()
    for w in words:
        _check_word(w)
        if group and w["start_ms"] - group[-1]["end_ms"] > 600:
            flush()
        group.append(w)
        if w["word"].strip().endswith(_SENT_END) or len(group) >= max_words:
            flush()
    flush()
    return cues

def dynamic_plan(cue, words, base_color="#FFFFFF", highlight_color="#3B82F6"):
    """576+578: per-word highlight windows inside a cue (dynamic captions)."""
    base, hl = validate_color(base_color), validate_color(highlight_color)
    spans = []
    for w in words:
        _check_word(w)
        if w["start_ms"] < cue["start_ms"] or w["end_ms"] > cue["end_ms"]:
            raise ValueError("mot hors de la fenêtre du cue")
        spans.append({"word": w["word"].strip(), "start_ms": w["start_ms"],
                      "end_ms": w["end_ms"], "color": base,
                      "highlight_color": hl, "highlighted_during": [w["start_ms"], w["end_ms"]]})
    return {"caption_id": cue["caption_id"], "mode": "dynamic", "spans": spans}

def animated_plan(cue, animation="pop", fps=30):
    """577: typed keyframes (pop/fade/slide_up), renderer executes them."""
    if animation not in ("pop", "fade", "slide_up"):
        raise ValueError("animation: pop|fade|slide_up")
    if not (1 <= fps <= 120): raise ValueError("fps 1..120")
    dur = cue["end_ms"] - cue["start_ms"]
    if dur <= 0: raise ValueError("cue vide")
    frames = max(1, round(min(150, dur // 3) * fps / 1000))
    keys = {"pop": [{"frame": 0, "scale": 0.92, "opacity": 0.0},
                    {"frame": frames, "scale": 1.06, "opacity": 1.0},
                    {"frame": frames + 2, "scale": 1.0, "opacity": 1.0}],
            "fade": [{"frame": 0, "opacity": 0.0}, {"frame": frames, "opacity": 1.0}],
            "slide_up": [{"frame": 0, "dy_pct": 4.0, "opacity": 0.0},
                         {"frame": frames, "dy_pct": 0.0, "opacity": 1.0}]}[animation]
    return {"caption_id": cue["caption_id"], "animation": animation, "fps": fps, "keyframes": keys}

def karaoke_plan(cue, words, sung_color="#3B82F6", unsung_color="#FFFFFF"):
    """579: progressive fill fraction per word (0 before, 1 after, linear during)."""
    sung, unsung = validate_color(sung_color), validate_color(unsung_color)
    spans = []
    for w in words:
        _check_word(w)
        spans.append({"word": w["word"].strip(), "start_ms": w["start_ms"], "end_ms": w["end_ms"],
                      "fill": {"from": 0.0, "to": 1.0, "start_ms": w["start_ms"], "end_ms": w["end_ms"]},
                      "sung_color": sung, "unsung_color": unsung})
    return {"caption_id": cue["caption_id"], "mode": "karaoke", "spans": spans}

def color_style(base="#FFFFFF", outline="#000000", highlight="#3B82F6", background=None):
    """580: validated colour style block (no free-form CSS)."""
    style = {"color": validate_color(base), "outline": validate_color(outline),
             "key_word_color": validate_color(highlight)}
    if background is not None:
        style["background"] = validate_color(background)
    return style
