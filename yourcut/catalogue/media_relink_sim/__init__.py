"""Prototype pur « contrat reliaison médias manquants par hash ».

Simulation mémoire seulement : reliaison par ``asset_id`` + empreinte
SHA-256 enregistrée, candidats hôtes opaques confinés, ambiguïté
refusée, proposition sans mutation, journal append-only et undo.
Aucun chemin libre pour l'IA, aucun branchement produit, aucun commit.
Contrat : ``docs/catalogue/media-relink-sim.md``.
"""
from yourcut.catalogue.media_relink_sim.sim import (
    ETATS, BornesReliaison, CandidatHote, EntreeJournal,
    RegistreReliaison, ResultatReliaison, main,
)

__all__ = [
    "ETATS", "BornesReliaison", "CandidatHote", "EntreeJournal",
    "RegistreReliaison", "ResultatReliaison", "main",
]
