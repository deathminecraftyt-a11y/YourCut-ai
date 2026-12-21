"""Simulateur clôture managers v2 (logique pure, dry-run).

Voir ``docs/catalogue/cloture-managers-v2.md``. Aucun renommage, aucune
régénération, aucun archivage réels : manifeste hashé et ancré, 20
renommages simulés, queue 150/0/0 simulée, vérification post simulée,
rollback diagnostique non destructeur, refus si état différent.
"""

from .simulateur import (
    ATTENTES_REELLES,
    AttentesCloture,
    ClotureRefuseeError,
    DiagnosticRollback,
    ErreurCloture,
    ResultatCloture,
    ResultatRollbackSimule,
    diagnostiquer_rollback,
    serialiser_manifeste,
    sha256_manifeste,
    simuler_cloture,
    simuler_rollback_complet,
    valider_manifeste,
)

__all__ = [
    "ATTENTES_REELLES",
    "AttentesCloture",
    "ClotureRefuseeError",
    "DiagnosticRollback",
    "ErreurCloture",
    "ResultatCloture",
    "ResultatRollbackSimule",
    "diagnostiquer_rollback",
    "serialiser_manifeste",
    "sha256_manifeste",
    "simuler_cloture",
    "simuler_rollback_complet",
    "valider_manifeste",
]
