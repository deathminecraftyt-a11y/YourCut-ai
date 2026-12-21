"""Prototype pur « contrat EQ/compresseur audio IA » (non branché).

Voir ``docs/catalogue/audio-eq-comp-sim.md`` : bandes/seuil/ratio
bornés, aperçu sur mesures déclarées uniquement, refus fail-closed,
aucun traitement audio réel.
"""

from .contract import (
    CompressorParams, DeclaredMeasurements, EqBand, EqCompChain, EqCompError,
    validate_chain_dict, validate_measurements_dict,
)
from .preview import (
    EqCompPreview, freeze_plan, gain_reduction_db, preview_eq_comp,
    validate_preview_dict,
)

__all__ = [
    "CompressorParams", "DeclaredMeasurements", "EqBand", "EqCompChain",
    "EqCompError", "EqCompPreview", "freeze_plan", "gain_reduction_db",
    "preview_eq_comp", "validate_chain_dict", "validate_measurements_dict",
    "validate_preview_dict",
]
