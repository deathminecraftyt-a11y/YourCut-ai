"""Prototype garde commit du lot notices (logique pure, aucun git réel)."""
from .gate import (
    DECLARED_HASHES,
    DECLARED_LOT,
    DECLARED_PATHS,
    GateResult,
    Violation,
    check_staging,
)

__all__ = [
    "DECLARED_HASHES",
    "DECLARED_LOT",
    "DECLARED_PATHS",
    "GateResult",
    "Violation",
    "check_staging",
]
