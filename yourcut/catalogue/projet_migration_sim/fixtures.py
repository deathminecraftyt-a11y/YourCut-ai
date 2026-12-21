"""Fixtures déterministes du prototype de migration projet JSON.

Chaque fonction retourne un dict neuf (aucun état partagé entre
appels). ``expected_v2_from_v1`` et ``expected_v3_from_v1`` sont
écrits à la main, indépendamment du code de migration : ce sont
eux qui servent d'oracle aux tests, pas la sortie du simulateur.
"""

from __future__ import annotations


def fixture_v1() -> dict:
    """Projet v1 avec champs inconnus aux trois niveaux + extra."""
    return {
        "schema_version": 1,
        "project_id": "proj-demo-001",
        "name": "Démo migration",
        "fps": 30,
        "tracks": [
            {
                "id": "track-video-1",
                "label": "Vidéo principale",
                "clips": [
                    {
                        "id": "clip-001",
                        "source": "asset-intro",
                        "start": {"num": 0, "den": 1},
                        "duration": {"num": 5, "den": 2},
                        "note_interne": "garder",
                        "extra": {"couleur_repere": "bleu"},
                    },
                    {
                        "id": "clip-002",
                        "source": "asset-intro",
                        "start": {"num": 5, "den": 2},
                        "duration": {"num": 7, "den": 4},
                    },
                ],
                "extra": {"verrouille": False},
                "champ_futur_track": [1, 2],
            },
            {
                "id": "track-audio-1",
                "label": "Musique",
                "clips": [
                    {
                        "id": "clip-003",
                        "source": "asset-musique",
                        "start": {"num": 0, "den": 1},
                        "duration": {"num": 17, "den": 4},
                    },
                ],
            },
        ],
        "extra": {"origine": "fixture"},
        "champ_inconnu_racine": {"nested": [True, None, "x"]},
    }


def expected_v2_from_v1() -> dict:
    """Résultat v2 attendu, écrit à la main."""
    return {
        "schema_version": 2,
        "project_id": "proj-demo-001",
        "title": "Démo migration",
        "timebase": {"num": 30, "den": 1},
        "tracks": [
            {
                "id": "track-video-1",
                "label": "Vidéo principale",
                "clips": [
                    {
                        "id": "clip-001",
                        "asset_id": "asset-intro",
                        "start": {"num": 0, "den": 1},
                        "duration": {"num": 5, "den": 2},
                        "extra": {
                            "couleur_repere": "bleu",
                            "note_interne": "garder",
                        },
                    },
                    {
                        "id": "clip-002",
                        "asset_id": "asset-intro",
                        "start": {"num": 5, "den": 2},
                        "duration": {"num": 7, "den": 4},
                    },
                ],
                "extra": {"verrouille": False, "champ_futur_track": [1, 2]},
            },
            {
                "id": "track-audio-1",
                "label": "Musique",
                "clips": [
                    {
                        "id": "clip-003",
                        "asset_id": "asset-musique",
                        "start": {"num": 0, "den": 1},
                        "duration": {"num": 17, "den": 4},
                    },
                ],
            },
        ],
        "extra": {
            "origine": "fixture",
            "champ_inconnu_racine": {"nested": [True, None, "x"]},
        },
    }


def expected_v3_from_v1() -> dict:
    """Résultat v3 attendu après chaîne 1 -> 2 -> 3, écrit à la main."""
    return {
        "schema_version": 3,
        "project_id": "proj-demo-001",
        "title": "Démo migration",
        "settings": {"timebase": {"num": 30, "den": 1}},
        "tracks": [
            {
                "id": "track-video-1",
                "name": "Vidéo principale",
                "clips": [
                    {
                        "id": "clip-001",
                        "asset_id": "asset-intro",
                        "range": {
                            "start": {"num": 0, "den": 1},
                            "duration": {"num": 5, "den": 2},
                        },
                        "extra": {
                            "couleur_repere": "bleu",
                            "note_interne": "garder",
                        },
                    },
                    {
                        "id": "clip-002",
                        "asset_id": "asset-intro",
                        "range": {
                            "start": {"num": 5, "den": 2},
                            "duration": {"num": 7, "den": 4},
                        },
                    },
                ],
                "extra": {"verrouille": False, "champ_futur_track": [1, 2]},
            },
            {
                "id": "track-audio-1",
                "name": "Musique",
                "clips": [
                    {
                        "id": "clip-003",
                        "asset_id": "asset-musique",
                        "range": {
                            "start": {"num": 0, "den": 1},
                            "duration": {"num": 17, "den": 4},
                        },
                    },
                ],
            },
        ],
        "extra": {
            "origine": "fixture",
            "champ_inconnu_racine": {"nested": [True, None, "x"]},
        },
    }


def fixture_v2() -> dict:
    """Projet v2 natif : timebase NTSC rationnelle 30000/1001."""
    return {
        "schema_version": 2,
        "project_id": "proj-ntsc-002",
        "title": "Projet NTSC",
        "timebase": {"num": 30000, "den": 1001},
        "tracks": [
            {
                "id": "track-v",
                "label": "Vidéo",
                "clips": [
                    {
                        "id": "clip-ntsc-1",
                        "asset_id": "asset-plan-1",
                        "start": {"num": 1001, "den": 30000},
                        "duration": {"num": 1001, "den": 1000},
                        "effet_brouillon": {"nom": "fondu"},
                    },
                ],
            },
        ],
        "markers_brouillon": [{"at": {"num": 1, "den": 1}}],
    }


def expected_v3_from_v2() -> dict:
    """Résultat v3 attendu depuis ``fixture_v2``, écrit à la main."""
    return {
        "schema_version": 3,
        "project_id": "proj-ntsc-002",
        "title": "Projet NTSC",
        "settings": {"timebase": {"num": 30000, "den": 1001}},
        "tracks": [
            {
                "id": "track-v",
                "name": "Vidéo",
                "clips": [
                    {
                        "id": "clip-ntsc-1",
                        "asset_id": "asset-plan-1",
                        "range": {
                            "start": {"num": 1001, "den": 30000},
                            "duration": {"num": 1001, "den": 1000},
                        },
                        "extra": {"effet_brouillon": {"nom": "fondu"}},
                    },
                ],
            },
        ],
        "extra": {"markers_brouillon": [{"at": {"num": 1, "den": 1}}]},
    }


def fixture_v1_text() -> str:
    """Texte JSON v1 déterministe, ordre de clés et espaces volontaires.

    Sert à prouver le rollback texte octet pour octet : le texte
    restauré doit être exactement celui-ci, pas une resérialisation.
    """
    return (
        '{\n'
        '  "tracks": [],\n'
        '  "fps": 25,\n'
        '  "name": "Texte",\n'
        '  "project_id": "proj-texte-003",\n'
        '  "schema_version": 1,\n'
        '  "inconnu": 42\n'
        '}\n'
    )
