"""Fixtures déclaratives du prototype QC densité d'effets (aucun média)."""
from __future__ import annotations

import copy


def _r(numerator: int, denominator: int = 1) -> dict:
    return {"numerator": numerator, "denominator": denominator}


def _effect(effect_id, type_, target, start, duration, intensity) -> dict:
    return {
        "effect_id": effect_id, "type": type_, "target_id": target,
        "start": _r(*start) if isinstance(start, tuple) else _r(start),
        "duration": _r(*duration) if isinstance(duration, tuple)
        else _r(duration),
        "intensity": _r(*intensity),
    }


def valid_payload() -> dict:
    """Montage déclaré dans les seuils : 3 effets, simultanéité 2."""
    return {
        "schema": "yourcut.effect_density_qc.v1",
        "review_only": True,
        "timeline_duration": _r(60),
        "window": _r(10),
        "thresholds": {
            "max_simultaneous": 3,
            "max_starts_per_window": 5,
            "max_intensity_sum": _r(2),
            "max_type_share": _r(1, 2),
        },
        "effects": [
            _effect("fx-1", "blur", "clip-a", 0, 4, (1, 2)),
            _effect("fx-2", "glow", "clip-a", 2, 4, (1, 4)),
            _effect("fx-3", "blur", "clip-b", 20, 5, (3, 4)),
        ],
    }


def dense_payload() -> dict:
    """Montage déclaré trop dense : simultanéité et intensité dépassées."""
    payload = valid_payload()
    payload["effects"] = [
        _effect("fx-1", "blur", "clip-a", 0, 10, (1, 1)),
        _effect("fx-2", "glow", "clip-a", 1, 10, (1, 1)),
        _effect("fx-3", "shake", "clip-b", 2, 10, (1, 1)),
        _effect("fx-4", "grain", "clip-b", 3, 10, (1, 1)),
    ]
    return copy.deepcopy(payload)
