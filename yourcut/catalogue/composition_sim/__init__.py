"""Prototype contrat analyse composition IA simulée (non câblé, logique pure).

Voir ``docs/catalogue/composition-sim.md``. Analyse déclarative à partir
de boîtes sujet et lignes décrites par l'hôte ; aucun pixel lu, aucun
recadrage appliqué, aucun code produit n'importe ce package.
"""
from .composition import (
    CONFIDENCE, DIRECTIONS, PROFILES, ROLES, RULES, CompositionRefusal,
    analyze_composition,
)

__all__ = [
    "CONFIDENCE", "DIRECTIONS", "PROFILES", "ROLES", "RULES",
    "CompositionRefusal", "analyze_composition",
]
