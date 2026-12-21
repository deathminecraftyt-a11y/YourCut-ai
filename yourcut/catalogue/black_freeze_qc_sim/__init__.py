"""Prototype pur : contrat QC plans noirs/blancs/gelés (voir contract.py)."""

from .contract import (
    INTENTIONS,
    KINDS,
    MAX_SEGMENTS,
    REPORT_SCHEMA,
    SCHEMA,
    VERDICTS,
    BlackFreezeQcError,
    evaluate,
)

__all__ = [
    "INTENTIONS",
    "KINDS",
    "MAX_SEGMENTS",
    "REPORT_SCHEMA",
    "SCHEMA",
    "VERDICTS",
    "BlackFreezeQcError",
    "evaluate",
]
