"""Démo rejouable : python3 -m yourcut.catalogue.color_palette_sim

Affiche la proposition de revue pour la fixture valide, en JSON trié.
Aucun fichier lu, aucun grade appliqué.
"""

from __future__ import annotations

import json

from .fixtures import exemple_valide
from .palette import analyser_palette


def main() -> int:
    resultat = analyser_palette(exemple_valide())
    print(json.dumps(resultat, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
