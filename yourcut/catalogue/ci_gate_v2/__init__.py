"""Garde CI du catalogue v2 (prototype) : plancher, discover simulé, arbre gelé.

Voir ``docs/catalogue/ci-gate-v2.md`` et le plan
``docs/catalogue/plan-tests-ci.md``. Aucun branchement CI pour l'instant.
"""

from .gate import (
    DEFAULT_FLOOR,
    EXCLUDED_DIRS,
    BareImport,
    CiStepProposal,
    DiscoverSimulation,
    GateCheck,
    GateReport,
    GateResult,
    Manifest,
    ParseError,
    Snapshot,
    TestFileInfo,
    build_manifest,
    check,
    diff_manifests,
    evaluate,
    propose_ci_step,
    scan,
    simulate_discover,
    snapshot,
)

__all__ = [
    "DEFAULT_FLOOR",
    "EXCLUDED_DIRS",
    "BareImport",
    "CiStepProposal",
    "DiscoverSimulation",
    "GateCheck",
    "GateReport",
    "GateResult",
    "Manifest",
    "ParseError",
    "Snapshot",
    "TestFileInfo",
    "build_manifest",
    "check",
    "diff_manifests",
    "evaluate",
    "propose_ci_step",
    "scan",
    "simulate_discover",
    "snapshot",
]
