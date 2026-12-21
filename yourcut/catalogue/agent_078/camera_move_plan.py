"""Agent 78 — plans deterministes camera/retime (logique pure stdlib).

Ne rend aucune image : produit des plans types (keyframes transform,
facteurs de retime, parametres de stabilisation) consommables par les
moteurs existants (transform keyframes, FFmpeg setpts/minterpolate,
FFmpeg vidstab en processus separe). asset_id seulement, aucun chemin,
aucun shell, aucun secret. QA (browser-qa-audit) : chaque controle UI
devra etre exerce et capture avant de declarer "prouvee". Securite
(vibe-coding-security-audit) : entrees typees bornees, aucun parametre
libre transmis a un moteur.
"""
from __future__ import annotations

import math
import re

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def _asset(asset_id: str) -> str:
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        raise ValueError("asset_id invalide (identifiant opaque requis)")
    return asset_id


def _rng(name, v, lo, hi):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
        raise ValueError(f"{name} hors [{lo},{hi}]: {v!r}")
    return float(v)


def _choice(name, v, allowed):
    if v not in allowed:
        raise ValueError(f"{name} doit etre dans {sorted(allowed)}: {v!r}")
    return v


def _ease(u: float) -> float:
    """Smoothstep : jamais lineaire (accel/decel doux)."""
    return u * u * (3 - 2 * u)


def _keyframes(duration_s, n, fn):
    return [fn(round(duration_s * i / (n - 1), 4), _ease(i / (n - 1)))
            for i in range(n)]


def drone_plan(asset_id, duration_s=6.0, move="rise_orbit",
               start_scale=1.6, end_scale=1.0, orbit_deg=35.0):
    """678 — drone : montee/orbite/poussee simulees par scale+translation."""
    _asset(asset_id)
    _rng("duration_s", duration_s, 0.5, 120)
    _choice("move", move, {"rise", "orbit", "push_in", "rise_orbit", "pull_back"})
    _rng("start_scale", start_scale, 1.0, 4.0)
    _rng("end_scale", end_scale, 1.0, 4.0)
    _rng("orbit_deg", orbit_deg, 0, 180)
    if move == "push_in" and end_scale <= start_scale:
        raise ValueError("push_in: end_scale > start_scale requis")
    if move in ("rise", "pull_back") and end_scale >= start_scale:
        raise ValueError(f"{move}: end_scale < start_scale requis")
    orbit = math.radians(orbit_deg) if "orbit" in move else 0.0

    def kf(t, u):
        return {"t_s": t, "scale": round(start_scale + (end_scale - start_scale) * u, 4),
                "dx_frac": round(0.12 * math.sin(orbit * u), 4),
                "dy_frac": round(-0.08 * u if "rise" in move else 0.0, 4),
                "rot_deg": round(math.degrees(orbit) * 0.05 * u, 4)}
    return {"asset_id": asset_id, "move": move,
            "keyframes": _keyframes(duration_s, 9, kf),
            "engine": "transform_keyframes (a brancher)",
            "note": "simulation 2.5D, pas de vraie parallaxe 3D"}


def pov_plan(asset_id, duration_s=6.0, bob_amp_frac=0.012, steps_per_s=1.8,
             sway_deg=1.2, breathing=True):
    """679 — camera subjective : balancement de pas + roulis + respiration."""
    _asset(asset_id)
    _rng("duration_s", duration_s, 0.5, 300)
    _rng("bob_amp_frac", bob_amp_frac, 0, 0.05)
    _rng("steps_per_s", steps_per_s, 0.2, 4.0)
    _rng("sway_deg", sway_deg, 0, 5.0)
    n = max(9, int(duration_s * steps_per_s * 4) + 1)

    def kf(t, _u):
        ph = 2 * math.pi * steps_per_s * t
        breathe = 0.003 * math.sin(2 * math.pi * 0.25 * t) if breathing else 0.0
        return {"t_s": t, "scale": round(1.05 + breathe, 4),
                "dx_frac": round(bob_amp_frac * 0.5 * math.sin(ph / 2), 5),
                "dy_frac": round(-abs(bob_amp_frac * math.sin(ph)), 5),
                "rot_deg": round(sway_deg * math.sin(ph / 2), 4)}
    return {"asset_id": asset_id, "keyframes": _keyframes(duration_s, n, kf),
            "engine": "transform_keyframes (a brancher)"}


