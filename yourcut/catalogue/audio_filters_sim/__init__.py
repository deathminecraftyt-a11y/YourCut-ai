"""Prototype pur « contrat filtres audio IA » (non branché).

Voir ``docs/catalogue/audio-filters-sim.md`` : types fermés
high_pass/low_pass/band_pass/notch, paramètres bornés, aperçu
analytique sur mesures déclarées uniquement, refus fail-closed,
aucun traitement audio réel.
"""

from .contract import (
    FILTER_ORDERS, FILTER_TYPES, AudioFilter, AudioFilterError,
    DeclaredMeasurements, FilterChain, SpectralProbe,
    validate_chain_dict, validate_measurements_dict,
)
from .preview import (
    FilterPreview, chain_response_db, freeze_plan, preview_filters,
    response_db, validate_preview_dict,
)

__all__ = [
    "FILTER_ORDERS", "FILTER_TYPES", "AudioFilter", "AudioFilterError",
    "DeclaredMeasurements", "FilterChain", "FilterPreview", "SpectralProbe",
    "chain_response_db", "freeze_plan", "preview_filters", "response_db",
    "validate_chain_dict", "validate_measurements_dict",
    "validate_preview_dict",
]
