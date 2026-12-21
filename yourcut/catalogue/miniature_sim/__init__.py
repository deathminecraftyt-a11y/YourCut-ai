"""Prototype contrat miniature/thumbnail IA simulé (non câblé, logique pure).

Voir ``docs/catalogue/miniature-sim.md``. Texte borné, contraste
mesuré recalculé, zone sûre, ``asset_id`` seulement, aperçu humain
obligatoire, refus texte trompeur déclaré / contraste insuffisant /
licence inconnue, jamais de publication automatique. Aucun code
produit n'importe ce package.
"""
from .contract import (
    Finding, MiniatureProposal, MiniatureReport, PreviewApproval, Rect,
    TextBlock, confirm_preview, contrast_ratio, evaluate,
)
from .fixtures import broken_proposal, valid_proposal

__all__ = [
    "Finding", "MiniatureProposal", "MiniatureReport", "PreviewApproval",
    "Rect", "TextBlock", "broken_proposal", "confirm_preview",
    "contrast_ratio", "evaluate", "valid_proposal",
]
