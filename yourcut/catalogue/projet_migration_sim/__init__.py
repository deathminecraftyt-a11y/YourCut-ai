"""Prototype pur du contrat de migration du projet JSON maître.

Voir ``docs/catalogue/projet-migration-sim.md``. Versions chaînées
1 -> 2 -> 3, temps rationnels canoniques, ids stables uniques,
champs inconnus préservés dans ``extra``, rollback exact par
enveloppe, hash avant/après. Aucune écriture disque, aucun format
Craft réel lu.
"""

from .sim import (
    CURRENT_VERSION,
    SUPPORTED_VERSIONS,
    MigrationRefused,
    MigrationResult,
    RollbackEnvelope,
    canonical_json,
    migrate,
    migrate_text,
    parse_project_json,
    project_hash,
    rollback,
    rollback_text,
    validate_project,
)

__all__ = [
    "CURRENT_VERSION",
    "SUPPORTED_VERSIONS",
    "MigrationRefused",
    "MigrationResult",
    "RollbackEnvelope",
    "canonical_json",
    "migrate",
    "migrate_text",
    "parse_project_json",
    "project_hash",
    "rollback",
    "rollback_text",
    "validate_project",
]
