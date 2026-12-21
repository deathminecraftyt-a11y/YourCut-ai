"""Démo rejouable : python3 -m yourcut.catalogue.language_id_sim"""

from __future__ import annotations

import json

from .contract import proposer_identification_langue
from .fixtures import demande_exemple


def main() -> None:
    resultat = proposer_identification_langue(demande_exemple())
    print(json.dumps(resultat, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
