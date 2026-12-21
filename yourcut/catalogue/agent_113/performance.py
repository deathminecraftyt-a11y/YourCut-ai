"""Agent 113 — performance decision logic (pure stdlib, no I/O except an
optional read of this process's own rusage).

This module does NOT decode, render, transcode or talk to a GPU. It turns
typed counters (the shape FilmCraft's ``perf.stats`` already emits: playback
shown/dropped, decode ms, export stage ms, cache MB, gpu submit ms, process
cpuS) into typed decisions an AI tool can act on: which proxy scale to
create, whether to step playback quality down/up, how complex a sequence
is, and which stage is the bottleneck. GPU/VRAM utilisation is reported as
unavailable rather than invented: wgpu exposes no portable utilisation or
VRAM-used counter, so that needs a per-platform driver probe.
"""
from __future__ import annotations

import os
import resource
from dataclasses import dataclass, field

PROXY_SCALES = (1.0, 0.5, 0.25)
PLAYBACK_SCALES = (1.0, 0.5, 0.25, 0.125)


def _check_rate(name: str, value: float) -> None:
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be within [0, 1], got {value!r}")


@dataclass(frozen=True)
class ProxyPlan:
    scale: float
    preset: str
    reason: str


def choose_proxy(width: int, height: int, fps: float, drop_rate: float = 0.0,
                 cpu_headroom: float = 0.5) -> ProxyPlan:
    """Adaptive proxy choice: heavier sources / worse playback -> smaller proxy.

    ``cpu_headroom`` is the free CPU fraction in [0, 1] (1 = idle machine).
    Presets mirror FilmCraft's real proxy presets (proxies.rs).
    """
    if width <= 0 or height <= 0 or fps <= 0:
        raise ValueError("width, height and fps must be positive")
    _check_rate("drop_rate", drop_rate)
    _check_rate("cpu_headroom", cpu_headroom)
    megapixels_per_s = width * height * fps / 1e6
    load = megapixels_per_s / 62.0  # ~1080p30 == 1.0
    load *= 1.0 + 2.0 * drop_rate
    load *= 1.5 - cpu_headroom
    if load <= 0.8:
        return ProxyPlan(1.0, "none", "source is light enough for full-resolution playback")
    if load <= 2.2:
        return ProxyPlan(0.5, "h264_half", f"load {load:.2f}: half-size proxy")
    return ProxyPlan(0.25, "prores_proxy_quarter", f"load {load:.2f}: quarter-size proxy")


@dataclass(frozen=True)
class QualityStep:
    scale: float
    changed: bool
    reason: str


def step_playback_quality(current_scale: float, drop_rate: float, shown: int,
                          min_shown: int = 60) -> QualityStep:
    """Hysteresis controller for automatic playback-quality reduction.

    Steps down fast when frames drop, steps up only on a clean window, and
    never reacts to a window too small to judge.
    """
    if current_scale not in PLAYBACK_SCALES:
        raise ValueError(f"current_scale must be one of {PLAYBACK_SCALES}")
    _check_rate("drop_rate", drop_rate)
    idx = PLAYBACK_SCALES.index(current_scale)
    if shown < min_shown:
        return QualityStep(current_scale, False, "window too small to judge")
    if drop_rate > 0.05 and idx < len(PLAYBACK_SCALES) - 1:
        return QualityStep(PLAYBACK_SCALES[idx + 1], True,
                           f"drop_rate {drop_rate:.3f} > 0.05: step down")
    if drop_rate == 0.0 and idx > 0:
        return QualityStep(PLAYBACK_SCALES[idx - 1], True, "clean window: step up")
    return QualityStep(current_scale, False, "within hysteresis band")


@dataclass(frozen=True)
class Complexity:
    score: float
    level: str
    recommendations: tuple[str, ...] = field(default_factory=tuple)


def sequence_complexity(clips: int, video_tracks: int, effects: int,
                        gpu_effects: int, width: int, height: int) -> Complexity:
    """Score a sequence and recommend concrete optimisations (no mutation)."""
    for name, v in (("clips", clips), ("video_tracks", video_tracks),
                    ("effects", effects), ("gpu_effects", gpu_effects)):
        if v < 0:
            raise ValueError(f"{name} must be >= 0")
    if gpu_effects > effects:
        raise ValueError("gpu_effects cannot exceed effects")
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    mp = width * height / 1e6
    score = (clips * 0.5 + video_tracks * 4.0 + effects * 2.0
             + (effects - gpu_effects) * 3.0 + mp * 5.0)
    recs: list[str] = []
    if effects - gpu_effects >= 5:
        recs.append("many CPU-only effects: pre-render or replace with GPU effects")
    if video_tracks >= 6:
        recs.append("many stacked tracks: nest or pre-compose static stacks")
    if mp >= 8.0:
        recs.append("4K+ sequence: create adaptive proxies before editing")
    if clips >= 200:
        recs.append("long sequence: split into reels or use render cache ranges")
    level = "light" if score < 40 else "moderate" if score < 120 else "heavy"
    if level == "heavy" and not recs:
        recs.append("heavy sequence: enable draft decode and half-resolution playback")
    return Complexity(round(score, 2), level, tuple(recs))


@dataclass(frozen=True)
class Bottleneck:
    stage: str
    share: float
    detail: str


def diagnose_bottleneck(stages_ms: dict[str, float],
                        cache_hit_rate: float | None = None) -> Bottleneck:
    """Name the dominant stage from perf.stats-style stage timings (ms)."""
    if not stages_ms:
        raise ValueError("stages_ms must not be empty")
    for k, v in stages_ms.items():
        if v < 0:
            raise ValueError(f"stage {k!r} must be >= 0")
    total = sum(stages_ms.values())
    if total == 0:
        return Bottleneck("none", 0.0, "all stage timings are zero")
    stage, ms = max(stages_ms.items(), key=lambda kv: kv[1])
    detail = f"{stage} takes {ms / total:.1%} of measured stage time"
    if cache_hit_rate is not None:
        _check_rate("cache_hit_rate", cache_hit_rate)
        if cache_hit_rate < 0.5 and stage == "decode":
            detail += f"; cache hit rate {cache_hit_rate:.2f} suggests seek thrashing"
    return Bottleneck(stage, round(ms / total, 4), detail)


def process_resources() -> dict:
    """Real, stdlib-only snapshot of THIS process (CPU time, peak RSS).

    GPU utilisation and VRAM are explicitly unavailable: no portable stdlib
    or wgpu counter exists, and fabricating numbers would be worse than none.
    """
    ru = resource.getrusage(resource.RUSAGE_SELF)
    times = os.times()
    # ru_maxrss is KiB on Linux, bytes on macOS.
    rss_mb = ru.ru_maxrss / 1024.0
    return {
        "cpu_user_s": round(times.user, 3),
        "cpu_system_s": round(times.system, 3),
        "peak_rss_mb": round(rss_mb, 2),
        "gpu_utilisation": None,
        "vram_used_mb": None,
        "unavailable_reason": "no portable GPU/VRAM counter (needs per-platform driver probe)",
    }
