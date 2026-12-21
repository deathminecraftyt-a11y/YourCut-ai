"""Démo : propositions de revue des trois fixtures (rien n'est appliqué)."""
from __future__ import annotations

import json

from .fixtures import (
    declaration_a_revoir, declaration_conforme, declaration_non_conforme,
)
from .qc import evaluer_qc_cadence


def main() -> None:
    for nom, fabrique in [
        ("conforme", declaration_conforme),
        ("a_revoir", declaration_a_revoir),
        ("non_conforme", declaration_non_conforme),
    ]:
        proposition = evaluer_qc_cadence(fabrique())
        print(f"== {nom} : verdict={proposition['verdict']} "
              f"appliquee={proposition['appliquee']} "
              f"constats={proposition['constats_total']}")
        print(json.dumps(proposition, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
