"""Demandes d'exemple synthétiques (aucun média réel, valeurs déclarées)."""
from __future__ import annotations

import copy


def rat(num: int, den: int = 1) -> dict:
    return {"num": num, "den": den}


def _sample(t_num, t_den, lum_num, lum_den, area=(1, 1), saturated="aucune"):
    return {
        "t": rat(t_num, t_den),
        "luminance": rat(lum_num, lum_den),
        "area_fraction": rat(*area),
        "saturated_color": saturated,
    }


def _base(samples, **overrides):
    request = {
        "asset_id": "asset-demo-001",
        "profile": "provisoire_v1",
        "thresholds": {
            "delta_luminance_min": rat(1, 5),
            "area_fraction_min": rat(1, 4),
            "window_seconds": rat(1),
            "max_transitions_per_window": 3,
        },
        "samples": samples,
    }
    request.update(overrides)
    return request


def calm_request() -> dict:
    """Luminance quasi stable : aucun dépassement des seuils déclarés."""
    return _base([
        _sample(0, 1, 1, 2), _sample(1, 2, 51, 100),
        _sample(1, 1, 1, 2), _sample(3, 2, 49, 100),
    ])


def flashing_request() -> dict:
    """Alternance noir/blanc toutes les 1/10 s : alerte à revoir."""
    samples = [
        _sample(i, 10, 1 if i % 2 else 0, 1) for i in range(11)
    ]
    return _base(samples)


def red_flash_request() -> dict:
    """Rouge saturé qui apparaît/disparaît à luminance constante."""
    samples = [
        _sample(i, 4, 1, 2, saturated="rouge_sature" if i % 2 else "aucune")
        for i in range(9)
    ]
    return _base(samples)


def claimed_safe_but_flashing_request() -> dict:
    """Verdict « safe » revendiqué sur un contenu clignotant : ignoré."""
    request = flashing_request()
    request["claimed_verdict"] = "safe"
    return copy.deepcopy(request)
