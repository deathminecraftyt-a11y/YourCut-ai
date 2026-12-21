"""Agent 039 — planificateur d'animation pur (stdlib, aucun rendu).

Couche logique testable pour les fonctionnalites 335-343 : echantillonnage
de keyframes (texte/image/video/forme/logo/2D), validation de jobs pour
moteurs separes (profondeur ML, personnage rigge, 3D Blender).
Aucun shell, aucun chemin libre : asset_id opaque uniquement.
Le rendu reel (FFmpeg/MLT/Blender/modele profondeur) reste a brancher et
a prouver bout en bout ; ce module ne pretend pas le faire.
"""
from __future__ import annotations

import math
import re

_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
EASINGS = ("linear", "ease_in", "ease_out", "ease_in_out", "hold", "spring")
TARGETS = ("text", "image", "video", "shape", "logo", "layer2d")
PROPERTIES = ("x", "y", "scale", "rotation_deg", "opacity", "blur_px",
              "letter_spacing", "stroke_width", "path_morph")


def _asset(v):
    if not isinstance(v, str) or not _ASSET.match(v):
        raise ValueError("asset_id invalide")
    return v


def ease(name: str, t: float) -> float:
    if name not in EASINGS:
        raise ValueError(f"easing inconnu: {name}")
    t = min(1.0, max(0.0, float(t)))
    if name == "linear":
        return t
    if name == "hold":
        return 0.0 if t < 1.0 else 1.0
    if name == "ease_in":
        return t * t
    if name == "ease_out":
        return 1 - (1 - t) ** 2
    if name == "ease_in_out":
        return 2 * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 2 / 2
    # spring amorti, borne, vaut 1 en t=1
    return 1 - math.exp(-6 * t) * math.cos(10 * t) if t < 1 else 1.0


def sample_track(keyframes, time_s: float) -> float:
    """keyframes: [{t, value, easing}] tries, easing = segment sortant."""
    if not keyframes:
        raise ValueError("track vide")
    ks = sorted(keyframes, key=lambda k: k["t"])
    for k in ks:
        if k["t"] < 0 or not math.isfinite(k["value"]):
            raise ValueError("keyframe invalide")
    if time_s <= ks[0]["t"]:
        return float(ks[0]["value"])
    if time_s >= ks[-1]["t"]:
        return float(ks[-1]["value"])
    for a, b in zip(ks, ks[1:]):
        if a["t"] <= time_s <= b["t"]:
            span = b["t"] - a["t"]
            if span <= 0:
                return float(b["value"])
            f = ease(a.get("easing", "linear"), (time_s - a["t"]) / span)
            return float(a["value"] + (b["value"] - a["value"]) * f)
    raise AssertionError("inatteignable")


def plan_animation(target: str, asset_id: str, duration_s: float,
                   tracks: dict, fps: int = 30) -> dict:
    """Plan d'animation 2D (texte/image/video/forme/logo) echantillonne."""
    if target not in TARGETS:
        raise ValueError(f"cible inconnue: {target}")
    _asset(asset_id)
    if not (0 < duration_s <= 3600) or fps not in (12, 24, 25, 30, 50, 60):
        raise ValueError("duree/fps invalide")
    if not tracks or set(tracks) - set(PROPERTIES):
        raise ValueError("proprietes invalides")
    frames = int(round(duration_s * fps)) + 1
    samples = {p: [round(sample_track(kf, i / fps), 6) for i in range(frames)]
               for p, kf in tracks.items()}
    if "opacity" in samples and not all(0 <= v <= 1 for v in samples["opacity"]):
        raise ValueError("opacity hors [0,1]")
    return {"target": target, "asset_id": asset_id, "fps": fps,
            "frames": frames, "duration_s": duration_s, "samples": samples,
            "engine": "yourcut-render-a-brancher", "render_proven": False}


PRESETS = {
    "text_pop": ("text", {"scale": [{"t": 0, "value": 0.85, "easing": "ease_out"},
                                     {"t": 0.17, "value": 1.06, "easing": "ease_in_out"},
                                     {"t": 0.34, "value": 1.0}],
                           "opacity": [{"t": 0, "value": 0, "easing": "linear"},
                                       {"t": 0.1, "value": 1}]}),
    "ken_burns": ("image", {"scale": [{"t": 0, "value": 1.0, "easing": "ease_in_out"},
                                       {"t": 4, "value": 1.15}],
                             "x": [{"t": 0, "value": 0, "easing": "ease_in_out"},
                                   {"t": 4, "value": -20}]}),
    "logo_reveal": ("logo", {"opacity": [{"t": 0, "value": 0, "easing": "ease_out"},
                                          {"t": 0.8, "value": 1}],
                              "blur_px": [{"t": 0, "value": 12, "easing": "ease_out"},
                                          {"t": 0.8, "value": 0}]}),
    "shape_morph": ("shape", {"path_morph": [{"t": 0, "value": 0, "easing": "ease_in_out"},
                                              {"t": 1, "value": 1}]}),
}


def apply_preset(name: str, asset_id: str, duration_s: float, fps: int = 30) -> dict:
    if name not in PRESETS:
        raise ValueError(f"preset inconnu: {name}")
    target, tracks = PRESETS[name]
    # reechelonne les temps du preset sur la duree demandee
    base = max(k["t"] for kf in tracks.values() for k in kf) or 1
    scaled = {p: [{**k, "t": k["t"] / base * duration_s} for k in kf]
              for p, kf in tracks.items()}
    return plan_animation(target, asset_id, duration_s, scaled, fps)


def plan_separate_engine_job(kind: str, asset_id: str, params: dict) -> dict:
    """Jobs moteurs separes : depth (modele ML), character (rig), scene3d (Blender GPL).
    Validation seulement ; execution = processus separe, approbation requise."""
    _asset(asset_id)
    allowed = {"depth": {"model_id", "temporal_smoothing"},
               "character": {"rig_id", "clip_id"},
               "scene3d": {"template_id", "frames", "fps"}}
    if kind not in allowed or set(params) - allowed[kind]:
        raise ValueError("job/parametres invalides")
    for v in params.values():
        if isinstance(v, str):
            _asset(v)
    return {"kind": kind, "asset_id": asset_id, "params": dict(params),
            "engine": "processus-separe", "approval_required": True,
            "render_proven": False}
