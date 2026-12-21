"""Fixtures synthétiques — aucun média réel, aucun chemin/URL."""
from __future__ import annotations

import copy


def demo_host():
    return {
        "segments": [
            {"segment_id": "seg_intro", "start_ms": 0, "duration_ms": 4000,
             "need_kind": "establishing_shot", "orientation": "landscape"},
            {"segment_id": "seg_detail", "start_ms": 4000, "duration_ms": 3000,
             "need_kind": "close_up", "orientation": "any"},
            {"segment_id": "seg_sans_candidat", "start_ms": 7000,
             "duration_ms": 2000, "need_kind": "diagram",
             "orientation": "any"},
        ],
        "assets": [
            {"asset_id": "asset_ville", "kind": "video",
             "visual_kind": "establishing_shot", "duration_ms": 6000,
             "width_px": 1920, "height_px": 1080, "license": "cc_by",
             "license_verified": True,
             "matches": [{"segment_id": "seg_intro",
                          "relevance_permille": 900}]},
            {"asset_id": "asset_main", "kind": "video",
             "visual_kind": "close_up", "duration_ms": 3000,
             "width_px": 1080, "height_px": 1920, "license": "cc0",
             "license_verified": False,
             "matches": [{"segment_id": "seg_detail",
                          "relevance_permille": 800}]},
        ],
    }


def demo_request():
    return {
        "min_broll_ms": 1000,
        "max_broll_ms": 5000,
        "target_coverage_permille": 700,
        "max_reuse_per_asset": 1,
        "license_policy": "declared_only",
        "allow_multiple_per_segment": False,
    }


def fresh():
    return copy.deepcopy(demo_host()), copy.deepcopy(demo_request())
