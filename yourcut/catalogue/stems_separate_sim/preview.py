"""Aperçu séparation stems sur mesures déclarées (pur, aucun modèle réel).

Modèle déclaré du prototype, pas un rendu : taille WAV estimée par stem
(durée × fréquence × canaux × octets + en-tête 44 o), durée de calcul en
intervalle depuis la vitesse déclarée du modèle, niveaux RMS par stem
uniquement si des parts d'énergie sont déclarées (sinon ``None``, jamais
inventés ; le pic par stem n'est jamais déduit). Aucune qualité de
séparation n'est prédite : fuite entre stems et artefacts restent non
modélisés et signalés comme tels.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Optional

from .contract import SeparateRequest, StemsSeparateError, validate_request_dict

__all__ = [
    "FrozenPlan", "StemPreview", "StemsPreview", "freeze_plan",
    "preview_separation", "validate_preview_dict",
]

_WAV_HEADER_BYTES = 44


@dataclass(frozen=True)
class StemPreview:
    stem: str
    output_asset_id: str
    estimated_bytes: int
    part_energie_declaree: Optional[float]
    rms_predit_dbfs: Optional[float]
    peak_predit_dbfs: None = None  # jamais déduit d'une part d'énergie

    def to_dict(self) -> dict:
        return {
            "stem": self.stem, "output_asset_id": self.output_asset_id,
            "estimated_bytes": self.estimated_bytes,
            "part_energie_declaree": self.part_energie_declaree,
            "rms_predit_dbfs": self.rms_predit_dbfs,
            "peak_predit_dbfs": self.peak_predit_dbfs,
            "unites": {"estimated_bytes": "octets",
                       "part_energie_declaree": "ratio",
                       "rms_predit_dbfs": "dBFS", "peak_predit_dbfs": "dBFS"},
        }


@dataclass(frozen=True)
class StemsPreview:
    preview_id: str
    stems: tuple
    total_estimated_bytes: int
    compute_seconds_low: float
    compute_seconds_high: float
    residual_energy_share: Optional[float]
    quality_risk: str
    warnings: tuple
    leakage_not_modeled: bool = True
    processing_performed: bool = False

    def to_dict(self) -> dict:
        return {
            "preview_id": self.preview_id,
            "stems": [s.to_dict() for s in self.stems],
            "total_estimated_bytes": self.total_estimated_bytes,
            "compute_seconds_low": self.compute_seconds_low,
            "compute_seconds_high": self.compute_seconds_high,
            "residual_energy_share": self.residual_energy_share,
            "quality_risk": self.quality_risk,
            "warnings": list(self.warnings),
            "leakage_not_modeled": self.leakage_not_modeled,
            "processing_performed": self.processing_performed,
            "unites": {"total_estimated_bytes": "octets",
                       "compute_seconds_low": "s",
                       "compute_seconds_high": "s",
                       "residual_energy_share": "ratio"},
        }


@dataclass(frozen=True)
class FrozenPlan:
    """Plan exact approuvable ; n'exécute rien."""

    preview_id: str
    request: dict
    preview: dict
    processing_performed: bool = False

    def to_dict(self) -> dict:
        return {
            "preview_id": self.preview_id, "request": self.request,
            "preview": self.preview,
            "processing_performed": self.processing_performed,
        }


def _preview_id(request: SeparateRequest) -> str:
    canonique = json.dumps(request.to_dict(), sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonique.encode("utf-8")).hexdigest()


