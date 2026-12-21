"""Prototype pur « contrat restauration image IA » (non branché).

Voir ``docs/catalogue/image-restore-sim.md`` : paramètres bornés,
licence modèle + poids, aperçu en intervalles sur dégradations
déclarées, refus fail-closed, aucun modèle ni pixel réel.
"""

from .contract import (
    DeclaredImage, ImageRestoreError, ModelDescriptor, RestoreParams,
    RestoreRequest, validate_image_dict, validate_request_dict,
)
from .preview import (
    FrozenPlan, RestorePreview, freeze_plan, preview_restore, tile_count,
    validate_preview_dict,
)

__all__ = [
    "DeclaredImage", "FrozenPlan", "ImageRestoreError", "ModelDescriptor",
    "RestoreParams", "RestorePreview", "RestoreRequest",
    "freeze_plan", "preview_restore", "tile_count",
    "validate_image_dict", "validate_preview_dict", "validate_request_dict",
]
