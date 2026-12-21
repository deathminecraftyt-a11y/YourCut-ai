"""Prototype pur : contrat retouche / suppression d'objet IA."""

from .contract import (
    ALLOWED_MODEL_LICENCES,
    EXECUTION_MODES,
    FILL_STRATEGIES,
    MAX_MASK_PIXELS,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    REGION_MAX_AREA_FRACTION,
    SCHEMA,
    TARGET_KINDS,
    ObjectRemoveContract,
    ObjectRemoveContractError,
    validate_model,
    validate_params,
    validate_region,
)

__all__ = [
    "ALLOWED_MODEL_LICENCES",
    "EXECUTION_MODES",
    "FILL_STRATEGIES",
    "MAX_MASK_PIXELS",
    "MAX_PENDING_PREVIEWS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "REGION_MAX_AREA_FRACTION",
    "SCHEMA",
    "TARGET_KINDS",
    "ObjectRemoveContract",
    "ObjectRemoveContractError",
    "validate_model",
    "validate_params",
    "validate_region",
]
