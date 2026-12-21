"""Agent 134 (1171-1179): vidéo immersive 360°, logique pure non branchée UI/MCP/moteur.

Plans déterministes (filtre ffmpeg v360 en chaîne, jamais exécuté ici).
Critic-loop: angles wrappés, NaN/inf rejetés, entrées vides refusées.
"""
from __future__ import annotations
import math

_PROJECTIONS = {"equirect", "e", "c3x2", "c6x1", "eac", "dfisheye", "fisheye", "flat"}
_STEREO = {"mono", "top_bottom", "side_by_side"}

def _num(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} numérique fini requis")
    return float(v)

def wrap_yaw(yaw):  # -> [-180,180)
    return ((_num(yaw, "yaw") + 180.0) % 360.0) - 180.0

def _clamp_pitch(p): return min(90.0, max(-90.0, _num(p, "pitch")))

def classify_360_import(width, height, *, projection=None, stereo="mono"):
    """1171: détecte un média 360 à l'import (métadonnée > heuristique 2:1)."""
    w, h = int(_num(width, "width")), int(_num(height, "height"))
    if w <= 0 or h <= 0: raise ValueError("dimensions positives requises")
    if stereo not in _STEREO: raise ValueError("stereo inconnu")
    proj = (projection or "").lower() or None
    if proj and proj not in _PROJECTIONS: raise ValueError("projection inconnue")
    ratio = w / h
    # TB stéréo: chaque oeil 2:1 => cadre 1:1 ; SBS: cadre 4:1
    expected = {"mono": 2.0, "top_bottom": 1.0, "side_by_side": 4.0}[stereo]
    heuristic = abs(ratio - expected) < 0.02
    is360 = proj not in (None, "flat") or (proj is None and heuristic)
    return {"is_360": bool(is360), "projection": proj or ("equirect" if heuristic else "flat"),
            "stereo": stereo, "ratio": round(ratio, 4),
            "confidence": "metadata" if proj else ("heuristic" if heuristic else "none"),
            "warnings": [] if proj or not heuristic else ["projection_devinee_ratio_seul_confirmer"]}

def spherical_preview_plan(yaw=0, pitch=0, fov=90, *, width=1280, height=720):
    """1172: aperçu sphérique = extraction rectilinéaire via v360 (plan, non exécuté)."""
    fov = min(120.0, max(30.0, _num(fov, "fov")))
    y, p = wrap_yaw(yaw), _clamp_pitch(pitch)
    w, h = int(_num(width, "width")), int(_num(height, "height"))
    if w <= 0 or h <= 0: raise ValueError("dimensions positives requises")
    return {"yaw": y, "pitch": p, "fov": fov, "width": w, "height": h,
            "ffmpeg_filter": f"v360=input=e:output=flat:yaw={y:g}:pitch={p:g}:h_fov={fov:g}:w={w}:h={h}"}

def edit_plan_360(segments):
    """1173: montage 360: segments validés, projection préservée, effets plats signalés."""
    if not segments: raise ValueError("au moins un segment requis")
    out, issues, cursor = [], [], 0.0
    for i, s in enumerate(segments):
        start, end = _num(s.get("start_s"), "start_s"), _num(s.get("end_s"), "end_s")
        if end <= start: raise ValueError(f"segment {i}: end>start requis")
        for fx in s.get("effects", []):
            if fx in ("crop_flat", "text_flat", "blur_flat"):
                issues.append(f"{i}:{fx}_casse_couture_spherique")
        out.append({"index": i, "start_s": start, "end_s": end,
                    "timeline_start_s": round(cursor, 6), "duration_s": round(end - start, 6),
                    "projection": s.get("projection", "equirect")})
        cursor += end - start
    return {"segments": out, "total_s": round(cursor, 6), "issues": issues,
            "preserve_spherical_metadata": True}

def stitch_correction_plan(cameras):
    """1174: correction d'assemblage: offsets par caméra bornés, référence = caméra 0."""
    if not cameras or len(cameras) < 2: raise ValueError(">=2 caméras requises")
    plan = []
    for i, c in enumerate(cameras):
        dy, dp = _num(c.get("yaw_offset", 0), "yaw_offset"), _num(c.get("pitch_offset", 0), "pitch_offset")
        if abs(dy) > 30 or abs(dp) > 30: raise ValueError(f"caméra {i}: offset >30° = recalibration requise")
        plan.append({"camera": i, "yaw_correction": -dy if i else 0.0,
                     "pitch_correction": -dp if i else 0.0, "reference": i == 0})
    return {"cameras": plan, "max_offset_deg": max(
        max(abs(c.get("yaw_offset", 0)), abs(c.get("pitch_offset", 0))) for c in cameras)}

