"""Prototype pur : QC déclaratif des chapitres IA (voir qc.py)."""

from .qc import (
    MAX_CHAPTERS,
    MAX_CONSTATS,
    MAX_TITLE_CHARS,
    MAX_TROUS,
    RESULT_SCHEMA,
    SCHEMA,
    ChapterQcError,
    evaluer_qc_chapitres,
)

__all__ = [
    "MAX_CHAPTERS",
    "MAX_CONSTATS",
    "MAX_TITLE_CHARS",
    "MAX_TROUS",
    "RESULT_SCHEMA",
    "SCHEMA",
    "ChapterQcError",
    "evaluer_qc_chapitres",
]
