"""Simulateur dry-run correction statuts prouvées IA (23 -> 16).

Voir ``docs/catalogue/statuts-correction-sim.md`` et le plan source
``docs/catalogue/plan-correction-statuts.md``. Logique pure, aucune E/S,
aucun JSON ni matrice modifié.
"""

from .simulateur import (
    CORRECTIONS,
    FICHIERS_TOUCHES,
    IDS_PROUVEES_APRES,
    TOTAUX_APRES,
    TOTAUX_AVANT,
    Changement,
    Correction,
    ErreurSimulation,
    GoldenMatrice,
    ResultatSimulation,
    appliquer_inverse,
    rollback,
    simuler_correction,
)

__all__ = [
    "CORRECTIONS",
    "FICHIERS_TOUCHES",
    "IDS_PROUVEES_APRES",
    "TOTAUX_APRES",
    "TOTAUX_AVANT",
    "Changement",
    "Correction",
    "ErreurSimulation",
    "GoldenMatrice",
    "ResultatSimulation",
    "appliquer_inverse",
    "rollback",
    "simuler_correction",
]
