"""Agent 053 — pure-logic colour pipeline helpers (stdlib only).

Covers catalogue ids 458-466 (colour grading / colour management):
shot harmonisation statistics, ACEScg (AP1) matrices derived from primaries,
custom colour spaces (SMPTE RP 177), tone mapping and gamma. No file, shell
or network access: callers pass asset_id-resolved statistics / values only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Vec3 = tuple[float, float, float]
Mat3 = tuple[Vec3, Vec3, Vec3]

# CIE xy primaries (r, g, b) and D65 white.
PRIMARIES: dict[str, tuple[Vec3, Vec3]] = {
    # name: ((rx,ry),(gx,gy),(bx,by)) flattened below via helper tables
}
_XY: dict[str, tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = {
    "rec709": ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060)),
    "rec2020": ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046)),
    "p3_d65": ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060)),
    # ACES AP1 (ACEScg) primaries, D60 white handled by caller adaptation note.
    "acescg_ap1": ((0.713, 0.293), (0.165, 0.830), (0.128, 0.044)),
    # ACES AP0 primaries.
    "aces_ap0": ((0.7347, 0.2653), (0.0000, 1.0000), (0.0001, -0.0770)),
}
D65: tuple[float, float] = (0.3127, 0.3290)
D60: tuple[float, float] = (0.32168, 0.33767)


def _xy_to_xyz(x: float, y: float) -> Vec3:
    if y == 0:
        raise ValueError("primary y must be non-zero")
    return (x / y, 1.0, (1.0 - x - y) / y)


def _mat_vec(m: Mat3, v: Vec3) -> Vec3:
    return tuple(sum(m[i][j] * v[j] for j in range(3)) for i in range(3))  # type: ignore[return-value]


def _inverse(m: Mat3) -> Mat3:
    (a, b, c), (d, e, f), (g, h, i) = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-15:
        raise ValueError("singular primaries matrix")
    return (
        ((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det),
        ((f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det),
        ((d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det),
    )


def rgb_to_xyz_matrix(primaries_xy, white_xy=D65) -> Mat3:
    """SMPTE RP 177 normalised primary matrix for any (custom) RGB space."""
    cols = [_xy_to_xyz(x, y) for x, y in primaries_xy]
    p: Mat3 = tuple(tuple(cols[j][i] for j in range(3)) for i in range(3))  # type: ignore[assignment]
    scales = _mat_vec(_inverse(p), _xy_to_xyz(*white_xy))
    return tuple(tuple(p[i][j] * scales[j] for j in range(3)) for i in range(3))  # type: ignore[return-value]


def named_space_matrix(name: str) -> Mat3:
    if name not in _XY:
        raise ValueError(f"unknown colour space: {name!r} (known: {sorted(_XY)})")
    white = D60 if name.startswith("aces") else D65
    return rgb_to_xyz_matrix(_XY[name], white)


def convert_rgb(rgb: Vec3, src: str, dst: str) -> Vec3:
    """Linear-light conversion between named spaces via XYZ (no chromatic
    adaptation beyond each space's own white — documented limitation)."""
    xyz = _mat_vec(named_space_matrix(src), rgb)
    return _mat_vec(_inverse(named_space_matrix(dst)), xyz)


# --- Gamma (466) -----------------------------------------------------------
def gamma_encode(linear: float, gamma: float = 2.4) -> float:
    if gamma <= 0:
        raise ValueError("gamma must be > 0")
    return math.copysign(abs(linear) ** (1.0 / gamma), linear)


def gamma_decode(encoded: float, gamma: float = 2.4) -> float:
    if gamma <= 0:
        raise ValueError("gamma must be > 0")
    return math.copysign(abs(encoded) ** gamma, encoded)


def srgb_encode(linear: float) -> float:
    a = abs(linear)
    v = 12.92 * a if a <= 0.0031308 else 1.055 * a ** (1 / 2.4) - 0.055
    return math.copysign(v, linear)


def srgb_decode(encoded: float) -> float:
    a = abs(encoded)
    v = a / 12.92 if a <= 0.04045 else ((a + 0.055) / 1.055) ** 2.4
    return math.copysign(v, encoded)


# --- Tone mapping (465), HDR->SDR helpers (463/464) ------------------------
def tone_map_reinhard(x: float, white: float = 4.0) -> float:
    if white <= 0:
        raise ValueError("white point must be > 0")
    return x * (1.0 + x / (white * white)) / (1.0 + x) if x >= 0 else x / (1.0 - x)


def tone_map_aces_filmic(x: float) -> float:
    """Narkowicz ACES filmic approximation, clamped to [0,1] for x>=0."""
    if x < 0:
        return x  # preserve sub-black for grading, do not clamp negatives
    return min(1.0, max(0.0, (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)))


def pq_decode(n: float) -> float:
    """ST 2084 EOTF: signal [0,1] -> cd/m2 (absolute, HDR)."""
    if not 0.0 <= n <= 1.0:
        raise ValueError("PQ signal must be in [0,1]")
    m1, m2, c1, c2, c3 = 0.1593017578125, 78.84375, 0.8359375, 18.8515625, 18.6875
    num = max(n ** (1 / m2) - c1, 0.0)
    den = c2 - c3 * n ** (1 / m2)
    return 10000.0 * (num / den) ** (1 / m1) if den > 0 else 10000.0


def pq_encode(nits: float) -> float:
    if nits < 0:
        raise ValueError("luminance must be >= 0")
    m1, m2, c1, c2, c3 = 0.1593017578125, 78.84375, 0.8359375, 18.8515625, 18.6875
    y = (min(nits, 10000.0) / 10000.0) ** m1
    return ((c1 + c2 * y) / (1.0 + c3 * y)) ** m2


# --- Shot harmonisation / camera matching (458/459) ------------------------
@dataclass(frozen=True)
class ChannelStats:
    mean: Vec3
    std: Vec3


def harmonise_gain_offset(source: ChannelStats, reference: ChannelStats,
                          strength: float = 1.0) -> tuple[Vec3, Vec3]:
    """Per-channel gain/offset mapping source stats onto reference stats.

    strength in [0,1] blends toward identity (0 = unchanged)."""
    if not 0.0 <= strength <= 1.0:
        raise ValueError("strength must be in [0,1]")
    gain, offset = [], []
    for c in range(3):
        if source.std[c] <= 0:
            raise ValueError("source std must be > 0 on every channel")
        g = reference.std[c] / source.std[c]
        g = 1.0 + (g - 1.0) * strength
        o = (reference.mean[c] - g * source.mean[c]) * strength
        gain.append(g)
        offset.append(o)
    return tuple(gain), tuple(offset)  # type: ignore[return-value]


def apply_gain_offset(rgb: Vec3, gain: Vec3, offset: Vec3) -> Vec3:
    return tuple(rgb[c] * gain[c] + offset[c] for c in range(3))  # type: ignore[return-value]
