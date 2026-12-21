"""Prototype pur « contrat meter + ducking IA » (SoundCraft, non branché).

Voir ``docs/catalogue/audio-meter-ducking-sim.md`` : mesures LUFS/dBTP
bornées à unités explicites, ducking typé sans clamp silencieux,
sidechain par asset_id, aperçu mesure avant/après obligatoire.
"""

from .contract import (
    DuckingParams,
    MeterDuckingError,
    MeterReading,
    SidechainSource,
    validate_meter_reading_dict,
)
from .ducking import (
    DuckingPreview,
    apply_ducking,
    envelope_follower,
    gain_reduction_db,
    preview_ducking,
)
from .meter import k_weighting_coefficients, measure, true_peak_linear

__all__ = [
    "DuckingParams",
    "DuckingPreview",
    "MeterDuckingError",
    "MeterReading",
    "SidechainSource",
    "apply_ducking",
    "envelope_follower",
    "gain_reduction_db",
    "k_weighting_coefficients",
    "measure",
    "preview_ducking",
    "true_peak_linear",
    "validate_meter_reading_dict",
]
