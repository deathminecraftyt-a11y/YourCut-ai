"""Garde CI du catalogue (prototype) : comptages AST, plancher 1300.

Voir ``docs/catalogue/ci-gate-prototype.md`` et le plan
``docs/catalogue/plan-tests-ci.md``. Aucun branchement CI pour l'instant.
"""

from .gate import (
    DEFAULT_EXCLUDED_DIRS,
    DEFAULT_FLOOR,
    BareImport,
    GateReport,
    GateResult,
    ParseError,
    evaluate,
    scan,
)

__all__ = [
    "DEFAULT_EXCLUDED_DIRS",
    "DEFAULT_FLOOR",
    "BareImport",
    "GateReport",
    "GateResult",
    "ParseError",
    "evaluate",
    "scan",
]
