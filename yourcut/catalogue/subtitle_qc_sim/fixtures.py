"""Fixtures déterministes du QC sous-titres (données figées, aucun média).

Une demande conforme déclarée et une demande portant des alertes de
plusieurs motifs, pour la démonstration documentaire et ``__main__``.
Métriques déclarées préférées ; une cue passe par le texte borné pour
montrer le recalcul. Aucun texte réel d'utilisateur.
"""
from __future__ import annotations

import copy


def demande_conforme() -> dict:
    """Trois cues sous le profil lecture_standard (aucune alerte)."""
    return {
        "profil": "lecture_standard",
        "cues": [
            {"id": "cue-001", "debut_ms": 0, "fin_ms": 2000,
             "langue": "fr", "nb_caracteres": 30, "nb_lignes": 1,
             "max_caracteres_ligne": 30},
            {"id": "cue-002", "debut_ms": 2200, "fin_ms": 5200,
             "langue": "fr", "style": "grand_texte",
             "texte": "Bonjour tout le monde,\nça va très bien."},
            {"id": "cue-003", "debut_ms": 5400, "fin_ms": 7400,
             "langue": "en", "nb_caracteres": 24, "nb_lignes": 1,
             "max_caracteres_ligne": 24},
        ],
    }


def demande_avec_alertes() -> dict:
    """Cues trop rapides/courtes/longues et écart trop court (à relire)."""
    demande = copy.deepcopy(demande_conforme())
    demande["cues"] = [
        # 50 caractères en 1 s = 50 car/s, ligne de 50, écart suivant 0 ms.
        {"id": "cue-rapide", "debut_ms": 0, "fin_ms": 1000,
         "langue": "fr", "nb_caracteres": 50, "nb_lignes": 1,
         "max_caracteres_ligne": 50},
        # Durée 500 ms < 1000 ms, écart 0 ms < 80 ms, 3 lignes > 2.
        {"id": "cue-courte", "debut_ms": 1000, "fin_ms": 1500,
         "langue": "fr", "nb_caracteres": 12, "nb_lignes": 3,
         "max_caracteres_ligne": 4},
        # Durée 9000 ms > 7000 ms.
        {"id": "cue-longue", "debut_ms": 2000, "fin_ms": 11000,
         "langue": "fr", "nb_caracteres": 20, "nb_lignes": 1,
         "max_caracteres_ligne": 20},
    ]
    return demande
