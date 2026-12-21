"""Prototype pur : contrat upscale vidéo IA (voir contract.py)."""

from .contract import (
    APPLIED_SCHEMA,
    COST_COEFFICIENTS,
    LICENCES,
    MAX_FACTOR,
    METHODS,
    PLAN_SCHEMA,
    PROPOSAL_SCHEMA,
    SCHEMA,
    UpscaleError,
    apply_upscale,
    propose_upscale,
)

__all__ = [
    "APPLIED_SCHEMA",
    "COST_COEFFICIENTS",
    "LICENCES",
    "MAX_FACTOR",
    "METHODS",
    "PLAN_SCHEMA",
    "PROPOSAL_SCHEMA",
    "SCHEMA",
    "UpscaleError",
    "apply_upscale",
    "propose_upscale",
]
