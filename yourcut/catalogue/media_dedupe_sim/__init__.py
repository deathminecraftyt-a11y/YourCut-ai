"""Prototype pur « contrat détection doublons médias IA ».

Simulation mémoire seulement : hash exact/perceptuel déclarés par
l'hôte, demande IA fermée en lecture seule, groupes bornés, aucune
suppression automatique ni membre désigné, refus fail-closed.
Aucun chemin libre, aucun branchement produit, aucun commit.
Contrat : ``docs/catalogue/media-dedupe-sim.md``.
"""
from yourcut.catalogue.media_dedupe_sim.sim import (
    ALGOS_PHASH, ETATS, KINDS, MODES, SEUIL_HAMMING_MAX, BornesDedupe,
    GroupeDoublons, MediaDeclare, RegistreDedupe, ResultatDedupe, main,
)

__all__ = [
    "ALGOS_PHASH", "ETATS", "KINDS", "MODES", "SEUIL_HAMMING_MAX",
    "BornesDedupe", "GroupeDoublons", "MediaDeclare", "RegistreDedupe",
    "ResultatDedupe", "main",
]
