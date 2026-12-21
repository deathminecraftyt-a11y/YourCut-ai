"""Proposition P0 : approbation liée à l'identité Quantum authentifiée.

Logique pure de référence (voir docs/catalogue/p0-approbation-auth.md).
Aucun câblage mcp/export ici : les équipes actives branchent ce contrat.
"""
from .approval import (  # noqa: F401
    SCOPES, ApprovalError, Challenge, NonceStore, canonical_signing_input,
    verify_approval,
)
