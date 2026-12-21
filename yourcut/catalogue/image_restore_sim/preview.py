"""Aperçu restauration image sur mesures déclarées (pur, aucun traitement).

Modèle *déclaré* du prototype, pas une mesure ni un rendu : sans
pixel ni modèle réel, l'efficacité est inconnue, donc l'aperçu donne
des **intervalles** honnêtes de dégradation résiduelle, jamais un
faux nombre précis, aucun PSNR, aucun « détail récupéré ».

- Chaque opération vise une dégradation déclarée et a un plafond de
  réduction relative (table ci-dessous, constante provisoire non
  calibrée). Réduction prédite : [0,5 × plafond, plafond] ×
  ``strength`` × ``wet_mix`` ; résidu = déclaré × (1 − réduction).
- Dégradation inconnue (``None``) => résidu ``None``, jamais inventé.
  Opération demandée sur dégradation déclarée à zéro ou inconnue =>
  warning (travail sans cible déclarée), pas un bénéfice promis.
- ``amelioration_visages`` et ``colorize`` n'ont pas de résidu
  chiffré : ce sont des inventions potentielles, signalées par le
  risque d'invention, pas par un score de qualité fabriqué.
- Géométrie de sortie = géométrie d'entrée, exactement. Tuiles,
  taille brute et coût sont des entiers/rationnels exacts dérivés
  des déclarations ; le coût est en unités abstraites comparables,
  pas un temps, pas un GPU, pas une qualité.
``processing_performed`` et ``model_executed`` valent toujours False.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Dict, Optional, Tuple

from .contract import ImageRestoreError, RestoreRequest, validate_request_dict

__all__ = [
    "COST_COEFFICIENTS", "REDUCTION_CAPS", "FrozenPlan", "RestorePreview",
    "freeze_plan", "preview_restore", "tile_count", "validate_preview_dict",
]

# opération -> (dégradation visée, plafond de réduction relative déclarée)
REDUCTION_CAPS: Dict[str, Tuple[str, float]] = {
    "debruitage": ("noise_level", 0.8),
    "accentuation_nette": ("blur_level", 0.6),
    "suppression_rayures": ("scratch_coverage", 0.9),
    "restauration_couleur": ("color_fade", 0.7),
    "reduction_artefacts_jpeg": ("jpeg_artifact_level", 0.75),
}
# Unités abstraites par mégapixel, par opération (comparaison/budget).
COST_COEFFICIENTS: Dict[str, int] = {
    "debruitage": 10, "accentuation_nette": 8, "suppression_rayures": 15,
    "restauration_couleur": 5, "reduction_artefacts_jpeg": 6,
    "amelioration_visages": 20,
}
COLORIZE_COST = 12


def tile_count(length_px: int, tile_size_px: int, overlap_px: int) -> int:
    """Tuiles exactes sur un axe ; la dernière peut déborder (padding moteur)."""
    if length_px <= tile_size_px:
        return 1
    step = tile_size_px - overlap_px
    return 1 + -(-(length_px - tile_size_px) // step)


@dataclass(frozen=True)
class RestorePreview:
    preview_id: str
    request: RestoreRequest
    output_width_px: int                 # == entrée, toujours
    output_height_px: int                # == entrée, toujours
    tiles_x: int
    tiles_y: int
    raw_output_bytes: int                # brut non compressé exact
    raw_tile_buffers_bytes: int          # 2 tampons tuile bruts, pas les activations
    cost_units: Fraction                 # unités abstraites exactes
    residual_intervals: Tuple[Tuple[str, Optional[Tuple[float, float]]], ...]
    invention_risk: str                  # faible | modere | eleve
    separate_engine_required: bool
    licence_declaration_verified: bool   # toujours False
    model_executed: bool                 # toujours False
    processing_performed: bool           # toujours False
    warnings: Tuple[str, ...]

    def residual(self, degradation: str) -> Optional[Tuple[float, float]]:
        return dict(self.residual_intervals)[degradation]

    def to_dict(self) -> dict[str, Any]:
        return {
            "preview_id": self.preview_id,
            "request": self.request.to_dict(),
            "output_width_px": self.output_width_px,
            "output_height_px": self.output_height_px,
            "tiles_x": self.tiles_x, "tiles_y": self.tiles_y,
            "raw_output_bytes": self.raw_output_bytes,
            "raw_tile_buffers_bytes": self.raw_tile_buffers_bytes,
            "cost_units": f"{self.cost_units.numerator}/"
                          f"{self.cost_units.denominator}",
            "residual_intervals": {
                k: (list(v) if v is not None else None)
                for k, v in self.residual_intervals},
            "invention_risk": self.invention_risk,
            "separate_engine_required": self.separate_engine_required,
            "licence_declaration_verified": self.licence_declaration_verified,
            "model_executed": self.model_executed,
            "processing_performed": self.processing_performed,
            "warnings": list(self.warnings),
            "units": {"output_width_px": "px", "output_height_px": "px",
                      "raw_output_bytes": "octets",
                      "raw_tile_buffers_bytes": "octets",
                      "cost_units": "unites_abstraites",
                      "residual_intervals": "ratio"},
        }


@dataclass(frozen=True)
class FrozenPlan:
    """Plan exact approuvable, figé par recalcul. N'exécute rien."""

    preview_id: str
    request: RestoreRequest
    original_preserved: bool     # toujours True : sortie = asset distinct
    processing_performed: bool   # toujours False

    def to_dict(self) -> dict[str, Any]:
        return {"preview_id": self.preview_id,
                "request": self.request.to_dict(),
                "original_preserved": self.original_preserved,
                "processing_performed": self.processing_performed}


