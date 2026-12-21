"""Prototype pur : contrat suppression de fond IA (voir contract.py)."""

from .contract import (
    ALLOWED_MODEL_LICENCES,
    EXECUTION_MODES,
    MAX_PENDING_PREVIEWS,
    MAX_PIXELS,
    OUTPUT_FORMATS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    SCHEMA,
    SUBJECT_KINDS,
    BackgroundRemoveContract,
    BackgroundRemoveContractError,
    validate_model,
    validate_params,
)

__all__ = [
    "ALLOWED_MODEL_LICENCES",
    "EXECUTION_MODES",
    "MAX_PENDING_PREVIEWS",
    "MAX_PIXELS",
    "OUTPUT_FORMATS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "SCHEMA",
    "SUBJECT_KINDS",
    "BackgroundRemoveContract",
    "BackgroundRemoveContractError",
    "validate_model",
    "validate_params",
]
