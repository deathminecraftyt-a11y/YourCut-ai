"""Agent 058 — pure-logic audio keyframes/fades/EQ/dynamics (stdlib only).

Reference logic for catalogue ids 502-510. No I/O, no shell, no paths:
callers pass samples/asset_id at the MCP layer; rendering stays in the
SoundCraft/FFmpeg engines. All gains in dB unless noted, samples in [-1,1].
"""
from __future__ import annotations
import math
from dataclasses import dataclass

def _db_to_lin(db: float) -> float: return 10.0 ** (db / 20.0)
def _lin_to_db(x: float) -> float: return 20.0 * math.log10(max(abs(x), 1e-12))
def _check_samples(s):
    out = [float(v) for v in s]
    if any(not math.isfinite(v) for v in out): raise ValueError("samples must be finite")
    return out

# 502 keyframes
def keyframe_gain_db(points, time_s: float, interpolation: str = "linear") -> float:
    pts = sorted((float(t), float(g)) for t, g in points)
    if not pts: raise ValueError("at least one keyframe required")
    if any(t < 0 for t, _ in pts): raise ValueError("keyframe time_s >= 0")
    if len({t for t, _ in pts}) != len(pts): raise ValueError("duplicate keyframe time")
    if interpolation not in ("linear", "smooth", "hold"): raise ValueError("interpolation")
    if time_s <= pts[0][0]: return pts[0][1]
    if time_s >= pts[-1][0]: return pts[-1][1]
    for (t0, g0), (t1, g1) in zip(pts, pts[1:]):
        if t0 <= time_s <= t1:
            if interpolation == "hold": return g0
            u = (time_s - t0) / (t1 - t0)
            if interpolation == "smooth": u = u * u * (3 - 2 * u)
            return g0 + (g1 - g0) * u
    raise AssertionError("unreachable")

def apply_keyframes(samples, sample_rate: int, points, interpolation="linear"):
    if sample_rate <= 0: raise ValueError("sample_rate > 0")
    return [v * _db_to_lin(keyframe_gain_db(points, i / sample_rate, interpolation))
            for i, v in enumerate(_check_samples(samples))]

# 503/504/505 fades & crossfade
def fade_gain(u: float, shape: str = "equal_power") -> float:
    u = min(1.0, max(0.0, float(u)))
    if shape == "linear": return u
    if shape == "equal_power": return math.sin(u * math.pi / 2)
    if shape == "smooth": return u * u * (3 - 2 * u)
    raise ValueError("shape")

def apply_fade(samples, fade_in_samples: int = 0, fade_out_samples: int = 0, shape="equal_power"):
    s = _check_samples(samples); n = len(s)
    if fade_in_samples < 0 or fade_out_samples < 0: raise ValueError("fade lengths >= 0")
    if fade_in_samples + fade_out_samples > n and n: raise ValueError("fades overlap clip")
    out = list(s)
    for i in range(min(fade_in_samples, n)):
        out[i] *= fade_gain((i + 1) / fade_in_samples, shape) if fade_in_samples else 1
    for j in range(min(fade_out_samples, n)):
        i = n - 1 - j
        out[i] *= fade_gain((j + 1) / fade_out_samples, shape) if fade_out_samples else 1
    return out

def crossfade(a, b, shape="equal_power"):
    """Mix equal-length overlap regions; returns len(a) samples."""
    x, y = _check_samples(a), _check_samples(b)
    if len(x) != len(y) or not x: raise ValueError("equal non-empty overlap required")
    out = []
    for i, (va, vb) in enumerate(zip(x, y)):
        u = (i + 1) / len(x)
        if shape == "equal_power":
            ga, gb = math.cos(u * math.pi / 2), math.sin(u * math.pi / 2)
        elif shape == "linear":
            ga, gb = 1 - u, u
        else: raise ValueError("shape")
        out.append(va * ga + vb * gb)
    return out

# 506 EQ (RBJ peaking biquad)
@dataclass(frozen=True)
class EqBand:
    freq_hz: float; gain_db: float; q: float = 1.0; kind: str = "peaking"
    def __post_init__(self):
        if self.kind != "peaking": raise ValueError("reference logic: peaking only")
        if not (20 <= self.freq_hz <= 20000): raise ValueError("freq_hz 20..20000")
        if not (-24 <= self.gain_db <= 24): raise ValueError("gain_db -24..24")
        if not (0.1 <= self.q <= 18): raise ValueError("q 0.1..18")

def apply_eq(samples, sample_rate: int, bands):
    if sample_rate <= 0: raise ValueError("sample_rate > 0")
    s = _check_samples(samples)
    for band in bands:
        if band.freq_hz >= sample_rate / 2: raise ValueError("freq_hz below Nyquist")
        A = 10 ** (band.gain_db / 40); w = 2 * math.pi * band.freq_hz / sample_rate
        alpha = math.sin(w) / (2 * band.q); cw = math.cos(w)
        b0, b1, b2 = 1 + alpha * A, -2 * cw, 1 - alpha * A
        a0, a1, a2 = 1 + alpha / A, -2 * cw, 1 - alpha / A
        x1 = x2 = y1 = y2 = 0.0; out = []
        for v in s:
            y = (b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) / a0
            out.append(y); x2, x1, y2, y1 = x1, v, y1, y
        s = out
    return s

# 507-510 dynamics
@dataclass(frozen=True)
class DynamicsParams:
    threshold_db: float = -18.0; ratio: float = 4.0; attack_ms: float = 10.0
    release_ms: float = 100.0; makeup_db: float = 0.0; range_db: float = 60.0
    ceiling_db: float = -1.0
    def __post_init__(self):
        if not (-80 <= self.threshold_db <= 0): raise ValueError("threshold_db -80..0")
        if not (1 <= self.ratio <= 100): raise ValueError("ratio 1..100")
        if self.attack_ms < 0 or self.release_ms < 0: raise ValueError("times >= 0")
        if not (0 <= self.range_db <= 90): raise ValueError("range_db 0..90")
        if not (-24 <= self.ceiling_db <= 0): raise ValueError("ceiling_db -24..0")

def static_gain_db(level_db: float, mode: str, p: DynamicsParams) -> float:
    if mode == "compressor":
        return 0.0 if level_db <= p.threshold_db else (p.threshold_db + (level_db - p.threshold_db) / p.ratio) - level_db
    if mode == "limiter":
        return min(0.0, p.ceiling_db - level_db)
    if mode in ("expander", "gate"):
        if level_db >= p.threshold_db: return 0.0
        ratio = p.ratio if mode == "expander" else max(p.ratio, 20.0)
        return max(-p.range_db, (level_db - p.threshold_db) * (ratio - 1))
    raise ValueError("mode")

def apply_dynamics(samples, sample_rate: int, mode: str, p: DynamicsParams = DynamicsParams()):
    if sample_rate <= 0: raise ValueError("sample_rate > 0")
    s = _check_samples(samples)
    def coeff(ms): return 0.0 if ms == 0 else math.exp(-1.0 / (ms / 1000 * sample_rate))
    ca, cr = coeff(p.attack_ms), coeff(p.release_ms); env = 0.0; out = []
    ceiling = _db_to_lin(p.ceiling_db)
    for v in s:
        level = abs(v)
        c = ca if level > env else cr
        env = c * env + (1 - c) * level
        g = _db_to_lin(static_gain_db(_lin_to_db(env), mode, p) + p.makeup_db)
        y = v * g
        if mode == "limiter": y = max(-ceiling, min(ceiling, y))
        out.append(y)
    return out
