"""Meter de référence pur : LUFS pondéré K (portes BS.1770) + true-peak 4x.

Calculs déterministes sur échantillons fournis par l'appelant. Ce n'est
pas un meter certifié EBU R128 : c'est le calcul de référence du contrat,
à porter en Rust (SoundCraft) et à confronter à un meter de référence
avant toute promesse produit.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

from .contract import (
    METER_FLOOR_DB,
    MeterReading,
    validate_channels,
    validate_sample_rate_hz,
)

__all__ = ["k_weighting_coefficients", "measure", "true_peak_linear"]

_OFFSET_LUFS = -0.691  # constante BS.1770


def k_weighting_coefficients(sample_rate_hz: int) -> tuple[tuple, tuple]:
    """Coefficients des 2 étages K (shelf + passe-haut), transformée bilinéaire.

    À 48 kHz, on retrouve les coefficients publiés BS.1770 :
    étage 1 b≈[1.53512485958697, -2.69169618940638, 1.19839281085285],
    a≈[1, -1.69065929318241, 0.73248077421585] ;
    étage 2 b=[1, -2, 1], a≈[1, -1.99004745483398, 0.99007225036621].
    """
    fs = validate_sample_rate_hz(sample_rate_hz)
    # Étage 1 : shelf hautes fréquences.
    f0, gain_db, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = math.tan(math.pi * f0 / fs)
    vh = 10.0 ** (gain_db / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k / q + k * k
    b1 = ((vh + vb * k / q + k * k) / a0,
          2.0 * (k * k - vh) / a0,
          (vh - vb * k / q + k * k) / a0)
    a1 = (1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0)
    # Étage 2 : passe-haut (pondération RLB).
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / fs)
    a0 = 1.0 + k / q + k * k
    b2 = (1.0, -2.0, 1.0)
    a2 = (1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0)
    return (b1, a1), (b2, a2)


def _biquad(x: Sequence[float], b: tuple, a: tuple) -> list[float]:
    y = [0.0] * len(x)
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for i, v in enumerate(x):
        out = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        y[i] = out
        x2, x1 = x1, v
        y2, y1 = y1, out
    return y


# Noyaux sinc fenêtrés (Hann, rayon 8) pour les phases 1/4, 1/2, 3/4.
_RADIUS = 8


def _sinc_kernels() -> tuple[tuple[float, ...], ...]:
    noyaux = []
    for phase in (0.25, 0.5, 0.75):
        noyau = []
        for k in range(-_RADIUS + 1, _RADIUS + 1):
            t = phase - k
            sinc = 1.0 if t == 0 else math.sin(math.pi * t) / (math.pi * t)
            fenetre = 0.5 + 0.5 * math.cos(math.pi * t / _RADIUS)
            noyau.append(sinc * fenetre)
        somme = sum(noyau)  # gain DC = 1 exact, pas d'overshoot systématique
        noyaux.append(tuple(v / somme for v in noyau))
    return tuple(noyaux)


_KERNELS = _sinc_kernels()


def true_peak_linear(canal: Sequence[float]) -> float:
    """Pic inter-échantillon estimé, suréchantillonnage 4x.

    L'interpolation n'est évaluée que là où le support du noyau est
    entièrement dans le signal (pas d'extrapolation de bord inventée) ;
    aux bords et pour les signaux très courts, seul le pic échantillon
    compte. Convention explicite du prototype, à aligner en Rust.
    """
    pic = max((abs(v) for v in canal), default=0.0)
    n = len(canal)
    for i in range(_RADIUS - 1, n - _RADIUS):
        fenetre = canal[i - _RADIUS + 1: i + _RADIUS + 1]  # i-7 .. i+8
        for noyau in _KERNELS:
            v = abs(sum(c * s for c, s in zip(noyau, fenetre)))
            if v > pic:
                pic = v
    return pic


def _db_ou_none(lineaire: float) -> Optional[float]:
    """dB d'une amplitude linéaire ; None sous le plancher explicite."""
    if lineaire <= 0.0:
        return None
    db = 20.0 * math.log10(lineaire)
    return db if db >= METER_FLOOR_DB else None


def _lufs_ou_none(mean_square: float) -> Optional[float]:
    if mean_square <= 0.0:
        return None
    lufs = _OFFSET_LUFS + 10.0 * math.log10(mean_square)
    return lufs if lufs >= METER_FLOOR_DB else None


def measure(channels: Sequence[Sequence[float]], sample_rate_hz: int) -> MeterReading:
    """Mesure bornée d'un signal mono/stéréo. Refuse NaN/infini/hors bornes."""
    fs = validate_sample_rate_hz(sample_rate_hz)
    canaux = validate_channels(channels, "channels")
    n = len(canaux[0])
    duree_s = n / fs

    pic_echantillon = max(abs(v) for c in canaux for v in c)
    is_silent = pic_echantillon == 0.0
    rms = math.sqrt(sum(v * v for c in canaux for v in c) / (n * len(canaux)))
    pic_vrai = max(true_peak_linear(c) for c in canaux)

    # z[i] = somme pondérée des carrés K par échantillon (poids L/R = 1).
    (b1, a1), (b2, a2) = k_weighting_coefficients(fs)
    z = [0.0] * n
    for canal in canaux:
        filtre = _biquad(_biquad(canal, b1, a1), b2, a2)
        for i, v in enumerate(filtre):
            z[i] += v * v
    prefixe = [0.0] * (n + 1)
    for i, v in enumerate(z):
        prefixe[i + 1] = prefixe[i] + v

    def fenetre_ms(debut: int, longueur: int) -> float:
        return (prefixe[debut + longueur] - prefixe[debut]) / longueur

    bloc = int(round(0.400 * fs))
    pas = int(round(0.100 * fs))
    if n < bloc:
        gating = "single_block_short_signal"
        blocs_ms = [fenetre_ms(0, n)]
        momentary = _lufs_ou_none(blocs_ms[0])
        short_term = momentary
        integre = momentary
        below_gate = integre is None
    else:
        gating = "bs1770_gated"
        debuts = list(range(0, n - bloc + 1, pas))
        blocs_ms = [fenetre_ms(d, bloc) for d in debuts]
        momentary = _lufs_ou_none(max(blocs_ms))
        fenetre_st = min(n, int(round(3.0 * fs)))
        short_term = _lufs_ou_none(max(
            fenetre_ms(d, fenetre_st) for d in range(0, n - fenetre_st + 1, pas)
        ))
        # Porte absolue -70 LUFS, puis porte relative -10 LU (BS.1770).
        retenus = [ms for ms in blocs_ms
                   if ms > 0 and _OFFSET_LUFS + 10.0 * math.log10(ms) > METER_FLOOR_DB]
        if not retenus:
            integre, below_gate = None, True
        else:
            moyenne = sum(retenus) / len(retenus)
            seuil_relatif = _OFFSET_LUFS + 10.0 * math.log10(moyenne) - 10.0
            finaux = [ms for ms in retenus
                      if _OFFSET_LUFS + 10.0 * math.log10(ms) > seuil_relatif]
            integre = _lufs_ou_none(sum(finaux) / len(finaux))
            below_gate = integre is None

    return MeterReading(
        integrated_lufs=integre,
        momentary_max_lufs=momentary,
        short_term_max_lufs=short_term,
        true_peak_dbtp=_db_ou_none(pic_vrai),
        sample_peak_dbfs=_db_ou_none(pic_echantillon),
        rms_dbfs=_db_ou_none(rms),
        duration_s=duree_s,
        sample_rate_hz=fs,
        channels=len(canaux),
        is_silent=is_silent,
        below_absolute_gate=below_gate,
        gating=gating,
    )
