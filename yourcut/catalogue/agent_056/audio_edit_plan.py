"""Pure-logic audio editing plans (agent 056). No I/O, no shell, asset_id only.

Models multitrack clips and computes split/move/trim/merge/separate/sync
plans plus waveform peaks. Rendering stays with SoundCraft/core engines.
"""
from __future__ import annotations
from dataclasses import dataclass, replace

@dataclass(frozen=True)
class Clip:
    clip_id: str; asset_id: str; track_id: str
    start_s: float; source_in_s: float; duration_s: float; gain_db: float = 0.0
    def __post_init__(self):
        if not self.clip_id or not self.asset_id or not self.track_id: raise ValueError("ids required")
        if self.start_s < 0 or self.source_in_s < 0 or self.duration_s <= 0: raise ValueError("bad timing")
    @property
    def end_s(self): return self.start_s + self.duration_s

def split_clip(clip: Clip, at_s: float, new_clip_id: str) -> tuple[Clip, Clip]:
    if not (clip.start_s < at_s < clip.end_s): raise ValueError("split point outside clip")
    left_d = at_s - clip.start_s
    return (replace(clip, duration_s=left_d),
            replace(clip, clip_id=new_clip_id, start_s=at_s,
                    source_in_s=clip.source_in_s + left_d, duration_s=clip.duration_s - left_d))

def move_clip(clip: Clip, track_id: str, start_s: float) -> Clip:
    return replace(clip, track_id=track_id, start_s=start_s)

def trim_clip(clip: Clip, head_s: float = 0.0, tail_s: float = 0.0) -> Clip:
    if head_s < 0 or tail_s < 0 or head_s + tail_s >= clip.duration_s: raise ValueError("bad trim")
    return replace(clip, start_s=clip.start_s + head_s, source_in_s=clip.source_in_s + head_s,
                   duration_s=clip.duration_s - head_s - tail_s)

def merge_tracks_plan(clips: list[Clip], target_track_id: str) -> dict:
    """Plan to fuse tracks: ordered clips on one target, overlaps reported (mix, not overwrite)."""
    if not clips: raise ValueError("no clips")
    ordered = sorted(clips, key=lambda c: (c.start_s, c.clip_id))
    overlaps = [(a.clip_id, b.clip_id) for i, a in enumerate(ordered) for b in ordered[i+1:] if b.start_s < a.end_s]
    return {"target_track_id": target_track_id, "mode": "mix_bounce" if overlaps else "consolidate",
            "clip_ids": [c.clip_id for c in ordered], "overlaps": overlaps,
            "duration_s": max(c.end_s for c in ordered)}

def separate_track_plan(track_id: str, channels: int, mode: str = "mono") -> dict:
    if channels < 1: raise ValueError("channels>=1")
    if mode == "mono":
        return {"source_track_id": track_id, "outputs": [
            {"track_id": f"{track_id}.ch{i+1}", "channel": i} for i in range(channels)]}
    if mode == "stems":
        return {"source_track_id": track_id, "outputs": [
            {"track_id": f"{track_id}.{n}", "stem": n} for n in ("voice", "music", "effects")],
            "requires": "separate_engine_model"}
    raise ValueError("mode mono|stems")

def sync_offset_s(reference: list[float], target: list[float], sample_rate: int, max_lag_s: float = 2.0) -> float:
    """Lag (s) to add to target start so it aligns with reference, by correlation of envelopes."""
    if sample_rate <= 0 or not reference or not target: raise ValueError("bad input")
    max_lag = min(int(max_lag_s * sample_rate), len(reference) - 1, len(target) - 1)
    best_lag, best = 0, None
    for lag in range(-max_lag, max_lag + 1):
        s = 0.0
        for i, v in enumerate(target):
            j = i + lag
            if 0 <= j < len(reference): s += v * reference[j]
        if best is None or s > best: best, best_lag = s, lag
    return best_lag / sample_rate

def waveform_peaks(samples: list[float], buckets: int) -> list[dict]:
    if buckets <= 0: raise ValueError("buckets>0")
    if not samples: return [{"min": 0.0, "max": 0.0} for _ in range(buckets)]
    out = []
    for b in range(buckets):
        chunk = samples[b * len(samples) // buckets:(b + 1) * len(samples) // buckets] or [0.0]
        out.append({"min": min(chunk), "max": max(chunk)})
    return out

def multitrack_summary(clips: list[Clip]) -> dict:
    tracks: dict[str, list[str]] = {}
    for c in clips: tracks.setdefault(c.track_id, []).append(c.clip_id)
    return {"track_count": len(tracks), "tracks": tracks,
            "duration_s": max((c.end_s for c in clips), default=0.0)}
