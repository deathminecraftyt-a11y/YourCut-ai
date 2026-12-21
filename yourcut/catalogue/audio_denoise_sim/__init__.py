"""Prototype pur « contrat réduction bruit audio IA » (non branché).

Voir ``docs/catalogue/audio-denoise-sim.md`` : paramètres bornés,
licence modèle + poids, aperçu en intervalles sur mesures déclarées,
refus fail-closed, aucun traitement audio réel.
"""

from .contract import (
    AudioDenoiseError, DeclaredMeasurements, DenoiseParams, DenoiseRequest,
    ModelDescriptor, validate_measurements_dict, validate_request_dict,
)
from .preview import (
    DenoisePreview, FrozenPlan, freeze_plan, match_factor, preview_denoise,
    validate_preview_dict,
)

__all__ = [
    "AudioDenoiseError", "DeclaredMeasurements", "DenoiseParams",
    "DenoisePreview", "DenoiseRequest", "FrozenPlan", "ModelDescriptor",
    "freeze_plan", "match_factor", "preview_denoise",
    "validate_measurements_dict", "validate_preview_dict",
    "validate_request_dict",
]
