"""Démo déterministe : un gelé inconnu trop long, un noir de transition.

Aucun média lu, aucune coupe : le rapport propose une revue humaine.
"""

import json

from .contract import evaluate


def _r(num, den=1):
    return {"num": num, "den": den}


DEMO_REQUEST = {
    "schema": "yourcut.black-freeze-qc/1",
    "asset_id": "demo-asset-1",
    "duration": _r(60),
    "thresholds": {"transition": _r(2), "effet": _r(5), "inconnu": _r(1)},
    "max_review_items": 10,
    "review_only": True,
    "segments": [
        {"start": _r(0), "end": _r(3, 2), "kind": "noir",
         "luminance": _r(1, 50), "variation": _r(0),
         "intention": "transition"},
        {"start": _r(10), "end": _r(27, 2), "kind": "gele",
         "luminance": _r(1, 2), "variation": _r(1, 200),
         "intention": "inconnu"},
    ],
}

if __name__ == "__main__":
    print(json.dumps(evaluate(DEMO_REQUEST), indent=2, ensure_ascii=False))
