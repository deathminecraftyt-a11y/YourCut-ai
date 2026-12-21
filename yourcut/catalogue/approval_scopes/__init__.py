"""Prototype inscription scopes approval_policy — dry-run, non câblé.

Aucun import du code produit, aucun enregistrement MCP, aucun scope
nouveau : ``enhanced`` reste un niveau d'approbation, pas un scope.
"""
from .inscription import (
    INSCRIPTIONS, INSCRIPTION_VERSION, LEVELS, SCOPE_FULL, SCOPE_READ,
    SCOPE_WRITE, DryRunDecision, DryRunReport, Inscription,
    InscriptionRefusal, authorize_dry_run, dry_run_inscribe,
    inscription_for, matrix, validate_inscriptions,
)

__all__ = [
    "INSCRIPTIONS", "INSCRIPTION_VERSION", "LEVELS", "SCOPE_FULL",
    "SCOPE_READ", "SCOPE_WRITE", "DryRunDecision", "DryRunReport",
    "Inscription", "InscriptionRefusal", "authorize_dry_run",
    "dry_run_inscribe", "inscription_for", "matrix",
    "validate_inscriptions",
]
