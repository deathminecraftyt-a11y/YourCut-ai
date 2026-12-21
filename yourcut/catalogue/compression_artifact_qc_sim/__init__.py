"""Prototype pur : contrat QC artefacts de compression (voir contract.py)."""

from .contract import (
    CODECS,
    KINDS,
    MAX_SEGMENTS,
    REPORT_SCHEMA,
    SCHEMA,
    VERDICTS,
    CompressionArtifactQcError,
    evaluate,
)

__all__ = [
    "CODECS",
    "KINDS",
    "MAX_SEGMENTS",
    "REPORT_SCHEMA",
    "SCHEMA",
    "VERDICTS",
    "CompressionArtifactQcError",
    "evaluate",
]