def preview_separation(request: SeparateRequest) -> StemsPreview:
    if not isinstance(request, SeparateRequest):
        raise StemsSeparateError(
            "type_invalide", "request doit être SeparateRequest")
    # Revalidation complète : un objet retouché après coup est refusé.
    request = validate_request_dict(request.to_dict())
    mes, par, mod = request.measurements, request.params, request.model
    warnings = []

    frames = int(round(mes.duration_s * mes.sample_rate_hz))
    bytes_per_stem = (frames * mes.channels * (par.bit_depth // 8)
                      + _WAV_HEADER_BYTES)
    parts = mes.parts
    stems = []
    for stem in par.requested_stems:
        part = parts.get(stem)
        rms = None
        if part is not None and mes.rms_dbfs is not None:
            rms = mes.rms_dbfs + 10.0 * math.log10(part)
        stems.append(StemPreview(
            stem=stem, output_asset_id=request.outputs[stem],
            estimated_bytes=bytes_per_stem,
            part_energie_declaree=part, rms_predit_dbfs=rms))
    residual = (1.0 - sum(parts.values())) if parts else None
    if not parts:
        warnings.append("parts_energie_non_declarees_niveaux_inconnus")
    elif residual is not None and residual > 0.1:
        warnings.append("energie_residuelle_declaree_importante")
    if mes.silence:
        warnings.append("source_silence_declare_stems_silencieux_attendus")

    # Calcul déclaré : passes (1+shifts), recouvrement 1/(1-overlap),
    # divisé par la vitesse déclarée (intervalle, matériel non précisé).
    base = mes.duration_s * (1 + par.shifts) / (1.0 - par.overlap)
    compute_low = base / mod.vitesse_max_x_temps_reel
    compute_high = base / mod.vitesse_min_x_temps_reel
    warnings.append("vitesse_declaree_non_calibree_materiel_non_precise")
    if mod.copyleft or mod.engine_kind == "moteur_separe":
        warnings.append("moteur_separe_requis")
    if mes.channels == 1:
        warnings.append("source_mono_separation_degradee_possible")
    if mes.sample_rate_hz < 44100:
        warnings.append("frequence_echantillonnage_basse")
    if mes.peak_dbfs is not None and mes.peak_dbfs > -0.3:
        warnings.append("source_proche_ecretage")
    if par.shifts >= 5:
        warnings.append("shifts_eleves_calcul_long")
    if par.overlap >= 0.5:
        warnings.append("overlap_eleve_calcul_long")
    if not par.normalize:
        warnings.append("normalisation_desactivee_niveaux_bruts")

    risque = "faible"
    if mes.silence:
        risque = "sans_objet"
    elif (mes.channels == 1 or mes.sample_rate_hz < 44100
          or (mes.peak_dbfs is not None and mes.peak_dbfs > -0.3)):
        risque = "eleve"
    elif par.shifts == 0 or par.overlap == 0.0:
        risque = "modere"

    return StemsPreview(
        preview_id=_preview_id(request), stems=tuple(stems),
        total_estimated_bytes=bytes_per_stem * len(stems),
        compute_seconds_low=compute_low, compute_seconds_high=compute_high,
        residual_energy_share=residual, quality_risk=risque,
        warnings=tuple(warnings))


def validate_preview_dict(request: SeparateRequest, data: Any) -> StemsPreview:
    """Recalcul exact : un aperçu retouché/forgé est refusé."""
    attendu = preview_separation(request)
    if not isinstance(data, dict) or data != attendu.to_dict():
        raise StemsSeparateError(
            "apercu_incoherent",
            "aperçu sérialisé != recalcul exact depuis la demande : refus")
    return attendu


def freeze_plan(request: SeparateRequest,
                preview: Optional[StemsPreview] = None) -> FrozenPlan:
    """Fige demande + aperçu recalculé ; absent/forgé => refus, rien exécuté."""
    if preview is None:
        raise StemsSeparateError(
            "apercu_manquant",
            "freeze_plan exige l'aperçu vu par l'utilisateur : refus")
    if not isinstance(preview, StemsPreview):
        raise StemsSeparateError(
            "type_invalide", "preview doit être StemsPreview")
    recalcule = preview_separation(request)
    if preview != recalcule:
        raise StemsSeparateError(
            "apercu_incoherent",
            "aperçu fourni != recalcul exact : plan refusé (forgé/retouché)")
    return FrozenPlan(preview_id=recalcule.preview_id,
                      request=validate_request_dict(request.to_dict()).to_dict(),
                      preview=recalcule.to_dict())
