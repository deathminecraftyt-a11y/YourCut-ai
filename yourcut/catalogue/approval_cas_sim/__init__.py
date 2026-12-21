"""Prototype CAS durable d'approbation — simulation tmp, non câblé.

Révision d'état durable + revalidation et effet atomiques
inter-processus (``flock``) : scope révoqué ou hash changé entre
``prepare`` et ``execute`` = refus sans effet, même décision exécutée
une seule fois même après redémarrage. Aucun câblage produit, aucun
mint.
"""
from .store import (
    CAS_SIM_VERSION, DEFAULT_MAX_EXECUTIONS, CasRefusal, CasSnapshot,
    CasStore, ExecutionReceipt, PreparedApproval,
)

__all__ = [
    "CAS_SIM_VERSION", "DEFAULT_MAX_EXECUTIONS", "CasRefusal",
    "CasSnapshot", "CasStore", "ExecutionReceipt", "PreparedApproval",
]
