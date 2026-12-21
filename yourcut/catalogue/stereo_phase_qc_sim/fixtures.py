"""Fixtures déclaratives rejouables (aucun audio réel, mesures inventées)."""
from __future__ import annotations


def hote_exemple() -> dict:
    """Timeline stéréo déclarée de 20 s, couverture complète."""
    return {
        "canaux": "stereo",
        "duree_totale_s": 20,
        "segments": [
            {"id": "intro", "debut_s": 0, "fin_s": 5,
             "niveau_gauche_db": "-12.5", "niveau_droit_db": "-13",
             "correlation": "4/5"},
            {"id": "voix-decalee", "debut_s": 5, "fin_s": 10,
             "niveau_gauche_db": -9, "niveau_droit_db": -15,
             "correlation": "1/2"},
            {"id": "nappe-hors-phase", "debut_s": 10, "fin_s": 15,
             "niveau_gauche_db": -14, "niveau_droit_db": -14,
             "correlation": "-3/4"},
            {"id": "pause", "debut_s": 15, "fin_s": 20,
             "niveau_gauche_db": -120, "niveau_droit_db": -120,
             "correlation": 0},
        ],
    }


def demande_exemple() -> dict:
    return {"profil": "diffusion"}
