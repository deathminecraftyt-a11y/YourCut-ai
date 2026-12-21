"""Démo déterministe : déclaration nominale -> proposition de revue JSON.
Aucun argument, aucun fichier lu, rien d'appliqué."""
import json

from .contract import SCHEMA, analyze_camera_motion

_DEMO = {
    "schema": SCHEMA,
    "duration_ms": 10000,
    "segments": [
        {"id": "pan-1", "type": "pan", "start_ms": 0, "end_ms": 2000,
         "direction": "right", "amplitude": {"num": 30, "den": 1},
         "speed": {"num": 20, "den": 1},
         "confidence": {"num": 9, "den": 10}},
        {"id": "shake-1", "type": "shake", "start_ms": 5000, "end_ms": 6000,
         "direction": "multi", "amplitude": {"num": 3, "den": 2},
         "speed": {"num": 15, "den": 1},
         "confidence": {"num": 2, "den": 5}},
        {"id": "zoom-1", "type": "zoom", "start_ms": 6000, "end_ms": 10000,
         "direction": "in", "amplitude": {"num": 1, "den": 2},
         "speed": {"num": 1, "den": 4},
         "confidence": {"num": 1, "den": 1}},
    ],
}

if __name__ == "__main__":
    print(json.dumps(analyze_camera_motion(_DEMO), indent=2,
                     sort_keys=True, ensure_ascii=False))