def _preview_id(request: RestoreRequest) -> str:
    canon = json.dumps(request.to_dict(), sort_keys=True,
                       separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(
        ("yourcut-image-restore-sim/v1\0" + canon).encode("utf-8")).hexdigest()


def _declared_degradations(request: RestoreRequest) -> Dict[str, Optional[float]]:
    img = request.image
    # Niveau d'artefacts JPEG dérivé de la qualité déclarée seulement :
    # qualité 100 => 0, qualité 1 => 0,99. Inconnue => None.
    jpeg = None if img.jpeg_quality is None else (100 - img.jpeg_quality) / 100
    return {"noise_level": img.noise_level, "blur_level": img.blur_level,
            "scratch_coverage": img.scratch_coverage,
            "color_fade": img.color_fade, "jpeg_artifact_level": jpeg}


def preview_restore(request: RestoreRequest) -> RestorePreview:
    if type(request) is not RestoreRequest:
        raise ImageRestoreError(
            "type_invalide", "request: RestoreRequest exact requis")
    p, img = request.params, request.image
    warnings: list[str] = []
    if request.model.separate_engine_required:
        warnings.append("moteur_separe_requis")
    if img.color_space == "inconnu":
        warnings.append("espace_couleur_inconnu")
    if img.channels == 4:
        warnings.append("canal_alpha_a_preserver_non_modelise")

    declared = _declared_degradations(request)
    targeted = {REDUCTION_CAPS[op][0]: op for op in p.operations
                if op in REDUCTION_CAPS}
    residuals: list[Tuple[str, Optional[Tuple[float, float]]]] = []
    for name in sorted(declared):
        value = declared[name]
        op = targeted.get(name)
        if value is None:
            if op is not None:
                warnings.append(f"degradation_inconnue_pour_{op}")
            residuals.append((name, None))
            continue
        if op is None:
            residuals.append((name, (value, value)))  # non visée : inchangée
            continue
        if value == 0.0:
            warnings.append(f"operation_sans_degradation_declaree_{op}")
        cap = REDUCTION_CAPS[op][1] * p.strength * p.wet_mix
        # Réduction [0,5×plafond, plafond] => résidu inversé, borné par
        # construction dans [0, déclaré] : aucun clamp nécessaire.
        residuals.append((name, (value * (1.0 - cap),
                                 value * (1.0 - 0.5 * cap))))

    if "amelioration_visages" in p.operations:
        if img.face_count is None:
            warnings.append("nombre_visages_inconnu")
        warnings.append("visages_modifies_identite_a_verifier")
    if p.colorize:
        warnings.append("couleurs_inventees_non_historiques")
    if p.preserve_grain and "debruitage" in p.operations:
        warnings.append("grain_preserve_debruitage_partiel")
    if p.strength >= 0.85:
        warnings.append("force_elevee_risque_artefacts")
    if p.tile_size_px > img.width_px and p.tile_size_px > img.height_px:
        warnings.append("tuile_plus_grande_que_image")

    # Risque d'invention : ce que le modèle devrait fabriquer.
    score = p.strength
    if "amelioration_visages" in p.operations:
        score += 0.5
    if p.colorize:
        score += 0.5
    if (img.scratch_coverage or 0.0) >= 0.3:
        score += 0.3
    if (img.blur_level or 0.0) >= 0.7 and "accentuation_nette" in p.operations:
        score += 0.3
    risk = "eleve" if score >= 1.2 else "modere" if score >= 0.7 else "faible"

    coeff = sum(COST_COEFFICIENTS[op] for op in p.operations)
    if p.colorize:
        coeff += COLORIZE_COST
    cost = Fraction(img.pixels, 1_000_000) * coeff
    if request.budget_cost_units is not None \
            and cost > request.budget_cost_units:
        warnings.append("budget_cout_depasse")

    return RestorePreview(
        preview_id=_preview_id(request), request=request,
        output_width_px=img.width_px, output_height_px=img.height_px,
        tiles_x=tile_count(img.width_px, p.tile_size_px, p.overlap_px),
        tiles_y=tile_count(img.height_px, p.tile_size_px, p.overlap_px),
        raw_output_bytes=img.raw_bytes,
        raw_tile_buffers_bytes=2 * p.tile_size_px ** 2 * img.channels
        * (img.bit_depth // 8),
        cost_units=cost,
        residual_intervals=tuple(residuals),
        invention_risk=risk,
        separate_engine_required=request.model.separate_engine_required,
        licence_declaration_verified=False,
        model_executed=False, processing_performed=False,
        warnings=tuple(warnings))


def validate_preview_dict(data: Any) -> RestorePreview:
    """Relecture sérialisée : recalcul exact, aperçu forgé refusé."""
    if not isinstance(data, dict):
        raise ImageRestoreError("type_invalide", "preview doit être un objet")
    if "request" not in data:
        raise ImageRestoreError("apercu_manquant", "preview.request manquant")
    recomputed = preview_restore(validate_request_dict(data["request"]))
    if data != recomputed.to_dict():
        raise ImageRestoreError(
            "apercu_incoherent",
            "aperçu différent du recalcul exact (forgé ou retouché) : refus")
    return recomputed


def freeze_plan(request: RestoreRequest,
                preview: Optional[RestorePreview]) -> FrozenPlan:
    """Fige le plan exact approuvable ; n'exécute aucun traitement.

    Refuse aussi si le coût estimé dépasse le budget déclaré : un
    aperçu « budget dépassé » ne se fige pas en plan approuvable.
    """
    if type(request) is not RestoreRequest:
        raise ImageRestoreError(
            "type_invalide", "request: RestoreRequest exact requis")
    if preview is None:
        raise ImageRestoreError("apercu_manquant", "aperçu requis avant plan figé")
    if type(preview) is not RestorePreview:
        raise ImageRestoreError(
            "type_invalide", "preview: RestorePreview exact requis")
    recomputed = preview_restore(request)
    if preview != recomputed:
        raise ImageRestoreError(
            "apercu_incoherent",
            "aperçu différent du recalcul (paramètre/mesure retouché ou forgé)")
    if request.budget_cost_units is not None \
            and recomputed.cost_units > request.budget_cost_units:
        raise ImageRestoreError(
            "budget_depasse",
            f"coût estimé {recomputed.cost_units} unités > budget "
            f"déclaré {request.budget_cost_units} : plan non figé")
    return FrozenPlan(preview_id=recomputed.preview_id, request=request,
                      original_preserved=True, processing_performed=False)
