"""Prototype contrat détection de redondances de script IA (non câblé).

Voir ``docs/catalogue/script-redundancy-sim.md``. Logique pure sur
déclarations hôte (empreintes, similarités permille, longueurs, densité
déclarée) ; aucun texte lu, aucune réécriture, aucune suppression,
aucun code produit n'importe ce package.
"""
from .redundancy import MAX_ALERTS, MAX_GROUPS, ROLES, analyze

__all__ = ["MAX_ALERTS", "MAX_GROUPS", "ROLES", "analyze"]
