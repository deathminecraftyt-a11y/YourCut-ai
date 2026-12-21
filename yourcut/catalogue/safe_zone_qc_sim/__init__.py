"""Prototype QC déclaratif des zones sûres (simulation, revue seulement)."""

from .qc import (
    ALL_PROFILES,
    CONTRACT_VERSION,
    SafeZoneQcError,
    evaluate_safe_zones,
)

__all__ = [
    "ALL_PROFILES",
    "CONTRACT_VERSION",
    "SafeZoneQcError",
    "evaluate_safe_zones",
]
