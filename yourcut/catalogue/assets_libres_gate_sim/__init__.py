"""Prototype pur « garde assets libres musique/B-roll » (simulation, fail-closed)."""

from .gate import (
    DECISION_SCOPE,
    KINDS,
    LICENCE_PROFILES,
    SCHEMA,
    AssetEntry,
    CommercialUse,
    Decision,
    ExplicitDecision,
    ExportDecision,
    Intent,
    LicenceProfile,
    default_registry,
    entry_fingerprint,
    evaluate,
    evaluate_export,
    licence_flags,
)

__all__ = [
    "DECISION_SCOPE",
    "KINDS",
    "LICENCE_PROFILES",
    "SCHEMA",
    "AssetEntry",
    "CommercialUse",
    "Decision",
    "ExplicitDecision",
    "ExportDecision",
    "Intent",
    "LicenceProfile",
    "default_registry",
    "entry_fingerprint",
    "evaluate",
    "evaluate_export",
    "licence_flags",
]
