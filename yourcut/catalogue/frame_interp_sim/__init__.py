"""Prototype pur : contrat interpolation d'images / ralenti IA (voir contract.py)."""

from .contract import (
    APPLIED_SCHEMA,
    COST_COEFFICIENTS,
    MAX_FACTOR,
    MAX_OUTPUT_FRAMES,
    METHODS,
    MODES,
    PLAN_SCHEMA,
    PROPOSAL_SCHEMA,
    SCHEMA,
    FrameInterpError,
    apply_interp,
    propose_interp,
)

__all__ = [
    "APPLIED_SCHEMA",
    "COST_COEFFICIENTS",
    "MAX_FACTOR",
    "MAX_OUTPUT_FRAMES",
    "METHODS",
    "MODES",
    "PLAN_SCHEMA",
    "PROPOSAL_SCHEMA",
    "SCHEMA",
    "FrameInterpError",
    "apply_interp",
    "propose_interp",
]
