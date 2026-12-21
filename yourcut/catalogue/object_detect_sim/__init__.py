"""Prototype pur : contrat détection d'objets IA.

Voir ``docs/catalogue/object-detect-sim.md``. Logique pure : boîtes
bornées simulées, classes fermées, aperçu obligatoire, refus
fail-closed, aucun modèle réel, non câblé.
"""

from .contract import (
    CLASSES,
    FORBIDDEN_IDENTITY_KEYS,
    FORBIDDEN_MODEL_KEYS,
    MAX_CANDIDATES,
    MAX_KEPT_TOTAL,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    PURPOSES,
    SCHEMA,
    ObjectDetectContract,
    ObjectDetectContractError,
    validate_authorization,
    validate_params,
)

__all__ = [
    "CLASSES",
    "FORBIDDEN_IDENTITY_KEYS",
    "FORBIDDEN_MODEL_KEYS",
    "MAX_CANDIDATES",
    "MAX_KEPT_TOTAL",
    "MAX_PENDING_PREVIEWS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "PURPOSES",
    "SCHEMA",
    "ObjectDetectContract",
    "ObjectDetectContractError",
    "validate_authorization",
    "validate_params",
]
