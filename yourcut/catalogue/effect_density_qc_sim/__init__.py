"""Prototype contrat QC densité d'effets IA (non câblé, logique pure).

Voir ``docs/catalogue/effect-density-qc-sim.md``. QC déclaratif des
effets déjà décrits dans un montage (types fermés, durées exactes,
simultanéité, intensité) sans média, sans chemin, sans correction
automatique ; sortie = proposition de revue seulement.
"""
from .fixtures import dense_payload, valid_payload
from .qc import (
    EFFECT_TYPES, MAX_EFFECTS, SCHEMA, EffectDensityQCError, Finding,
    QCReport, Segment, TypeStats, evaluate,
)

__all__ = [
    "EFFECT_TYPES", "MAX_EFFECTS", "SCHEMA", "EffectDensityQCError",
    "Finding", "QCReport", "Segment", "TypeStats",
    "dense_payload", "evaluate", "valid_payload",
]
