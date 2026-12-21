"""Démo rejouable : python3 -m yourcut.catalogue.storage_budget_sim"""

import json

from .budget import evaluer_budget_stockage
from .fixtures import DEMANDE_DEMO, HOTE_DEMO

if __name__ == "__main__":
    print(
        json.dumps(
            evaluer_budget_stockage(HOTE_DEMO, DEMANDE_DEMO),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
