"""Fixtures déclaratives rejouables (aucun audio, mesures inventées)."""
from __future__ import annotations

from copy import deepcopy


def hote_exemple() -> dict:
    """Trois segments déclarés : un conforme podcast, un critique, un limite."""
    return {"segments": [
        {"id": "seg-001", "debut_s": "0", "fin_s": "4",
         "snr_db": "20", "reverberation_s": "0.4",
         "debit_mots_min": "150", "musique_presente": False,
         "effets_presents": False, "confiance_transcription": "0.95"},
        {"id": "seg-002", "debut_s": "4", "fin_s": "10",
         "snr_db": "2", "reverberation_s": "1.5",
         "debit_mots_min": "210", "musique_presente": True,
         "effets_presents": True, "confiance_transcription": "0.6"},
        {"id": "seg-003", "debut_s": "12", "fin_s": "15",
         "snr_db": "12", "reverberation_s": "0.8",
         "debit_mots_min": "180", "musique_presente": False,
         "effets_presents": True, "confiance_transcription": "0.85"},
    ]}


def demande_podcast() -> dict:
    return {"profil": "podcast"}


def demande_seuils_exacts() -> dict:
    return {"seuils": {
        "snr_min_db": "15/2",
        "reverberation_max_s": "1",
        "debit_min_mots_min": "80",
        "debit_max_mots_min": "220",
        "musique_sur_parole_autorisee": True,
    }}


def copie(valeur):
    return deepcopy(valeur)
