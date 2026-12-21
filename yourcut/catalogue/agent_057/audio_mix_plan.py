"""Pure-logic audio mix plans (agent 057, features 493-501). No I/O, no shell.

Spectrogram (STFT magnitude), volume/gain clamps aligned on the real engines
(SoundCraft mix.volume -144..+12 dB; core audio.set_gain -60..+12 dB),
equal-power pan, stereo balance (attenuation only, distinct from pan),
surround pan validation, multichannel layouts + 5.1->stereo fold-down, and
volume/pan automation lanes (incl. -10 dB ducking plan, video-sound-design).
Rendering/DSP stays with SoundCraft/core; this module only plans/validates.
Critic-loop note: measured, not heard -- gains are numbers, loudness (LUFS)
must be measured on the rendered bounce before claiming a mix is right.
"""
from __future__ import annotations
import math
from dataclasses import dataclass

def _finite(v: float, name: str) -> float:
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    return float(v)

# 493 -- Spectrogramme -------------------------------------------------------
def spectrogram(samples: list[float], sample_rate: int, window: int = 256,
                hop: int | None = None) -> dict:
    """STFT magnitude spectrogram (Hann window, naive DFT; plan/analysis size).

    Returns frames of dB magnitudes per bin 0..window/2. Production rendering
    should reuse SoundCraft dsp spectrum FFT; this proves the data contract.
    """
    if sample_rate <= 0 or window < 8 or window % 2:
        raise ValueError("sample_rate>0, even window>=8")
    hop = window // 2 if hop is None else hop
    if hop <= 0:
        raise ValueError("hop>0")
    for s in samples:
        _finite(s, "sample")
    frames = []
    starts = range(0, max(1, len(samples) - window + 1), hop) if samples else []
    for start in starts:
        seg = samples[start:start + window]
        seg = seg + [0.0] * (window - len(seg))
        win = [x * (0.5 - 0.5 * math.cos(2 * math.pi * i / (window - 1)))
               for i, x in enumerate(seg)]
        mags_db = []
        for k in range(window // 2 + 1):
            re = sum(x * math.cos(2 * math.pi * k * i / window) for i, x in enumerate(win))
            im = -sum(x * math.sin(2 * math.pi * k * i / window) for i, x in enumerate(win))
            mag = math.hypot(re, im) / (window / 2)
            mags_db.append(round(20 * math.log10(mag), 3) if mag > 1e-12 else -240.0)
        frames.append({"t_s": start / sample_rate, "magnitudes_db": mags_db})
    return {"sample_rate": sample_rate, "window": window, "hop": hop,
            "freqs_hz": [round(k * sample_rate / window, 3) for k in range(window // 2 + 1)],
            "frames": frames}

# 494/495 -- Volume (track fader) vs gain (clip) -----------------------------
VOLUME_DB_RANGE = (-144.0, 12.0)   # SoundCraft mix.volume
CLIP_GAIN_DB_RANGE = (-60.0, 12.0)  # core operations audio.set_gain

def clamp_db(db: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, _finite(db, "db")))

def volume_plan(track_id: str, db: float | None = None,
                delta_db: float | None = None, current_db: float = 0.0) -> dict:
    if not track_id:
        raise ValueError("track_id required")
    if (db is None) == (delta_db is None):
        raise ValueError("give exactly one of db / delta_db (mix.volume contract)")
    target = db if db is not None else _finite(current_db, "current_db") + _finite(delta_db, "delta_db")
    clamped = clamp_db(target, *VOLUME_DB_RANGE)
    return {"track_id": track_id, "db": clamped, "clamped": clamped != target,
            "linear": db_to_linear(clamped), "engine_cmd": "mix.volume"}

def clip_gain_plan(clip_id: str, gain_db: float) -> dict:
    if not clip_id:
        raise ValueError("clip_id required")
    g = _finite(gain_db, "gain_db")
    if not CLIP_GAIN_DB_RANGE[0] <= g <= CLIP_GAIN_DB_RANGE[1]:
        raise ValueError(f"gain_db outside {CLIP_GAIN_DB_RANGE} (core rejects, no clamp)")
    return {"clip_id": clip_id, "gain_db": g, "linear": db_to_linear(g),
            "engine_op": "audio.set_gain"}

def db_to_linear(db: float) -> float:
    return 0.0 if db <= -144.0 else 10 ** (_finite(db, "db") / 20.0)

def linear_to_db(linear: float) -> float:
    v = _finite(linear, "linear")
    if v < 0:
        raise ValueError("linear>=0")
    return -144.0 if v == 0 else max(-144.0, 20 * math.log10(v))

# 496 -- Panoramique (equal-power) -------------------------------------------
def pan_gains(pan: float) -> tuple[float, float]:
    """Mono -> stereo, constant power: pan -1=left, 0=center (-3 dB/side), +1=right."""
    p = _finite(pan, "pan")
    if not -1.0 <= p <= 1.0:
        raise ValueError("pan in -1..1 (mix.pan contract)")
    angle = (p + 1) * math.pi / 4
    return (math.cos(angle), math.sin(angle))

def pan_plan(track_id: str, pan: float, channels: int = 1,
             index: int | None = None) -> dict:
    if not track_id or channels < 1:
        raise ValueError("track_id and channels>=1 required")
    if channels == 2 and index not in (0, 1):
        raise ValueError("stereo track: index 0 (left) or 1 (right) required (mix.pan)")
    if channels == 1 and index not in (None, 0):
        raise ValueError("mono track: only panner index 0")
    left, right = pan_gains(pan)
    return {"track_id": track_id, "pan": float(pan), "index": index or 0,
            "left_gain": left, "right_gain": right, "engine_cmd": "mix.pan"}

# 497 -- Balance stereo (attenuation only, never boosts) ---------------------
def balance_gains(balance: float) -> tuple[float, float]:
    """Stereo balance: turning right only lowers the left channel (unlike pan)."""
    b = _finite(balance, "balance")
    if not -1.0 <= b <= 1.0:
        raise ValueError("balance in -1..1")
    return (1.0 - max(0.0, b), 1.0 - max(0.0, -b))

# 498 -- Surround -------------------------------------------------------------
def surround_plan(track_id: str, x: float = 0.0, y: float = 1.0, z: float = 0.0,
                  divergence: float = 0.0, center: float = 0.0,
                  lfe_db: float = -144.0) -> dict:
    """Validate/clamp mix.surround_pan fields; weights are a plan, not VBAP DSP."""
    if not track_id:
        raise ValueError("track_id required")
    x, y = clamp_db(x, -1, 1), clamp_db(y, -1, 1)          # left..right, back..front
    z, div = clamp_db(z, 0, 1), clamp_db(divergence, 0, 1)
    center, lfe = clamp_db(center, 0, 100), clamp_db(lfe_db, *VOLUME_DB_RANGE)
    front = (y + 1) / 2
    return {"track_id": track_id, "x": x, "y": y, "z": z, "divergence": div,
            "center": center, "lfe_db": lfe, "engine_cmd": "mix.surround_pan",
            "weights": {"front_left": front * (1 - x) / 2, "front_right": front * (1 + x) / 2,
                        "back_left": (1 - front) * (1 - x) / 2,
                        "back_right": (1 - front) * (1 + x) / 2, "height": z}}

# 499 -- Mixage multicanal ----------------------------------------------------
LAYOUTS = {  # subset of SoundCraft setup.main_format, channel order explicit
    "mono": ["C"], "stereo": ["L", "R"], "LCR": ["L", "C", "R"],
    "Quad": ["L", "R", "Ls", "Rs"], "5.0": ["L", "R", "C", "Ls", "Rs"],
    "5.1": ["L", "R", "C", "LFE", "Ls", "Rs"],
    "7.1": ["L", "R", "C", "LFE", "Ls", "Rs", "Lrs", "Rrs"],
    "7.1.4": ["L", "R", "C", "LFE", "Ls", "Rs", "Lrs", "Rrs",
              "Ltf", "Rtf", "Ltr", "Rtr"],
    "9.1.6": ["L", "R", "C", "LFE", "Ls", "Rs", "Lrs", "Rrs", "Lw", "Rw",
              "Ltf", "Rtf", "Ltm", "Rtm", "Ltr", "Rtr"],
}

def layout_channels(fmt: str) -> list[str]:
    if fmt not in LAYOUTS:
        raise ValueError(f"unknown format {fmt!r}; known: {sorted(LAYOUTS)}")
    return list(LAYOUTS[fmt])

def fold_down_51_to_stereo(ch: dict[str, float]) -> tuple[float, float]:
    """ITU-style 5.1 -> stereo: L + 0.707*C + 0.707*Ls (LFE dropped)."""
    for k, v in ch.items():
        if k not in LAYOUTS["5.1"]:
            raise ValueError(f"channel {k!r} not in 5.1")
        _finite(v, k)
    c = math.sqrt(0.5)
    return (ch.get("L", 0.0) + c * ch.get("C", 0.0) + c * ch.get("Ls", 0.0),
            ch.get("R", 0.0) + c * ch.get("C", 0.0) + c * ch.get("Rs", 0.0))

def multichannel_mix_plan(fmt: str, track_ids: list[str]) -> dict:
    chans = layout_channels(fmt)
    if not track_ids or len(set(track_ids)) != len(track_ids):
        raise ValueError("unique non-empty track_ids required")
    return {"format": fmt, "channels": chans, "channel_count": len(chans),
            "track_ids": list(track_ids), "engine_cmd": "setup.main_format",
            "fold_down_stereo": fmt == "5.1"}

# 500/501 -- Automation du volume / du panoramique ----------------------------
@dataclass(frozen=True)
class Breakpoint:
    at_s: float
    value: float
    def __post_init__(self):
        if _finite(self.at_s, "at_s") < 0:
            raise ValueError("at_s>=0")
        _finite(self.value, "value")

def automation_lane(param: str, points: list[Breakpoint]) -> dict:
    """Sorted, deduplicated (last wins) lane; value range checked per param."""
    ranges = {"volume": VOLUME_DB_RANGE, "pan": (-1.0, 1.0)}
    if param not in ranges:
        raise ValueError("param volume|pan (automation.set_point contract)")
    if not points:
        raise ValueError("at least one breakpoint")
    lo, hi = ranges[param]
    by_at = {p.at_s: clamp_db(p.value, lo, hi) for p in points}
    return {"param": param, "engine_cmd": "automation.set_point",
            "points": [{"at_s": at, "value": by_at[at]} for at in sorted(by_at)]}

def automation_value_at(lane: dict, at_s: float) -> float:
    """Linear interpolation; holds first/last value outside the lane."""
    t = _finite(at_s, "at_s")
    pts = lane["points"]
    if t <= pts[0]["at_s"]:
        return pts[0]["value"]
    if t >= pts[-1]["at_s"]:
        return pts[-1]["value"]
    for a, b in zip(pts, pts[1:]):
        if a["at_s"] <= t <= b["at_s"]:
            r = (t - a["at_s"]) / (b["at_s"] - a["at_s"])
            return a["value"] + r * (b["value"] - a["value"])
    raise AssertionError("unreachable")

def ducking_volume_lane(voice_ranges: list[tuple[float, float]], amount_db: float = 10.0,
                        attack_s: float = 0.1, release_s: float = 0.4,
                        base_db: float = 0.0) -> dict:
    """Plan of automation.ducking: -amount_db under voice (skill rule: ~-10 dB)."""
    if amount_db <= 0 or attack_s < 0 or release_s < 0:
        raise ValueError("amount_db>0, attack/release>=0")
    pts: list[Breakpoint] = []
    for start, end in sorted(voice_ranges):
        if start < 0 or end <= start:
            raise ValueError("voice range 0<=start<end")
        pts += [Breakpoint(max(0.0, start - attack_s), base_db),
                Breakpoint(start, base_db - amount_db),
                Breakpoint(end, base_db - amount_db),
                Breakpoint(end + release_s, base_db)]
    if not pts:
        raise ValueError("at least one voice range")
    return automation_lane("volume", pts)
