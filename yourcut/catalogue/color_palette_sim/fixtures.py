"""Fixtures déclaratives rejouables (aucun média réel, aucune extraction)."""

from __future__ import annotations

import copy


def exemple_valide() -> dict:
    """Deux plans cohérents, paire texte/fond au-dessus du seuil AA."""
    return {
        "schema_version": "color-palette-sim/1",
        "shots": [
            {
                "shot_id": "plan-001",
                "asset_id": "asset-opaque-1",
                "color_space": "srgb_8bit",
                "colors": [
                    {"color_id": "fond-nuit", "role": "dominante",
                     "components": {"r": 16, "g": 32, "b": 96},
                     "proportion": {"numerator": 3, "denominator": 5}},
                    {"color_id": "accent-royal", "role": "accent",
                     "components": {"r": 29, "g": 78, "b": 216},
                     "proportion": {"numerator": 1, "denominator": 5}},
                    {"color_id": "texte-blanc", "role": "texte",
                     "components": {"r": 255, "g": 255, "b": 255},
                     "proportion": {"numerator": 1, "denominator": 10}},
                    {"color_id": "fond-carte", "role": "fond",
                     "components": {"r": 10, "g": 16, "b": 48},
                     "proportion": {"numerator": 1, "denominator": 10}},
                ],
            },
            {
                "shot_id": "plan-002",
                "asset_id": "asset-opaque-1",
                "color_space": "srgb_8bit",
                "colors": [
                    {"color_id": "fond-nuit-2", "role": "dominante",
                     "components": {"r": 20, "g": 36, "b": 100},
                     "proportion": {"numerator": 3, "denominator": 5}},
                    {"color_id": "accent-royal-2", "role": "accent",
                     "components": {"r": 37, "g": 99, "b": 235},
                     "proportion": {"numerator": 1, "denominator": 5}},
                    {"color_id": "texte-blanc-2", "role": "texte",
                     "components": {"r": 255, "g": 255, "b": 255},
                     "proportion": {"numerator": 1, "denominator": 10}},
                    {"color_id": "fond-carte-2", "role": "fond",
                     "components": {"r": 12, "g": 18, "b": 52},
                     "proportion": {"numerator": 1, "denominator": 10}},
                ],
            },
        ],
        "request": {
            "profile": "wcag_aa",
            "contrast_pairs": [
                {"shot_id": "plan-001", "texte_color_id": "texte-blanc",
                 "fond_color_id": "fond-carte"},
                {"shot_id": "plan-002", "texte_color_id": "texte-blanc-2",
                 "fond_color_id": "fond-carte-2"},
            ],
            "coherence_tolerance": {"numerator": 1, "denominator": 10},
        },
    }


def exemple_alertes() -> dict:
    """Contraste faible déclaré et écart de cohérence : alertes attendues."""
    entree = copy.deepcopy(exemple_valide())
    # Texte gris moyen sur fond gris proche : ratio très inférieur à 4.5.
    entree["shots"][0]["colors"][2]["components"] = {"r": 128, "g": 128,
                                                     "b": 128}
    entree["shots"][0]["colors"][3]["components"] = {"r": 140, "g": 140,
                                                     "b": 140}
    # Second plan déclaré très clair : écart de centroïde au-delà de 1/10.
    for couleur in entree["shots"][1]["colors"]:
        couleur["components"] = {"r": 240, "g": 235, "b": 220}
    entree["shots"][1]["colors"][1]["components"] = {"r": 230, "g": 220,
                                                     "b": 200}
    entree["shots"][1]["colors"][2]["components"] = {"r": 255, "g": 255,
                                                     "b": 255}
    entree["shots"][1]["colors"][3]["components"] = {"r": 200, "g": 190,
                                                     "b": 170}
    return entree
