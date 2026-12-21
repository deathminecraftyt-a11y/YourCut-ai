"""Pure-logic timeline model (agent 015): no I/O, no shell, asset_id only.

Covers catalogue ids 124-132 as a validated data model: mask/composition
tracks, magnetic (gap-closing + snapping) and classic timelines, multilayer
ordering, nested/multiple sequences and per-sequence resolutions.
Rendering/compositing stays in FilmCraft; this module only validates and
computes deterministic timeline operations for AI tools.
"""
from __future__ import annotations
from dataclasses import dataclass, field

TRACK_KINDS = ("video", "audio", "mask", "composition", "caption")
MODES = ("classic", "magnetic")

@dataclass(frozen=True)
class Clip:
    clip_id: str
    asset_id: str | None  # None only for nested-sequence clips
    start_ticks: int
    duration_ticks: int
    nested_sequence_id: str | None = None
    def __post_init__(self):
        if not self.clip_id or self.start_ticks < 0 or self.duration_ticks <= 0:
            raise ValueError("clip: id, start>=0, duration>0 required")
        if bool(self.asset_id) == bool(self.nested_sequence_id):
            raise ValueError("clip: exactly one of asset_id / nested_sequence_id")
    @property
    def end_ticks(self): return self.start_ticks + self.duration_ticks

@dataclass
class Track:
    track_id: str
    kind: str
    clips: list[Clip] = field(default_factory=list)
    target_track_id: str | None = None  # mask/composition: track they affect
    def __post_init__(self):
        if self.kind not in TRACK_KINDS: raise ValueError(f"unknown track kind {self.kind!r}")
        if self.kind in ("mask", "composition") and not self.target_track_id:
            raise ValueError(f"{self.kind} track requires target_track_id")
        ordered = sorted(self.clips, key=lambda c: c.start_ticks)
        for a, b in zip(ordered, ordered[1:]):
            if b.start_ticks < a.end_ticks: raise ValueError(f"overlap on track {self.track_id}")

@dataclass
class Sequence:
    sequence_id: str
    width: int
    height: int
    fps_num: int = 25
    fps_den: int = 1
    mode: str = "classic"
    tracks: list[Track] = field(default_factory=list)  # bottom -> top (multilayer)
    def __post_init__(self):
        if self.width <= 0 or self.height <= 0 or self.fps_num <= 0 or self.fps_den <= 0:
            raise ValueError("sequence: positive resolution and fps required")
        if self.mode not in MODES: raise ValueError(f"unknown mode {self.mode!r}")
        ids = [t.track_id for t in self.tracks]
        if len(ids) != len(set(ids)): raise ValueError("duplicate track_id")
        for t in self.tracks:
            if t.target_track_id and t.target_track_id not in ids:
                raise ValueError(f"target track {t.target_track_id} not in sequence")

def validate_project(sequences: list[Sequence]) -> dict:
    """Multiple sequences, differing resolutions, nested refs, cycle check."""
    if not sequences: raise ValueError("project needs at least one sequence")
    by_id = {s.sequence_id: s for s in sequences}
    if len(by_id) != len(sequences): raise ValueError("duplicate sequence_id")
    graph = {sid: [c.nested_sequence_id for t in s.tracks for c in t.clips if c.nested_sequence_id]
             for sid, s in by_id.items()}
    for sid, refs in graph.items():
        for r in refs:
            if r not in by_id: raise ValueError(f"{sid}: unknown nested sequence {r}")
    state = {}
    def visit(n, path):
        if state.get(n) == 1: raise ValueError("nested sequence cycle: " + "->".join(path + [n]))
        if state.get(n) == 2: return
        state[n] = 1
        for r in graph[n]: visit(r, path + [n])
        state[n] = 2
    for sid in by_id: visit(sid, [])
    return {"sequence_count": len(sequences),
            "resolutions": sorted({(s.width, s.height) for s in sequences}),
            "nested_refs": sum(len(v) for v in graph.values())}

def magnetic_close_gaps(track: Track) -> Track:
    """Magnetic timeline: pull clips together, preserving order/durations."""
    pos, out = 0, []
    for c in sorted(track.clips, key=lambda c: c.start_ticks):
        out.append(Clip(c.clip_id, c.asset_id, pos, c.duration_ticks, c.nested_sequence_id))
        pos += c.duration_ticks
    return Track(track.track_id, track.kind, out, track.target_track_id)

def snap_tick(tick: int, anchors: list[int], threshold: int) -> int:
    """Snap a tick to the nearest anchor within threshold (magnetic snapping)."""
    if threshold < 0: raise ValueError("threshold >= 0")
    near = [a for a in anchors if abs(a - tick) <= threshold]
    return min(near, key=lambda a: abs(a - tick)) if near else tick

def flatten_nested(sequences: list[Sequence], root_id: str, offset: int = 0) -> list[dict]:
    """Resolve nested sequences to leaf clips with absolute starts (classic view)."""
    validate_project(sequences)
    by_id = {s.sequence_id: s for s in sequences}
    if root_id not in by_id: raise ValueError(f"unknown sequence {root_id}")
    out = []
    for ti, t in enumerate(by_id[root_id].tracks):
        for c in t.clips:
            if c.nested_sequence_id:
                out += flatten_nested(sequences, c.nested_sequence_id, offset + c.start_ticks)
            else:
                out.append({"clip_id": c.clip_id, "asset_id": c.asset_id, "track_id": t.track_id,
                            "track_kind": t.kind, "layer": ti,
                            "start_ticks": offset + c.start_ticks, "duration_ticks": c.duration_ticks})
    return sorted(out, key=lambda d: (d["start_ticks"], d["layer"]))
