"""Prototype pur : contrat détection de logos IA.

Voir ``docs/catalogue/logo-detect-sim.md``. Logique pure : boîtes
bornées simulées, étiquettes déclarées fermées, aucun asset de logo,
aperçu obligatoire, refus fail-closed, aucun modèle réel, non câblé.
"""

from .contract import (
    FORBIDDEN_ASSET_KEYS,
    MAX_CANDIDATES,
    MAX_DECLARED_LABELS,
    MAX_KEPT_TOTAL,
    MAX_PENDING_PREVIEWS,
    PLAN_SCHEMA,
    PREVIEW_SCHEMA,
    PURPOSES,
    RIGHTS_BASES,
    SCHEMA,
    LogoDetectContract,
    LogoDetectContractError,
    validate_consent,
    validate_declared_labels,
    validate_params,
)

__all__ = [
    "FORBIDDEN_ASSET_KEYS", "MAX_CANDIDATES", "MAX_DECLARED_LABELS",
    "MAX_KEPT_TOTAL", "MAX_PENDING_PREVIEWS", "PLAN_SCHEMA",
    "PREVIEW_SCHEMA", "PURPOSES", "RIGHTS_BASES", "SCHEMA",
    "LogoDetectContract", "LogoDetectContractError",
    "validate_consent", "validate_declared_labels", "validate_params",
]
