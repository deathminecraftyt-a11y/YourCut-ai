"""Démo déterministe : python -m yourcut.catalogue.transition_qc_sim"""
import json

from .qc import evaluate_transition_qc

DEMO = {
    "timeline_duration_frames": 3000,
    "fps": {"numerator": 25, "denominator": 1},
    "policy": {
        "min_duration_frames": 6, "max_duration_frames": 50,
        "min_gap_frames": 25, "max_density_per_minute": 30,
        "max_same_type_permille": 800, "handle_policy": "warn",
    },
    "transitions": [
        {"id": "t1", "type": "cut", "start_frame": 500, "duration_frames": 0,
         "handle_before_frames": 0, "handle_after_frames": 0,
         "clip_before_id": "plan_a", "clip_after_id": "plan_b"},
        {"id": "t2", "type": "dissolve", "start_frame": 1200,
         "duration_frames": 25, "handle_before_frames": 20,
         "handle_after_frames": 5, "clip_before_id": "plan_b",
         "clip_after_id": "plan_c"},
    ],
}

if __name__ == "__main__":
    print(json.dumps(evaluate_transition_qc(DEMO), indent=2, sort_keys=True))
