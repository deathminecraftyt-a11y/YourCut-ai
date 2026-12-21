"""Démo déterministe : rapport déclaré synthétique, verdict imprimé en JSON.

Aucun audio réel : les mesures ci-dessous sont inventées pour montrer le
contrat. Lancer depuis la racine du dépôt :
``python3 -m yourcut.catalogue.audio_distortion_qc_sim``
"""

from __future__ import annotations

import json

from .qc import evaluate_distortion_qc

DEMO_REPORT = {
    "schema": "yourcut.audio_distortion_qc.v1",
    "asset_id": "voix-demo-1",
    "duration_ms": 4000,
    "thresholds": {
        "peak_warn_dbfs": "-3",
        "peak_fail_dbfs": "-0.3",
        "thd_warn_ratio": "1/100",
        "thd_fail_ratio": "5/100",
        "clipped_warn_fraction": "1/1000",
        "clipped_fail_fraction": "1/100",
    },
    "segments": [
        {
            "segment_id": "seg-1",
            "start_ms": 0,
            "end_ms": 2000,
            "channel": "mono",
            "peak_dbfs": "-6.5",
            "thd_ratio": "1/500",
            "clipped_fraction": "0",
            "clipped_samples": 0,
            "total_samples": 96000,
        },
        {
            "segment_id": "seg-2",
            "start_ms": 2000,
            "end_ms": 3000,
            "channel": "mono",
            "peak_dbfs": "-0.1",
            "thd_ratio": "3/50",
            "clipped_fraction": "1/50",
            "clipped_samples": 960,
            "total_samples": 48000,
        },
        {
            "segment_id": "seg-3",
            "start_ms": 3000,
            "end_ms": 4000,
            "channel": "mono",
            "peak_dbfs": "-2",
            "thd_ratio": "1/200",
            "clipped_fraction": "0",
            "clipped_samples": 0,
            "total_samples": 48000,
        },
    ],
}


def main() -> None:
    result = evaluate_distortion_qc(DEMO_REPORT)
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
