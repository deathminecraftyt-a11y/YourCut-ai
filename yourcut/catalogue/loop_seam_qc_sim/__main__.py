"""Démo : revue QC d'une jonction boucle déclarée (aucun média lu)."""

import json

from .contract import review_loop_seam


def _r(num, den=1):
    return {"num": num, "den": den}


def main():
    request = {
        "schema": "yourcut.loop-seam-qc/1",
        "clip_id": "demo-short",
        "duration_seconds": _r(15),
        "seam_window_seconds": _r(1, 2),
        "method": "ai_declared",
        "confidence": _r(19, 20),
        "thresholds": {"warn_gap": _r(1, 10), "max_gap": _r(1, 4)},
        "start": {
            "luminance": _r(1, 2),
            "color": {"r": _r(1, 5), "g": _r(2, 5), "b": _r(3, 5)},
            "audio_level": _r(1, 2),
            "text_state": "complete",
            "motion_direction": "right",
            "motion_speed": _r(1, 4),
        },
        "end": {
            "luminance": _r(51, 100),
            "color": {"r": _r(21, 100), "g": _r(2, 5), "b": _r(59, 100)},
            "audio_level": _r(49, 100),
            "text_state": "complete",
            "motion_direction": "right",
            "motion_speed": _r(13, 50),
        },
        "similarities": {
            "visual": _r(99, 100), "audio": _r(49, 50),
            "text": _r(1), "motion": _r(97, 100),
        },
    }
    print(json.dumps(review_loop_seam(request), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
