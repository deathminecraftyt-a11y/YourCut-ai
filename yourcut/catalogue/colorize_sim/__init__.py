"""Prototype pur : contrat colorisation IA (voir contract.py)."""

from .contract import (
    ALLOWED_MODEL_LICENCES,
    ERA_HINTS,
    EXECUTION_MODES,
    MAX_PENDING_PREVIEWS,
    MAX_PIXELS,
    OUTPUT_COLORSPACES,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    SCHEMA,
    ColorizeContract,
    ColorizeContractError,
    validate_model,
    validate_params,
)

__all__ = [
    "ALLOWED_MODEL_LICENCES",
    "ERA_HINTS",
    "EXECUTION_MODES",
    "MAX_PENDING_PREVIEWS",
    "MAX_PIXELS",
    "OUTPUT_COLORSPACES",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "SCHEMA",
    "ColorizeContract",
    "ColorizeContractError",
    "validate_model",
    "validate_params",
]
