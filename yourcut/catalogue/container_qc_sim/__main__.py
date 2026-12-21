"""Démo rejouable : rapport QC sur un export décrit fictif conforme.

python3 -m yourcut.catalogue.container_qc_sim
Aucun fichier lu, aucun réencodage : sortie JSON déterministe.
Chiffres exacts : débit total moyen 8 250 000 bps × 60 s / 8
= 61 875 000 octets estimés = taille déclarée.
"""

import json

from .contract import HOST_SCHEMA, REQUEST_SCHEMA, evaluate_container_qc


def _r(num, den=1):
    return {"num": num, "den": den}


def demo():
    host = {
        "schema": HOST_SCHEMA,
        "export_id": "export-demo-1",
        "container": "mp4",
        "duration_seconds": _r(60),
        "file_size_bytes": 61_875_000,
        "average_total_bitrate_bps": 8_250_000,
        "tracks": [
            {"track_id": "v1", "kind": "video", "codec": "h264",
             "duration_seconds": _r(60), "average_bitrate_bps": 8_000_000,
             "width": 1920, "height": 1080, "fps": _r(30)},
            {"track_id": "a1", "kind": "audio", "codec": "aac",
             "duration_seconds": _r(60), "average_bitrate_bps": 192_000,
             "sample_rate_hz": 48000, "channels": 2},
        ],
    }
    request = {
        "schema": REQUEST_SCHEMA,
        "profile": "web_1080p30_mp4_h264_aac",
        "expected_duration_seconds": _r(60),
        "duration_tolerance_seconds": _r(1, 2),
        "max_size_deviation_ratio": _r(1, 20),
        "correction_policy": "propose_review_only",
    }
    return evaluate_container_qc(host, request)


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2, sort_keys=True, ensure_ascii=False))
