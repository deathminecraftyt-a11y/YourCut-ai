"""Démo rejouable : rapport QC sur la fixture déclarative, en JSON exact."""
from __future__ import annotations

import json

from .fixtures import demande_podcast, hote_exemple
from .intelligibilite import evaluer_intelligibilite_declaree


def main() -> None:
    rapport = evaluer_intelligibilite_declaree(hote_exemple(),
                                               demande_podcast())
    print(json.dumps(rapport, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
