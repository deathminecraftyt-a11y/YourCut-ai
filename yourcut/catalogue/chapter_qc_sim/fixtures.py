"""Fixtures synthétiques (aucun média, aucun titre réel)."""

from __future__ import annotations

import copy

from .qc import SCHEMA


def _r(num, den=1):
    return {"num": num, "den": den}


def _regles(**over):
    regles = {
        "duree_min_chapitre": _r(10),
        "duree_max_chapitre": _r(600),
        "couverture_min": _r(1),
        "debut_zero_requis": True,
        "titre_max_caracteres": 60,
        "nombre_min_chapitres": 3,
    }
    regles.update(over)
    return regles


def demande_conforme():
    return {
        "schema": SCHEMA,
        "duree_totale": _r(180),
        "regles": _regles(),
        "chapitres": [
            {"debut": _r(0), "titre": "Introduction"},
            {"debut": _r(30), "titre": "Partie principale"},
            {"debut": _r(120), "titre": "Conclusion"},
        ],
    }


def demande_a_revoir():
    """Trou, chapitre court, doublon normalisé, premier pas à zéro."""
    return {
        "schema": SCHEMA,
        "duree_totale": _r(200),
        "regles": _regles(),
        "chapitres": [
            {"debut": _r(5), "fin": _r(12), "titre": "Intro !"},
            {"debut": _r(20), "titre": "intro"},
            {"debut": _r(100), "titre": "Développement"},
        ],
    }


def demande_metriques():
    """Titres en métriques seulement : doublons non vérifiables."""
    return {
        "schema": SCHEMA,
        "duree_totale": _r(90),
        "regles": _regles(),
        "chapitres": [
            {"debut": _r(0),
             "titre_metriques": {"caracteres": 12, "mots": 2}},
            {"debut": _r(30),
             "titre_metriques": {"caracteres": 12, "mots": 2}},
            {"debut": _r(60),
             "titre_metriques": {"caracteres": 9}},
        ],
    }


def copie(demande):
    return copy.deepcopy(demande)
