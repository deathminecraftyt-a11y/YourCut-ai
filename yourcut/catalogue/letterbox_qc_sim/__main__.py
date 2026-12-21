"""Démo déterministe : letterbox artistique puis pillarbox inconnu.

Aucun média lu, aucun recadrage : le rapport propose une revue humaine.
Le premier segment dépasse légèrement son seuil (7/27 > 1/4), le
second, d'intention inconnue, dépasse le sien (1/4 > 1/10) : verdict
``non_conforme``.
"""

import json

from .contract import evaluate


def _r(num, den=1):
    return {"num": num, "den": den}


DEMO_REQUEST = {
    "schema": "yourcut.letterbox-qc/1",
    "asset_id": "demo-asset-1",
    "duration": _r(60),
    "thresholds": {"artistique": _r(1, 4), "format_source": _r(1, 3),
                   "inconnu": _r(1, 10)},
    "max_output_items": 10,
    "review_only": True,
    "segments": [
        {"start": _r(0), "end": _r(30), "kind": "letterbox",
         "frame": {"width": 1920, "height": 1080},
         "content": {"width": 1920, "height": 800},
         "margins": {"top": 140, "bottom": 140, "left": 0, "right": 0},
         "intention": "artistique"},
        {"start": _r(30), "end": _r(60), "kind": "pillarbox",
         "frame": {"width": 1920, "height": 1080},
         "content": {"width": 1440, "height": 1080},
         "margins": {"top": 0, "bottom": 0, "left": 240, "right": 240},
         "intention": "inconnu"},
    ],
}

if __name__ == "__main__":
    print(json.dumps(evaluate(DEMO_REQUEST), indent=2, ensure_ascii=False))
