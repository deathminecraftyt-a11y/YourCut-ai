"""Fixture déclarative rejouable (aucun média réel, scores inventés
pour l'exemple et étiquetés « déclaré non vérifié » par le contrat)."""
from __future__ import annotations

import copy


def exemple_short_30s() -> dict:
    """Short 30 s : 4 candidats non chevauchants sur un actif de 120 s."""
    return {
        "actif": {"asset_id": "asset-demo-1",
                  "duree_totale": {"ms": 120_000}},
        "segments": [
            {"segment_id": "seg-intro", "debut": {"ms": 0},
             "fin": {"ms": 10_000},
             "scores": {"interet": 400, "clarte": 800},
             "signaux": ["texte"], "label": "Intro"},
            {"segment_id": "seg-pic", "debut": {"ms": 20_000},
             "duree": {"ms": 12_000},
             "scores": {"interet": 950, "emotion": 900, "action": 700},
             "signaux": ["visage", "beat"], "label": "Pic"},
            {"segment_id": "seg-creux", "debut": {"ms": 50_000},
             "fin": {"ms": 62_000},
             "scores": {"interet": 200},
             "signaux": ["silence"]},
            {"segment_id": "seg-final", "debut": {"num": 90, "den": 1},
             "duree": {"num": 18, "den": 1},
             "scores": {"interet": 850, "clarte": 700, "emotion": 800},
             "label": "Final"},
        ],
        "demande": {
            "profil": "short_30s",
            "nombre_max_moments": 3,
            "duree_min_moment": {"ms": 5_000},
            "duree_max_moment": {"ms": 20_000},
            "ecart_minimal": {"ms": 2_000},
            "ordre_sortie": "chronologique",
        },
    }


def copie_exemple() -> dict:
    return copy.deepcopy(exemple_short_30s())


if __name__ == "__main__":
    import json

    from .selection import select_highlights

    print(json.dumps(select_highlights(exemple_short_30s()),
                     ensure_ascii=False, indent=2))
