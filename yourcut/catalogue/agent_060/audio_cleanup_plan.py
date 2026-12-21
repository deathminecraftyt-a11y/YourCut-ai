"""Agent 060 - pure-logic planners for audio cleanup features 520-528.

Stdlib only, no shell, no file access. Each planner validates typed
parameters and returns a declarative stage plan (asset_id based) that a
separate engine (FFmpeg / SoundCraft) can execute after approval.
"""
from __future__ import annotations

import math
import re

_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def _asset(asset_id: str) -> str:
    if not isinstance(asset_id, str) or not _ASSET.match(asset_id):
        raise ValueError("asset_id invalide (jamais un chemin)")
    return asset_id


def _num(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} doit etre un nombre")
    v = float(value)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} hors bornes [{lo}, {hi}]")
    return v


def time_stretch_plan(asset_id, ratio):
    """520: decompose ratio into atempo factors each within [0.5, 2.0]."""
    ratio = _num("ratio", ratio, 0.25, 4.0)
    factors, remaining = [], ratio
    while remaining > 2.0:
        factors.append(2.0); remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5); remaining /= 0.5
    factors.append(round(remaining, 6))
    return {"asset_id": _asset(asset_id), "feature": 520,
            "engine": "soundcraft_audiosuite|ffmpeg_atempo",
            "stages": [{"filter": "atempo", "tempo": f} for f in factors],
            "duration_factor": round(1.0 / ratio, 6)}


def dialogue_cleanup_plan(asset_id, noise_reduction_db=18.0, declick=True,
                          hum_hz=50.0, highpass_hz=70.0, leveler=False):
    """521/523/524/526/527: mirror of proven DialogueRestorer chain."""
    nr = _num("noise_reduction_db", noise_reduction_db, 0, 40)
    hum = _num("hum_hz", hum_hz, 0, 60)
    hp = _num("highpass_hz", highpass_hz, 20, 150)
    if not isinstance(declick, bool) or not isinstance(leveler, bool):
        raise ValueError("declick/leveler doivent etre bool")
    stages = [{"filter": "highpass", "hz": hp}]
    if hum:
        stages += [{"filter": "bandreject", "hz": hum * m}
                   for m in (1, 3, 5)]
    if declick:
        stages.append({"filter": "adeclick", "threshold": 2.0})
    if nr > 0:
        stages.append({"filter": "afftdn", "nr_db": nr})
    stages.append({"filter": "alimiter", "limit": 0.89})
    if leveler:
        stages.append({"filter": "static_leveler", "target_rms": 0.16})
    return {"asset_id": _asset(asset_id), "features": [521, 523, 524, 526, 527],
            "engine": "ffmpeg_dialogue_restorer", "stages": stages}


def breath_reduction_plan(asset_id, reduction_db=12.0, threshold_db=-38.0,
                          attack_ms=20.0, release_ms=180.0):
    """522 (a creer): expander/gate plan targeting breaths between phrases."""
    return {"asset_id": _asset(asset_id), "feature": 522,
            "engine": "ffmpeg_agate_a_creer",
            "stages": [{"filter": "agate",
                        "threshold_db": _num("threshold_db", threshold_db, -60, -12),
                        "reduction_db": _num("reduction_db", reduction_db, 0, 30),
                        "attack_ms": _num("attack_ms", attack_ms, 1, 200),
                        "release_ms": _num("release_ms", release_ms, 20, 1000)}],
            "qa": "verifier aucune consonne coupee (skill in-this-town-qa-video)"}


def resonance_notch_plan(asset_id, resonances_hz, max_notches=6):
    """525 (a creer): bounded notch plan from detected resonance peaks."""
    if not isinstance(resonances_hz, (list, tuple)) or not resonances_hz:
        raise ValueError("resonances_hz: liste non vide requise")
    if isinstance(max_notches, bool) or not isinstance(max_notches, int) \
            or not 1 <= max_notches <= 12:
        raise ValueError("max_notches entier [1,12]")
    freqs = sorted({_num("hz", f, 80, 12000) for f in resonances_hz})
    return {"asset_id": _asset(asset_id), "feature": 525,
            "engine": "ffmpeg_bandreject_a_creer",
            "stages": [{"filter": "bandreject", "hz": f, "q": 12.0,
                        "cut_db": -6.0} for f in freqs[:max_notches]]}


def normalization_plan(asset_id, measured_lufs, target_lufs=-14.0,
                       true_peak_dbtp=-1.0, measured_tp_dbtp=None):
    """528: linear gain to target, capped so true peak stays under ceiling."""
    m = _num("measured_lufs", measured_lufs, -70, 0)
    t = _num("target_lufs", target_lufs, -40, -6)
    ceiling = _num("true_peak_dbtp", true_peak_dbtp, -6, 0)
    gain = t - m
    capped = False
    if measured_tp_dbtp is not None:
        tp = _num("measured_tp_dbtp", measured_tp_dbtp, -30, 3)
        if tp + gain > ceiling:
            gain, capped = ceiling - tp, True
    return {"asset_id": _asset(asset_id), "feature": 528,
            "engine": "ffmpeg_loudnorm_2passes",
            "gain_db": round(gain, 3), "capped_by_true_peak": capped,
            "target_lufs": t, "true_peak_dbtp": ceiling}
