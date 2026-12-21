"""Prototype pur « contrat restauration dialogue audio » (non branché).

Voir ``docs/catalogue/dialogue-restore-sim.md`` : paramètres typés
bornés, aperçu mesure avant/après obligatoire, asset_id seulement,
refus NaN/force hors bornes/licence modèle inconnue, original jamais
détruit (hash revérifié, asset dérivé distinct).
"""

from .contract import (
    DialogueRestoreError,
    DialogueRestoreParams,
    MeasureWindow,
    ModelDescriptor,
    RestoreRequest,
    canonical_samples_hash,
)
from .restore import (
    DialogueMeasure,
    RestorePreview,
    RestoreResult,
    apply_restore,
    measure_dialogue,
    preview_restore,
    simulate_restore,
)

__all__ = [
    "DialogueMeasure",
    "DialogueRestoreError",
    "DialogueRestoreParams",
    "MeasureWindow",
    "ModelDescriptor",
    "RestorePreview",
    "RestoreRequest",
    "RestoreResult",
    "apply_restore",
    "canonical_samples_hash",
    "measure_dialogue",
    "preview_restore",
    "simulate_restore",
]
