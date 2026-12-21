"""Prototype contrat QC cadence images IA (non câblé, logique pure).

Voir ``docs/catalogue/frame-rate-qc-sim.md``. Valide une déclaration de
cadence (segments, fps rationnels exacts, compteurs, dupliquées/perdues)
sans analyser de média et sans convertir : sortie = proposition de revue
jamais appliquée. Aucun code produit n'importe ce package.
"""
from .fixtures import (
    declaration_a_revoir, declaration_conforme, declaration_non_conforme,
)
from .qc import RefusCadenceQC, evaluer_qc_cadence

__all__ = [
    "RefusCadenceQC", "declaration_a_revoir", "declaration_conforme",
    "declaration_non_conforme", "evaluer_qc_cadence",
]
