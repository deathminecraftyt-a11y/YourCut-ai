"""Prototype chaîne d'approbation intégrée simulée (non câblé, aucun mint).

Voir ``docs/catalogue/approval-chain-sim.md``. La preuve est fabriquée
uniquement par le double de test étiqueté du vérificateur ; ce package
ne signe rien et n'est importé par aucun code produit.
"""
from .chain import (
    SCOPE, ApprovalChainSim, ChainRefusal, ChainResult, PreparedApproval,
)

__all__ = ["SCOPE", "ApprovalChainSim", "ChainRefusal", "ChainResult",
           "PreparedApproval"]
