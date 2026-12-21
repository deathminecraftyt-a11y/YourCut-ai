"""Fixtures déclaratives du prototype QC miniature (aucun média réel)."""

from __future__ import annotations

import copy


def _r(num: int, den: int) -> dict:
    return {"numerator": num, "denominator": den}


def exemple_valide() -> dict:
    """Miniature 1280x720 déclarée, affichage cible 320x180, sans écart."""
    return {
        "schema_version": "thumbnail-qc-sim/1",
        "espace_couleur": "srgb_8bit",
        "profil": "standard",
        "dimensions": {"largeur_px": 1280, "hauteur_px": 720},
        "affichage_cible": {"largeur_px": 320, "hauteur_px": 180},
        "fond": {"couleur": {"r": 16, "g": 24, "b": 64}},
        "elements": [
            {
                "id": "titre",
                "role": "texte",
                "boite": {"x": _r(1, 20), "y": _r(1, 10),
                          "largeur": _r(1, 2), "hauteur": _r(1, 5)},
                "texte": "ENFIN TERMINE",
                "couleur_texte": {"r": 255, "g": 255, "b": 255},
                "couleur_fond_local": {"r": 0, "g": 0, "b": 0},
                "contraste_declare": _r(21, 1),
            },
            {
                "id": "sujet-principal",
                "role": "sujet",
                "boite": {"x": _r(3, 5), "y": _r(1, 5),
                          "largeur": _r(1, 3), "hauteur": _r(3, 5)},
                "couleur_dominante": {"r": 240, "g": 200, "b": 40},
            },
            {
                "id": "halo",
                "role": "decor",
                "boite": {"x": _r(0, 1), "y": _r(3, 4),
                          "largeur": _r(1, 1), "hauteur": _r(1, 4)},
                "couleur_dominante": {"r": 29, "g": 78, "b": 216},
            },
        ],
    }


def exemple_a_revoir() -> dict:
    """Variante avec écarts : contraste faible, texte long, chevauchement."""
    exemple = copy.deepcopy(exemple_valide())
    titre = exemple["elements"][0]
    titre["texte"] = "VOUS NE DEVINEREZ JAMAIS CE QUI ARRIVE ENSUITE"
    titre["couleur_texte"] = {"r": 90, "g": 90, "b": 90}
    titre["couleur_fond_local"] = {"r": 110, "g": 110, "b": 110}
    del titre["contraste_declare"]
    titre["boite"] = {"x": _r(1, 20), "y": _r(1, 10),
                      "largeur": _r(3, 4), "hauteur": _r(1, 5)}
    return exemple
