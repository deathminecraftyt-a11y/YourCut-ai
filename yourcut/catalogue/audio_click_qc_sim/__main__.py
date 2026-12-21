"""Démo sans E/S fichier : mesures déclarées fictives -> rapport JSON."""
import json

from .contract import evaluate_click_qc

DEMO = {
    "schema_version": 1,
    "asset_id": "prise_demo",
    "duration_s": 60,
    "window_s": 10,
    "segments": [{"segment_id": "seg_1", "start_s": 0, "end_s": 60}],
    "events": [
        {"event_id": "ev_1", "type": "clic", "start_s": "3/2",
         "duration_s": "1/100", "amplitude": "9/10"},
        {"event_id": "ev_2", "type": "coupure", "start_s": 20,
         "duration_s": 2, "amplitude": 1},
    ],
}

if __name__ == "__main__":
    print(json.dumps(evaluate_click_qc(DEMO), ensure_ascii=False, indent=2))
