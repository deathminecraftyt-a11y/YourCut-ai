"""Agent 77 — plans deterministes de simulation camera (logique pure stdlib).

Ne rend aucune image : produit des plans types (keyframes/rayons de flou)
consommables par les moteurs existants (EffectCraft DOF/bokeh, FilmCraft
camera_shake/lens_flare, operations blur/zoom). asset_id seulement,
aucun chemin, aucun shell, aucun secret.
Style UI associe (skill quantum-royal-glass-style) : panneaux translucides
bleu royal #1D4ED8/#3B82F6, reduced-motion respecte. Mouvement
(skill motion-design-premium) : jamais lineaire, camera vivante mais
sans tremblement gratuit, amplitudes bornees.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def _asset(asset_id: str) -> str:
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        raise ValueError("asset_id invalide (identifiant opaque requis)")
    return asset_id


def _rng_check(name, v, lo, hi):
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
        raise ValueError(f"{name} hors [{lo},{hi}]: {v!r}")
    return float(v)


@dataclass(frozen=True)
class Keyframe:
    t_s: float
    scale: float
    dx_px: float
    dy_px: float
    rot_deg: float


def dof_blur_radius_px(depth_m: float, focus_m: float, f_number: float,
                       focal_mm: float = 50.0, max_radius_px: float = 40.0) -> float:
    """Rayon de flou DOF simplifie (cercle de confusion proportionnel)."""
    _rng_check("depth_m", depth_m, 0.05, 10000)
    _rng_check("focus_m", focus_m, 0.05, 10000)
    _rng_check("f_number", f_number, 0.7, 64)
    _rng_check("focal_mm", focal_mm, 8, 800)
    _rng_check("max_radius_px", max_radius_px, 0, 200)
    coc = (focal_mm / f_number) * abs(depth_m - focus_m) / max(depth_m, focus_m)
    return round(min(max_radius_px, coc), 4)


def region_blur_plan(asset_id: str, region: str, strength: float,
                     focus_m: float = 2.0, region_depth_m: float = 8.0,
                     f_number: float = 1.8) -> dict:
    """Plan flou arriere-plan (region='background') ou avant-plan ('foreground')."""
    _asset(asset_id)
    if region not in ("background", "foreground"):
        raise ValueError("region: background|foreground")
    _rng_check("strength", strength, 0, 1)
    if region == "background" and region_depth_m <= focus_m:
        raise ValueError("arriere-plan doit etre plus loin que la mise au point")
    if region == "foreground" and region_depth_m >= focus_m:
        raise ValueError("avant-plan doit etre plus proche que la mise au point")
    radius = dof_blur_radius_px(region_depth_m, focus_m, f_number) * strength
    return {"asset_id": asset_id, "region": region, "blur_radius_px": round(radius, 4),
            "requires": "depth_map_or_segmentation_mask",
            "engine": "effectcraft.dof/bokeh (a brancher via asset_id)"}


def anamorphic_plan(asset_id: str, squeeze: float = 2.0, flare_strength: float = 0.6) -> dict:
    _asset(asset_id)
    _rng_check("squeeze", squeeze, 1.0, 2.0)
    _rng_check("flare_strength", flare_strength, 0, 1)
    return {"asset_id": asset_id, "squeeze": squeeze,
            "desqueeze_scale_x": round(1.0 / squeeze, 4),
            "bokeh_oval_ratio": squeeze, "flare": "horizontal_streak",
            "flare_strength": flare_strength,
            "engine": "filmcraft lens_flare lens_type=Anamorphic (streak code) + desqueeze a creer"}


def _smooth_noise(rng: random.Random, n: int, amp: float) -> list[float]:
    raw = [rng.uniform(-1, 1) for _ in range(n)]
    out, prev = [], 0.0
    for v in raw:  # lissage exponentiel: pas de tremblement gratuit
        prev = 0.65 * prev + 0.35 * v
        out.append(round(prev * amp, 4))
    return out


def handheld_plan(asset_id: str, duration_s: float, fps: int = 25,
                  style: str = "handheld", seed: int = 77) -> dict:
    """style='shoulder' (epaule: basse frequence, amplitude douce) ou 'handheld'."""
    _asset(asset_id)
    _rng_check("duration_s", duration_s, 0.04, 3600)
    if style not in ("shoulder", "handheld"):
        raise ValueError("style: shoulder|handheld")
    if not isinstance(fps, int) or not 1 <= fps <= 240:
        raise ValueError("fps invalide")
    amp, rot_amp, base_scale = (6.0, 0.25, 1.03) if style == "shoulder" else (14.0, 0.6, 1.06)
    n = max(2, round(duration_s * fps) + 1)
    rng = random.Random(seed)
    xs, ys, rs = _smooth_noise(rng, n, amp), _smooth_noise(rng, n, amp * 0.7), _smooth_noise(rng, n, rot_amp)
    frames = [Keyframe(round(i / fps, 4), base_scale, xs[i], ys[i], rs[i]).__dict__ for i in range(n)]
    return {"asset_id": asset_id, "style": style, "fps": fps, "seed": seed,
            "overscan_scale": base_scale, "keyframes": frames,
            "engine": "filmcraft camera_shake (code) ou transform keyframes"}


def travelling_plan(asset_id: str, duration_s: float, direction: str = "in",
                    distance_ratio: float = 0.25, pan_px: float = 0.0) -> dict:
    """Travelling simule: echelle ease-in-out (jamais lineaire) + pan optionnel."""
    _asset(asset_id)
    _rng_check("duration_s", duration_s, 0.04, 3600)
    _rng_check("distance_ratio", distance_ratio, 0, 2)
    if direction not in ("in", "out", "lateral"):
        raise ValueError("direction: in|out|lateral")
    steps = 9
    frames = []
    for i in range(steps):
        u = i / (steps - 1)
        e = u * u * (3 - 2 * u)  # smoothstep
        if direction == "in":
            scale = 1.0 + distance_ratio * e
        elif direction == "out":
            scale = 1.0 + distance_ratio * (1 - e)
        else:
            scale = 1.0 + distance_ratio * 0.5
        frames.append(Keyframe(round(duration_s * u, 4), round(scale, 4),
                               round(pan_px * e, 4), 0.0, 0.0).__dict__)
    return {"asset_id": asset_id, "direction": direction, "keyframes": frames,
            "note": "parallaxe reelle impossible sans profondeur/3D; simulation 2D",
            "engine": "transform keyframes (a brancher) / effectcraft dolly en comp 3D"}


def zoom_plan(asset_id: str, mode: str, factor: float, source_w: int, source_h: int,
              out_w: int, out_h: int) -> dict:
    """Zoom optique simule (recadrage sans perte annoncee si source>=sortie*facteur)
    vs numerique (upscale, perte de resolution effective chiffree)."""
    _asset(asset_id)
    if mode not in ("optical", "digital"):
        raise ValueError("mode: optical|digital")
    _rng_check("factor", factor, 1.0, 20.0)
    for n, v in (("source_w", source_w), ("source_h", source_h), ("out_w", out_w), ("out_h", out_h)):
        if not isinstance(v, int) or not 16 <= v <= 16384:
            raise ValueError(f"{n} invalide")
    crop_w, crop_h = source_w / factor, source_h / factor
    upscale = max(out_w / crop_w, out_h / crop_h)
    return {"asset_id": asset_id, "mode": mode, "factor": factor,
            "crop_w": round(crop_w, 2), "crop_h": round(crop_h, 2),
            "upscale_factor": round(upscale, 4),
            "effective_resolution_loss": round(max(0.0, 1 - 1 / upscale), 4) if upscale > 1 else 0.0,
            "lossless": upscale <= 1.0,
            "engine": "operations zoom (code) + crop/scale moteur rendu"}
