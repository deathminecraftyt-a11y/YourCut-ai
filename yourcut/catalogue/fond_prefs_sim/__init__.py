"""Prototype pur « contrat préférences fond modifiable » (docs/catalogue/fond-prefs-sim.md)."""
from .prefs import (
    JSON_MAX_OCTETS,
    LICENCES_OK,
    MOTIFS_TREND,
    ROYAL_CLAIR,
    ROYAL_SOMBRE,
    SCHEMA,
    SEUIL_AA,
    VOILE_MAX,
    VOILE_MIN,
    AssetRef,
    BackgroundPrefs,
    ErreurFond,
    Resolution,
    Verdict,
    contraste_hex,
    deserialiser,
    depuis_dict,
    melanger,
    resoudre,
    serialiser,
    valider,
    vers_dict,
)

__all__ = [
    "JSON_MAX_OCTETS", "LICENCES_OK", "MOTIFS_TREND", "ROYAL_CLAIR",
    "ROYAL_SOMBRE", "SCHEMA", "SEUIL_AA", "VOILE_MAX", "VOILE_MIN",
    "AssetRef", "BackgroundPrefs", "ErreurFond", "Resolution", "Verdict",
    "contraste_hex", "deserialiser", "depuis_dict", "melanger", "resoudre",
    "serialiser", "valider", "vers_dict",
]
