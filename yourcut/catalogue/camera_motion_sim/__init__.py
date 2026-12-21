"""Prototype pur « contrat analyse mouvement caméra IA » : segments
déclaratifs fermés (pan/tilt/roll/dolly/zoom/shake), rationnels exacts,
refus fail-closed, proposition de revue jamais appliquée. Aucun pixel
analysé, aucune stabilisation automatique, aucun moteur branché."""
from .contract import (  # noqa: F401
    AMPLITUDE_BOUNDS, DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    DEFAULT_SHAKE_SPEED_THRESHOLD, DIRECTIONS, MAX_ACTIONS,
    MAX_DURATION_MS, MAX_LISTED_IDS, MAX_SEGMENTS, MAX_WARNINGS,
    MOTION_TYPES, RESULT_SCHEMA, SCHEMA, SPEED_BOUNDS, UNITS,
    ContractError, analyze_camera_motion, validate_request,
)
