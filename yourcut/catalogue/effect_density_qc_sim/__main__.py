"""Démo : rapport QC de la fixture dense, en JSON exact (aucun flottant)."""
from __future__ import annotations

import json

from .fixtures import dense_payload
from .qc import evaluate


def main() -> None:
    print(json.dumps(evaluate(dense_payload()).to_dict(),
                     ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
