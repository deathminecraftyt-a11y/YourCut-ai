"""Prototype pur « contrat autosave/récupération crash projet » (non branché).

Voir ``docs/catalogue/autosave-recovery-sim.md`` : snapshots hashés
(métadonnées + payload), génération monotone jamais réutilisée même
après crash/partiel/corrompu, récupération confirmée sans écrasement
ni retour arrière silencieux, bornes de rétention avec candidat
protégé, simulation fichier confinée au répertoire temporaire.
"""

from .contract import (
    AutosaveDecision,
    AutosavePolicy,
    AutosaveRecoveryError,
    CandidateAssessment,
    RecoveryPlan,
    RetentionPlan,
    RetentionPolicy,
    SnapshotRecord,
    compute_snapshot_hash,
    plan_recovery,
    plan_retention,
    should_autosave,
)
from .store import AutosaveStore, RecoveredCopy, ScanReport, assert_tmp_root

__all__ = [
    "AutosaveDecision",
    "AutosavePolicy",
    "AutosaveRecoveryError",
    "AutosaveStore",
    "CandidateAssessment",
    "RecoveredCopy",
    "RecoveryPlan",
    "RetentionPlan",
    "RetentionPolicy",
    "ScanReport",
    "SnapshotRecord",
    "assert_tmp_root",
    "compute_snapshot_hash",
    "plan_recovery",
    "plan_retention",
    "should_autosave",
]
