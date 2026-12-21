"""Démo déterministe : blocage sévère long, banding sous le seuil.

Aucun média lu, aucun réencodage : le rapport propose une revue humaine.
"""

import json

from .contract import evaluate


def _r(num, den=1):
    return {"num": num, "den": den}


DEMO_REQUEST = {
    "schema": "yourcut.compression-artifact-qc/1",
    "asset_id": "demo-asset-1",
    "duration": _r(60),
    "encoding": {"codec": "h264", "bitrate_kbps": 2500},
    "severity_thresholds": {
        "blocage": _r(3, 5), "banding": _r(1, 2),
        "ringing": _r(1, 2), "perte_detail": _r(7, 10),
    },
    "max_over_ratio": _r(1, 20),
    "max_review_items": 10,
    "review_only": True,
    "segments": [
        {"start": _r(5), "end": _r(9), "kind": "blocage",
         "severity": _r(4, 5), "confidence": _r(9, 10)},
        {"start": _r(20), "end": _r(45, 2), "kind": "banding",
         "severity": _r(1, 4), "confidence": _r(3, 4)},
    ],
}

if __name__ == "__main__":
    print(json.dumps(evaluate(DEMO_REQUEST), indent=2, ensure_ascii=False))
