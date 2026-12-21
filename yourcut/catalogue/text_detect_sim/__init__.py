"""Prototype pur : contrat détection de blocs de texte IA.

Voir ``docs/catalogue/text-detect-sim.md``. Logique pure : blocs
bornés simulés, aucune transcription, consentement, aperçu
obligatoire, refus fail-closed, aucun modèle réel, non câblé.
"""

from .contract import (
    FORBIDDEN_CONTENT_KEYS,
    KINDS,
    MAX_CANDIDATES,
    MAX_KEPT_TOTAL,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    PURPOSES,
    SCHEMA,
    TextDetectContract,
    TextDetectContractError,
    validate_consent,
    validate_params,
)

__all__ = [
    "FORBIDDEN_CONTENT_KEYS",
    "KINDS",
    "MAX_CANDIDATES",
    "MAX_KEPT_TOTAL",
    "MAX_PENDING_PREVIEWS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "PURPOSES",
    "SCHEMA",
    "TextDetectContract",
    "TextDetectContractError",
    "validate_consent",
    "validate_params",
]
