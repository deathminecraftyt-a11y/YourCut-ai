"""Démo rejouable : rapport QC sur repères déclarés fictifs.

python3 -m yourcut.catalogue.av_sync_qc_sim
Aucun média lu, aucun décalage appliqué : sortie JSON déterministe.
"""

import json

from .contract import HOST_SCHEMA, REQUEST_SCHEMA, evaluate_av_sync_qc


def _r(num, den=1):
    return {"num": num, "den": den}


def demo():
    host = {
        "schema": HOST_SCHEMA,
        "asset_id": "asset-demo-1",
        "duration_seconds": _r(120),
        "markers": [
            {"marker_id": "m1", "kind": "mouth_closure",
             "video_time_seconds": _r(10), "offset_seconds": _r(1, 4),
             "confidence": _r(19, 20)},
            {"marker_id": "m2", "kind": "sound_onset",
             "video_time_seconds": _r(40), "audio_time_seconds": _r(161, 4),
             "confidence": _r(9, 10)},
            {"marker_id": "m3", "kind": "clap",
             "video_time_seconds": _r(90), "offset_seconds": _r(1, 4),
             "confidence": _r(1)},
        ],
    }
    request = {
        "schema": REQUEST_SCHEMA,
        "tolerance_seconds": _r(1, 25),
        "max_drift_seconds": _r(1, 20),
        "correction_policy": "propose_constant_shift",
    }
    return evaluate_av_sync_qc(host, request)


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2, sort_keys=True, ensure_ascii=False))
