"""Fixtures déterministes du prototype QC artefacts temporels.

Aucun média réel : uniquement des segments déclarés inventés pour la
démo et les tests. Chaque fabrique renvoie un objet neuf.
"""
from __future__ import annotations

import copy


def rat(num: int, den: int = 1) -> dict:
    return {"num": num, "den": den}


def _base(segments: list) -> dict:
    return {
        "asset_id": "asset-demo-1",
        "profile": "provisoire_v1",
        "duration_seconds": rat(60),
        "thresholds": {
            "score_attention_min": rat(1, 2),
            "score_critique_min": rat(4, 5),
            "proportion_attention_max": rat(1, 10),
            "proportion_critique_max": rat(1, 50),
        },
        "segments": segments,
    }


def calm_request() -> dict:
    """Scores sous le seuil d'attention : aucun dépassement déclaré."""
    return _base([
        {"debut": rat(2), "fin": rat(4), "type": "scintillement",
         "score": rat(1, 5)},
        {"debut": rat(10), "fin": rat(13), "type": "ghosting",
         "score": rat(3, 10)},
    ])


def review_request() -> dict:
    """Un segment d'attention, proportions tolérées : revue recommandée."""
    return _base([
        {"debut": rat(5), "fin": rat(8), "type": "saccades",
         "score": rat(3, 5)},
    ])


def alert_request() -> dict:
    """Segment critique long : proportion critique 6/60 > 1/50, alerte."""
    return _base([
        {"debut": rat(0), "fin": rat(6), "type": "scintillement",
         "score": rat(9, 10)},
        {"debut": rat(6), "fin": rat(9), "type": "ghosting",
         "score": rat(7, 10)},
    ])


def claimed_clean_but_alert_request() -> dict:
    """Verdict « propre » revendiqué mais calculé en alerte : ignoré."""
    request = copy.deepcopy(alert_request())
    request["claimed_verdict"] = "propre"
    return request
