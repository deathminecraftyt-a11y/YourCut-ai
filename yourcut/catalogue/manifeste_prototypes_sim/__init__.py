"""Prototype manifeste des prototypes catalogue simulé (logique pure).

Voir ``docs/catalogue/manifeste-prototypes-sim.md``. Valide des
déclarations (statuts canonique/gelé/archivé/réservoir, couverture
contre un inventaire déclaré, hash déclarés, refus des doublons) sans
aucun scan réel du dépôt ; aucun code produit n'importe ce package.
"""
from .fixtures import manifeste_casse, manifeste_valide
from .manifeste import (
    RAISONS, STATUTS, TRANSITIONS, Entree, Finding, ManifesteReport,
    charger_json, evaluer, normaliser_statut, valider_chemin,
    valider_transition, verifier_hash_declares, vers_json,
)

__all__ = [
    "RAISONS", "STATUTS", "TRANSITIONS", "Entree", "Finding",
    "ManifesteReport", "charger_json", "evaluer", "manifeste_casse",
    "manifeste_valide", "normaliser_statut", "valider_chemin",
    "valider_transition", "verifier_hash_declares", "vers_json",
]
