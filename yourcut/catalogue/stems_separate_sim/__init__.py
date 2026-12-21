"""Prototype pur « contrat séparation stems audio IA » (non branché).

Voir ``docs/catalogue/stems-separate-sim.md`` : stems fermés 2/4/6,
licence modèle + poids, aperçu sur mesures déclarées, refus
fail-closed, aucun modèle réel, aucun traitement audio.
"""

from .contract import (
    DeclaredMeasurements, ModelDescriptor, SeparateParams, SeparateRequest,
    StemsSeparateError, validate_measurements_dict, validate_request_dict,
)
from .preview import (
    FrozenPlan, StemPreview, StemsPreview, freeze_plan, preview_separation,
    validate_preview_dict,
)

__all__ = [
    "DeclaredMeasurements", "FrozenPlan", "ModelDescriptor",
    "SeparateParams", "SeparateRequest", "StemPreview", "StemsPreview",
    "StemsSeparateError", "freeze_plan", "preview_separation",
    "validate_measurements_dict", "validate_preview_dict",
    "validate_request_dict",
]
