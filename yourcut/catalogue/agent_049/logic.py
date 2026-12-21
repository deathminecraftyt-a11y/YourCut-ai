"""Agent 49 pure logic (stdlib): safe-area clamp, spellcheck, colour params.
No shell, no network, no secrets; asset_id only at tool layer (spec.json)."""
from __future__ import annotations
import re

def clamp_to_safe_area(box, safe):
    """box/safe: dicts x,y,w,h in 0..1. Return box moved/shrunk inside safe."""
    for d in (box, safe):
        if set(d) != {"x","y","w","h"} or any(not isinstance(v,(int,float)) or isinstance(v,bool) for v in d.values()):
            raise ValueError("box/safe need numeric x,y,w,h")
        if d["w"] <= 0 or d["h"] <= 0:
            raise ValueError("w/h must be > 0")
    w, h = min(box["w"], safe["w"]), min(box["h"], safe["h"])
    x = min(max(box["x"], safe["x"]), safe["x"] + safe["w"] - w)
    y = min(max(box["y"], safe["y"]), safe["y"] + safe["h"] - h)
    return {"x": round(x,6), "y": round(y,6), "w": round(w,6), "h": round(h,6),
            "changed": (x,y,w,h) != (box["x"],box["y"],box["w"],box["h"])}

def _lev(a, b):
    prev = list(range(len(b)+1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j]+1, cur[j-1]+1, prev[j-1]+(ca != cb)))
        prev = cur
    return prev[-1]

def spellcheck(text, dictionary, max_suggestions=3):
    """Flag words absent from caller-supplied dictionary (no bundled wordlist claim)."""
    vocab = {w.lower() for w in dictionary}
    out = []
    for m in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿ']+", text):
        word = m.group(0)
        if word.lower() in vocab or len(word) < 2:
            continue
        sugg = sorted(vocab, key=lambda v: (_lev(word.lower(), v), v))[:max_suggestions]
        sugg = [s for s in sugg if _lev(word.lower(), s) <= 2]
        out.append({"word": word, "start": m.start(), "end": m.end(), "suggestions": sugg})
    return out

RANGES = {"temperature": (-100,100), "tint": (-100,100), "exposure": (-5,5),
          "contrast": (-100,100), "brightness": (-100,100), "whites": (-100,100), "blacks": (-100,100)}

def validate_colour_params(params):
    unknown = set(params) - set(RANGES)
    if unknown:
        raise ValueError(f"unknown colour params: {sorted(unknown)}")
    out = {}
    for k, v in params.items():
        if not isinstance(v,(int,float)) or isinstance(v,bool):
            raise ValueError(f"{k} must be numeric")
        lo, hi = RANGES[k]
        out[k] = max(lo, min(hi, float(v)))
    return out

def auto_colour_suggestion(mean_rgb, target=0.5):
    """Heuristic suggestion only (approval required): exposure from luma,
    temperature from R-B imbalance. mean_rgb in 0..1."""
    if len(mean_rgb) != 3 or any(not 0 <= v <= 1 for v in mean_rgb):
        raise ValueError("mean_rgb must be 3 values in 0..1")
    r, g, b = mean_rgb
    luma = 0.2126*r + 0.7152*g + 0.0722*b
    exposure = 0.0 if luma <= 0 else max(-2.0, min(2.0, (target-luma)*2.0))
    temperature = max(-50.0, min(50.0, (b-r)*100.0))
    return validate_colour_params({"exposure": round(exposure,3), "temperature": round(temperature,3)})
