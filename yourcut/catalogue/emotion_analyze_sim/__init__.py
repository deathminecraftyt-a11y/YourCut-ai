"""Prototype pur : contrat analyse d'émotions apparentes IA.

Voir ``docs/catalogue/emotion-analyze-sim.md``. Logique pure :
segments agrégés bornés simulés, aucune identification, aucun
diagnostic, consentement, aperçu obligatoire, refus fail-closed,
aucun modèle réel, non câblé.
"""

from .contract import (
    FORBIDDEN_IDENTITY_KEYS,
    LABELS,
    MAX_CANDIDATES,
    MAX_KEPT_TOTAL,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    PURPOSES,
    SCHEMA,
    EmotionAnalyzeContract,
    EmotionAnalyzeContractError,
    validate_consent,
    validate_params,
)

__all__ = [
    "FORBIDDEN_IDENTITY_KEYS",
    "LABELS",
    "MAX_CANDIDATES",
    "MAX_KEPT_TOTAL",
    "MAX_PENDING_PREVIEWS",
    "PLAN_SCHEMA",
    "PREVIEW_SCHEMA",
    "PURPOSES",
    "SCHEMA",
    "EmotionAnalyzeContract",
    "EmotionAnalyzeContractError",
    "validate_consent",
    "validate_params",
]
