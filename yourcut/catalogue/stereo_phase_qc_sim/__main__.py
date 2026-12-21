"""Démo rejouable : rapport QC sur la fixture déclarative, en JSON exact."""
from __future__ import annotations

import json

from .fixtures import demande_exemple, hote_exemple
from .qc import evaluer_stereo_phase_declare


def main() -> None:
    rapport = evaluer_stereo_phase_declare(hote_exemple(), demande_exemple())
    print(json.dumps(rapport, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
