"""Prototype pur : contrat courbes couleur IA (voir contract.py)."""

from .contract import (
    CHANNELS,
    COLOR_SPACES,
    INTERPOLATION,
    MAX_POINTS,
    MAX_PROBES,
    MAX_SAMPLE_COUNT,
    MIN_X_GAP,
    PREVIEW_SCHEMA,
    SCHEMA,
    CurveContractError,
    evaluate_curve,
    preview_curves,
    validate_curves,
)

__all__ = [
    "CHANNELS",
    "COLOR_SPACES",
    "INTERPOLATION",
    "MAX_POINTS",
    "MAX_PROBES",
    "MAX_SAMPLE_COUNT",
    "MIN_X_GAP",
    "PREVIEW_SCHEMA",
    "SCHEMA",
    "CurveContractError",
    "evaluate_curve",
    "preview_curves",
    "validate_curves",
]
