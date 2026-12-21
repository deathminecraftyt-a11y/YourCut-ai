"""Démo rejouable : métriques déclarées fictives, aucun média réel.

Usage (depuis la racine du dépôt) :
    python3 -m yourcut.catalogue.sharpness_exposure_sim
"""

import json

from .contract import SCHEMA, analyze_sharpness_exposure

DEMO_REQUEST = {
    "schema": SCHEMA,
    "asset": {
        "asset_id": "asset-demo-001",
        "kind": "video",
        "width": 1920,
        "height": 1080,
        "color_space": "rec709",
        "gamma": "gamma24",
        "label": "plan démo",
        "frame_count": 240,
    },
    "profile": "standard_review",
    "samples": [
        {"index": 0, "sharpness": "4/5", "mean_luminance": "1/2",
         "luminance_p05": "1/10", "luminance_p50": "1/2",
         "luminance_p95": "9/10", "clip_black_fraction": "1/100",
         "clip_white_fraction": "1/100", "noise_level": "1/10"},
        {"index": 120, "sharpness": "1/5", "mean_luminance": "1/2",
         "luminance_p05": "1/10", "luminance_p50": "1/2",
         "luminance_p95": "9/10", "clip_black_fraction": "1/100",
         "clip_white_fraction": "1/100", "noise_level": "1/10"},
        {"index": 239, "sharpness": "3/4", "mean_luminance": "9/10",
         "luminance_p05": "1/2", "luminance_p50": "9/10",
         "luminance_p95": "1", "clip_black_fraction": "0",
         "clip_white_fraction": "1/5", "noise_level": "1/10"},
    ],
}


def main():
    result = analyze_sharpness_exposure(DEMO_REQUEST)
    print(json.dumps(result, ensure_ascii=False, indent=2,
                     sort_keys=True))


if __name__ == "__main__":
    main()
