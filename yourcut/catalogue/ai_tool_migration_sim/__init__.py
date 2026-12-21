"""Prototype migration ``ai_tool`` dry-run porte B (mémoire seule).

Applique le golden 96 aux 96 lignes non canoniques, propose
l'enrichissement par défauts G3d des 1224 canoniques, simule le diff
de matrice sous le rendu gardé G6 (borné aux 96 cellules cibles),
prouve rollback et idempotence, et refuse si les empreintes du
corpus (F8/G7) ont changé. Aucun JSON ni matrice modifié.
"""
from yourcut.catalogue.ai_tool_migration_sim.sim import (
    CATEGORIE_CANONIQUE, CHAMPS_AJOUTES, MigrationRefusee,
    ResultatSimulation, appel_canonique, charger_lignes, main,
    rendre_cellule_outil, restaurer, simuler_migration,
)

__all__ = [
    "CATEGORIE_CANONIQUE", "CHAMPS_AJOUTES", "MigrationRefusee",
    "ResultatSimulation", "appel_canonique", "charger_lignes", "main",
    "rendre_cellule_outil", "restaurer", "simuler_migration",
]
