"""Normaliseur spec.json v2 (prototype logique pure, non appliqué).

Voir ``docs/catalogue/spec-normalizer-v2.md``,
``docs/catalogue/plan-spec-v1.md`` et les QA/plan de corrections
cités dans ``normalizer.py``. Aucune I/O : dict → dict, extra
préservé verbatim, conflits d'alias en échec explicite, idempotent.
"""

from .normalizer import (
    MAX_DEPTH,
    SCHEMA_VERSION,
    SpecConflictError,
    SpecError,
    normalize_spec,
    reconstruct_agent_045,
)

__all__ = [
    "MAX_DEPTH",
    "SCHEMA_VERSION",
    "SpecConflictError",
    "SpecError",
    "normalize_spec",
    "reconstruct_agent_045",
]
