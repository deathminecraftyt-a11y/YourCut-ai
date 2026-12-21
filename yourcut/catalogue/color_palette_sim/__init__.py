"""Prototype catalogue YourCut : contrat analyse palette couleurs IA.

Logique pure, palette déclarée par l'hôte, proposition seulement.
Aucun câblage produit, aucun MCP (dernière étape seulement).
"""

from .palette import (
    CONFIANCE,
    SCHEMA_VERSION,
    PaletteContractError,
    analyser_palette,
    contraste_arrondi,
    famille_teinte,
    luminance_relative,
    teinte_exacte,
)

__all__ = [
    "CONFIANCE",
    "SCHEMA_VERSION",
    "PaletteContractError",
    "analyser_palette",
    "contraste_arrondi",
    "famille_teinte",
    "luminance_relative",
    "teinte_exacte",
]
