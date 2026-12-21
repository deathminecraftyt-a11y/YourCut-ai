"""Aperçu statique EQ + compresseur sur mesures déclarées (pur).

Aucun échantillon n'entre ni ne sort : l'aperçu est un modèle statique
déclaré, pas une mesure et pas un rendu.

- Par bande : niveau déclaré + gain de la bande.
- Pic : *borne supérieure* prudente ``pic + somme des gains positifs``
  (les bandes se recouvrent ; le pic réel après EQ est <= cette borne
  dans le modèle additif en dB), puis courbe statique du compresseur.
- RMS/LUFS : *intervalle* [cumul négatif - GR(pic borne), cumul
  positif - GR(niveau borne)] + makeup. Un intervalle honnête plutôt
  qu'un faux nombre précis : sans signal, on ne sait pas où l'énergie
  se trouve dans le spectre.
- Attack/release ne sont PAS modélisés (temporel) : drapeau explicite
  ``temporal_behavior_not_modeled`` toujours vrai. Le pompage, la
  distorsion d'attaque rapide et le true-peak inter-échantillon ne
  sont pas prédits.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from .contract import (
    CompressorParams, DeclaredMeasurements, EqCompChain, EqCompError,
    validate_chain_dict, validate_measurements_dict,
)

__all__ = ["EqCompPreview", "freeze_plan", "gain_reduction_db",
           "preview_eq_comp", "validate_preview_dict"]

LOW_HEADROOM_DB = 1.0


def gain_reduction_db(level_dbfs: float, comp: CompressorParams) -> float:
    """Courbe statique : réduction >= 0 dB pour un niveau déclaré.

    Genou doux quadratique standard ; ratio 1 => exactement 0.
    """
    if type(comp) is not CompressorParams:
        raise EqCompError("type_invalide", "comp: CompressorParams exact requis")
    if isinstance(level_dbfs, bool) or not isinstance(level_dbfs, (int, float)):
        raise EqCompError("type_invalide", "level_dbfs: nombre requis")
    level = float(level_dbfs)
    if level != level or level in (float("inf"), float("-inf")):
        raise EqCompError("non_fini", "level_dbfs non fini refusé")
    slope = 1.0 - 1.0 / comp.ratio
    over = level - comp.threshold_dbfs
    knee = comp.knee_db
    if knee == 0.0:
        return slope * over if over > 0 else 0.0
    if 2 * over < -knee:
        return 0.0
    if 2 * abs(over) <= knee:
        return slope * (over + knee / 2) ** 2 / (2 * knee)
    return slope * over


@dataclass(frozen=True)
class EqCompPreview:
    preview_id: str
    chain: EqCompChain
    measurements: DeclaredMeasurements
    band_output_levels_dbfs: Optional[Tuple[float, ...]]
    eq_peak_upper_bound_dbfs: Optional[float]
    gain_reduction_at_peak_db: float
    predicted_peak_upper_bound_dbfs: Optional[float]
    predicted_peak_lower_bound_dbfs: Optional[float]
    predicted_rms_interval_dbfs: Optional[Tuple[float, float]]
    predicted_lufs_interval: Optional[Tuple[float, float]]
    headroom_db: Optional[float]          # -borne supérieure du pic prédit
    exceeds_full_scale_upper_bound: bool
    temporal_behavior_not_modeled: bool
    processing_performed: bool            # toujours False ici
    warnings: Tuple[str, ...]

    def to_dict(self) -> dict:
        def iv(v):
            return list(v) if v is not None else None
        return {
            "preview_id": self.preview_id,
            "chain": self.chain.to_dict(),
            "measurements": self.measurements.to_dict(),
            "band_output_levels_dbfs": iv(self.band_output_levels_dbfs),
            "eq_peak_upper_bound_dbfs": self.eq_peak_upper_bound_dbfs,
            "gain_reduction_at_peak_db": self.gain_reduction_at_peak_db,
            "predicted_peak_upper_bound_dbfs": self.predicted_peak_upper_bound_dbfs,
            "predicted_peak_lower_bound_dbfs": self.predicted_peak_lower_bound_dbfs,
            "predicted_rms_interval_dbfs": iv(self.predicted_rms_interval_dbfs),
            "predicted_lufs_interval": iv(self.predicted_lufs_interval),
            "headroom_db": self.headroom_db,
            "exceeds_full_scale_upper_bound": self.exceeds_full_scale_upper_bound,
            "temporal_behavior_not_modeled": self.temporal_behavior_not_modeled,
            "processing_performed": self.processing_performed,
            "warnings": list(self.warnings),
            "units": {"band_output_levels_dbfs": "dBFS",
                      "eq_peak_upper_bound_dbfs": "dBFS",
                      "gain_reduction_at_peak_db": "dB",
                      "predicted_peak_upper_bound_dbfs": "dBFS",
                      "predicted_peak_lower_bound_dbfs": "dBFS",
                      "predicted_rms_interval_dbfs": "dBFS",
                      "predicted_lufs_interval": "LUFS",
                      "headroom_db": "dB"},
        }


def _preview_id(chain: EqCompChain, meas: DeclaredMeasurements) -> str:
    canon = json.dumps({"chain": chain.to_dict(), "measurements": meas.to_dict()},
                       sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def preview_eq_comp(chain: EqCompChain, meas: DeclaredMeasurements) -> EqCompPreview:
    if type(chain) is not EqCompChain or type(meas) is not DeclaredMeasurements:
        raise EqCompError("type_invalide", "chain/measurements: types exacts requis")
    nyquist = meas.sample_rate_hz / 2
    for b in chain.bands:
        if b.frequency_hz >= nyquist:
            raise EqCompError("hors_bornes",
                              f"bande {b.frequency_hz} Hz >= Nyquist {nyquist} Hz (sr déclarée)")
    warnings = ["temporal_behavior_not_modeled"]
    if not chain.eq_enabled:
        warnings.append("eq_disabled_no_effect")
    if not chain.compressor_enabled:
        warnings.append("compressor_disabled_no_effect")
    pid = _preview_id(chain, meas)
    if meas.is_silent:
        warnings.append("silent_declared_no_effect")
        return EqCompPreview(pid, chain, meas, None, None, 0.0, None, None,
                             None, None, None, False, True, False, tuple(warnings))
    levels = meas.band_levels_dbfs
    if len(levels) != len(chain.bands):  # type: ignore[arg-type]
        raise EqCompError("mesures_incoherentes",
                          f"{len(levels)} niveaux de bande pour {len(chain.bands)} bandes")  # type: ignore[arg-type]
    gains = [b.gain_db if chain.eq_enabled else 0.0 for b in chain.bands]
    band_out = tuple(lv + g for lv, g in zip(levels, gains))  # type: ignore[arg-type]
    if any(v > 0 for v in band_out):
        warnings.append("eq_band_above_full_scale")
    pos, neg = chain.total_positive_gain_db, chain.total_negative_gain_db
    peak, rms = meas.sample_peak_dbfs, meas.rms_dbfs
    eq_peak_upper = peak + pos  # type: ignore[operator]
    comp = chain.compressor
    makeup = comp.makeup_gain_db if chain.compressor_enabled else 0.0

    def gr(level: float) -> float:
        return gain_reduction_db(level, comp) if chain.compressor_enabled else 0.0

    gr_peak = gr(eq_peak_upper)
    pred_peak_upper = eq_peak_upper - gr_peak + makeup
    pred_peak_lower = peak + neg - gr_peak + makeup  # type: ignore[operator]
    rms_interval = (rms + neg - gr_peak + makeup,  # type: ignore[operator]
                    rms + pos - gr(rms + pos) + makeup)  # type: ignore[operator]
    lufs_interval = None
    if meas.integrated_lufs is not None:
        lufs_interval = (meas.integrated_lufs + neg - gr_peak + makeup,
                         meas.integrated_lufs + pos - gr(meas.integrated_lufs + pos) + makeup)
    headroom = -pred_peak_upper
    exceeds = pred_peak_upper > 0
    if exceeds:
        warnings.append("exceeds_full_scale_upper_bound")
    elif headroom < LOW_HEADROOM_DB:
        warnings.append("low_headroom_upper_bound")
    if makeup and pred_peak_upper > eq_peak_upper - gr_peak:
        warnings.append("makeup_gain_applied_in_preview")
    return EqCompPreview(pid, chain, meas, band_out, eq_peak_upper, gr_peak,
                         pred_peak_upper, pred_peak_lower, rms_interval,
                         lufs_interval, headroom, exceeds, True, False,
                         tuple(warnings))


_PREVIEW_KEYS = {"preview_id", "chain", "measurements", "band_output_levels_dbfs",
                 "eq_peak_upper_bound_dbfs", "gain_reduction_at_peak_db",
                 "predicted_peak_upper_bound_dbfs", "predicted_peak_lower_bound_dbfs",
                 "predicted_rms_interval_dbfs", "predicted_lufs_interval",
                 "headroom_db", "exceeds_full_scale_upper_bound",
                 "temporal_behavior_not_modeled", "processing_performed",
                 "warnings", "units"}


def validate_preview_dict(d: Any) -> EqCompPreview:
    """Relit un aperçu sérialisé en le recalculant : forgé => refus."""
    if not isinstance(d, dict) or set(d) != _PREVIEW_KEYS:
        raise EqCompError("champs_invalides", "preview: champs exacts requis (fail-closed)")
    chain = validate_chain_dict(d["chain"])
    meas = validate_measurements_dict(d["measurements"])
    recomputed = preview_eq_comp(chain, meas)
    if recomputed.to_dict() != d:
        raise EqCompError("apercu_incoherent",
                          "aperçu sérialisé != recalcul exact (statistiques forgées refusées)")
    return recomputed


def freeze_plan(preview: EqCompPreview, chain: EqCompChain,
                meas: DeclaredMeasurements) -> dict:
    """Fige le plan exact approuvable — n'exécute AUCUN traitement.

    Recalcule l'aperçu complet : paramètre retouché, mesure différente
    ou aperçu forgé => ``apercu_incoherent``. Le moteur réel (SoundCraft)
    consommera ce plan plus tard, hors de ce prototype.
    """
    if preview is None:
        raise EqCompError("apercu_manquant", "aperçu obligatoire avant de figer un plan")
    if type(preview) is not EqCompPreview:
        raise EqCompError("type_invalide", "preview: EqCompPreview exact requis")
    recomputed = preview_eq_comp(chain, meas)
    if recomputed != preview:
        raise EqCompError("apercu_incoherent",
                          "aperçu != recalcul exact (chaîne/mesures retouchées refusées)")
    return {"status": "plan_fige_non_execute", "processing_performed": False,
            "preview_id": preview.preview_id, "asset_id": meas.asset_id,
            "chain": chain.to_dict(), "measurements": meas.to_dict(),
            "preview": preview.to_dict()}
