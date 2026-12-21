"""Agent 80: pure-logic cinema framing + creative libraries (stdlib only).

No rendering, no shell, no paths: asset_id only at the AI-tool layer (spec.json).
Geometry/registry logic is testable; pixel rendering remains to integrate
in FilmCraft/EffectCraft and is NOT claimed proven here.
"""
from fractions import Fraction
import math

CINEMATIC_RATIOS = {
    "1.33:1": Fraction(4,3), "1.66:1": Fraction(166,100), "1.78:1": Fraction(16,9),
    "1.85:1": Fraction(185,100), "2.00:1": Fraction(2,1), "2.20:1": Fraction(220,100),
    "2.35:1": Fraction(235,100), "2.39:1": Fraction(239,100), "2.55:1": Fraction(255,100),
    "2.76:1": Fraction(276,100), "9:16": Fraction(9,16), "1:1": Fraction(1,1),
}
ANAMORPHIC_SQUEEZES = (1.25, 1.33, 1.5, 1.6, 1.8, 2.0)
# Generic, original profile descriptors (no brand LUTs / no third-party data).
CAMERA_PROFILES = {
    "quantum_cine_log": {"log_curve": "log", "gamut": "rec2020", "white_balance_k": 5600, "grain": 0.0},
    "quantum_cine709": {"log_curve": "rec709", "gamut": "rec709", "white_balance_k": 5600, "grain": 0.0},
    "quantum_film_35mm": {"log_curve": "filmic", "gamut": "rec709", "white_balance_k": 3200, "grain": 0.35},
    "quantum_film_16mm": {"log_curve": "filmic", "gamut": "rec709", "white_balance_k": 3200, "grain": 0.6},
}
LIBRARY_KINDS = ("title", "transition", "filter", "lut")

def _pos_int(v, name):
    if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
        raise ValueError(f"{name} must be a positive int")
    return v

def ratio_value(ratio):
    if isinstance(ratio, str):
        if ratio not in CINEMATIC_RATIOS: raise ValueError(f"unknown ratio {ratio!r}")
        return CINEMATIC_RATIOS[ratio]
    if isinstance(ratio, (int, float)) and not isinstance(ratio, bool) and ratio > 0:
        return Fraction(ratio).limit_denominator(10000)
    raise ValueError("ratio must be a known label or positive number")

def film_borders(width, height, ratio, *, even=True):
    """Letterbox/pillarbox bars to fit `ratio` inside width x height (no crop)."""
    _pos_int(width, "width"); _pos_int(height, "height")
    r = ratio_value(ratio); src = Fraction(width, height)
    if src > r:  # too wide -> pillarbox
        content_w = int(height * r); content_h = height
    else:
        content_w = width; content_h = int(width / r)
    if even:
        content_w -= content_w % 2; content_h -= content_h % 2
    if content_w <= 0 or content_h <= 0: raise ValueError("frame too small for ratio")
    left = (width - content_w) // 2; top = (height - content_h) // 2
    return {"content": {"x": left, "y": top, "width": content_w, "height": content_h},
            "bars": {"left": left, "right": width - content_w - left,
                     "top": top, "bottom": height - content_h - top},
            "ratio": float(r)}

def desqueeze(width, height, squeeze):
    """Desanamorphose: stored width x squeeze = display width (height unchanged)."""
    _pos_int(width, "width"); _pos_int(height, "height")
    if squeeze not in ANAMORPHIC_SQUEEZES and not (isinstance(squeeze,(int,float)) and 1.0 < squeeze <= 3.0):
        raise ValueError("squeeze must be in (1, 3]")
    display_w = round(width * squeeze); display_w -= display_w % 2
    return {"stored": {"width": width, "height": height},
            "display": {"width": display_w, "height": height},
            "squeeze": float(squeeze), "display_ratio": display_w / height}

def squeeze_for_display(stored_w, stored_h, target_ratio):
    _pos_int(stored_w, "stored_w"); _pos_int(stored_h, "stored_h")
    return float(ratio_value(target_ratio) / Fraction(stored_w, stored_h))

_CAMERA_FIELDS = {"make": str, "model": str, "lens": str, "iso": int,
                  "shutter_angle": (int, float), "white_balance_k": int,
                  "focal_length_mm": (int, float), "timecode": str, "reel": str}
def normalize_camera_metadata(meta):
    """Validate/normalize camera metadata dict; unknown keys rejected (no free-form)."""
    if not isinstance(meta, dict): raise ValueError("meta must be a dict")
    out = {}
    for k, v in meta.items():
        if k not in _CAMERA_FIELDS: raise ValueError(f"unknown camera field {k!r}")
        types = _CAMERA_FIELDS[k]
        if isinstance(v, bool) or not isinstance(v, types): raise ValueError(f"bad type for {k}")
        if k == "iso" and not (25 <= v <= 409600): raise ValueError("iso out of range")
        if k == "white_balance_k" and not (1000 <= v <= 20000): raise ValueError("white_balance_k out of range")
        if k == "shutter_angle" and not (0 < v <= 360): raise ValueError("shutter_angle out of range")
        out[k] = v.strip() if isinstance(v, str) else v
    return out

def camera_profile(name):
    if name not in CAMERA_PROFILES: raise ValueError(f"unknown camera profile {name!r}")
    return dict(CAMERA_PROFILES[name])

class CreativeLibrary:
    """Registry for title/transition/filter/LUT entries (asset_id only, no paths)."""
    def __init__(self):
        self._entries = {}
    def add(self, kind, entry_id, name, *, asset_id=None, tags=()):
        if kind not in LIBRARY_KINDS: raise ValueError(f"unknown kind {kind!r}")
        if not entry_id or not isinstance(entry_id, str): raise ValueError("entry_id required")
        if asset_id is not None and (not isinstance(asset_id, str) or "/" in asset_id or "\\" in asset_id):
            raise ValueError("asset_id must be an opaque id, not a path")
        key = (kind, entry_id)
        if key in self._entries: raise ValueError(f"duplicate {kind} {entry_id!r}")
        e = {"kind": kind, "id": entry_id, "name": str(name), "asset_id": asset_id,
             "tags": sorted({str(t).lower() for t in tags})}
        self._entries[key] = e; return dict(e)
    def search(self, kind=None, query=""):
        q = query.lower()
        return [dict(e) for (k, _), e in sorted(self._entries.items())
                if (kind is None or k == kind) and (q in e["name"].lower() or q in e["id"].lower()
                or any(q in t for t in e["tags"]))]
    def counts(self):
        c = {k: 0 for k in LIBRARY_KINDS}
        for k, _ in self._entries: c[k] += 1
        return c
