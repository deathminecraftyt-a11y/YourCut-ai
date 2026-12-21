"""Démo synthétique : python3 -m yourcut.catalogue.loudness_dynamics_qc_sim

Aucun audio réel : segments déclarés inventés pour montrer le contrat.
"""

import json

from .contract import SCHEMA, build_review

_DEMO = {
    "schema": SCHEMA,
    "duration_ms": 12000,
    "target": {
        "target_lufs": "-16",
        "tolerance_lu": "2",
        "max_adjacent_jump_lu": "6",
        "max_true_peak_dbtp": "-1",
    },
    "segments": [
        {"id": "intro", "start_ms": 0, "end_ms": 4000, "kind": "mesure",
         "short_term_lufs": "-17.5", "true_peak_dbtp": "-3"},
        {"id": "pause", "start_ms": 4000, "end_ms": 6000, "kind": "silence",
         "short_term_lufs": None, "true_peak_dbtp": None},
        {"id": "refrain", "start_ms": 6000, "end_ms": 12000, "kind": "mesure",
         "short_term_lufs": "-11", "true_peak_dbtp": "-0.5"},
    ],
}


def main() -> None:
    print(json.dumps(build_review(_DEMO), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
