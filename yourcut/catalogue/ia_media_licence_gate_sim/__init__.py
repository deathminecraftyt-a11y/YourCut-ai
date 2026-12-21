"""Prototype pur « garde licence IA média » (simulation, fail-closed)."""

from .gate import (
    CommercialUse,
    Decision,
    EngineEntry,
    Intent,
    LicenceLink,
    NcException,
    attribution_bundle,
    default_registry,
    entry_fingerprint,
    evaluate,
    evaluate_registry,
    verify_presented_hashes,
)

__all__ = [
    "CommercialUse",
    "Decision",
    "EngineEntry",
    "Intent",
    "LicenceLink",
    "NcException",
    "attribution_bundle",
    "default_registry",
    "entry_fingerprint",
    "evaluate",
    "evaluate_registry",
    "verify_presented_hashes",
]
