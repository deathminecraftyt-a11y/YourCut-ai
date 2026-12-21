"""Restauration de dialogue P1 — chaîne native, non destructive.

Constat d'audit (``docs/parite/audio.md`` P1/P5) : aucune réduction de
bruit, aucun dé-click/dé-hum/dé-plosive, aucun dialogue leveler.

Chaîne pure (ordre fixe, chaque étage débrayable) :

1. dé-click : pic isolé dont les voisins s'accordent -> interpolé ;
2. passe-haut biquad (ronronnement, plosives, DC) ;
3. dé-hum : notches biquad au fondamental 50/60 Hz + harmoniques ;
4. réduction de bruit spectrale (STFT radix-2 maison, Hann, overlap-add)
   à profil appris sur une sélection de bruit seul, ou estimé par
   percentile bas par bande si aucune sélection n'est fournie ;
5. dé-esseur dynamique (atténue la composante haute fréquence quand
   elle domine, signe de sibilance) ;
6. dialogue leveler : gain lent vers un RMS cible, jamais de remontée
   du silence (le bruit de fond ne doit pas respirer) ;
7. plafond de sortie avec comptage des échantillons limités.

Honnêteté : l'écrêtage source n'est pas « restauré » (compté et
signalé), la réparation spectrale interactive type RX est hors
périmètre, et le rapport avant/après accompagne toujours le résultat.
L'entrée n'est jamais mutée.
"""

from __future__ import annotations

import cmath
import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from .common import (
    AudioContractError,
    check_channels,
    check_range,
    check_sample_rate,
    db_to_linear,
    linear_to_db,
    peak,
    rms,
)

__all__ = [
    "DialogueConfig",
    "DialogueResult",
    "preset_dialogue_leger",
    "preset_dialogue_telephone",
    "preset_dialogue_voix_ia",
    "process_dialogue",
]


