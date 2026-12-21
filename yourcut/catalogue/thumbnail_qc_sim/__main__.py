"""Démo rejouable : python3 -m yourcut.catalogue.thumbnail_qc_sim

Affiche la proposition de revue pour la fixture valide, en JSON trié.
Aucun fichier lu, aucune image générée ou modifiée, rien n'est appliqué.
"""

from __future__ import annotations

import json

from .fixtures import exemple_valide
from .qc import controler_miniature


def main() -> int:
    resultat = controler_miniature(exemple_valide())
    print(json.dumps(resultat, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
