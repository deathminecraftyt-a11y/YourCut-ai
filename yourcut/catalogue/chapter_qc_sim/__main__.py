"""Démonstration rejouable : python3 -m yourcut.catalogue.chapter_qc_sim"""
from __future__ import annotations

import json

from .fixtures import demande_a_revoir, demande_conforme, demande_metriques
from .qc import evaluer_qc_chapitres


def main() -> None:
    for nom, demande in (("conforme", demande_conforme()),
                         ("a_revoir", demande_a_revoir()),
                         ("metriques", demande_metriques())):
        print(f"== {nom} ==")
        print(json.dumps(evaluer_qc_chapitres(demande),
                         ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
