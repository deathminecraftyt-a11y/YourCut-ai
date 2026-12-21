"""Prototype pur : contrat analyse du rythme de montage IA (voir contract.py)."""

from .contract import (
    DISTRIBUTION_BUCKETS,
    MARKER_KINDS,
    MAX_DECLARED_GAPS,
    MAX_LABEL_LEN,
    MAX_MARKERS,
    MAX_OUTPUT_JSON_BYTES,
    MAX_RECOMMENDATIONS,
    MAX_SEGMENTS,
    MAX_SHOTS,
    MAX_WARNINGS,
    PROFILES,
    RESULT_SCHEMA,
    SCHEMA,
    SHOT_KINDS,
    PacingAnalysisError,
    analyze_pacing,
)

__all__ = [
    "DISTRIBUTION_BUCKETS",
    "MARKER_KINDS",
    "MAX_DECLARED_GAPS",
    "MAX_LABEL_LEN",
    "MAX_MARKERS",
    "MAX_OUTPUT_JSON_BYTES",
    "MAX_RECOMMENDATIONS",
    "MAX_SEGMENTS",
    "MAX_SHOTS",
    "MAX_WARNINGS",
    "PROFILES",
    "RESULT_SCHEMA",
    "SCHEMA",
    "SHOT_KINDS",
    "PacingAnalysisError",
    "analyze_pacing",
]
