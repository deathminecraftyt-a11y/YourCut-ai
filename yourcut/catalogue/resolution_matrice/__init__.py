"""Prototype de résolution ``ai_tool`` matrice -> registre/alias/ui_only.

Logique pure selon les prototypes registre et alias ; texte libre et
inconnus refusés, compteurs par catégorie/code. Aucun outil n'est
enregistré dans le MCP par ce paquet, aucune E/S.
"""
from yourcut.catalogue.resolution_matrice.fixtures import (
    EXPECTED_COUNTERS, FIXTURE_ROWS, build_fixture_rapport,
)
from yourcut.catalogue.resolution_matrice.resolution import (
    CATEGORIES, Compteurs, LigneResolue, RapportResolution,
    resolve_ai_tool, resolve_matrice,
)

__all__ = [
    "CATEGORIES", "EXPECTED_COUNTERS", "FIXTURE_ROWS", "Compteurs",
    "LigneResolue", "RapportResolution", "build_fixture_rapport",
    "resolve_ai_tool", "resolve_matrice",
]
