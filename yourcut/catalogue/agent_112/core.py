"""Agent 112 — VRAM, cache (smart/auto/manual/clean), background render,
low/high preview planning. Pure logic only: no filesystem, no deletion,
no GPU probe, no shell. Callers execute a returned plan after approval
(design-premium: dry-run feedback + undoable/confirmable destructive step;
cache cleaning is destructive, so plans never delete by themselves).
Ids are opaque; sizes/ticks are bounded ints supplied by a confined layer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
KINDS = ("proxy", "frame", "audio", "waveform", "render")
MODES = ("smart", "auto", "manual")
# Smart eviction: cheap-to-regenerate kinds go first (waveform/audio),
# expensive renders last. Lower weight = evicted earlier.
_KIND_WEIGHT = {"waveform": 0, "audio": 1, "frame": 2, "proxy": 3, "render": 4}
MAX_BYTES = 1 << 42  # 4 TiB sanity bound


def _int(value, name, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ValueError(f"{name}: int {lo}..{hi} requis")
    return value


@dataclass(frozen=True)
class CacheEntry:
    entry_id: str
    kind: str
    size_bytes: int
    last_access_tick: int  # monotonic tick from caller, higher = newer
    pinned: bool = False

    def __post_init__(self):
        if not isinstance(self.entry_id, str) or not _ID.match(self.entry_id):
            raise ValueError("entry_id opaque invalide")
        if self.kind not in KINDS:
            raise ValueError(f"kind: {KINDS}")
        _int(self.size_bytes, "size_bytes", 0, MAX_BYTES)
        _int(self.last_access_tick, "last_access_tick", 0, 1 << 53)
        if not isinstance(self.pinned, bool):
            raise ValueError("pinned: bool requis")


def _entries(entries):
    entries = list(entries)
    if len(entries) > 100_000:
        raise ValueError("trop d'entrées")
    if len({e.entry_id for e in entries}) != len(entries):
        raise ValueError("entry_id en double")
    if not all(isinstance(e, CacheEntry) for e in entries):
        raise ValueError("CacheEntry requis")
    return entries


def cache_status(entries, budget_bytes):
    entries = _entries(entries)
    _int(budget_bytes, "budget_bytes", 0, MAX_BYTES)
    used = sum(e.size_bytes for e in entries)
    by_kind = {k: sum(e.size_bytes for e in entries if e.kind == k) for k in KINDS}
    return {"used_bytes": used, "budget_bytes": budget_bytes,
            "free_bytes": max(0, budget_bytes - used),
            "over_budget_bytes": max(0, used - budget_bytes),
            "entries": len(entries),
            "pinned_bytes": sum(e.size_bytes for e in entries if e.pinned),
            "by_kind": by_kind}


def plan_eviction(entries, budget_bytes, mode="smart", incoming_bytes=0):
    """Plan (never execute) evictions to fit budget + incoming.

    smart: unpinned, cheapest-to-regenerate then oldest first.
    auto:  unpinned, plain LRU (oldest first).
    manual: no automatic eviction; report overflow, human decides.
    Pinned entries are never evicted in any mode.
    """
    entries = _entries(entries)
    _int(budget_bytes, "budget_bytes", 0, MAX_BYTES)
    _int(incoming_bytes, "incoming_bytes", 0, MAX_BYTES)
    if mode not in MODES:
        raise ValueError(f"mode: {MODES}")
    overflow = sum(e.size_bytes for e in entries) + incoming_bytes - budget_bytes
    if overflow <= 0:
        return {"mode": mode, "evict": [], "freed_bytes": 0,
                "remaining_over_bytes": 0, "needs_approval": False}
    if mode == "manual":
        return {"mode": mode, "evict": [], "freed_bytes": 0,
                "remaining_over_bytes": overflow, "needs_approval": True}
    candidates = [e for e in entries if not e.pinned]
    if mode == "smart":
        candidates.sort(key=lambda e: (_KIND_WEIGHT[e.kind],
                                       e.last_access_tick, e.entry_id))
    else:  # auto = LRU
        candidates.sort(key=lambda e: (e.last_access_tick, e.entry_id))
    evict, freed = [], 0
    for e in candidates:
        if freed >= overflow:
            break
        evict.append(e.entry_id)
        freed += e.size_bytes
    return {"mode": mode, "evict": evict, "freed_bytes": freed,
            "remaining_over_bytes": max(0, overflow - freed),
            "needs_approval": False}


def clean_plan(entries, scope="all_unpinned", selected_ids=()):
    """Dry-run cleaning plan. Pinned always protected; approval always
    required before a caller deletes anything (mediaCache.clean raw is
    forbidden level-0 in core/rules.toml — this is the confined variant)."""
    entries = _entries(entries)
    if scope not in ("all_unpinned", "selected"):
        raise ValueError("scope: all_unpinned|selected")
    if scope == "selected":
        selected = list(selected_ids)
        if not selected or len(selected) > 1000:
            raise ValueError("selected_ids: 1..1000 requis")
        known = {e.entry_id: e for e in entries}
        unknown = [i for i in selected if i not in known]
        if unknown:
            raise ValueError(f"selected_ids inconnus: {unknown[:3]}")
        targets = [known[i] for i in dict.fromkeys(selected) if not known[i].pinned]
        protected = [i for i in dict.fromkeys(selected) if known[i].pinned]
    else:
        targets = [e for e in entries if not e.pinned]
        protected = [e.entry_id for e in entries if e.pinned]
    return {"scope": scope, "delete": [e.entry_id for e in targets],
            "freed_bytes": sum(e.size_bytes for e in targets),
            "protected_pinned": protected, "needs_approval": True,
            "executed": False}


def vram_plan(vram_mb, width, height, layers=1):
    """Estimate VRAM for preview buffers. vram_mb=None (no GPU probed /
    software path) -> honest software fallback, never an invented GPU."""
    _int(width, "width", 16, 16384)
    _int(height, "height", 16, 16384)
    _int(layers, "layers", 1, 64)
    frame_bytes = width * height * 4  # RGBA8
    # working set: source + composite + output per layer stack, x1.25 margin
    needed = int(frame_bytes * (2 + layers) * 1.25)
    if vram_mb is None:
        return {"gpu": False, "fallback": "software", "frame_bytes": frame_bytes,
                "needed_bytes": needed, "fits": None, "max_cached_frames": 0,
                "recommended_preview": preview_plan(width, height, "low")}
    _int(vram_mb, "vram_mb", 128, 1 << 20)
    budget = int(vram_mb * 1024 * 1024 * 0.8)  # keep 20% headroom
    fits = needed <= budget
    return {"gpu": True, "fallback": None if fits else "lower_preview",
            "frame_bytes": frame_bytes, "needed_bytes": needed,
            "budget_bytes": budget, "fits": fits,
            "max_cached_frames": max(0, (budget - needed) // frame_bytes),
            "recommended_preview": preview_plan(
                width, height, "high" if fits else "low")}


def _even(n):
    return max(2, n - n % 2)


def preview_plan(width, height, quality):
    """Closed preview resolutions. low caps at proxy-540p box (960x540,
    existing preset); high keeps native, capped 3840x2160. Aspect kept,
    dimensions even (codec requirement)."""
    _int(width, "width", 16, 16384)
    _int(height, "height", 16, 16384)
    if quality not in ("low", "high"):
        raise ValueError("quality: low|high")
    box = (960, 540) if quality == "low" else (3840, 2160)
    scale = min(1.0, box[0] / width, box[1] / height)
    w, h = _even(round(width * scale)), _even(round(height * scale))
    return {"quality": quality, "width": w, "height": h,
            "scale": round(scale, 4),
            "preset_id": "proxy-540p" if quality == "low" and (w, h) == (960, 540)
                         else None,
            "is_native": (w, h) == (_even(width), _even(height))}


def background_render_plan(priority="normal", max_workers=2, queued=0):
    """Validate a background-render request against the existing bounded
    JobManager contract (mcp/jobs.py: max_workers 1..8). Foreground
    editing keeps one worker slot free unless priority is high."""
    if priority not in ("low", "normal", "high"):
        raise ValueError("priority: low|normal|high")
    _int(max_workers, "max_workers", 1, 8)
    _int(queued, "queued", 0, 100_000)
    usable = max_workers if priority == "high" else max(1, max_workers - 1)
    return {"priority": priority, "usable_workers": usable,
            "reserved_foreground": max_workers - usable,
            "queued": queued, "needs_approval": True,
            "engine": "mcp/jobs.py JobManager (kind rendu à enregistrer)"}
