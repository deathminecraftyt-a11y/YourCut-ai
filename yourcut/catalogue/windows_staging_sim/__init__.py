"""Prototype staging Windows anti faux-vert (P1-C, logique pure)."""
from .staging import (
    BINAIRES_ATTENDUS,
    CREDIT,
    TAILLE_MIN_DEFAUT,
    Issue,
    Verdict,
    charger_dossier,
    detecter_python,
    format_rapport,
    valider_staging,
)

__all__ = [
    "BINAIRES_ATTENDUS", "CREDIT", "TAILLE_MIN_DEFAUT", "Issue", "Verdict",
    "charger_dossier", "detecter_python", "format_rapport", "valider_staging",
]
