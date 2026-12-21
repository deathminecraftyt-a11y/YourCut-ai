"""Prototype pur « contrat génération image IA » (simulation, fail-closed)."""

from .contrat import (
    SCHEMA,
    ImageGenerateRefused,
    ModelEntry,
    default_registry,
    entry_fingerprint,
    evaluate,
)

__all__ = [
    "SCHEMA",
    "ImageGenerateRefused",
    "ModelEntry",
    "default_registry",
    "entry_fingerprint",
    "evaluate",
]
