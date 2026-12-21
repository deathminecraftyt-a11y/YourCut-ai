"""Démo déterministe : grain créatif toléré, chrominance inconnue en excès.

Aucun média lu, aucun débruitage : le rapport propose une revue humaine.
"""

import json

from .contract import evaluate


def _r(num, den=1):
    return {"num": num, "den": den}


DEMO_REQUEST = {
    "schema": "yourcut.image-noise-qc/1",
    "asset_id": "demo-asset-1",
    "duration": _r(60),
    "thresholds": {"propre_attendu": _r(1, 10), "inconnu": _r(1, 5),
                   "grain_creatif": _r(2, 5)},
    "max_review_items": 10,
    "review_only": True,
    "segments": [
        {"start": _r(0), "end": _r(20), "noise_type": "grain_argentique",
         "level": _r(3, 10), "intention": "grain_creatif"},
        {"start": _r(20), "end": _r(25), "noise_type": "chrominance",
         "level": _r(1, 2), "intention": "inconnu"},
        {"start": _r(30), "end": _r(60), "noise_type": "luminance",
         "level": _r(1, 20), "intention": "propre_attendu"},
    ],
}

if __name__ == "__main__":
    print(json.dumps(evaluate(DEMO_REQUEST), indent=2, ensure_ascii=False))
