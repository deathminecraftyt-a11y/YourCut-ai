"""Prototype pur : contrat QC déclaratif synchronisation audio-vidéo."""

from .contract import (
    CORRECTION_POLICIES,
    HOST_SCHEMA,
    MARKER_KINDS,
    MAX_MARKERS,
    REPORT_SCHEMA,
    REQUEST_SCHEMA,
    VERDICTS,
    AvSyncQcError,
    evaluate_av_sync_qc,
)

__all__ = [
    "CORRECTION_POLICIES",
    "HOST_SCHEMA",
    "MARKER_KINDS",
    "MAX_MARKERS",
    "REPORT_SCHEMA",
    "REQUEST_SCHEMA",
    "VERDICTS",
    "AvSyncQcError",
    "evaluate_av_sync_qc",
]
