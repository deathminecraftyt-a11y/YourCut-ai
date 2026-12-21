"""Démo rejouable : timeline déclarée avec un trou et un chevauchement."""
import json

from .contract import evaluate


def _r(num, den=1):
    return {"num": num, "den": den}


DEMO = {
    "schema": "yourcut.timeline-qc/1",
    "timeline_duration": _r(10),
    "assets": [{"asset_id": "asset-a", "duration": _r(20)},
               {"asset_id": "asset-unused", "duration": _r(5)}],
    "tracks": [
        {"track_id": "v1", "kind": "video", "clips": [
            {"clip_id": "c1", "asset_id": "asset-a",
             "start": _r(0), "duration": _r(4)},
            {"clip_id": "c2", "asset_id": "asset-a",
             "start": _r(3), "duration": _r(4), "source_offset": _r(4)},
            {"clip_id": "c3", "asset_id": None,
             "start": _r(8), "duration": _r(2)},
        ]},
        {"track_id": "a1", "kind": "audio", "clips": [
            {"clip_id": "c4", "asset_id": "asset-a",
             "start": _r(0), "duration": _r(10), "source_offset": _r(10)},
        ]},
    ],
    "policy": {"gap": "warn", "overlap": "forbid", "orphan_clip": "warn"},
}

if __name__ == "__main__":
    print(json.dumps(evaluate(DEMO), ensure_ascii=False, indent=2,
                     sort_keys=True))
