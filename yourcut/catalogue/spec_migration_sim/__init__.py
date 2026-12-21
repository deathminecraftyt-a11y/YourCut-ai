"""Simulateur dry-run de la migration spec v1 (mémoire uniquement).

Voir ``docs/catalogue/spec-migration-sim.md``. Aucune écriture disque,
aucun mode apply : simulation, diff par fichier/champ, idempotence,
rollback virtuel vérifié, refus si l'empreinte globale des sources
change pendant la simulation.
"""

from .simulator import (
    ROOT_FIELDS,
    SimulationRefused,
    diff_stats,
    global_fingerprint,
    run_dry_run,
    serialize_spec,
    sha256_hex,
    simulate_snapshot,
    virtual_apply_and_rollback,
)

__all__ = [
    "ROOT_FIELDS",
    "SimulationRefused",
    "diff_stats",
    "global_fingerprint",
    "run_dry_run",
    "serialize_spec",
    "sha256_hex",
    "simulate_snapshot",
    "virtual_apply_and_rollback",
]
