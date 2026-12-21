"""Simulation pure de restauration dialogue + aperçu avant/après.

DSP de référence déterministe, bibliothèque standard uniquement, aucune
E/S : passe-haut unipolaire, retrait du ronflement par projection
sinusoïdale (fondamentale + harmoniques impaires), dé-clic par
détection d'écart à la médiane locale, atténuation du bruit par gain
de trame piloté par la fenêtre bruit mesurée, plafond de crête par
gain statique rapporté. Ce n'est PAS le moteur réel (FFmpeg
``dialogue.py`` / modèle IA) : c'est le contrat mesurable que le
moteur devra satisfaire. Aucune qualité perceptuelle n'est prétendue.

Non-destructif par construction : l'entrée est copiée défensivement,
jamais mutée ; l'aperçu porte le hash SHA-256 de l'original et celui
du dérivé simulé ; ``apply_restore`` recalcule l'aperçu complet,
refuse tout écart (paramètre retouché, signal différent, aperçu
forgé), revérifie le hash de l'original avant/après, et ne rend que
le nouvel asset dérivé.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from .contract import (
    MEASURE_FLOOR_DB,
    DialogueRestoreError,
    DialogueRestoreParams,
    MeasureWindow,
    RestoreRequest,
    canonical_samples_hash,
    validate_channels,
    validate_sample_rate_hz,
)

__all__ = [
    "DialogueMeasure",
    "RestorePreview",
    "RestoreResult",
    "apply_restore",
    "measure_dialogue",
    "preview_restore",
    "simulate_restore",
]

# Perte voix tolérée dans l'aperçu quand preserve_voice=True (dB).
MAX_VOICE_LOSS_DB = 3.0
_FRAME = 256  # trame du gain anti-bruit simulé (échantillons)


def _db(linear: float) -> Optional[float]:
    if linear <= 0.0:
        return None
    v = 20.0 * math.log10(linear)
    return v if v >= MEASURE_FLOOR_DB else None


def _rms(values: Sequence[float]) -> float:
    return math.sqrt(sum(v * v for v in values) / len(values)) if values else 0.0


def _window_slice(
    channels: tuple[tuple[float, ...], ...], rate: int,
    window: Optional[MeasureWindow], nom: str,
) -> Optional[list[float]]:
    if window is None:
        return None
    total = len(channels[0])
    start = int(round(window.start_s * rate))
    end = int(round(window.end_s * rate))
    if start < 0 or end > total or end - start < 16:
        raise DialogueRestoreError(
            "fenetre_hors_signal",
            f"{nom} [{window.start_s}, {window.end_s}) s hors signal "
            f"({total / rate:.3f} s) ou trop courte : refus",
        )
    out: list[float] = []
    for ch in channels:
        out.extend(ch[start:end])
    return out


def _hum_rms_db(
    channels: tuple[tuple[float, ...], ...], rate: int, hum_hz: int
) -> Optional[float]:
    """RMS de la composante ronflement (projection sin/cos, Goertzel)."""
    if hum_hz == 0:
        return None
    total_power = 0.0
    for ch in channels:
        n = len(ch)
        w = 2.0 * math.pi * hum_hz / rate
        s = sum(x * math.sin(w * i) for i, x in enumerate(ch))
        c = sum(x * math.cos(w * i) for i, x in enumerate(ch))
        amp = 2.0 * math.hypot(s, c) / n  # amplitude crête estimée
        total_power += (amp / math.sqrt(2.0)) ** 2
    return _db(math.sqrt(total_power / len(channels)))


@dataclass(frozen=True)
class DialogueMeasure:
    """Mesure bornée à unités explicites ; sous le plancher => None."""

    duration_s: float
    sample_rate_hz: int
    channels: int
    rms_dbfs: Optional[float]
    peak_dbfs: Optional[float]
    dc_offset: float
    noise_rms_dbfs: Optional[float]
    voice_rms_dbfs: Optional[float]
    snr_db: Optional[float]        # voix - bruit, si les deux fenêtres
    hum_rms_dbfs: Optional[float]
    is_silent: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration_s": self.duration_s,
            "sample_rate_hz": self.sample_rate_hz,
            "channels": self.channels,
            "rms_dbfs": self.rms_dbfs,
            "peak_dbfs": self.peak_dbfs,
            "dc_offset": self.dc_offset,
            "noise_rms_dbfs": self.noise_rms_dbfs,
            "voice_rms_dbfs": self.voice_rms_dbfs,
            "snr_db": self.snr_db,
            "hum_rms_dbfs": self.hum_rms_dbfs,
            "is_silent": self.is_silent,
            "units": {
                "duration_s": "s", "sample_rate_hz": "Hz",
                "rms_dbfs": "dBFS", "peak_dbfs": "dBFS",
                "noise_rms_dbfs": "dBFS", "voice_rms_dbfs": "dBFS",
                "snr_db": "dB", "hum_rms_dbfs": "dBFS",
            },
        }


def measure_dialogue(
    channels: Any, sample_rate_hz: Any, request: RestoreRequest
) -> DialogueMeasure:
    rate = validate_sample_rate_hz(sample_rate_hz)
    chans = validate_channels(channels)
    flat = [x for ch in chans for x in ch]
    peak = max(abs(x) for x in flat)
    noise = _window_slice(chans, rate, request.noise_window, "noise_window")
    voice = _window_slice(chans, rate, request.voice_window, "voice_window")
    noise_db = _db(_rms(noise)) if noise is not None else None
    voice_db = _db(_rms(voice)) if voice is not None else None
    snr = (
        voice_db - noise_db
        if voice_db is not None and noise_db is not None else None
    )
    return DialogueMeasure(
        duration_s=len(chans[0]) / rate,
        sample_rate_hz=rate,
        channels=len(chans),
        rms_dbfs=_db(_rms(flat)),
        peak_dbfs=_db(peak),
        dc_offset=sum(flat) / len(flat),
        noise_rms_dbfs=noise_db,
        voice_rms_dbfs=voice_db,
        snr_db=snr,
        hum_rms_dbfs=_hum_rms_db(chans, rate, request.params.hum_hz),
        is_silent=(peak == 0.0),
    )


# --- DSP simulé (déterministe, sans état global) ----------------------

def _highpass(ch: tuple[float, ...], rate: int, fc_hz: float) -> list[float]:
    rc = 1.0 / (2.0 * math.pi * fc_hz)
    dt = 1.0 / rate
    alpha = rc / (rc + dt)
    out: list[float] = []
    prev_x = ch[0]
    prev_y = 0.0
    for x in ch:
        y = alpha * (prev_y + x - prev_x)
        out.append(y)
        prev_x, prev_y = x, y
    return out


def _remove_hum(
    ch: list[float], rate: int, hum_hz: int, harmonics: int, amount: float
) -> list[float]:
    if hum_hz == 0 or amount <= 0.0:
        return list(ch)
    out = list(ch)
    n = len(ch)
    for k in range(harmonics):
        freq = hum_hz * (2 * k + 1)
        if freq >= rate / 2:
            break
        w = 2.0 * math.pi * freq / rate
        s = sum(x * math.sin(w * i) for i, x in enumerate(out))
        c = sum(x * math.cos(w * i) for i, x in enumerate(out))
        a_sin = 2.0 * s / n
        a_cos = 2.0 * c / n
        out = [
            x - amount * (a_sin * math.sin(w * i) + a_cos * math.cos(w * i))
            for i, x in enumerate(out)
        ]
    return out


def _declick(ch: list[float], amount: float) -> tuple[list[float], int]:
    """Remplace les écarts impulsifs à la médiane locale (fenêtre 5)."""
    if amount <= 0.0:
        return list(ch), 0
    out = list(ch)
    fixed = 0
    for i in range(2, len(ch) - 2):
        neigh = sorted((ch[i - 2], ch[i - 1], ch[i + 1], ch[i + 2]))
        median = (neigh[1] + neigh[2]) / 2.0
        spread = max(abs(v - median) for v in neigh)
        deviation = ch[i] - median
        # Clic = écart très supérieur à la dispersion locale du signal.
        if abs(deviation) > max(0.15, 6.0 * spread):
            out[i] = ch[i] - amount * deviation
            fixed += 1
    return out, fixed


def _denoise_frames(
    ch: list[float], noise_rms: float, max_atten_db: float
) -> list[float]:
    """Gain de trame type Wiener simplifié, plancher explicite en dB."""
    if max_atten_db <= 0.0 or noise_rms <= 0.0:
        return list(ch)
    floor_gain = 10.0 ** (-max_atten_db / 20.0)
    gains: list[float] = []
    for start in range(0, len(ch), _FRAME):
        frame = ch[start:start + _FRAME]
        frame_rms = _rms(frame)
        if frame_rms <= noise_rms:
            gain = floor_gain
        else:
            # Part de puissance attribuée au bruit, retirée en gain.
            gain = math.sqrt(max(0.0, 1.0 - (noise_rms / frame_rms) ** 2))
            gain = max(floor_gain, gain)
        gains.append(gain)
    # Lissage inter-trames (rampe linéaire) : pas de marche audible simulée.
    out = list(ch)
    for idx, gain in enumerate(gains):
        prev_gain = gains[idx - 1] if idx > 0 else gain
        start = idx * _FRAME
        for j in range(start, min(start + _FRAME, len(ch))):
            t = (j - start) / _FRAME
            out[j] = ch[j] * (prev_gain + (gain - prev_gain) * t)
    return out


def _dereverb_sim(ch: list[float], amount: float, rate: int) -> list[float]:
    """Simulation grossière : soustraction d'une queue retardée atténuée.

    Ne prétend pas modéliser une réverbération réelle ; sert uniquement
    à borner/ mesurer l'effet d'un paramètre ``dereverb_strength`` dans
    le contrat. Moteur réel non vérifié (voir doc).
    """
    if amount <= 0.0:
        return list(ch)
    delay = max(1, int(round(0.03 * rate)))  # 30 ms
    coef = 0.35 * amount
    return [
        x - (coef * ch[i - delay] if i >= delay else 0.0)
        for i, x in enumerate(ch)
    ]


@dataclass(frozen=True)
class _SimStats:
    clicks_fixed: int
    ceiling_gain_db: float
    is_noop: bool


def _simulate(
    chans: tuple[tuple[float, ...], ...], rate: int, request: RestoreRequest
) -> tuple[tuple[tuple[float, ...], ...], _SimStats]:
    p: DialogueRestoreParams = request.params
    noise = _window_slice(chans, rate, request.noise_window, "noise_window")
    noise_rms = _rms(noise) if noise else 0.0
    strength = p.strength
    out_channels: list[tuple[float, ...]] = []
    clicks = 0
    for ch in chans:
        # Mélange force : sortie = (1-force)*entrée + force*traité, par
        # étage, pour que strength borne réellement l'effet total.
        hp = _highpass(ch, rate, p.highpass_hz)
        stage = [x + strength * (y - x) for x, y in zip(ch, hp)]
        stage = _remove_hum(stage, rate, p.hum_hz, p.hum_harmonics, strength)
        stage, fixed = _declick(stage, strength * p.declick_strength)
        clicks += fixed
        stage = _denoise_frames(stage, noise_rms, strength * p.denoise_db)
        stage = _dereverb_sim(stage, strength * p.dereverb_strength, rate)
        out_channels.append(tuple(stage))
    # Plafond de crête par gain statique global (rapporté, jamais un
    # écrêtage silencieux échantillon par échantillon).
    ceiling = 10.0 ** (p.ceiling_dbfs / 20.0)
    peak = max(abs(x) for ch in out_channels for x in ch)
    gain_db = 0.0
    if peak > ceiling and peak > 0.0:
        gain = ceiling / peak
        gain_db = 20.0 * math.log10(gain)
        out_channels = [tuple(x * gain for x in ch) for ch in out_channels]
    result = tuple(out_channels)
    return result, _SimStats(
        clicks_fixed=clicks,
        ceiling_gain_db=gain_db,
        is_noop=(result == chans),
    )


def simulate_restore(
    channels: Any, sample_rate_hz: Any, request: RestoreRequest
) -> tuple[tuple[float, ...], ...]:
    """Signal dérivé simulé (nouveau tuple ; l'entrée n'est jamais mutée)."""
    if not isinstance(request, RestoreRequest):
        raise DialogueRestoreError("type_invalide", "request doit être une RestoreRequest")
    rate = validate_sample_rate_hz(sample_rate_hz)
    chans = validate_channels(channels)
    _window_slice(chans, rate, request.noise_window, "noise_window")
    _window_slice(chans, rate, request.voice_window, "voice_window")
    out, _ = _simulate(chans, rate, request)
    return out


# --- Aperçu obligatoire + application liée ----------------------------

def _delta(after: Optional[float], before: Optional[float]) -> Optional[float]:
    return after - before if after is not None and before is not None else None


@dataclass(frozen=True)
class RestorePreview:
    preview_id: str
    request: RestoreRequest
    sample_rate_hz: int
    original_hash: str
    derived_hash: str
    before: DialogueMeasure
    after: DialogueMeasure
    noise_reduction_db: Optional[float]   # > 0 : bruit baissé
    voice_change_db: Optional[float]      # ~0 attendu si preserve_voice
    hum_reduction_db: Optional[float]
    snr_gain_db: Optional[float]
    peak_change_db: Optional[float]
    clicks_fixed: int
    ceiling_gain_db: float
    is_noop: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "preview_id": self.preview_id,
            "request": self.request.to_dict(),
            "sample_rate_hz": self.sample_rate_hz,
            "original_hash": self.original_hash,
            "derived_hash": self.derived_hash,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "deltas": {
                "noise_reduction_db": self.noise_reduction_db,
                "voice_change_db": self.voice_change_db,
                "hum_reduction_db": self.hum_reduction_db,
                "snr_gain_db": self.snr_gain_db,
                "peak_change_db": self.peak_change_db,
                "units": "dB",
            },
            "clicks_fixed": self.clicks_fixed,
            "ceiling_gain_db": self.ceiling_gain_db,
            "is_noop": self.is_noop,
            "warnings": list(self.warnings),
            "non_destructif": True,
        }


def preview_restore(
    channels: Any, sample_rate_hz: Any, request: RestoreRequest
) -> RestorePreview:
    """Aperçu mesure avant/après, sans livrer le signal traité."""
    if not isinstance(request, RestoreRequest):
        raise DialogueRestoreError("type_invalide", "request doit être une RestoreRequest")
    rate = validate_sample_rate_hz(sample_rate_hz)
    chans = validate_channels(channels)
    original_hash = canonical_samples_hash(request.source_asset_id, rate, chans)
    before = measure_dialogue(chans, rate, request)
    derived, stats = _simulate(chans, rate, request)
    after = measure_dialogue(derived, rate, request)
    derived_hash = canonical_samples_hash(request.output_asset_id, rate, derived)

    voice_change = _delta(after.voice_rms_dbfs, before.voice_rms_dbfs)
    warnings: list[str] = []
    if before.is_silent:
        warnings.append("signal_silencieux: aucune restauration mesurable")
    if stats.is_noop:
        warnings.append("sans_effet: sortie identique a l'original (force nulle ?)")
    if request.params.preserve_voice and voice_change is not None \
            and voice_change < -MAX_VOICE_LOSS_DB:
        warnings.append(
            f"perte_voix: {voice_change:.2f} dB < -{MAX_VOICE_LOSS_DB} dB "
            "malgre preserve_voice"
        )
    if stats.ceiling_gain_db < 0.0:
        warnings.append(
            f"plafond: gain statique {stats.ceiling_gain_db:.2f} dB applique"
        )

    payload = {
        "request": request.to_dict(),
        "sample_rate_hz": rate,
        "original_hash": original_hash,
        "derived_hash": derived_hash,
        "before": before.to_dict(),
        "after": after.to_dict(),
        "clicks_fixed": stats.clicks_fixed,
        "ceiling_gain_db": stats.ceiling_gain_db,
    }
    preview_id = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return RestorePreview(
        preview_id=preview_id,
        request=request,
        sample_rate_hz=rate,
        original_hash=original_hash,
        derived_hash=derived_hash,
        before=before,
        after=after,
        noise_reduction_db=(
            -_delta(after.noise_rms_dbfs, before.noise_rms_dbfs)
            if _delta(after.noise_rms_dbfs, before.noise_rms_dbfs) is not None
            else None
        ),
        voice_change_db=voice_change,
        hum_reduction_db=(
            -_delta(after.hum_rms_dbfs, before.hum_rms_dbfs)
            if _delta(after.hum_rms_dbfs, before.hum_rms_dbfs) is not None
            else None
        ),
        snr_gain_db=_delta(after.snr_db, before.snr_db),
        peak_change_db=_delta(after.peak_dbfs, before.peak_dbfs),
        clicks_fixed=stats.clicks_fixed,
        ceiling_gain_db=stats.ceiling_gain_db,
        is_noop=stats.is_noop,
        warnings=tuple(warnings),
    )


@dataclass(frozen=True)
class RestoreResult:
    source_asset_id: str
    output_asset_id: str
    preview_id: str
    original_hash: str
    original_hash_after: str  # revérifié : doit égaler original_hash
    derived_hash: str
    channels: tuple[tuple[float, ...], ...]
    sample_rate_hz: int
    preview: RestorePreview

    @property
    def original_preserved(self) -> bool:
        return self.original_hash == self.original_hash_after


def apply_restore(
    preview: Any, channels: Any, sample_rate_hz: Any, request: RestoreRequest
) -> RestoreResult:
    """Applique seulement avec l'aperçu exact, recalculé intégralement."""
    if preview is None:
        raise DialogueRestoreError(
            "apercu_manquant",
            "aperçu avant/après obligatoire : apply sans preview refusé",
        )
    if not isinstance(preview, RestorePreview):
        raise DialogueRestoreError("type_invalide", "preview doit être un RestorePreview")
    if not isinstance(request, RestoreRequest):
        raise DialogueRestoreError("type_invalide", "request doit être une RestoreRequest")
    rate = validate_sample_rate_hz(sample_rate_hz)
    chans = validate_channels(channels)
    hash_before = canonical_samples_hash(request.source_asset_id, rate, chans)
    recomputed = preview_restore(chans, rate, request)
    if recomputed != preview:
        raise DialogueRestoreError(
            "apercu_incoherent",
            "aperçu incohérent avec la demande/signal actuels "
            "(paramètre retouché, signal différent ou aperçu forgé) : refus",
        )
    if preview.is_noop:
        raise DialogueRestoreError(
            "restauration_sans_effet",
            "sortie identique à l'original : création d'un asset dérivé "
            "sans effet refusée",
        )
    if request.params.preserve_voice and preview.voice_change_db is not None \
            and preview.voice_change_db < -MAX_VOICE_LOSS_DB:
        raise DialogueRestoreError(
            "perte_voix_excessive",
            f"perte voix mesurée {preview.voice_change_db:.2f} dB "
            f"(< -{MAX_VOICE_LOSS_DB} dB) avec preserve_voice : refus, "
            "baisser la force ou désactiver explicitement la garde",
        )
    derived, _ = _simulate(chans, rate, request)
    # L'original (copie défensive) doit être bit-identique après coup.
    hash_after = canonical_samples_hash(request.source_asset_id, rate, chans)
    if hash_before != hash_after or hash_after != preview.original_hash:
        raise DialogueRestoreError(
            "original_altere", "hash de l'original modifié : refus, rien livré"
        )
    derived_hash = canonical_samples_hash(request.output_asset_id, rate, derived)
    if derived_hash != preview.derived_hash:
        raise DialogueRestoreError(
            "apercu_incoherent", "hash du dérivé différent de l'aperçu : refus"
        )
    return RestoreResult(
        source_asset_id=request.source_asset_id,
        output_asset_id=request.output_asset_id,
        preview_id=preview.preview_id,
        original_hash=hash_before,
        original_hash_after=hash_after,
        derived_hash=derived_hash,
        channels=derived,
        sample_rate_hz=rate,
        preview=preview,
    )
