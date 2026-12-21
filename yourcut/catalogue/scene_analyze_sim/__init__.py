"""Prototype pur : contrat analyse de scènes IA (voir contract.py)."""

from .contract import (
    LABELS,
    MAX_CANDIDATES,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    PURPOSES,
    SCHEMA,
    SceneAnalyzeContract,
    SceneAnalyzeContractError,
)

__all__ = [
    "LABELS",
    "MAX_CANDIDATES",
    "MAX_PENDING_PREVIEWS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "PURPOSES",
    "SCHEMA",
    "SceneAnalyzeContract",
    "SceneAnalyzeContractError",
]
