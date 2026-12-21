"""Prototype logique pure — sélection des meilleurs moments IA.

Aucun câblage produit/MCP, aucun média réel, aucune coupe appliquée.
Voir ``selection.py`` pour le contrat et
``docs/catalogue/highlights-sim.md`` pour la documentation.
"""
from .selection import HighlightsRefusal, select_highlights

__all__ = ["HighlightsRefusal", "select_highlights"]
