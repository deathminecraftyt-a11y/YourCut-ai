"""Prototype pur : contrat scopes couleur IA (voir contract.py)."""

from .contract import (
    COLOR_SPACES,
    LUT_LICENCES,
    MEASUREMENT_POINTS,
    SCHEMA,
    ScopeContractError,
    analyze_scopes,
    compare_before_after,
    validate_lut,
)

__all__ = [
    "COLOR_SPACES",
    "LUT_LICENCES",
    "MEASUREMENT_POINTS",
    "SCHEMA",
    "ScopeContractError",
    "analyze_scopes",
    "compare_before_after",
    "validate_lut",
]
