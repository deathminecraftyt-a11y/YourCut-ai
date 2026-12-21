"""Démo rejouable : python3 -m yourcut.catalogue.hook_analysis_sim"""

import json

from .contract import _demo

if __name__ == "__main__":
    print(json.dumps(_demo(), ensure_ascii=False, indent=2, sort_keys=True))
