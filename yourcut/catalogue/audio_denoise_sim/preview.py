"""Aperçu réduction de bruit sur mesures déclarées (pur, aucun traitement).

Modèle *déclaré* du prototype, pas une mesure ni un rendu : sans
signal, l'efficacité réelle d'un modèle IA est inconnue, donc
l'aperçu donne des **intervalles** honnêtes, jamais un faux nombre
précis.

- Atténuation plafond : ``strength * max_attenuation_db * wet_mix``.
- Facteur d'adéquation mode/type de bruit déclaré (table ci-dessous) ;
  bruit ``inconnu`` ou mode inadapté => intervalle abaissé + warning.
- Atténuation prédite : [0,5 × plafond × facteur, plafond × facteur].
- Perte voix prédite : [0, strength² × 3 dB] (× 0,5 si
  ``preserve_voice``) ; les transitoires ne sont pas modélisés.
- Gain SNR prédit : [atténuation basse − perte voix haute,
  atténuation haute − perte voix basse]. Sans voix déclarée, SNR et
  voix prédite valent ``None`` (pas d'invention).
- Silence déclaré : aucun niveau prédit, avertissement explicite.
``processing_performed`` vaut toujours ``False``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Optional, Tuple

from .contract import (
    MEASURE_FLOOR_DBFS, AudioDenoiseError, DenoiseRequest,
    validate_request_dict,
)

__all__ = ["DenoisePreview", "FrozenPlan", "freeze_plan",
           "match_factor", "preview_denoise", "validate_preview_dict"]

# (mode, type de bruit déclaré) -> facteur d'adéquation du modèle déclaré.
_MATCH = {
    ("stationnaire", "stationnaire"): 1.0,
    ("stationnaire", "ronflement"): 0.8,
    ("stationnaire", "non_stationnaire"): 0.5,
    ("stationnaire", "vent"): 0.5,
    ("non_stationnaire", "non_stationnaire"): 1.0,
    ("non_stationnaire", "vent"): 0.8,
    ("non_stationnaire", "stationnaire"): 0.9,
    ("non_stationnaire", "ronflement"): 0.7,
    ("voix_isolee", "non_stationnaire"): 0.9,
    ("voix_isolee", "stationnaire"): 0.9,
    ("voix_isolee", "vent"): 0.7,
    ("voix_isolee", "ronflement"): 0.7,
}
UNKNOWN_NOISE_FACTOR = 0.6


def match_factor(mode: str, noise_type: str) -> float:
    if noise_type == "inconnu":
        return UNKNOWN_NOISE_FACTOR
    try:
        return _MATCH[(mode, noise_type)]
    except KeyError:
        raise AudioDenoiseError(
            "type_invalide", f"mode/noise_type inconnus : {mode!r}/{noise_type!r}")


@dataclass(frozen=True)
class DenoisePreview:
    preview_id: str
    request: DenoiseRequest
    declared_snr_db: Optional[float]
    attenuation_interval_db: Optional[Tuple[float, float]]
    voice_loss_interval_db: Optional[Tuple[float, float]]
    predicted_noise_floor_interval_dbfs: Optional[Tuple[float, float]]
    predicted_voice_rms_interval_dbfs: Optional[Tuple[float, float]]
    predicted_snr_gain_interval_db: Optional[Tuple[float, float]]
    artefact_risk: str            # faible | modere | eleve | sans_objet
    separate_engine_required: bool
    transients_not_modeled: bool  # toujours True
    processing_performed: bool    # toujours False ici
    warnings: Tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        def iv(v):
            return list(v) if v is not None else None
        return {
            "preview_id": self.preview_id,
            "request": self.request.to_dict(),
            "declared_snr_db": self.declared_snr_db,
            "attenuation_interval_db": iv(self.attenuation_interval_db),
            "voice_loss_interval_db": iv(self.voice_loss_interval_db),
            "predicted_noise_floor_interval_dbfs":
                iv(self.predicted_noise_floor_interval_dbfs),
            "predicted_voice_rms_interval_dbfs":
                iv(self.predicted_voice_rms_interval_dbfs),
            "predicted_snr_gain_interval_db":
                iv(self.predicted_snr_gain_interval_db),
            "artefact_risk": self.artefact_risk,
            "separate_engine_required": self.separate_engine_required,
            "transients_not_modeled": self.transients_not_modeled,
            "processing_performed": self.processing_performed,
            "warnings": list(self.warnings),
            "units": {"declared_snr_db": "dB",
                      "attenuation_interval_db": "dB",
                      "voice_loss_interval_db": "dB",
                      "predicted_noise_floor_interval_dbfs": "dBFS",
                      "predicted_voice_rms_interval_dbfs": "dBFS",
                      "predicted_snr_gain_interval_db": "dB"},
        }


@dataclass(frozen=True)
class FrozenPlan:
    """Plan exact approuvable, figé par recalcul. N'exécute rien."""

    preview_id: str
    request: DenoiseRequest
    processing_performed: bool  # toujours False

    def to_dict(self) -> dict[str, Any]:
        return {"preview_id": self.preview_id,
                "request": self.request.to_dict(),
                "processing_performed": self.processing_performed}


