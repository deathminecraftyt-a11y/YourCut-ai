"""Prototype contrat QC artefacts temporels IA (non câblé, logique pure).

Voir ``docs/catalogue/temporal-artifact-qc-sim.md``. QC déclaratif de
segments déjà mesurés par l'hôte (scintillement, ghosting, saccades) :
aucun média analysé, aucune correction automatique, proposition de
revue seulement.
"""
from .fixtures import (
    alert_request, calm_request, claimed_clean_but_alert_request, rat,
    review_request,
)
from .qc import TemporalArtifactQcRefusal, evaluate_temporal_artifact_qc

__all__ = [
    "TemporalArtifactQcRefusal", "alert_request", "calm_request",
    "claimed_clean_but_alert_request", "evaluate_temporal_artifact_qc",
    "rat", "review_request",
]
