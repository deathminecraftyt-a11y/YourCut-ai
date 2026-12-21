"""Agent 073 - pure planning logic (stdlib only, no shell, asset_id only).

Covers planning for: highlight extraction (634), automatic Shorts/Reels/TikToks
(635-637) and smart reframe / subject-follow crop planning (638-639).
It never renders, never calls a model and never touches the filesystem:
inputs are typed signals (scene cuts, loudness peaks, transcript density,
subject boxes) produced by existing engines / separate AI engines, output is
a proposal that still requires human approval before any edit is applied.
"""
from dataclasses import dataclass, field

PLATFORMS = {
    "shorts": {"preset_id": "yourcut-shorts", "width": 1080, "height": 1920,
               "max_duration_s": 180.0, "safe_top_px": 140, "safe_bottom_px": 320},
    "reels": {"preset_id": "yourcut-reels", "width": 1080, "height": 1920,
              "max_duration_s": 180.0, "safe_top_px": 220, "safe_bottom_px": 420},
    "tiktok": {"preset_id": "yourcut-tiktok", "width": 1080, "height": 1920,
               "max_duration_s": 600.0, "safe_top_px": 140, "safe_bottom_px": 480},
}

def _check_asset(asset_id):
    if not isinstance(asset_id, str) or not asset_id or "/" in asset_id or "\\" in asset_id:
        raise ValueError("asset_id must be a non-empty opaque identifier")

@dataclass
class Segment:
    start_s: float
    end_s: float
    loudness: float = 0.0        # 0..1 normalised peak/energy
    speech_density: float = 0.0  # 0..1 words per second, normalised
    scene_change: float = 0.0    # 0..1 visual novelty at segment start
    silence_ratio: float = 0.0   # 0..1, penalised
    def __post_init__(self):
        if self.end_s <= self.start_s:
            raise ValueError("end_s must exceed start_s")
        for v in (self.loudness, self.speech_density, self.scene_change, self.silence_ratio):
            if not 0.0 <= v <= 1.0:
                raise ValueError("signals must be in [0,1]")
    @property
    def duration_s(self): return self.end_s - self.start_s
    @property
    def score(self):
        return round(0.35*self.loudness + 0.35*self.speech_density
                     + 0.30*self.scene_change - 0.50*self.silence_ratio, 6)

def extract_highlights(asset_id, segments, *, max_clips=5, min_duration_s=3.0,
                       max_duration_s=60.0, min_gap_s=2.0):
    """Rank non-overlapping highlight proposals. Proposal only: approval required."""
    _check_asset(asset_id)
    if max_clips < 1: raise ValueError("max_clips >= 1")
    cands = [s for s in segments if min_duration_s <= s.duration_s <= max_duration_s]
    cands.sort(key=lambda s: (-s.score, s.start_s))
    chosen = []
    for s in cands:
        if any(not (s.end_s + min_gap_s <= c.start_s or c.end_s + min_gap_s <= s.start_s)
               for c in chosen):
            continue
        chosen.append(s)
        if len(chosen) == max_clips: break
    chosen.sort(key=lambda s: s.start_s)
    return {"asset_id": asset_id, "status": "pending_approval",
            "highlights": [{"start_s": s.start_s, "end_s": s.end_s,
                            "duration_s": round(s.duration_s, 3), "score": s.score}
                           for s in chosen]}

def vertical_plan(asset_id, platform, highlight, *, captions=True):
    """Typed Shorts/Reels/TikTok creation plan from one approved highlight."""
    _check_asset(asset_id)
    if platform not in PLATFORMS: raise ValueError(f"unknown platform {platform!r}")
    p = PLATFORMS[platform]
    dur = float(highlight["end_s"]) - float(highlight["start_s"])
    if dur <= 0: raise ValueError("highlight duration must be positive")
    if dur > p["max_duration_s"]:
        raise ValueError(f"{platform} max duration {p['max_duration_s']}s exceeded")
    return {"asset_id": asset_id, "platform": platform, "preset_id": p["preset_id"],
            "width": p["width"], "height": p["height"], "aspect": "9:16",
            "start_s": float(highlight["start_s"]), "end_s": float(highlight["end_s"]),
            "duration_s": round(dur, 3), "captions": bool(captions),
            "safe_zone_px": {"top": p["safe_top_px"], "bottom": p["safe_bottom_px"]},
            "status": "pending_approval"}

def reframe_track(source_w, source_h, subject_boxes, *, target_aspect=9/16,
                  smoothing=0.35):
    """Smart-reframe crop windows following a subject (boxes: (t,cx,cy) normalised).

    Crop keeps full source height, width = height*aspect (clamped to source),
    centre follows the subject with exponential smoothing and stays in-frame.
    Subject detection itself is a separate engine; this is only the planner.
    """
    if source_w <= 0 or source_h <= 0: raise ValueError("source size must be positive")
    if not 0.0 < smoothing <= 1.0: raise ValueError("smoothing in (0,1]")
    if not subject_boxes: raise ValueError("at least one subject box required")
    crop_w = min(float(source_w), source_h * target_aspect)
    crop_h = crop_w / target_aspect
    if crop_h > source_h:
        crop_h = float(source_h); crop_w = crop_h * target_aspect
    out, cx_s, cy_s = [], None, None
    for t, cx, cy in subject_boxes:
        if not (0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0):
            raise ValueError("subject centre must be normalised [0,1]")
        cx_s = cx if cx_s is None else cx_s + smoothing * (cx - cx_s)
        cy_s = cy if cy_s is None else cy_s + smoothing * (cy - cy_s)
        x = min(max(cx_s * source_w - crop_w / 2, 0.0), source_w - crop_w)
        y = min(max(cy_s * source_h - crop_h / 2, 0.0), source_h - crop_h)
        out.append({"t_s": float(t), "x": round(x, 2), "y": round(y, 2),
                    "width": round(crop_w, 2), "height": round(crop_h, 2)})
    return out
