"""Démo rejouable : deux plans déclarés, alertes de continuité.

Usage : python3 -m yourcut.catalogue.continuity_check_sim
Aucun média lu ; valeurs synthétiques déclarées seulement.
"""

from __future__ import annotations

import json

from .contract import SCHEMA, check_continuity


def _shot(shot_id, start, gaze, axis, temperature, props):
    return {
        "shot_id": shot_id,
        "scene_id": "scene-1",
        "start_s": {"num": start, "den": 1},
        "duration_s": {"num": 2, "den": 1},
        "gaze_direction": gaze,
        "movement_direction": "static",
        "camera_axis_side": axis,
        "color_temperature_k": {"num": temperature, "den": 1},
        "luminance": {"num": 1, "den": 2},
        "characters": [{
            "role_id": "role-1",
            "wardrobe_id": "tenue-1",
            "prop_ids": props,
        }],
        "continuity_events": [],
    }


def main() -> None:
    request = {
        "schema": SCHEMA,
        "shots": [
            _shot("plan-1", 0, "left", "left", 5600, ["chapeau-1"]),
            _shot("plan-2", 2, "right", "right", 3200, []),
        ],
        "rules": {
            "enabled": ["direction_inversion", "camera_axis_jump",
                        "light_color_shift", "prop_wardrobe_change"],
            "temperature_delta_k_max": {"num": 500, "den": 1},
            "luminance_delta_max": {"num": 1, "den": 5},
        },
    }
    print(json.dumps(check_continuity(request), ensure_ascii=False,
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