def stitch_plan(inputs, *, layout="dual_fisheye", out_w=3840, out_h=1920):
    """1175: assemblage multi-caméras -> equirect (plan v360)."""
    if not inputs or len(inputs) < 2: raise ValueError(">=2 images caméra requises")
    src = {"dual_fisheye": "dfisheye", "fisheye": "fisheye", "equirect": "e"}.get(layout)
    if not src: raise ValueError("layout inconnu")
    if out_w != 2 * out_h: raise ValueError("sortie equirect 2:1 requise")
    return {"inputs": len(inputs), "layout": layout, "output": "equirect",
            "width": out_w, "height": out_h,
            "ffmpeg_filter": f"v360=input={src}:output=e:w={out_w}:h={out_h}"}

def seam_correction(*, blend_px=64, exposure_delta=0.0, offset_px=0.0):
    """1176: coutures: fondu + écart d'exposition/alignement -> score et actions."""
    blend = _num(blend_px, "blend_px"); exp = _num(exposure_delta, "exposure_delta")
    off = abs(_num(offset_px, "offset_px"))
    if blend < 0: raise ValueError("blend_px >=0 requis")
    issues = []
    if blend < 16: issues.append("fondu_trop_etroit")
    if abs(exp) > 0.15: issues.append("exposition_a_egaliser")
    if off > 4: issues.append("alignement_a_corriger")
    score = max(0.0, 1.0 - (0.3 if blend < 16 else 0) - min(0.4, abs(exp)) - min(0.3, off / 20))
    return {"ok": not issues, "issues": issues, "score": round(score, 3),
            "blend_px": blend, "recommended_blend_px": max(16.0, blend)}

def stabilization_360(samples, *, window=5, max_correction_deg=15.0):
    """1177: stabilisation: lissage wrap-aware du yaw, correction bornée par échantillon."""
    if not samples: raise ValueError("échantillons requis")
    if window < 1 or window % 2 == 0: raise ValueError("window impaire >=1 requise")
    half, out = window // 2, []
    yaws = [wrap_yaw(s.get("yaw", 0)) for s in samples]
    for i, s in enumerate(samples):
        lo, hi = max(0, i - half), min(len(samples), i + half + 1)
        # moyenne circulaire du yaw (évite le saut ±180)
        ang = [math.radians(y) for y in yaws[lo:hi]]
        smooth = math.degrees(math.atan2(sum(map(math.sin, ang)), sum(map(math.cos, ang))))
        corr = wrap_yaw(smooth - yaws[i])
        corr = min(max_correction_deg, max(-max_correction_deg, corr))
        out.append({"index": i, "yaw": yaws[i], "yaw_correction": round(corr, 4),
                    "pitch_correction": round(min(max_correction_deg, max(-max_correction_deg,
                        -_clamp_pitch(s.get("pitch", 0)) * 0.5)), 4)})
    return {"samples": out, "window": window, "max_correction_deg": max_correction_deg}

def recenter_horizon(pitch, roll):
    """1178: recentrage horizon: corrections inverses bornées ±90/±180."""
    p, r = _clamp_pitch(pitch), wrap_yaw(roll)
    return {"pitch_correction": -p, "roll_correction": -r, "level": p == 0 and r == 0,
            "ffmpeg_filter": f"v360=input=e:output=e:pitch={-p:g}:roll={-r:g}"}

def view_orientation(yaw=0, pitch=0, roll=0):
    """1179: orientation de vue normalisée + vecteur direction unitaire."""
    y, p, r = wrap_yaw(yaw), _clamp_pitch(pitch), wrap_yaw(roll)
    yr, pr = math.radians(y), math.radians(p)
    vec = (math.cos(pr) * math.sin(yr), math.sin(pr), -math.cos(pr) * math.cos(yr))
    return {"yaw": y, "pitch": p, "roll": r,
            "direction": [round(v, 6) for v in vec],
            "at_pole": abs(p) == 90.0}  # yaw indéfini au pôle: signalé, pas masqué
