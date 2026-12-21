"""Prototype pur : contrat détection scènes/silences (voir contract.py)."""

from .contract import (
    APPROVED_PLAN_SCHEMA,
    PROPOSAL_SCHEMA,
    RESULT_SCHEMA,
    SCHEMA,
    SCENE_METHODS,
    DetectionContractError,
    SceneThresholds,
    SilenceThresholds,
    apply_cut_proposal,
    propose_cuts,
    simulate_detection,
    validate_asset_id,
    validate_detection_request,
    validate_segments,
)

__all__ = [
    "APPROVED_PLAN_SCHEMA",
    "PROPOSAL_SCHEMA",
    "RESULT_SCHEMA",
    "SCHEMA",
    "SCENE_METHODS",
    "DetectionContractError",
    "SceneThresholds",
    "SilenceThresholds",
    "apply_cut_proposal",
    "propose_cuts",
    "simulate_detection",
    "validate_asset_id",
    "validate_detection_request",
    "validate_segments",
]
