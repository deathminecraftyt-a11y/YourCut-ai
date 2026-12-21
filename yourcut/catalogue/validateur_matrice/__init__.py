"""Prototype validateur catalogue fail-closed (logique pure, aucune E/S).

Voir ``docs/catalogue/validateur-matrice.md`` et le plan
``docs/catalogue/plan-build-matrix.md``. Ne touche ni ``build_matrix.py``
ni les rapports agents.
"""

from .validateur import (
    CHAMPS_LIGNE,
    STATUTS_AUTORISES,
    ErreurValidation,
    RapportValidation,
    ValidationCatalogueError,
    valider_catalogue,
)

__all__ = [
    "CHAMPS_LIGNE",
    "STATUTS_AUTORISES",
    "ErreurValidation",
    "RapportValidation",
    "ValidationCatalogueError",
    "valider_catalogue",
]
