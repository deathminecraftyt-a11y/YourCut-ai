"""Prototype résolveur d'approbation par appel — dry-run, non câblé.

Scope accordé + niveau dynamique borné [min, max], plafond statique
fail-closed, le scope ne donne jamais l'approbation, état changé =
refus. Aucun câblage MCP/produit, aucun mint.
"""
from .resolver import (
    RESOLVER_SIM_VERSION, CallDecision, ResolverRefusal, SimulatedExecutor,
    revalidate_before_execute, resolve_call, static_ceiling,
)

__all__ = [
    "RESOLVER_SIM_VERSION", "CallDecision", "ResolverRefusal",
    "SimulatedExecutor", "revalidate_before_execute", "resolve_call",
    "static_ceiling",
]
