"""Démonstration rejouable : python3 -m yourcut.catalogue.subtitle_qc_sim"""
from __future__ import annotations

import json

from .fixtures import demande_avec_alertes, demande_conforme
from .qc import evaluer_qc


def main() -> None:
    for nom, demande in (("conforme", demande_conforme()),
                         ("avec_alertes", demande_avec_alertes())):
        print(f"== {nom} ==")
        print(json.dumps(evaluer_qc(demande), ensure_ascii=False,
                         indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
