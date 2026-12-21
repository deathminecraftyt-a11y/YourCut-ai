"""Normalisation des imports du catalogue (prototype dry-run).

Voir ``docs/catalogue/normalisation-imports-prototype.md`` et le plan
``docs/catalogue/plan-tests-ci.md``. Planification AST en lecture
seule : rien n'est appliqué, aucun fichier n'est modifié.
"""

from .plan import (
    DEFAULT_EXCLUDED_DIRS,
    DEFAULT_PREFIX,
    Action,
    BenignCollision,
    Plan,
    Refusal,
    Simulation,
    build_plan,
    simulate,
)

__all__ = [
    "DEFAULT_EXCLUDED_DIRS",
    "DEFAULT_PREFIX",
    "Action",
    "BenignCollision",
    "Plan",
    "Refusal",
    "Simulation",
    "build_plan",
    "simulate",
]
