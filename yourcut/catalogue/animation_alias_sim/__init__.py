"""Prototype renommage simulé ``animation.2d/3d`` → ``animation_2d/3d``.

Simulation mémoire seule (option A de
``docs/catalogue/audit-animation-alias.md``) : ids 342/343, alias
consigné jamais exposé MCP, mapping v2 1320/1320 et spec v2
1151/1151 après renommage simulé, aucune collision, rollback exact.
Aucun JSON ni code existant modifié, aucun commit. Contrat :
``docs/catalogue/animation-alias-sim.md``.
"""
from yourcut.catalogue.animation_alias_sim.sim import (
    ALIAS, RACINE, RENOMMAGES, SPEC_039, TOTAL_OUTILS_SPEC,
    TOTAL_RAPPORTS, Renommage, ResultatSimulation, SimulationRefusee,
    charger_corpus, empreinte, main, restaurer, simuler,
)

__all__ = [
    "ALIAS", "RACINE", "RENOMMAGES", "SPEC_039", "TOTAL_OUTILS_SPEC",
    "TOTAL_RAPPORTS", "Renommage", "ResultatSimulation",
    "SimulationRefusee", "charger_corpus", "empreinte", "main",
    "restaurer", "simuler",
]
