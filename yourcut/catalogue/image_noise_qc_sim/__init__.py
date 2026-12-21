"""Prototype pur : contrat QC bruit/grain image (voir contract.py)."""

from .contract import (
    INTENTIONS,
    MAX_SEGMENTS,
    NOISE_TYPES,
    REPORT_SCHEMA,
    SCHEMA,
    VERDICTS,
    ImageNoiseQcError,
    evaluate,
)

__all__ = [
    "INTENTIONS",
    "MAX_SEGMENTS",
    "NOISE_TYPES",
    "REPORT_SCHEMA",
    "SCHEMA",
    "VERDICTS",
    "ImageNoiseQcError",
    "evaluate",
]
