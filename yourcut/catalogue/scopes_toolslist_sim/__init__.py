"""Prototype pur cohérence scopes × tools/list — simulation, non câblé.

Aucun import du code produit, aucun enregistrement MCP : valide sur
données injectées que tout outil listé a un scope, tout scope couvre
au moins un outil, lecture != écriture, ``enhanced`` jamais implicite
ni scope, alias jamais exposé, inconnu/non branché absent de la liste,
plafond de noms respecté avec compteur.
"""
from .coherence import (
    APPROVAL_LEVELS, DEFAULT_CEILING, EFFECTS, PLAN_GEL_ALIASES,
    REQUIRED_SCOPES, SCOPE_ENHANCED_FORBIDDEN, SCOPE_FULL, SCOPE_READ,
    SCOPE_WRITE, SIMULATED_CURRENT_COUNT, CoherenceReport,
    SimulatedFixture, ToolDecl, simulated_current_38, validate_coherence,
)

__all__ = [
    "APPROVAL_LEVELS", "DEFAULT_CEILING", "EFFECTS", "PLAN_GEL_ALIASES",
    "REQUIRED_SCOPES", "SCOPE_ENHANCED_FORBIDDEN", "SCOPE_FULL",
    "SCOPE_READ", "SCOPE_WRITE", "SIMULATED_CURRENT_COUNT",
    "CoherenceReport", "SimulatedFixture", "ToolDecl",
    "simulated_current_38", "validate_coherence",
]