@dataclass(frozen=True)
class DialogueConfig:
    highpass_hz: Optional[float] = 70.0
    hum_hz: Optional[float] = None          # 50.0 ou 60.0
    hum_harmonics: int = 3
    hum_q: float = 12.0  # assez étroit, transitoire court (~Q/f)
    declick_threshold: Optional[float] = 0.25
    noise_reduction: float = 0.0            # 0..1 (0 = étage éteint)
    noise_range_s: Optional[tuple[float, float]] = None
    deess_amount: float = 0.0               # 0..1
    leveler_target_rms_db: Optional[float] = None
    leveler_max_gain_db: float = 12.0
    leveler_max_cut_db: float = 12.0
    ceiling_db: float = -1.0

    def __post_init__(self) -> None:
        if self.highpass_hz is not None:
            check_range(self.highpass_hz, "highpass_hz", 20.0, 400.0)
        if self.hum_hz is not None and self.hum_hz not in (50.0, 60.0):
            raise AudioContractError(
                "invalid_dialogue", "hum_hz : 50.0, 60.0 ou None requis.")
        if isinstance(self.hum_harmonics, bool) \
                or not isinstance(self.hum_harmonics, int) \
                or not 1 <= self.hum_harmonics <= 8:
            raise AudioContractError(
                "invalid_dialogue", "hum_harmonics : entier 1..8 requis.")
        check_range(self.hum_q, "hum_q", 2.0, 100.0)
        if self.declick_threshold is not None:
            check_range(self.declick_threshold, "declick_threshold",
                        0.02, 1.0)
        check_range(self.noise_reduction, "noise_reduction", 0.0, 1.0)
        if self.noise_range_s is not None:
            start, end = self.noise_range_s
            check_range(start, "noise_range_s[0]", 0.0, 86400.0)
            check_range(end, "noise_range_s[1]", 0.0, 86400.0)
            if end <= start:
                raise AudioContractError(
                    "invalid_dialogue",
                    "noise_range_s : fin strictement après le début.")
            if self.noise_reduction == 0.0:
                raise AudioContractError(
                    "invalid_dialogue",
                    "noise_range_s fourni mais noise_reduction=0 : "
                    "profil appris jamais utilisé, refusé.")
        check_range(self.deess_amount, "deess_amount", 0.0, 1.0)
        if self.leveler_target_rms_db is not None:
            check_range(self.leveler_target_rms_db,
                        "leveler_target_rms_db", -40.0, -6.0)
        check_range(self.leveler_max_gain_db, "leveler_max_gain_db",
                    0.0, 24.0)
        check_range(self.leveler_max_cut_db, "leveler_max_cut_db",
                    0.0, 24.0)
        check_range(self.ceiling_db, "ceiling_db", -12.0, 0.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "highpass_hz": self.highpass_hz,
            "hum_hz": self.hum_hz,
            "hum_harmonics": self.hum_harmonics,
            "hum_q": self.hum_q,
            "declick_threshold": self.declick_threshold,
            "noise_reduction": self.noise_reduction,
            "noise_range_s": (list(self.noise_range_s)
                              if self.noise_range_s else None),
            "deess_amount": self.deess_amount,
            "leveler_target_rms_db": self.leveler_target_rms_db,
            "leveler_max_gain_db": self.leveler_max_gain_db,
            "leveler_max_cut_db": self.leveler_max_cut_db,
            "ceiling_db": self.ceiling_db,
        }

    def config_hash(self) -> str:
        canonical = json.dumps(self.to_dict(), sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        return "sha256:" + hashlib.sha256(canonical).hexdigest()


def preset_dialogue_leger() -> DialogueConfig:
    """Voix déjà propre : sécurité seulement, aucune coloration."""
    return DialogueConfig(noise_reduction=0.0, deess_amount=0.2)


def preset_dialogue_telephone(hum_hz: float = 50.0) -> DialogueConfig:
    """Enregistrement téléphone/tablette : hum, souffle, niveau instable."""
    return DialogueConfig(
        highpass_hz=80.0, hum_hz=hum_hz, hum_harmonics=4,
        noise_reduction=0.7, deess_amount=0.4,
        leveler_target_rms_db=-20.0)


def preset_dialogue_voix_ia() -> DialogueConfig:
    """Voix synthétique : pas de hum, sibilance et niveau à régulariser."""
    return DialogueConfig(
        highpass_hz=60.0, hum_hz=None, noise_reduction=0.25,
        deess_amount=0.5, leveler_target_rms_db=-19.0)


@dataclass(frozen=True)
class DialogueResult:
    channels: tuple[tuple[float, ...], ...]
    sample_rate: int
    config: DialogueConfig
    report: dict[str, Any]


# --- biquads (RBJ) -----------------------------------------------------

def _biquad(samples: list[float], b: tuple[float, float, float],
            a: tuple[float, float, float]) -> list[float]:
    b0, b1, b2 = b
    _, a1, a2 = a
    out: list[float] = []
    x1 = x2 = y1 = y2 = 0.0
    for x in samples:
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        out.append(y)
        x2, x1 = x1, x
        y2, y1 = y1, y
    return out


def _highpass(samples: list[float], sr: int, freq: float) -> list[float]:
    w = 2.0 * math.pi * freq / sr
    alpha = math.sin(w) / (2.0 * 0.7071)
    cos_w = math.cos(w)
    a0 = 1.0 + alpha
    b = ((1.0 + cos_w) / 2.0 / a0, -(1.0 + cos_w) / a0,
         (1.0 + cos_w) / 2.0 / a0)
    a = (1.0, -2.0 * cos_w / a0, (1.0 - alpha) / a0)
    return _biquad(samples, b, a)


def _notch(samples: list[float], sr: int, freq: float,
           q: float) -> list[float]:
    w = 2.0 * math.pi * freq / sr
    alpha = math.sin(w) / (2.0 * q)
    cos_w = math.cos(w)
    a0 = 1.0 + alpha
    b = (1.0 / a0, -2.0 * cos_w / a0, 1.0 / a0)
    a = (1.0, -2.0 * cos_w / a0, (1.0 - alpha) / a0)
    return _biquad(samples, b, a)


def _goertzel_db(samples: Sequence[float], sr: int, freq: float) -> float:
    if not samples:
        return -120.0
    w = 2.0 * math.pi * freq / sr
    coeff = 2.0 * math.cos(w)
    s1 = s2 = 0.0
    for x in samples:
        s0 = x + coeff * s1 - s2
        s2, s1 = s1, s0
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    amplitude = 2.0 * math.sqrt(max(power, 0.0)) / len(samples)
    return linear_to_db(amplitude)


# --- dé-click ----------------------------------------------------------

def _declick(samples: list[float], threshold: float) -> tuple[list[float], int]:
    out = list(samples)
    repaired = 0
    for i in range(1, len(out) - 1):
        left, centre, right = samples[i - 1], samples[i], samples[i + 1]
        predicted = (left + right) / 2.0
        # Les voisins d'une voix pentue diffèrent légitimement ; ce qui
        # signe le click, c'est l'écart au centre prédit, pas la pente.
        neighbours_agree = abs(left - right) < threshold
        if neighbours_agree and abs(centre - predicted) > threshold:
            out[i] = predicted
            repaired += 1
    return out, repaired


# --- réduction spectrale ----------------------------------------------

def _fft(values: list[complex], invert: bool) -> list[complex]:
    n = len(values)
    if n == 1:
        return values
    even = _fft(values[0::2], invert)
    odd = _fft(values[1::2], invert)
    angle = (2.0 if invert else -2.0) * math.pi / n
    out = [0j] * n
    for k in range(n // 2):
        t = cmath.exp(1j * angle * k) * odd[k]
        out[k] = even[k] + t
        out[k + n // 2] = even[k] - t
    return out


def _spectral_denoise(samples: list[float], sr: int, amount: float,
                      noise_range_s: Optional[tuple[float, float]],
                      ) -> tuple[list[float], str]:
    frame = 1024 if sr >= 16000 else 512
    hop = frame // 2
    window = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / frame)
              for i in range(frame)]
    padded = [0.0] * hop + samples + [0.0] * frame
    starts = list(range(0, len(padded) - frame + 1, hop))
    spectra: list[list[complex]] = []
    for start in starts:
        spectra.append(_fft(
            [complex(padded[start + i] * window[i], 0.0)
             for i in range(frame)], invert=False))

    bins = frame // 2 + 1
    if noise_range_s is not None:
        lo = int(noise_range_s[0] * sr) + hop
        hi = int(noise_range_s[1] * sr) + hop
        chosen = [s for s, st in zip(spectra, starts)
                  if lo <= st + frame // 2 <= hi]
        if not chosen:
            raise AudioContractError(
                "invalid_dialogue",
                "noise_range_s ne couvre aucune trame d'analyse : "
                "élargir la sélection de bruit seul.")
        profile = [sum(abs(s[b]) for s in chosen) / len(chosen)
                   for b in range(bins)]
        source = "learned_selection"
    else:
        profile = []
        for b in range(bins):
            magnitudes = sorted(abs(s[b]) for s in spectra)
            profile.append(magnitudes[int(0.10 * (len(magnitudes) - 1))])
        source = "estimated_percentile"

    floor = 1.0 - 0.92 * amount
    previous_gain = [1.0] * bins
    out = [0.0] * len(padded)
    norm = [0.0] * len(padded)
    for spectrum, start in zip(spectra, starts):
        cleaned = [0j] * frame
        for b in range(bins):
            magnitude = abs(spectrum[b])
            noise = profile[b]
            wiener = 1.0 - amount * (noise * noise) / (
                magnitude * magnitude + 1e-12)
            gain = max(floor, min(1.0, wiener))
            gain = 0.6 * previous_gain[b] + 0.4 * gain  # anti-musical
            previous_gain[b] = gain
            cleaned[b] = spectrum[b] * gain
            if 0 < b < frame // 2:
                cleaned[frame - b] = spectrum[frame - b] * gain
        time = _fft(cleaned, invert=True)
        for i in range(frame):
            out[start + i] += (time[i].real / frame) * window[i]
            norm[start + i] += window[i] * window[i]
    result = [out[i + hop] / norm[i + hop] if norm[i + hop] > 1e-9 else 0.0
              for i in range(len(samples))]
    return result, source


# --- dé-esseur ---------------------------------------------------------

def _deess(samples: list[float], sr: int, amount: float) -> list[float]:
    attack = math.exp(-1.0 / (0.002 * sr))
    release = math.exp(-1.0 / (0.060 * sr))
    hf_env = broad_env = gain_smooth = 0.0
    out: list[float] = []
    previous = 0.0
    for x in samples:
        hf = x - previous
        previous = x
        for_env = abs(hf)
        coeff = attack if for_env > hf_env else release
        hf_env = coeff * hf_env + (1.0 - coeff) * for_env
        coeff = attack if abs(x) > broad_env else release
        broad_env = coeff * broad_env + (1.0 - coeff) * abs(x)
        ratio = hf_env / (broad_env + 1e-9)
        excess = max(0.0, min(1.0, (ratio - 0.35) / 0.65))
        target = amount * 0.8 * excess
        coeff = attack if target > gain_smooth else release
        gain_smooth = coeff * gain_smooth + (1.0 - coeff) * target
        out.append(x - gain_smooth * hf)
    return out


# --- leveler -----------------------------------------------------------

def _leveler(channels: list[list[float]], sr: int,
             cfg: DialogueConfig) -> list[list[float]]:
    assert cfg.leveler_target_rms_db is not None
    n = len(channels[0])
    window = max(1, int(0.400 * sr))
    hop = max(1, int(0.100 * sr))
    centres: list[int] = []
    gains_db: list[float] = []
    for start in range(0, n, hop):
        segment = [sum(ch[i] for ch in channels) / len(channels)
                   for i in range(start, min(n, start + window))]
        level_db = linear_to_db(rms(segment))
        if level_db < -55.0:
            gain_db = 0.0  # silence : ne jamais remonter le fond
        else:
            gain_db = max(-cfg.leveler_max_cut_db,
                          min(cfg.leveler_max_gain_db,
                              cfg.leveler_target_rms_db - level_db))
        centres.append(min(n - 1, start + len(segment) // 2))
        gains_db.append(gain_db)
    gains: list[float] = []
    idx = 0
    for i in range(n):
        while idx + 1 < len(centres) and centres[idx + 1] < i:
            idx += 1
        if idx + 1 < len(centres) and centres[idx] <= i:
            span = max(1, centres[idx + 1] - centres[idx])
            frac = min(1.0, (i - centres[idx]) / span)
            gain_db = gains_db[idx] * (1.0 - frac) + gains_db[idx + 1] * frac
        else:
            gain_db = gains_db[idx] if gains_db else 0.0
        gains.append(db_to_linear(gain_db))
    return [[ch[i] * gains[i] for i in range(n)] for ch in channels]


# --- chaîne complète ---------------------------------------------------

def process_dialogue(
    channels: Sequence[Sequence[float]],
    sample_rate: int,
    config: DialogueConfig,
) -> DialogueResult:
    sr = check_sample_rate(sample_rate)
    if not isinstance(config, DialogueConfig):
        raise AudioContractError(
            "invalid_dialogue", "DialogueConfig typée requise.")
    work = check_channels(channels, "channels")
    original = [list(ch) for ch in work]
    warnings: list[str] = []

    clipped_in = sum(1 for ch in original for s in ch if abs(s) >= 0.999)
    if clipped_in:
        warnings.append(
            f"ecrêtage source : {clipped_in} échantillon(s) à pleine "
            "échelle, non restaurable(s) par cette chaîne.")
    if all(peak(ch) == 0.0 for ch in original):
        warnings.append("signal entièrement silencieux.")

    clicks = 0
    if config.declick_threshold is not None:
        repaired_channels = []
        for ch in work:
            fixed, count = _declick(ch, config.declick_threshold)
            repaired_channels.append(fixed)
            clicks += count
        work = repaired_channels

    if config.highpass_hz is not None:
        work = [_highpass(ch, sr, config.highpass_hz) for ch in work]

    hum_before = hum_after = None
    if config.hum_hz is not None:
        hum_before = _goertzel_db(original[0], sr, config.hum_hz)
        for harmonic in range(1, config.hum_harmonics + 1):
            freq = config.hum_hz * harmonic
            if freq < sr / 2.0 * 0.9:
                work = [_notch(ch, sr, freq, config.hum_q) for ch in work]
        hum_after = _goertzel_db(work[0], sr, config.hum_hz)

    noise_source = None
    if config.noise_reduction > 0.0:
        denoised = []
        for ch in work:
            cleaned, noise_source = _spectral_denoise(
                ch, sr, config.noise_reduction, config.noise_range_s)
            denoised.append(cleaned)
        work = denoised
        if noise_source == "estimated_percentile":
            warnings.append(
                "profil de bruit estimé (percentile), pas appris sur "
                "une sélection : vérifier à l'écoute, artefacts possibles.")

    if config.deess_amount > 0.0:
        work = [_deess(ch, sr, config.deess_amount) for ch in work]

    if config.leveler_target_rms_db is not None:
        work = _leveler(work, sr, config)

    ceiling = db_to_linear(config.ceiling_db)
    limited = 0
    final: list[tuple[float, ...]] = []
    for ch in work:
        out_ch = []
        for sample in ch:
            if abs(sample) > ceiling:
                limited += 1
                sample = math.copysign(ceiling, sample)
            out_ch.append(sample)
        final.append(tuple(out_ch))
    if limited:
        warnings.append(
            f"plafond {config.ceiling_db} dBFS : {limited} "
            "échantillon(s) limité(s).")

    def stats(chans: Sequence[Sequence[float]]) -> dict[str, float]:
        flat = [s for ch in chans for s in ch]
        return {
            "peak_db": round(linear_to_db(peak(flat)), 3),
            "rms_db": round(linear_to_db(rms(flat)), 3),
            "dc_offset": round(sum(flat) / len(flat), 6) if flat else 0.0,
        }

    report: dict[str, Any] = {
        "config_hash": config.config_hash(),
        "config": config.to_dict(),
        "before": stats(original),
        "after": stats(final),
        "clicks_repaired": clicks,
        "clipped_input_samples": clipped_in,
        "limited_output_samples": limited,
        "noise_profile_source": noise_source,
        "warnings": warnings,
    }
    if hum_before is not None:
        report["hum_db_before"] = round(hum_before, 3)
        report["hum_db_after"] = round(hum_after or -120.0, 3)
    return DialogueResult(
        channels=tuple(final), sample_rate=sr, config=config,
        report=report)
