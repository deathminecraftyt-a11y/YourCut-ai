"""Prototype pur : contrat masques formes IA (voir contract.py)."""

from .contract import (
    INTERPOLATIONS,
    MODES,
    PREVIEW_SCHEMA,
    SCHEMA,
    SHAPE_KINDS,
    MaskShapeError,
    evaluate_at,
    preview_mask,
    validate_mask,
)

__all__ = [
    "INTERPOLATIONS",
    "MODES",
    "PREVIEW_SCHEMA",
    "SCHEMA",
    "SHAPE_KINDS",
    "MaskShapeError",
    "evaluate_at",
    "preview_mask",
    "validate_mask",
]
