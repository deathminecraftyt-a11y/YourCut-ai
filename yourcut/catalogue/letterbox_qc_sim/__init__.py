"""Prototype pur : contrat QC letterbox/pillarbox/ratios (voir contract.py)."""

from .contract import (
    INTENTIONS,
    KINDS,
    MAX_SEGMENTS,
    REPORT_SCHEMA,
    SCHEMA,
    VERDICTS,
    LetterboxQcError,
    evaluate,
)

__all__ = [
    "INTENTIONS",
    "KINDS",
    "MAX_SEGMENTS",
    "REPORT_SCHEMA",
    "SCHEMA",
    "VERDICTS",
    "LetterboxQcError",
    "evaluate",
]
