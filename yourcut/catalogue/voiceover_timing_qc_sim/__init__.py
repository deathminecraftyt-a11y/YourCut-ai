"""Prototype contrat QC timing voix off IA simulé (non câblé, logique pure).

Voir ``docs/catalogue/voiceover-timing-qc-sim.md``. QC déclaratif de
segments voix off déjà décrits (durées, pauses, débit, plans déclarés)
sans audio réel, sans synthèse, sans correction appliquée ; aucun
code produit n'importe ce package.
"""
from .fixtures import broken_voiceover, clean_voiceover
from .qc import VoiceoverTimingQcRefusal, evaluate_voiceover_timing

__all__ = [
    "VoiceoverTimingQcRefusal",
    "broken_voiceover",
    "clean_voiceover",
    "evaluate_voiceover_timing",
]