def _preview_id(request: DenoiseRequest) -> str:
    canon = json.dumps(request.to_dict(), sort_keys=True,
                       separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(
        ("yourcut-audio-denoise-sim/v1\0" + canon).encode("utf-8")).hexdigest()


def preview_denoise(request: DenoiseRequest) -> DenoisePreview:
    if type(request) is not DenoiseRequest:
        raise AudioDenoiseError("type_invalide", "request: DenoiseRequest exact requis")
    p, m = request.params, request.measurements
    warnings: list[str] = []
    if request.model.separate_engine_required:
        warnings.append("moteur_separe_requis")
    base = dict(preview_id=_preview_id(request), request=request,
                separate_engine_required=request.model.separate_engine_required,
                transients_not_modeled=True, processing_performed=False)
    if m.silence:
        warnings.append("silence_declare_aucun_niveau_predit")
        return DenoisePreview(
            declared_snr_db=None, attenuation_interval_db=None,
            voice_loss_interval_db=None,
            predicted_noise_floor_interval_dbfs=None,
            predicted_voice_rms_interval_dbfs=None,
            predicted_snr_gain_interval_db=None,
            artefact_risk="sans_objet", warnings=tuple(warnings), **base)

    factor = match_factor(p.mode, m.noise_type)
    if m.noise_type == "inconnu":
        warnings.append("type_bruit_inconnu_efficacite_reduite")
    elif factor < 0.8:
        warnings.append("mode_inadapte_au_bruit_declare")
    ceiling = p.strength * p.max_attenuation_db * p.wet_mix
    att_hi = ceiling * factor
    att = (0.5 * att_hi, att_hi)
    voice_hi = p.strength ** 2 * 3.0 * (0.5 if p.preserve_voice else 1.0)
    voice_loss = (0.0, voice_hi)
    noise_iv = (m.noise_floor_dbfs - att[1], m.noise_floor_dbfs - att[0])
    if noise_iv[0] < MEASURE_FLOOR_DBFS:
        warnings.append("plancher_predit_sous_plancher_de_mesure")
    snr = m.declared_snr_db
    if m.voice_rms_dbfs is None:
        warnings.append("voix_non_declaree_snr_inconnu")
        voice_iv = snr_gain = None
    else:
        voice_iv = (m.voice_rms_dbfs - voice_loss[1], m.voice_rms_dbfs)
        snr_gain = (att[0] - voice_loss[1], att[1])
    if p.strength == 0.0 or p.wet_mix == 0.0 or p.max_attenuation_db == 0.0:
        warnings.append("aucune_attenuation_demandee")
    if snr is not None and snr < p.sensitivity_db:
        warnings.append("snr_declare_sous_sensibilite")
    if p.strength >= 0.85 and (snr is None or snr < 10.0):
        risk = "eleve"
        warnings.append("force_elevee_risque_artefacts")
    elif p.strength >= 0.6 or factor < 0.8:
        risk = "modere"
    else:
        risk = "faible"
    if not p.preserve_transients:
        warnings.append("transitoires_non_preserves")
    return DenoisePreview(
        declared_snr_db=snr, attenuation_interval_db=att,
        voice_loss_interval_db=voice_loss,
        predicted_noise_floor_interval_dbfs=noise_iv,
        predicted_voice_rms_interval_dbfs=voice_iv,
        predicted_snr_gain_interval_db=snr_gain,
        artefact_risk=risk, warnings=tuple(warnings), **base)


def validate_preview_dict(data: Any) -> DenoisePreview:
    """Relecture sérialisée : recalcul exact, aperçu forgé refusé."""
    if not isinstance(data, dict):
        raise AudioDenoiseError("type_invalide", "preview doit être un objet")
    if "request" not in data:
        raise AudioDenoiseError("apercu_manquant", "preview.request manquant")
    recomputed = preview_denoise(validate_request_dict(data["request"]))
    if data != recomputed.to_dict():
        raise AudioDenoiseError(
            "apercu_incoherent",
            "aperçu différent du recalcul exact (forgé ou retouché) : refus")
    return recomputed


def freeze_plan(request: DenoiseRequest,
                preview: Optional[DenoisePreview]) -> FrozenPlan:
    """Fige le plan exact approuvable ; n'exécute aucun traitement."""
    if type(request) is not DenoiseRequest:
        raise AudioDenoiseError("type_invalide", "request: DenoiseRequest exact requis")
    if preview is None:
        raise AudioDenoiseError("apercu_manquant", "aperçu requis avant plan figé")
    if type(preview) is not DenoisePreview:
        raise AudioDenoiseError("type_invalide", "preview: DenoisePreview exact requis")
    recomputed = preview_denoise(request)
    if preview != recomputed:
        raise AudioDenoiseError(
            "apercu_incoherent",
            "aperçu différent du recalcul (paramètre/mesure retouché ou forgé)")
    return FrozenPlan(preview_id=recomputed.preview_id, request=request,
                      processing_performed=False)
