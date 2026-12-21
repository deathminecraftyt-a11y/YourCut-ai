"""Prototype pur : contrat keyframes / courbes IA (voir contract.py)."""

from .contract import (
    EXTRAPOLATIONS,
    INTERPOLATIONS,
    MAX_KEYFRAMES,
    MAX_SAMPLES,
    PREVIEW_SCHEMA,
    PROPERTIES,
    SCHEMA,
    KeyframeCurveError,
    describe_properties,
    preview_curve,
)

__all__ = [
    "EXTRAPOLATIONS",
    "INTERPOLATIONS",
    "MAX_KEYFRAMES",
    "MAX_SAMPLES",
    "PREVIEW_SCHEMA",
    "PROPERTIES",
    "SCHEMA",
    "KeyframeCurveError",
    "describe_properties",
    "preview_curve",
]
