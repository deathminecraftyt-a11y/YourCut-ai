"""Prototype validateur matrice v2 strict (logique pure, aucune E/S).

Tolérance des noms non paddés configurable et exacte, ``rapport.ok``
toujours strict, inventaire total (parasites/doublons), ids stricts.
Voir ``docs/catalogue/validateur-matrice-v2.md``. Ne touche ni les
rapports agents, ni ``slices-150.json``, ni les générateurs.
"""

from .validateur import (
    CHAMPS_LIGNE,
    STATUTS_AUTORISES,
    ClassificationEntree,
    EntreeInventaire,
    ErreurValidation,
    RapportValidationV2,
    ValidationCatalogueError,
    valider_catalogue_v2,
)

__all__ = [
    "CHAMPS_LIGNE",
    "STATUTS_AUTORISES",
    "ClassificationEntree",
    "EntreeInventaire",
    "ErreurValidation",
    "RapportValidationV2",
    "ValidationCatalogueError",
    "valider_catalogue_v2",
]
