"""Prototype pur « contrat QC stéréo et phase audio IA » (non branché).

Voir ``docs/catalogue/stereo-phase-qc-sim.md`` : équilibre gauche/droit
et corrélation de phase déclarés par l'hôte, rationnels exacts bornés,
mono/stéréo fermé, proposition de revue seulement, jamais appliquée.
"""

from .qc import (
    CANAUX_AUTORISES,
    PLANCHER_SILENCE_DB,
    PROFILS,
    RefusQC,
    evaluer_stereo_phase_declare,
)

__all__ = [
    "CANAUX_AUTORISES",
    "PLANCHER_SILENCE_DB",
    "PROFILS",
    "RefusQC",
    "evaluer_stereo_phase_declare",
]
