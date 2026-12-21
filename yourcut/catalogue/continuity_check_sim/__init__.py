"""Prototype pur : contrat contrôle de continuité IA (voir contract.py)."""

from .contract import (
    CAMERA_AXIS_SIDES,
    CONFIDENCE,
    EVENT_KINDS,
    GAZE_DIRECTIONS,
    MAX_ALERTS_RETURNED,
    MAX_SHOTS,
    MOVEMENT_DIRECTIONS,
    RESULT_SCHEMA,
    RULES,
    SCHEMA,
    SEVERITIES,
    ContinuityCheckError,
    check_continuity,
)

__all__ = [
    "CAMERA_AXIS_SIDES",
    "CONFIDENCE",
    "EVENT_KINDS",
    "GAZE_DIRECTIONS",
    "MAX_ALERTS_RETURNED",
    "MAX_SHOTS",
    "MOVEMENT_DIRECTIONS",
    "RESULT_SCHEMA",
    "RULES",
    "SCHEMA",
    "SEVERITIES",
    "ContinuityCheckError",
    "check_continuity",
]
