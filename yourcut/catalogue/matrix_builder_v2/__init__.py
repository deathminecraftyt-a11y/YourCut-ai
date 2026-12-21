"""Builder matrice v2 — logique pure, fail-closed, rendu sans perte.

Voir ``docs/catalogue/matrix-builder-v2.md`` et le plan
``docs/catalogue/plan-build-matrix.md``. Ne touche ni ``build_matrix.py``
ni les rapports agents, n'écrit rien.
"""

from .builder import (
    CHAMPS_LIGNE,
    STATUTS_AUTORISES,
    STATUT_RESERVE,
    ConstructionMatriceError,
    ErreurValidation,
    ResultatConstruction,
    construire_matrice,
    decoder_cellule,
    echapper_cellule,
)

__all__ = [
    "CHAMPS_LIGNE",
    "STATUTS_AUTORISES",
    "STATUT_RESERVE",
    "ConstructionMatriceError",
    "ErreurValidation",
    "ResultatConstruction",
    "construire_matrice",
    "decoder_cellule",
    "echapper_cellule",
]
