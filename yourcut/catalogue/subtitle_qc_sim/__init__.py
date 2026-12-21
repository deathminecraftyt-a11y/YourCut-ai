"""Prototype contrat QC lisibilité sous-titres IA (non câblé, logique pure).

Voir ``docs/catalogue/subtitle-qc-sim.md``. Évalue la lisibilité déclarée
de cues déjà décrites (vitesse de lecture, durées, lignes, écarts) sans
lire de vidéo, sans mesurer d'image et sans réécrire de sous-titre ;
aucun code produit n'importe ce package.
"""
from .fixtures import demande_avec_alertes, demande_conforme
from .qc import (
    LANGUES_FERMEES, MAX_ALERTES_SORTIE, MAX_CUES, PROFILS, STYLES_FERMES,
    RefusQc, evaluer_qc,
)

__all__ = [
    "LANGUES_FERMEES", "MAX_ALERTES_SORTIE", "MAX_CUES", "PROFILS",
    "STYLES_FERMES", "RefusQc", "demande_avec_alertes", "demande_conforme",
    "evaluer_qc",
]
