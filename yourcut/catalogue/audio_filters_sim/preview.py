"""Aperçu analytique filtres audio sur mesures déclarées (pur).

Aucun échantillon n'entre ni ne sort : l'aperçu est un modèle
analytique déclaré, pas une mesure et pas un rendu.

Modèle de réponse en magnitude (toujours <= 0 dB, atténuation seule) :

- ``high_pass`` Butterworth ordre n : ``-10*log10(1 + (fc/f)^(2n))``
  (-3,01 dB à fc, pente 6n dB/octave sous fc) ;
- ``low_pass`` symétrique : ``-10*log10(1 + (f/fc)^(2n))`` ;
- ``band_pass`` : ``-10*log10(1 + Q^2*(f/fc - fc/f)^2)`` (0 dB à fc) ;
- ``notch`` : lorentzienne en dB ``depth / (1 + (Q*(f/fc - fc/f))^2)``
  (``depth_db`` exactement à fc, -> 0 loin de fc). Profondeur finie
  déclarée : un vrai notch biquad tend vers -infini à fc, ce modèle
  refuse ce faux infini et exige la profondeur annoncée.

- Par sonde : niveau déclaré + réponse totale de la chaîne activée.
- Pic/RMS/LUFS : *intervalle estimé borné par les sondes*
  [niveau + réponse min aux sondes, niveau + réponse max aux
  sondes], étiqueté ``probe_limited_estimate`` : entre/hors sondes,
  la réponse réelle peut sortir de cet intervalle (ex. creux de
  notch entre deux sondes). Seule garantie du modèle : réponse
  <= 0 partout, donc ``headroom_at_least_db = -pic`` (le pic ne peut
  pas monter dans ce modèle d'atténuation seule).
- Phase, transitoires, ringing, pré-écho et true-peak inter-
  échantillon ne sont PAS modélisés : drapeau explicite
  ``phase_and_transient_not_modeled`` toujours vrai.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from .contract import (
    LEVEL_FLOOR_DBFS, AudioFilter, AudioFilterError, DeclaredMeasurements,
    FilterChain, validate_chain_dict, validate_measurements_dict,
)

__all__ = ["FilterPreview", "chain_response_db", "freeze_plan",
           "preview_filters", "response_db", "validate_preview_dict"]

STRONG_ATTENUATION_DB = -24.0
_MAX_RESPONSE_FREQ_HZ = 192_000.0


def _freq(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AudioFilterError("type_invalide", "frequency_hz: nombre requis")
    v = float(value)
    if not math.isfinite(v):
        raise AudioFilterError("non_fini", "frequency_hz non finie refusée")
    if v <= 0.0 or v > _MAX_RESPONSE_FREQ_HZ:
        raise AudioFilterError(
            "hors_bornes",
            f"frequency_hz={v} hors (0, {_MAX_RESPONSE_FREQ_HZ}] (aucun clamp)")
    return v


def response_db(filt: AudioFilter, frequency_hz: float) -> float:
    """Réponse du modèle déclaré (<= 0 dB). Filtre désactivé => 0."""
    if type(filt) is not AudioFilter:
        raise AudioFilterError("type_invalide", "filt: AudioFilter exact requis")
    f = _freq(frequency_hz)
    if not filt.enabled:
        return 0.0
    fc = filt.cutoff_hz
    if filt.filter_type == "high_pass":
        return -10.0 * math.log10(1.0 + (fc / f) ** (2 * filt.order))
    if filt.filter_type == "low_pass":
        return -10.0 * math.log10(1.0 + (f / fc) ** (2 * filt.order))
    x = f / fc - fc / f
    if filt.filter_type == "band_pass":
        return -10.0 * math.log10(1.0 + (filt.q * x) ** 2)
    # notch : depth_db < 0, lorentzienne en dB
    return filt.depth_db / (1.0 + (filt.q * x) ** 2)


def chain_response_db(chain: FilterChain, frequency_hz: float) -> float:
    """Somme des réponses des filtres activés (<= 0 dB)."""
    if type(chain) is not FilterChain:
        raise AudioFilterError("type_invalide", "chain: FilterChain exact requis")
    f = _freq(frequency_hz)
    return sum(response_db(flt, f) for flt in chain.filters)


@dataclass(frozen=True)
class FilterPreview:
    preview_id: str
    chain: FilterChain
    measurements: DeclaredMeasurements
    probe_responses_db: Optional[Tuple[float, ...]]
    predicted_probe_levels_dbfs: Optional[Tuple[float, ...]]
    min_probe_response_db: Optional[float]   # atténuation la plus forte aux sondes
    max_probe_response_db: Optional[float]   # atténuation la plus faible aux sondes
    predicted_peak_interval_dbfs: Optional[Tuple[float, float]]
    predicted_rms_interval_dbfs: Optional[Tuple[float, float]]
    predicted_lufs_interval: Optional[Tuple[float, float]]
    headroom_at_least_db: Optional[float]    # -pic : garanti dans le modèle
    phase_and_transient_not_modeled: bool
    processing_performed: bool               # toujours False ici
    warnings: Tuple[str, ...]

    def to_dict(self) -> dict:
        def iv(v):
            return list(v) if v is not None else None
        return {
            "preview_id": self.preview_id,
            "chain": self.chain.to_dict(),
            "measurements": self.measurements.to_dict(),
            "probe_responses_db": iv(self.probe_responses_db),
            "predicted_probe_levels_dbfs": iv(self.predicted_probe_levels_dbfs),
            "min_probe_response_db": self.min_probe_response_db,
            "max_probe_response_db": self.max_probe_response_db,
            "predicted_peak_interval_dbfs": iv(self.predicted_peak_interval_dbfs),
            "predicted_rms_interval_dbfs": iv(self.predicted_rms_interval_dbfs),
            "predicted_lufs_interval": iv(self.predicted_lufs_interval),
            "headroom_at_least_db": self.headroom_at_least_db,
            "phase_and_transient_not_modeled": self.phase_and_transient_not_modeled,
            "processing_performed": self.processing_performed,
            "warnings": list(self.warnings),
            "units": {"probe_responses_db": "dB",
                      "predicted_probe_levels_dbfs": "dBFS",
                      "min_probe_response_db": "dB",
                      "max_probe_response_db": "dB",
                      "predicted_peak_interval_dbfs": "dBFS",
                      "predicted_rms_interval_dbfs": "dBFS",
                      "predicted_lufs_interval": "LUFS",
                      "headroom_at_least_db": "dB"},
        }


def _preview_id(chain: FilterChain, meas: DeclaredMeasurements) -> str:
    canon = json.dumps({"chain": chain.to_dict(), "measurements": meas.to_dict()},
                       sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def preview_filters(chain: FilterChain, meas: DeclaredMeasurements) -> FilterPreview:
    if type(chain) is not FilterChain or type(meas) is not DeclaredMeasurements:
        raise AudioFilterError(
            "type_invalide", "chain/measurements: types exacts requis")
    nyquist = meas.sample_rate_hz / 2
    for flt in chain.filters:
        if flt.cutoff_hz >= nyquist:
            raise AudioFilterError(
                "hors_bornes",
                f"cutoff {flt.cutoff_hz} Hz >= Nyquist {nyquist} Hz (sr déclarée)")
    warnings = ["phase_and_transient_not_modeled"]
    disabled = [f for f in chain.filters if not f.enabled]
    if disabled and len(disabled) < len(chain.filters):
        warnings.append("some_filters_disabled_no_effect")
    if disabled and len(disabled) == len(chain.filters):
        warnings.append("all_filters_disabled_no_effect")
    pid = _preview_id(chain, meas)
    if meas.is_silent:
        warnings.append("silent_declared_no_effect")
        return FilterPreview(pid, chain, meas, None, None, None, None,
                             None, None, None, None, True, False,
                             tuple(warnings))
    for p in meas.probes:  # type: ignore[union-attr]
        if p.frequency_hz >= nyquist:
            raise AudioFilterError(
                "hors_bornes",
                f"sonde {p.frequency_hz} Hz >= Nyquist {nyquist} Hz (sr déclarée)")
    warnings.append("probe_limited_estimate")
    responses = tuple(chain_response_db(chain, p.frequency_hz)
                      for p in meas.probes)  # type: ignore[union-attr]
    predicted = tuple(p.level_dbfs + r
                      for p, r in zip(meas.probes, responses))  # type: ignore[arg-type]
    r_min, r_max = min(responses), max(responses)
    if r_min < STRONG_ATTENUATION_DB:
        warnings.append("strong_attenuation_at_probe")
    if any(v < LEVEL_FLOOR_DBFS for v in predicted):
        warnings.append("predicted_probe_below_declared_floor")
    peak, rms = meas.sample_peak_dbfs, meas.rms_dbfs
    lufs_interval = None
    if meas.integrated_lufs is not None:
        lufs_interval = (meas.integrated_lufs + r_min,
                         meas.integrated_lufs + r_max)
    return FilterPreview(
        pid, chain, meas, responses, predicted, r_min, r_max,
        (peak + r_min, peak + r_max),  # type: ignore[operator]
        (rms + r_min, rms + r_max),  # type: ignore[operator]
        lufs_interval, -peak, True, False, tuple(warnings))  # type: ignore[operator]


_PREVIEW_KEYS = {"preview_id", "chain", "measurements", "probe_responses_db",
                 "predicted_probe_levels_dbfs", "min_probe_response_db",
                 "max_probe_response_db", "predicted_peak_interval_dbfs",
                 "predicted_rms_interval_dbfs", "predicted_lufs_interval",
                 "headroom_at_least_db", "phase_and_transient_not_modeled",
                 "processing_performed", "warnings", "units"}


def validate_preview_dict(d: Any) -> FilterPreview:
    """Relit un aperçu sérialisé en le recalculant : forgé => refus."""
    if not isinstance(d, dict) or set(d) != _PREVIEW_KEYS:
        raise AudioFilterError(
            "champs_invalides", "preview: champs exacts requis (fail-closed)")
    chain = validate_chain_dict(d["chain"])
    meas = validate_measurements_dict(d["measurements"])
    recomputed = preview_filters(chain, meas)
    if recomputed.to_dict() != d:
        raise AudioFilterError(
            "apercu_incoherent",
            "aperçu sérialisé != recalcul exact (statistiques forgées refusées)")
    return recomputed


def freeze_plan(preview: FilterPreview, chain: FilterChain,
                meas: DeclaredMeasurements) -> dict:
    """Fige le plan exact approuvable — n'exécute AUCUN traitement.

    Recalcule l'aperçu complet : paramètre retouché, mesure
    différente ou aperçu forgé => ``apercu_incoherent``. Le moteur
    réel (SoundCraft/FFmpeg séparé) consommera ce plan plus tard,
    hors de ce prototype.
    """
    if preview is None:
        raise AudioFilterError(
            "apercu_manquant", "aperçu obligatoire avant de figer un plan")
    if type(preview) is not FilterPreview:
        raise AudioFilterError("type_invalide", "preview: FilterPreview exact requis")
    recomputed = preview_filters(chain, meas)
    if recomputed != preview:
        raise AudioFilterError(
            "apercu_incoherent",
            "aperçu != recalcul exact (chaîne/mesures retouchées refusées)")
    return {"status": "plan_fige_non_execute", "processing_performed": False,
            "preview_id": preview.preview_id, "asset_id": meas.asset_id,
            "chain": chain.to_dict(), "measurements": meas.to_dict(),
            "preview": preview.to_dict()}
