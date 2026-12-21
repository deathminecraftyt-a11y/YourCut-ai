"""Prototype pur : contrat synchronisation multicaméra (voir contract.py)."""

from .contract import (
    APPLIED_SCHEMA,
    MAX_CAMERAS,
    MAX_DRIFT_PPM,
    METHODS,
    PLAN_SCHEMA,
    PROPOSAL_SCHEMA,
    SAFE_MIN_CONFIDENCE,
    SCHEMA,
    MulticamSyncError,
    apply_sync,
    propose_sync,
)

__all__ = [
    "APPLIED_SCHEMA",
    "MAX_CAMERAS",
    "MAX_DRIFT_PPM",
    "METHODS",
    "PLAN_SCHEMA",
    "PROPOSAL_SCHEMA",
    "SAFE_MIN_CONFIDENCE",
    "SCHEMA",
    "MulticamSyncError",
    "apply_sync",
    "propose_sync",
]
