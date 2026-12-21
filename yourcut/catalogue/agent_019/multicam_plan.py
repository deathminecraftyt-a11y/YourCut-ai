"""Pure planning logic for catalogue agent 019 (ids 159-167).

No I/O, no shell, no paths: callers pass asset_id strings and numeric
envelopes/frames only. This layer plans and validates; the FilmCraft engine
executes. It does not by itself prove any yourcut.* AI tool end to end.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def _check_id(v: object, field: str) -> str:
    if not isinstance(v, str) or not v or "/" in v or "\\" in v or ".." in v:
        raise ValueError(f"{field} must be a non-empty asset_id")
    return v


# 159 - waveform synchronisation ------------------------------------------------
def waveform_offset(reference: list[float], target: list[float],
                    max_lag: int | None = None) -> dict:
    """Best lag aligning target onto reference by normalised correlation.

    lag > 0 means target content occurs `lag` samples later than in
    reference, so target must be shifted by -lag to synchronise.
    """
    if len(reference) < 4 or len(target) < 4:
        raise ValueError("envelopes need at least 4 samples")
    if any(not math.isfinite(x) for x in reference + target):
        raise ValueError("envelope samples must be finite")
    limit = min(len(reference), len(target)) - 1
    if max_lag is not None:
        if max_lag < 0:
            raise ValueError("max_lag must be >= 0")
        limit = min(limit, max_lag)
    best_lag, best_score, second = 0, -2.0, -2.0
    for lag in range(-limit, limit + 1):
        pairs = [(reference[i], target[i + lag]) for i in range(len(reference))
                 if 0 <= i + lag < len(target)]
        if len(pairs) < 4:
            continue
        ma = sum(a for a, _ in pairs) / len(pairs)
        mb = sum(b for _, b in pairs) / len(pairs)
        num = sum((a - ma) * (b - mb) for a, b in pairs)
        den = math.sqrt(sum((a - ma) ** 2 for a, _ in pairs)
                        * sum((b - mb) ** 2 for _, b in pairs))
        score = num / den if den else 0.0
        if score > best_score:
            second, best_score, best_lag = best_score, score, lag
        elif score > second:
            second = score
    return {"lag_samples": best_lag, "shift_samples": -best_lag,
            "score": round(best_score, 6),
            "margin": round(best_score - max(second, -1.0), 6),
            "reliable": best_score >= 0.7}


# 160/161/162 - multicam creation + angle switching ----------------------------
def plan_multicam(asset_ids: list[str], offsets_frames: list[int]) -> dict:
    if len(asset_ids) < 2 or len(asset_ids) != len(offsets_frames):
        raise ValueError("need >=2 angles with one offset each")
    ids = [_check_id(a, "asset_id") for a in asset_ids]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate asset_id")
    base = min(offsets_frames)
    return {"angles": [{"angle": i, "asset_id": a,
                        "start_frame": o - base}
                       for i, (a, o) in enumerate(zip(ids, offsets_frames))],
            "audio_mode": "camera1"}


def plan_angle_cuts(duration_frames: int, angle_count: int,
                    cuts: list[tuple[int, int]], first_angle: int = 0) -> list[dict]:
    if duration_frames <= 0 or angle_count < 1:
        raise ValueError("invalid duration/angle_count")
    if not 0 <= first_angle < angle_count:
        raise ValueError("first_angle out of range")
    pts = [(0, first_angle)]
    for frame, angle in cuts:
        if not 0 < frame < duration_frames:
            raise ValueError("cut frame out of range")
        if not 0 <= angle < angle_count:
            raise ValueError("cut angle out of range")
        if frame <= pts[-1][0]:
            raise ValueError("cuts must be strictly increasing")
        if angle == pts[-1][1]:
            raise ValueError("cut to same angle is a no-op")
        pts.append((frame, angle))
    return [{"start_frame": f, "end_frame": (pts[i + 1][0] if i + 1 < len(pts)
                                             else duration_frames),
             "angle": a} for i, (f, a) in enumerate(pts)]


# 163 - multi-angle preview grid ------------------------------------------------
def preview_grid(angle_count: int, layout: str = "auto") -> dict:
    if angle_count < 1:
        raise ValueError("angle_count must be >= 1")
    side = {"2x2": 2, "3x3": 3, "4x4": 4}.get(layout)
    if layout == "auto":
        side = 2 if angle_count <= 4 else 3 if angle_count <= 9 else 4
    elif side is None:
        raise ValueError("layout must be auto|2x2|3x3|4x4")
    per = side * side
    pages = [list(range(i, min(i + per, angle_count)))
             for i in range(0, angle_count, per)]
    return {"layout": f"{side}x{side}", "per_page": per, "pages": pages}


# 164 - per-angle edit ----------------------------------------------------------
def edit_angle(angles: list[dict], angle: int, name: str | None = None,
               enabled: bool | None = None) -> list[dict]:
    if not 0 <= angle < len(angles):
        raise ValueError("angle out of range")
    out = [dict(a) for a in angles]
    if name is not None:
        if not name.strip() or len(name) > 120:
            raise ValueError("invalid angle name")
        out[angle]["name"] = name.strip()
    if enabled is not None:
        out[angle]["enabled"] = bool(enabled)
    if not any(a.get("enabled", True) for a in out):
        raise ValueError("at least one angle must stay enabled")
    return out


# 165/166 - groups and compound clips -------------------------------------------
def make_group(clip_ids: list[str]) -> dict:
    ids = [_check_id(c, "clip_id") for c in clip_ids]
    if len(ids) < 2 or len(set(ids)) != len(ids):
        raise ValueError("a group needs >=2 distinct clips")
    return {"clip_ids": ids}


def flatten_compound(compound_id: str, children: dict[str, list[str]]) -> list[str]:
    """Leaf clip ids in order; rejects cycles and unknown compounds."""
    _check_id(compound_id, "compound_id")
    seen: list[str] = []

    def walk(node: str, stack: tuple[str, ...]) -> None:
        if node in stack:
            raise ValueError(f"compound cycle at {node}")
        if node not in children:
            seen.append(node)
            return
        if not children[node]:
            raise ValueError(f"empty compound {node}")
        for child in children[node]:
            walk(_check_id(child, "clip_id"), stack + (node,))

    walk(compound_id, ())
    return seen


# 167 - markers -----------------------------------------------------------------
@dataclass(frozen=True)
class Marker:
    frame: int
    name: str
    kind: str = "comment"
    duration_frames: int = 0


def validate_markers(markers: list[Marker], duration_frames: int) -> list[dict]:
    kinds = {"comment", "chapter", "segmentation", "webLink", "flashCue"}
    out = []
    for m in markers:
        if not 0 <= m.frame < duration_frames:
            raise ValueError("marker frame out of range")
        if m.kind not in kinds or not m.name.strip() or m.duration_frames < 0:
            raise ValueError("invalid marker")
        if m.frame + m.duration_frames > duration_frames:
            raise ValueError("marker range exceeds sequence")
        out.append({"frame": m.frame, "name": m.name.strip(), "kind": m.kind,
                    "duration_frames": m.duration_frames})
    return sorted(out, key=lambda x: (x["frame"], x["name"]))
