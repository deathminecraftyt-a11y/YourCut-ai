"""Fixtures déterministes du contrat marqueurs/chapitres (synthétiques).

Aucun média réel : une durée de 200 s, trois chapitres (0, 65, 130 s),
un marqueur ponctuel coloré à 65 s (même temps qu'un chapitre, type
différent : autorisé) et un marqueur intervalle [150, 160) commenté.
Un début est écrit 260/4 pour prouver la réduction canonique en 65/1.
Voir test_contract.py pour les attendus calculés à la main.
"""

from .contract import SCHEMA


def _marker(marker_id, kind, start, title, end=None, color=None,
            comment=None):
    return {"id": marker_id, "kind": kind, "start": start, "end": end,
            "title": title, "color": color, "comment": comment}


FIXTURE_REQUEST = {
    "schema": SCHEMA,
    "asset_id": "asset_fixture_001",
    "duration": {"num": 200, "den": 1},
    "markers": [
        _marker("chap_intro", "chapter", {"num": 0, "den": 1}, "Intro"),
        _marker("chap_milieu", "chapter", {"num": 260, "den": 4},
                "Milieu"),
        _marker("mark_sync", "marker", {"num": 65, "den": 1},
                "Point de synchro", color="blue"),
        _marker("chap_fin", "chapter", {"num": 130, "den": 1}, "Fin"),
        _marker("mark_zone", "marker", {"num": 150, "den": 1},
                "Zone à vérifier", end={"num": 160, "den": 1},
                color="yellow", comment="Bruit de fond"),
    ],
}

# Export texte générique et youtube identiques sur cette fixture
# (premier chapitre à 0, 3 chapitres, chacun >= 10 s).
FIXTURE_EXPORT_TEXT = "00:00 Intro\n01:05 Milieu\n02:10 Fin"
