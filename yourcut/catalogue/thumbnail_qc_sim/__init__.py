"""Prototype catalogue YourCut : contrat QC déclaratif de miniature IA.

Logique pure, miniature déjà décrite par l'hôte, proposition de revue
seulement. Aucun câblage produit, aucun MCP (dernière étape seulement).
"""

from .qc import (
    CONFIANCE,
    MODE,
    SCHEMA_VERSION,
    ThumbnailQcContractError,
    contraste_recalcule,
    controler_miniature,
    luminance_relative,
)

__all__ = [
    "CONFIANCE",
    "MODE",
    "SCHEMA_VERSION",
    "ThumbnailQcContractError",
    "contraste_recalcule",
    "controler_miniature",
    "luminance_relative",
]
