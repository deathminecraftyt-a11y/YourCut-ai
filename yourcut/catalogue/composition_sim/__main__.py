"""Démo rejouable déterministe : ``python3 -m yourcut.catalogue.composition_sim``.

Données fictives déclarées, aucun média réel. Imprime le résultat JSON
exact (fractions en chaînes) ; rien n'est appliqué ni écrit.
"""
from __future__ import annotations

import json

from .composition import analyze_composition

DEMO_HOST = {
    "asset_id": "plan-demo-001",
    "frame_width": 1920,
    "frame_height": 1080,
    "declared_ratio": "16/9",
    "subjects": [{
        "subject_id": "sujet-a",
        "role": "sujet_principal",
        "box": {"x0": "1/6", "y0": "1/6", "x1": "1/2", "y1": "5/6"},
        "gaze": "droite",
        "motion": "droite",
    }, {
        "subject_id": "objet-b",
        "role": "objet",
        "box": {"x0": "3/4", "y0": "1/2", "x1": "7/8", "y1": "3/4"},
    }],
    "text_zones": [{
        "zone_id": "captions-bas",
        "kind": "captions",
        "box": {"x0": "1/4", "y0": "7/8", "x1": "3/4", "y1": "15/16"},
    }],
    "horizon": {"y": "1/3", "tilt": "plat"},
}

DEMO_REQUEST = {
    "profile": "equilibre_classique",
    "rules": ["regle_des_tiers", "headroom", "espace_regard",
              "espace_mouvement", "equilibre", "chevauchement_texte",
              "horizon"],
}


def main() -> None:
    result = analyze_composition(DEMO_HOST, DEMO_REQUEST)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
