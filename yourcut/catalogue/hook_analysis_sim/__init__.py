"""Prototype pur : contrat analyse hook Shorts IA (voir contract.py)."""

from .contract import (
    CHANNELS,
    DEFAULT_PROFILE,
    EVENT_KINDS,
    MAX_EVENTS,
    MAX_LABEL_LEN,
    MAX_OUTPUT_JSON_BYTES,
    MAX_RECOMMENDATIONS,
    MAX_WARNINGS,
    MAX_WINDOW_MS,
    PROFILES,
    RESULT_SCHEMA,
    SCHEMA,
    HookAnalysisError,
    analyze_hook,
)

__all__ = [
    "CHANNELS",
    "DEFAULT_PROFILE",
    "EVENT_KINDS",
    "MAX_EVENTS",
    "MAX_LABEL_LEN",
    "MAX_OUTPUT_JSON_BYTES",
    "MAX_RECOMMENDATIONS",
    "MAX_WARNINGS",
    "MAX_WINDOW_MS",
    "PROFILES",
    "RESULT_SCHEMA",
    "SCHEMA",
    "HookAnalysisError",
    "analyze_hook",
]
