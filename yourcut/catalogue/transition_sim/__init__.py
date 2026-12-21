"""Prototype pur : contrat transitions IA (voir contract.py)."""

from .contract import (
    ALIGNMENTS,
    DIRECTIONS,
    EASINGS,
    MAX_DURATION_SECONDS,
    MAX_SAMPLES,
    PREVIEW_SCHEMA,
    SCHEMA,
    TRANSITION_TYPES,
    TransitionError,
    describe_transition_types,
    preview_transition,
)

__all__ = [
    "ALIGNMENTS",
    "DIRECTIONS",
    "EASINGS",
    "MAX_DURATION_SECONDS",
    "MAX_SAMPLES",
    "PREVIEW_SCHEMA",
    "SCHEMA",
    "TRANSITION_TYPES",
    "TransitionError",
    "describe_transition_types",
    "preview_transition",
]
