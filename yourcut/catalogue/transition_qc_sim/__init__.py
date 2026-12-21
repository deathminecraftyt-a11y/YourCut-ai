"""Prototype QC déclaratif des transitions (logique pure, non câblé).

Voir ``docs/catalogue/transition-qc-sim.md``. Valide types fermés, durées,
poignées déclarées et fréquence de transitions déjà décrites, sans média
et sans modification automatique ; sortie = proposition de revue.
"""
from .qc import (
    HANDLE_POLICIES, MAX_TRANSITIONS, MAX_WARNINGS, TRANSITION_TYPES,
    TransitionQcError, evaluate_transition_qc,
)

__all__ = [
    "HANDLE_POLICIES", "MAX_TRANSITIONS", "MAX_WARNINGS", "TRANSITION_TYPES",
    "TransitionQcError", "evaluate_transition_qc",
]
