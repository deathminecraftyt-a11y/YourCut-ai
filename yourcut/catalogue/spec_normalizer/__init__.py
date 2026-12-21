"""Normaliseur spec.json v1 (prototype logique pure, non appliqué).

Voir ``docs/catalogue/spec-normalizer-prototype.md`` et le plan
``docs/catalogue/plan-normalisation.md`` §3.3. Aucune I/O : dict → dict,
extra préservé verbatim, conflits d'alias en échec explicite.
"""

from .normalizer import (
    SCHEMA_VERSION,
    SpecConflictError,
    SpecError,
    normalize_spec,
    reconstruct_agent_045,
)

__all__ = [
    "SCHEMA_VERSION",
    "SpecConflictError",
    "SpecError",
    "normalize_spec",
    "reconstruct_agent_045",
]
