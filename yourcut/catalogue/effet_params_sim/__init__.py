"""Prototype pur : contrat paramètres d'effet IA (voir contract.py)."""

from .contract import (
    FALLBACK_KINDS,
    MAX_RESPONSE_BYTES,
    PARAM_TYPES,
    SCHEMA,
    UNITS,
    EffetParamsError,
    describe_effect,
    preview,
    validate_params,
)

__all__ = [
    "FALLBACK_KINDS",
    "MAX_RESPONSE_BYTES",
    "PARAM_TYPES",
    "SCHEMA",
    "UNITS",
    "EffetParamsError",
    "describe_effect",
    "preview",
    "validate_params",
]
