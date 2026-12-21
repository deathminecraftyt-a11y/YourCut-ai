"""Pure-logic mask model (stdlib only) mirroring FilmCraft Mask/MaskMode semantics.

Reference semantics read in craft/filmcraft/crates/project/src/mask.rs:
keyframable path/feather/opacity/expansion, inverted flag, MaskMode combine
formulas, vertex-wise interpolation when vertex counts match, hold otherwise.
No rendering, no shell, asset_id only at the AI-tool layer (see spec.json).
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field

MODES = ("none","add","subtract","intersect","lighten","darken","difference")

def combine(mode: str, a: float, m: float) -> float:
    if mode not in MODES: raise ValueError(f"unknown mask mode: {mode}")
    a, m = _clamp01(a), _clamp01(m)
    return {"none": a, "add": a+m-a*m, "subtract": a*(1-m), "intersect": a*m,
            "lighten": max(a,m), "darken": min(a,m), "difference": a+m-2*a*m}[mode]

def _clamp01(v: float) -> float:
    if not math.isfinite(v): raise ValueError("non-finite coverage")
    return min(1.0, max(0.0, float(v)))

def feather_alpha(signed_distance: float, feather_px: float) -> float:
    """Coverage from signed distance to edge (positive = inside), feather centred on edge."""
    if feather_px < 0 or not math.isfinite(feather_px): raise ValueError("feather_px >= 0")
    if feather_px == 0: return 1.0 if signed_distance >= 0 else 0.0
    return _clamp01(0.5 + signed_distance / feather_px)

def apply_mask(coverage: float, opacity_pct: float = 100.0, inverted: bool = False) -> float:
    if not (0.0 <= opacity_pct <= 100.0): raise ValueError("opacity_pct in [0,100]")
    c = _clamp01(coverage)
    if inverted: c = 1.0 - c
    return c * opacity_pct / 100.0

def stack_coverages(coverages: list[tuple[str, float]]) -> float:
    """Combine multiple masks top-to-bottom as (mode, coverage); first is base."""
    if not coverages: return 0.0
    acc = _clamp01(coverages[0][1])
    for mode, cov in coverages[1:]:
        acc = combine(mode, acc, cov)
    return acc

@dataclass
class MaskKeyframe:
    time_s: float
    vertices: list[tuple[float, float]]
    feather_px: float = 10.0
    opacity_pct: float = 100.0

@dataclass
class AnimatedMask:
    keyframes: list[MaskKeyframe]
    inverted: bool = False
    mode: str = "add"
    def __post_init__(self):
        if not self.keyframes: raise ValueError("at least one keyframe (manual roto)")
        if self.mode not in MODES: raise ValueError("unknown mode")
        self.keyframes.sort(key=lambda k: k.time_s)
        for k in self.keyframes:
            if len(k.vertices) < 3: raise ValueError("mask path needs >=3 vertices")
    def at(self, time_s: float) -> MaskKeyframe:
        ks = self.keyframes
        if time_s <= ks[0].time_s: return ks[0]
        if time_s >= ks[-1].time_s: return ks[-1]
        for a, b in zip(ks, ks[1:]):
            if a.time_s <= time_s <= b.time_s:
                if len(a.vertices) != len(b.vertices): return a  # hold, as FilmCraft
                t = (time_s - a.time_s) / (b.time_s - a.time_s) if b.time_s > a.time_s else 0.0
                verts = [(ax+(bx-ax)*t, ay+(by-ay)*t) for (ax,ay),(bx,by) in zip(a.vertices,b.vertices)]
                return MaskKeyframe(time_s, verts,
                    a.feather_px+(b.feather_px-a.feather_px)*t,
                    a.opacity_pct+(b.opacity_pct-a.opacity_pct)*t)
        return ks[-1]

def point_in_polygon(x: float, y: float, vertices: list[tuple[float,float]]) -> bool:
    inside, n = False, len(vertices)
    for i in range(n):
        x1,y1 = vertices[i]; x2,y2 = vertices[(i+1)%n]
        if (y1 > y) != (y2 > y) and x < (x2-x1)*(y-y1)/(y2-y1)+x1:
            inside = not inside
    return inside

def track_offset(centers: list[tuple[float,float]]) -> list[tuple[float,float]]:
    """Per-frame offsets from tracked centers (motion/object/mask tracking output shape)."""
    if not centers: return []
    x0,y0 = centers[0]
    return [(x-x0, y-y0) for x,y in centers]