def pan_plan(asset_id, duration_s=4.0, direction="right", travel_frac=0.35,
             start_scale=1.4):
    """680 — panoramique horizontal simule (crop glissant, scale>1 requis)."""
    _asset(asset_id)
    _rng("duration_s", duration_s, 0.3, 120)
    _choice("direction", direction, {"left", "right"})
    _rng("travel_frac", travel_frac, 0.01, 0.9)
    _rng("start_scale", start_scale, 1.0, 4.0)
    # marge disponible de chaque cote : (1 - 1/scale)/2
    margin = (1 - 1 / start_scale) / 2
    if travel_frac / 2 > margin:
        raise ValueError(f"travel_frac {travel_frac} > marge crop {2*margin:.3f} "
                         f"a scale {start_scale}: augmenter start_scale")
    sign = 1 if direction == "right" else -1

    def kf(t, u):
        return {"t_s": t, "scale": start_scale,
                "dx_frac": round(sign * travel_frac * (u - 0.5), 4),
                "dy_frac": 0.0, "rot_deg": 0.0}
    return {"asset_id": asset_id, "direction": direction,
            "keyframes": _keyframes(duration_s, 9, kf),
            "engine": "transform_keyframes/crop (a brancher)"}


def tilt_plan(asset_id, duration_s=4.0, direction="up", travel_frac=0.3,
              start_scale=1.4):
    """681 — tilt vertical simule (meme contrainte de marge que le pan)."""
    base = pan_plan(asset_id, duration_s, "right", travel_frac, start_scale)
    _choice("direction", direction, {"up", "down"})
    sign = -1 if direction == "up" else 1
    for k in base["keyframes"]:
        k["dy_frac"] = round(sign * abs(k["dx_frac"]) *
                             (1 if k["dx_frac"] >= 0 else -1), 4)
        k["dx_frac"] = 0.0
    base["direction"] = direction
    return base


def dolly_zoom_plan(asset_id, duration_s=5.0, focal_start_mm=24.0,
                    focal_end_mm=85.0, subject_distance_m=3.0):
    """682 — dolly zoom : sujet a taille constante, arriere-plan qui respire.

    Taille sujet ~ focale/distance : pour la garder constante, la distance
    varie proportionnellement a la focale. Le fond (a l'infini) scale comme
    la focale seule.
    """
    _asset(asset_id)
    _rng("duration_s", duration_s, 0.3, 60)
    _rng("focal_start_mm", focal_start_mm, 8, 400)
    _rng("focal_end_mm", focal_end_mm, 8, 400)
    _rng("subject_distance_m", subject_distance_m, 0.3, 100)
    if focal_start_mm == focal_end_mm:
        raise ValueError("focales identiques: aucun effet dolly zoom")
    ratio = focal_end_mm / focal_start_mm

    def kf(t, u):
        f = focal_start_mm * (ratio ** u)
        return {"t_s": t, "focal_mm": round(f, 2),
                "camera_distance_m": round(subject_distance_m * f / focal_start_mm, 4),
                "subject_scale": 1.0,
                "background_scale": round(f / focal_start_mm, 4)}
    return {"asset_id": asset_id, "effect": "vertigo" if ratio > 1 else "reverse_vertigo",
            "keyframes": _keyframes(duration_s, 9, kf),
            "engine": "comp 3D/depth (effectcraft, a brancher); "
                      "approximation 2D impossible sans separation sujet/fond"}


