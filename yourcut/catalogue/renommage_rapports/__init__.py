"""Prototype dry-run du renommage des rapports catalogue (logique pure).

Voir ``docs/catalogue/renommage-rapports.md``. Aucun renommage réel :
le plan est calculé et vérifié en mémoire, l'exécution éventuelle reste
à coordonner (plan-build-matrix §0.4).
"""

from .renommage import (
    NUMEROS_CATALOGUE,
    ErreurRenommage,
    PlanRenommage,
    RapportVerification,
    Renommage,
    RenommageRefuseError,
    nom_canonique,
    planifier_renommage,
    simuler_renommage,
    verifier_apres,
)

__all__ = [
    "NUMEROS_CATALOGUE",
    "ErreurRenommage",
    "PlanRenommage",
    "RapportVerification",
    "Renommage",
    "RenommageRefuseError",
    "nom_canonique",
    "planifier_renommage",
    "simuler_renommage",
    "verifier_apres",
]
