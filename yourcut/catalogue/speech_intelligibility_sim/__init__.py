"""Prototype contrat QC intelligibilité parole déclarée (non câblé).

Voir ``docs/catalogue/speech-intelligibility-sim.md``. Logique pure sur
segments et mesures déclarés par l'hôte : aucun audio réel, aucune
correction automatique, aucun code produit n'importe ce package.
"""
from .fixtures import demande_podcast, demande_seuils_exacts, hote_exemple
from .intelligibilite import (
    PROFILS, RefusQC, evaluer_intelligibilite_declaree,
)

__all__ = [
    "PROFILS", "RefusQC", "demande_podcast", "demande_seuils_exacts",
    "evaluer_intelligibilite_declaree", "hote_exemple",
]
