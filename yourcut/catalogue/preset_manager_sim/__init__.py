"""Prototype pur : contrat presets immuables IA (voir contract.py).

Aucun enregistrement MCP : ce paquet n'expose aucun outil et ne
s'enregistre nulle part.
"""

from .contract import (
    ALLOWED_LICENCES,
    ATTRIBUTION_REQUIRED,
    MAX_CANONICAL_BYTES,
    MAX_PARAMS,
    PARAM_TYPES,
    PRESET_KINDS,
    SCHEMA,
    SIGNATURE_ALGORITHM,
    UNITS,
    ImmutablePreset,
    ImportResult,
    PresetError,
    PresetManager,
    PresetParameter,
    build_unsigned_preset,
    compute_content_hash,
    parse_version,
    validate_preset,
)

__all__ = [
    "ALLOWED_LICENCES",
    "ATTRIBUTION_REQUIRED",
    "MAX_CANONICAL_BYTES",
    "MAX_PARAMS",
    "PARAM_TYPES",
    "PRESET_KINDS",
    "SCHEMA",
    "SIGNATURE_ALGORITHM",
    "UNITS",
    "ImmutablePreset",
    "ImportResult",
    "PresetError",
    "PresetManager",
    "PresetParameter",
    "build_unsigned_preset",
    "compute_content_hash",
    "parse_version",
    "validate_preset",
]
