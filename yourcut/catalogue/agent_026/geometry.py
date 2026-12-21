"""Agent 026 — géométrie pure (stdlib) pour les fonctionnalités 221-228.

Planificateurs déterministes, sans shell, sans chemin, sans secret :
ils produisent des rectangles/paramètres typés que les moteurs existants
(FilmCraft/EffectCraft/FFmpeg via outils typés) consommeront après approbation.
Aucun asset n'est lu ici ; l'appelant ne passe que des asset_id opaques.
"""
from __future__ import annotations

import math
import re

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def _check_asset(asset_id: str) -> str:
    if not isinstance(asset_id, str) or not _ASSET_ID.match(asset_id):
        raise ValueError("asset_id invalide (identifiant opaque attendu)")
    return asset_id


def _check_canvas(width: int, height: int) -> None:
    if not (16 <= width <= 16384 and 16 <= height <= 16384):
        raise ValueError("canvas hors bornes 16..16384")


def split_screen_layout(asset_ids, width=1920, height=1080, orientation="vertical",
                        gap_px=0, weights=None):
    """221 Écran partagé : rectangles égaux/pondérés, sans recouvrement."""
    ids = [_check_asset(a) for a in asset_ids]
    if not 2 <= len(ids) <= 9:
        raise ValueError("2 à 9 panneaux")
    _check_canvas(width, height)
    if orientation not in ("vertical", "horizontal"):
        raise ValueError("orientation vertical|horizontal")
    if not 0 <= gap_px <= 256:
        raise ValueError("gap_px 0..256")
    w = list(weights) if weights is not None else [1.0] * len(ids)
    if len(w) != len(ids) or any(not (0 < x <= 100) for x in w):
        raise ValueError("weights invalides")
    total = sum(w)
    axis = width if orientation == "vertical" else height
    usable = axis - gap_px * (len(ids) - 1)
    if usable < len(ids) * 16:
        raise ValueError("canvas trop petit pour les panneaux")
    panels, pos, used = [], 0, 0
    for i, (aid, weight) in enumerate(zip(ids, w)):
        size = usable - used if i == len(ids) - 1 else round(usable * weight / total)
        used += size
        if orientation == "vertical":
            rect = {"x": pos, "y": 0, "width": size, "height": height}
        else:
            rect = {"x": 0, "y": pos, "width": width, "height": size}
        panels.append({"asset_id": aid, **rect})
        pos += size + gap_px
    return {"orientation": orientation, "gap_px": gap_px, "panels": panels}


def before_after_wipe(position=0.5, orientation="vertical", labels=("Avant", "Après")):
    """222 Comparaison avant/après : géométrie de balayage normalisée."""
    if not 0.0 <= position <= 1.0:
        raise ValueError("position 0..1")
    if orientation not in ("vertical", "horizontal"):
        raise ValueError("orientation vertical|horizontal")
    if len(labels) != 2 or any(not isinstance(s, str) or not s or len(s) > 40 for s in labels):
        raise ValueError("labels: 2 chaînes de 1..40 caractères")
    return {"orientation": orientation, "split": position,
            "before_fraction": position, "after_fraction": 1.0 - position,
            "labels": list(labels)}


def smooth_stabilization_path(points, window=5, max_correction_px=200.0):
    """223 Stabilisation : corrections = trajectoire lissée − trajectoire brute.

    ``points`` = [(x, y), ...] positions mesurées par le moteur d'analyse ;
    retourne les corrections bornées à appliquer, image par image.
    """
    pts = [(float(x), float(y)) for x, y in points]
    if not pts or len(pts) > 100000:
        raise ValueError("1..100000 points")
    if not 1 <= window <= 301 or window % 2 == 0:
        raise ValueError("window impair 1..301")
    if not 0 < max_correction_px <= 2000:
        raise ValueError("max_correction_px hors bornes")
    half = window // 2
    out = []
    for i, (x, y) in enumerate(pts):
        seg = pts[max(0, i - half): i + half + 1]
        sx = sum(p[0] for p in seg) / len(seg)
        sy = sum(p[1] for p in seg) / len(seg)
        cx = max(-max_correction_px, min(max_correction_px, sx - x))
        cy = max(-max_correction_px, min(max_correction_px, sy - y))
        out.append({"frame": i, "dx": round(cx, 4), "dy": round(cy, 4)})
    return out


def radial_distortion_factor(r, k1=0.0, k2=0.0, k3=0.0):
    """225/226/227 : facteur radial Brown-Conrady 1 + k1 r² + k2 r⁴ + k3 r⁶."""
    if not 0.0 <= r <= 2.0:
        raise ValueError("r normalisé 0..2")
    for k in (k1, k2, k3):
        if not -2.0 <= k <= 2.0:
            raise ValueError("coefficients k bornés à ±2")
    r2 = r * r
    return 1.0 + k1 * r2 + k2 * r2 ** 2 + k3 * r2 ** 3


def fisheye_to_rectilinear_scale(fov_deg, strength=1.0):
    """227 Fisheye : échelle centrale approximative pour dé-fisheye borné."""
    if not 30.0 <= fov_deg <= 220.0:
        raise ValueError("fov_deg 30..220")
    if not 0.0 <= strength <= 1.0:
        raise ValueError("strength 0..1")
    half = math.radians(min(fov_deg, 179.0) / 2.0)
    full = math.tan(half) / half if half else 1.0
    return round(1.0 + strength * (full - 1.0), 6)


def smart_crop_window(src_w, src_h, target_aspect, focus=(0.5, 0.5), zoom=1.0):
    """228 Recadrage intelligent : fenêtre au ratio cible centrée sur le foyer.

    ``focus`` normalisé (saillance/visage fourni par le moteur d'analyse) ;
    la fenêtre reste entièrement dans la source.
    """
    _check_canvas(src_w, src_h)
    if not 0.1 <= target_aspect <= 10.0:
        raise ValueError("target_aspect 0.1..10")
    fx, fy = focus
    if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
        raise ValueError("focus normalisé 0..1")
    if not 1.0 <= zoom <= 8.0:
        raise ValueError("zoom 1..8")
    if src_w / src_h > target_aspect:
        h = src_h / zoom
        w = h * target_aspect
    else:
        w = src_w / zoom
        h = w / target_aspect
    x = min(max(fx * src_w - w / 2, 0.0), src_w - w)
    y = min(max(fy * src_h - h / 2, 0.0), src_h - h)
    return {"x": round(x, 3), "y": round(y, 3),
            "width": round(w, 3), "height": round(h, 3),
            "aspect": round(w / h, 6)}