def slow_motion_plan(asset_id, source_duration_s, source_fps=25.0,
                     factor=0.25, interpolation="optical_flow"):
    """683 — ralenti : factor<1. Optical flow = moteur FFmpeg minterpolate."""
    _asset(asset_id)
    _rng("source_duration_s", source_duration_s, 0.1, 3600)
    _rng("source_fps", source_fps, 1, 480)
    _rng("factor", factor, 0.02, 0.99)
    _choice("interpolation", interpolation,
            {"none", "frame_blend", "optical_flow"})
    out_dur = source_duration_s / factor
    src_frames = source_duration_s * source_fps
    out_frames = out_dur * source_fps
    return {"asset_id": asset_id, "factor": factor,
            "output_duration_s": round(out_dur, 4),
            "source_frames": int(round(src_frames)),
            "output_frames": int(round(out_frames)),
            "synthetic_frames_needed": max(0, int(round(out_frames - src_frames))),
            "interpolation": interpolation,
            "quality_warning": ("saccade: chaque image repetee"
                                if interpolation == "none" and factor < 0.5 else None),
            "engine": "ffmpeg setpts + minterpolate (processus separe, a brancher)"}


def timelapse_plan(asset_id, capture_duration_s, interval_s=2.0,
                   output_fps=25.0, target_duration_s=None):
    """684 — time-lapse : 1 image toutes les interval_s."""
    _asset(asset_id)
    _rng("capture_duration_s", capture_duration_s, 1, 86400 * 30)
    _rng("interval_s", interval_s, 0.04, 3600)
    _rng("output_fps", output_fps, 1, 120)
    frames = int(capture_duration_s // interval_s)
    if frames < 2:
        raise ValueError("moins de 2 images: reduire interval_s")
    out_dur = frames / output_fps
    plan = {"asset_id": asset_id, "frames": frames,
            "output_duration_s": round(out_dur, 4),
            "speedup_x": round(capture_duration_s / out_dur, 2),
            "engine": "ffmpeg select/setpts (processus separe, a brancher)"}
    if target_duration_s is not None:
        _rng("target_duration_s", target_duration_s, 0.1, 3600)
        plan["interval_for_target_s"] = round(
            capture_duration_s / (target_duration_s * output_fps), 4)
    return plan


def hyperlapse_plan(asset_id, distance_m, step_m=0.5, output_fps=25.0,
                    stabilize=True):
    """685 — hyperlapse : camera en mouvement, 1 image par pas."""
    _asset(asset_id)
    _rng("distance_m", distance_m, 1, 100000)
    _rng("step_m", step_m, 0.05, 50)
    _rng("output_fps", output_fps, 1, 120)
    frames = int(distance_m // step_m)
    if frames < 2:
        raise ValueError("moins de 2 images: reduire step_m")
    return {"asset_id": asset_id, "frames": frames,
            "output_duration_s": round(frames / output_fps, 4),
            "stabilize": bool(stabilize),
            "requires": "alignement point fixe + stabilisation (686)",
            "engine": "ffmpeg select + vidstab (processus separe, a brancher)"}


def stabilization_plan(asset_id, shakiness=5, smoothing_frames=15,
                       max_crop_frac=0.15):
    """686 — stabilisation avancee : plan vidstab 2 passes (moteur separe)."""
    _asset(asset_id)
    if not isinstance(shakiness, int) or isinstance(shakiness, bool) \
            or not 1 <= shakiness <= 10:
        raise ValueError("shakiness entier 1..10 (echelle vidstabdetect)")
    if not isinstance(smoothing_frames, int) or isinstance(smoothing_frames, bool) \
            or not 0 <= smoothing_frames <= 300:
        raise ValueError("smoothing_frames entier 0..300")
    _rng("max_crop_frac", max_crop_frac, 0.0, 0.5)
    # marge de crop conseillee croissante avec le tremblement
    crop = min(max_crop_frac, 0.01 + 0.012 * shakiness)
    return {"asset_id": asset_id, "passes": ["vidstabdetect", "vidstabtransform"],
            "shakiness": shakiness, "smoothing_frames": smoothing_frames,
            "crop_frac": round(crop, 4),
            "result_scale": round(1 / (1 - crop), 4) if crop < 1 else None,
            "engine": "ffmpeg libvidstab (processus separe, GPL: ne pas lier, "
                      "invoquer en binaire externe seulement)"}
