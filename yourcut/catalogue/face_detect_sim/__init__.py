"""Prototype pur : contrat détection de visages anonymes IA.

Voir ``docs/catalogue/face-detect-sim.md``. Logique pure : boîtes
bornées simulées, aucune identification, consentement, aperçu
obligatoire, refus fail-closed, aucun modèle réel, non câblé.
"""

from .contract import (
    FORBIDDEN_IDENTITY_KEYS,
    MAX_CANDIDATES,
    MAX_KEPT_TOTAL,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    PURPOSES,
    SCHEMA,
    FaceDetectContract,
    FaceDetectContractError,
    validate_consent,
    validate_params,
)

__all__ = [
    "FORBIDDEN_IDENTITY_KEYS",
    "MAX_CANDIDATES",
    "MAX_KEPT_TOTAL",
    "MAX_PENDING_PREVIEWS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "PURPOSES",
    "SCHEMA",
    "FaceDetectContract",
    "FaceDetectContractError",
    "validate_consent",
    "validate_params",
]
