"""Lot wave3-lot02 (2026-12-27) — animation physique/squelette,
IDs matrice 365-374, aucun nouvel outil (plafond 167).

Branchement : ``params.anim.operation`` sur les outils existants
``yourcut.clip_create`` / ``yourcut.clip_update`` (dispatch dans
``anim_text.normalize_anim`` / ``render_anim``). À l'écriture
approuvée, les images sont rendues en PNG sous
``<racine>/.yourcut-anim/<clip>/``, mesurées (pixels non-fond,
bbox, centroïde, sha256) et la preuve est persistée dans
``clip.params.anim_proof``.

Moteur local déterministe, aucun ML : intégration semi-implicite
à pas fixe (1/240 s) réutilisant la logique pure catalogue
``agent_042`` (gravité, collisions bornes, ressort, skinning
linéaire) et ``agent_043`` (FK 2D/3D, chemin longueur d'arc,
texte décalé, validation de rig). Limites honnêtes : un seul
corps ponctuel avec rayon (pas de corps rigides, pas de
friction, pas de collision entre objets), skinning 2 os sur
grille synthétique déclarée (pas un personnage importé), rig
validé et dessiné mais pas d'IK ni de pondération de maillage
importé, projection 3D orthographique ajustée au cadre.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

from yourcut.catalogue.agent_042.animation import (
    apply_gravity, deform_character, resolve_collisions,
    simulate_physics, spring_step)
from yourcut.catalogue.agent_043.motion import (
    ease, fk_2d, fk_3d, path_samples, text_stagger,
    validate_rig)

__all__ = ["WAVE3_FEATURES", "Wave3AnimError",
           "normalize_wave3", "render_wave3"]

WAVE3_FEATURES = {
    "physics_simulate": 365, "gravity": 366, "collision": 367,
    "spring": 368, "deform_character": 369, "rig_validate": 370,
    "skeleton_2d": 371, "skeleton_3d": 372, "path_follow": 373,
    "text_stagger": 374,
}
_KEYS = {
    "physics_simulate": {"gravity_px_s2", "vx_px_s", "vy_px_s",
                         "duration_ms", "restitution",
                         "radius_px", "start_x", "start_y"},
    "gravity": {"gravity_px_s2", "drop_px", "radius_px"},
    "collision": {"vx_px_s", "vy_px_s", "gravity_px_s2",
                  "restitution", "duration_ms", "radius_px"},
    "spring": {"stiffness", "damping", "mass", "from_px",
               "target_px", "duration_ms"},
    "deform_character": {"bend_deg"},
    "rig_validate": {"bones"},
    "skeleton_2d": {"bone_lengths_px", "angles_deg",
                    "angles_end_deg"},
    "skeleton_3d": {"bone_lengths_px", "yaw_pitch_deg",
                    "yaw_pitch_end_deg"},
    "path_follow": {"points", "easing"},
    "text_stagger": {"stagger", "easing"},
}
_COMMON = {"operation", "text", "color", "bg", "frames",
           "width", "height", "font_id"}
_EASINGS = ("linear", "ease_in", "ease_out", "ease_in_out")
_DT = 1.0 / 240.0


class Wave3AnimError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(msg: str) -> Wave3AnimError:
    return Wave3AnimError("invalid_argument",
                          f"params.anim : {msg}")


def _num(v, champ, mini, maxi, default):
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not mini <= v <= maxi:
        raise _bad(f"{champ} hors [{mini}, {maxi}]")
    return float(v)


def _nums(v, champ, mini, maxi, n_min, n_max, default=None):
    if v is None:
        if default is None:
            raise _bad(f"{champ} requis (tableau de nombres)")
        return list(default)
    if not isinstance(v, list) or not n_min <= len(v) <= n_max:
        raise _bad(f"{champ} : {n_min}..{n_max} nombres")
    return [_num(x, champ, mini, maxi, 0) for x in v]


def _easing(v):
    v = v or "ease_out"
    if v not in _EASINGS:
        raise _bad(f"easing : {'|'.join(_EASINGS)}")
    return v


def normalize_wave3(value: dict, out: dict) -> dict:
    """Valide strictement une opération wave3-lot02.

    ``out`` porte déjà les champs communs normalisés par
    ``anim_text.normalize_anim`` (text/color/bg/frames/width/
    height/feature_id). Refus typés avant approbation.
    """
    op = value["operation"]
    unknown = sorted(set(value) - _COMMON - _KEYS[op])
    if unknown:
        raise _bad(f"{op} : paramètre(s) non autorisé(s) "
                   + ", ".join(unknown))
    if "frames" not in value:
        out["frames"] = 5
    a = value
    if op == "physics_simulate":
        out["gravity_px_s2"] = _num(a.get("gravity_px_s2"),
                                    "gravity_px_s2", 0, 3000, 900)
        out["vx_px_s"] = _num(a.get("vx_px_s"), "vx_px_s",
                              -600, 600, 140)
        out["vy_px_s"] = _num(a.get("vy_px_s"), "vy_px_s",
                              -600, 600, -260)
        out["duration_ms"] = _num(a.get("duration_ms"),
                                  "duration_ms", 100, 5000, 1200)
        out["restitution"] = _num(a.get("restitution"),
                                  "restitution", 0, 0.95, 0.75)
        out["radius_px"] = _num(a.get("radius_px"), "radius_px",
                                4, 40, 14)
        out["start_x"] = _num(a.get("start_x"), "start_x",
                              0.05, 0.95, 0.125)
        out["start_y"] = _num(a.get("start_y"), "start_y",
                              0.05, 0.95, 0.55)
    elif op == "gravity":
        out["gravity_px_s2"] = _num(a.get("gravity_px_s2"),
                                    "gravity_px_s2", 50, 3000, 980)
        out["drop_px"] = _num(a.get("drop_px"), "drop_px",
                              10, 300, 120)
        out["radius_px"] = _num(a.get("radius_px"), "radius_px",
                                4, 40, 14)
        if out["drop_px"] > out["height"] - 50:
            raise _bad("drop_px trop grand pour la hauteur "
                       "d'image (chute hors cadre)")
    elif op == "collision":
        out["vx_px_s"] = _num(a.get("vx_px_s"), "vx_px_s",
                              -900, 900, 320)
        out["vy_px_s"] = _num(a.get("vy_px_s"), "vy_px_s",
                              -900, 900, 200)
        out["gravity_px_s2"] = _num(a.get("gravity_px_s2"),
                                    "gravity_px_s2", 0, 3000, 0)
        out["restitution"] = _num(a.get("restitution"),
                                  "restitution", 0, 0.95, 0.8)
        out["duration_ms"] = _num(a.get("duration_ms"),
                                  "duration_ms", 100, 5000, 2000)
        out["radius_px"] = _num(a.get("radius_px"), "radius_px",
                                4, 40, 14)
        if out["vx_px_s"] == 0 and out["vy_px_s"] == 0 \
                and out["gravity_px_s2"] == 0:
            raise _bad("collision : vitesse et gravité nulles, "
                       "aucune collision possible")
    elif op == "spring":
        out["stiffness"] = _num(a.get("stiffness"), "stiffness",
                                1, 1000, 120)
        out["damping"] = _num(a.get("damping"), "damping",
                              0, 100, 6)
        out["mass"] = _num(a.get("mass"), "mass", 0.1, 20, 1)
        out["from_px"] = _num(a.get("from_px"), "from_px",
                              0, 640, 40)
        out["target_px"] = _num(a.get("target_px"), "target_px",
                                0, 640, 240)
        out["duration_ms"] = _num(a.get("duration_ms"),
                                  "duration_ms", 100, 8000, 2500)
        if out["from_px"] == out["target_px"]:
            raise _bad("spring : from_px == target_px, aucun "
                       "mouvement")
    elif op == "deform_character":
        out["bend_deg"] = _num(a.get("bend_deg"), "bend_deg",
                               -90, 90, 55)
    elif op == "rig_validate":
        bones = a.get("bones")
        if not isinstance(bones, list) \
                or not 1 <= len(bones) <= 32:
            raise _bad("bones : 1..32 os {name,parent,length}")
        norm = []
        for b in bones:
            if not isinstance(b, dict) \
                    or set(b) - {"name", "parent", "length"}:
                raise _bad("bones[] : clés name/parent/length "
                           "seulement")
            name = b.get("name")
            if not isinstance(name, str) or not 1 <= len(name) <= 40:
                raise _bad("bones[].name : 1..40 caractères")
            parent = b.get("parent")
            if parent is not None and not isinstance(parent, str):
                raise _bad("bones[].parent : nom ou null")
            norm.append({
                "name": name, "parent": parent,
                "length": _num(b.get("length"), "bones[].length",
                               1, 200, 30)})
        try:
            validate_rig(norm)
        except ValueError as exc:
            raise _bad(f"rig invalide : {exc}") from None
        out["bones"] = norm
    elif op == "skeleton_2d":
        out["bone_lengths_px"] = _nums(
            a.get("bone_lengths_px"), "bone_lengths_px",
            5, 200, 1, 8, default=[60, 50, 40])
        n_bones = len(out["bone_lengths_px"])
        out["angles_deg"] = _nums(a.get("angles_deg"),
                                  "angles_deg", -180, 180,
                                  n_bones, n_bones,
                                  default=[-90, 20, 30][:n_bones]
                                  if n_bones <= 3 else None)
        if a.get("angles_end_deg") is not None:
            out["angles_end_deg"] = _nums(
                a.get("angles_end_deg"), "angles_end_deg",
                -180, 180, n_bones, n_bones)
        else:
            out["angles_end_deg"] = list(out["angles_deg"])
    elif op == "skeleton_3d":
        out["bone_lengths_px"] = _nums(
            a.get("bone_lengths_px"), "bone_lengths_px",
            5, 200, 1, 8, default=[70, 55, 45])
        n_bones = len(out["bone_lengths_px"])

        def _pairs(v, champ, default):
            if v is None:
                if default is None:
                    raise _bad(f"{champ} requis")
                return [list(p) for p in default]
            if not isinstance(v, list) or len(v) != n_bones:
                raise _bad(f"{champ} : {n_bones} paires "
                           "[yaw_deg,pitch_deg]")
            out_pairs = []
            for p in v:
                if not isinstance(p, list) or len(p) != 2:
                    raise _bad(f"{champ} : chaque élément est "
                               "[yaw_deg,pitch_deg]")
                out_pairs.append([
                    _num(p[0], champ + ".yaw", -180, 180, 0),
                    _num(p[1], champ + ".pitch", -90, 90, 0)])
            return out_pairs

        out["yaw_pitch_deg"] = _pairs(
            a.get("yaw_pitch_deg"), "yaw_pitch_deg",
            [[0, 60], [30, 20], [20, -30]][:n_bones]
            if n_bones <= 3 else None)
        out["yaw_pitch_end_deg"] = _pairs(
            a.get("yaw_pitch_end_deg"), "yaw_pitch_end_deg",
            out["yaw_pitch_deg"])
    elif op == "path_follow":
        pts = a.get("points")
        if not isinstance(pts, list) or not 2 <= len(pts) <= 32:
            raise _bad("points : 2..32 points [x,y] normalisés")
        norm = []
        for p in pts:
            if not isinstance(p, list) or len(p) != 2:
                raise _bad("points : chaque point est [x,y]")
            norm.append([_num(p[0], "points.x", 0, 1, 0),
                         _num(p[1], "points.y", 0, 1, 0)])
        if all(p == norm[0] for p in norm):
            raise _bad("points : chemin de longueur nulle")
        out["points"] = norm
        out["easing"] = _easing(a.get("easing"))
    elif op == "text_stagger":
        out["stagger"] = _num(a.get("stagger"), "stagger",
                              0.01, 0.5, 0.09)
        out["easing"] = _easing(a.get("easing"))
    return out


# ------------------------------------------------------------------
# Rendu + mesures
# ------------------------------------------------------------------

def _rgb(hexv: str) -> tuple:
    return tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))


def _measure(img, bg_hex: str) -> dict:
    bg = bytes(_rgb(bg_hex))
    data = img.convert("RGB").tobytes()
    w = img.width
    count, sx, sy = 0, 0, 0
    minx = miny = 10 ** 9
    maxx = maxy = -1
    for i in range(0, len(data), 3):
        if data[i:i + 3] != bg:
            x, y = (i // 3) % w, (i // 3) // w
            count += 1
            sx += x
            sy += y
            minx, maxx = min(minx, x), max(maxx, x)
            miny, maxy = min(miny, y), max(maxy, y)
    return {"non_bg_px": count,
            "bbox": ([minx, miny, maxx, maxy] if count else None),
            "centroid": ([round(sx / count, 2),
                          round(sy / count, 2)] if count else None)}


def _canvas(anim):
    from PIL import Image
    return Image.new("RGBA", (anim["width"], anim["height"]),
                     _rgb(anim["bg"]) + (255,))


def _ball(draw, x, y, r, color):
    draw.ellipse([x - r, y - r, x + r, y + r],
                 fill=_rgb(color) + (255,))


def _sample_indices(total: int, n: int) -> list:
    if n == 1:
        return [total - 1]
    return [round(i * (total - 1) / (n - 1)) for i in range(n)]


def render_wave3(root: Path, clip: dict, project: dict) -> dict:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise Wave3AnimError(
            "render_unavailable",
            "Rendu animation physique indisponible : Pillow non "
            "installé côté serveur.") from None
    anim = clip["params"]["anim"]
    op = anim["operation"]
    W, H, n = anim["width"], anim["height"], anim["frames"]
    color = anim["color"]
    frames: list = []
    extra: dict[str, Any] = {}
    algorithm = ("moteur local déterministe (catalogue agent_042/"
                 "043), aucun ML")
    limits: list[str] = []

    def ts(i):
        return i / (n - 1) if n > 1 else 1.0

    if op in ("physics_simulate", "gravity", "collision"):
        r = anim["radius_px"]
        if op == "physics_simulate":
            limits = ["un corps ponctuel avec rayon, gravité "
                      "uniforme, rebond sur les bornes du cadre ; "
                      "pas de friction, pas de rotation, pas de "
                      "collision entre objets"]
            steps = max(1, int(anim["duration_ms"] / 1000 / _DT))
            sim = simulate_physics(
                pos=(anim["start_x"] * W, anim["start_y"] * H),
                vel=(anim["vx_px_s"], anim["vy_px_s"]),
                gravity=anim["gravity_px_s2"], dt=_DT,
                steps=steps, radius=r, bounds=(0, 0, W, H),
                restitution=anim["restitution"])
            positions = [f["position"] for f in sim]
            extra["steps_simulated"] = steps
            extra["final_velocity_px_s"] = [
                round(v, 2) for v in sim[-1]["velocity"]]
        elif op == "gravity":
            limits = ["chute libre d'un corps ponctuel sans "
                      "frottement de l'air ; temps et vitesse "
                      "d'impact comparés à la solution analytique"]
            g, drop = anim["gravity_px_s2"], anim["drop_px"]
            floor_y = H - 20
            y0 = floor_y - r - drop
            x = W / 2
            pos, vel = (x, y0), (0.0, 0.0)
            positions, t = [], 0.0
            impact_v = None
            while t < 5.0:
                vel = apply_gravity(vel, g, _DT)
                pos = (pos[0], pos[1] + vel[1] * _DT)
                t += _DT
                if pos[1] >= floor_y - r:
                    pos = (pos[0], floor_y - r)
                    impact_v = vel[1]
                    positions.append(pos)
                    break
                positions.append(pos)
            extra["fall_time_s"] = round(t, 4)
            extra["analytic_fall_time_s"] = math.sqrt(2 * drop / g)
            extra["impact_velocity_px_s"] = round(impact_v or 0, 2)
            extra["steps_simulated"] = len(positions)
        else:  # collision
            limits = ["collision d'un corps ponctuel avec les "
                      "bornes du cadre seulement ; restitution "
                      "mesurée au premier rebond ; pas de "
                      "collision objet-objet ni de friction"]
            steps = max(1, int(anim["duration_ms"] / 1000 / _DT))
            pos = (W * 0.2, H * 0.3)
            vel = (anim["vx_px_s"], anim["vy_px_s"])
            positions, bounces = [], 0
            measured = None
            max_pen = 0.0
            for _ in range(steps):
                vel = apply_gravity(vel, anim["gravity_px_s2"],
                                    _DT)
                pos = (pos[0] + vel[0] * _DT,
                       pos[1] + vel[1] * _DT)
                before = vel
                pos, vel = resolve_collisions(
                    pos, vel, r, (0, 0, W, H),
                    anim["restitution"])
                for axis in (0, 1):
                    if before[axis] != 0 and (
                            vel[axis] == 0
                            or (vel[axis] < 0) != (before[axis] < 0)):
                        bounces += 1
                        if measured is None:
                            measured = abs(vel[axis] / before[axis])
                pen = max(r - pos[0], pos[0] - (W - r),
                          r - pos[1], pos[1] - (H - r), 0.0)
                max_pen = max(max_pen, pen)
                positions.append(pos)
            extra["bounces"] = bounces
            extra["measured_restitution"] = (
                round(measured, 4) if measured is not None
                else None)
            extra["max_penetration_px"] = round(max_pen, 4)
            extra["steps_simulated"] = steps
        idx = _sample_indices(len(positions), n)
        traj = [positions[i] for i in idx]
        extra["trajectory_px"] = [[round(x, 2), round(y, 2)]
                                  for x, y in traj]
        for k, (x, y) in enumerate(traj):
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 20, W, H], fill=(30, 41, 59, 255))
            if op == "collision":
                d.rectangle([1, 1, W - 2, H - 2],
                            outline=(100, 116, 139, 255), width=2)
            if k:
                d.line([(px, py) for px, py in traj[:k + 1]],
                       fill=(100, 116, 139, 255), width=2)
            _ball(d, x, y, r, color)
            frames.append(img)
    elif op == "spring":
        limits = ["ressort linéaire 1D intégré à pas fixe ; "
                  "pas de limite de course ni de frottement sec"]
        steps = max(1, int(anim["duration_ms"] / 1000 / _DT))
        x, v = anim["from_px"], 0.0
        target = anim["target_px"]
        xs, settle = [], 0.0
        for i in range(steps):
            x, v = spring_step(x, v, target, anim["stiffness"],
                               anim["damping"], anim["mass"], _DT)
            xs.append(x)
            if abs(x - target) > 2:
                settle = (i + 1) * _DT
        idx = _sample_indices(len(xs), n)
        traj = [[round(xs[i], 2), round(H / 2, 2)] for i in idx]
        extra["trajectory_px"] = traj
        extra["overshoot_px"] = round(
            max(0.0, (max(xs) - target) if target > anim["from_px"]
                else (target - min(xs))), 2)
        extra["final_error_px"] = round(abs(xs[-1] - target), 3)
        extra["settle_time_s"] = round(settle, 3)
        extra["steps_simulated"] = steps
        for k, i in enumerate(idx):
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.line([(target, 20), (target, H - 20)],
                   fill=(100, 116, 139, 255), width=2)
            mx = xs[i]
            coils = 10
            pts = [(10, H / 2)]
            for c in range(1, coils):
                pts.append((10 + (mx - 10) * c / coils,
                            H / 2 + (14 if c % 2 else -14)))
            pts.append((mx, H / 2))
            d.line(pts, fill=_rgb(color) + (255,), width=3)
            d.rectangle([mx - 10, H / 2 - 18, mx + 10,
                         H / 2 + 18], fill=_rgb(color) + (255,))
            frames.append(img)
    elif op == "deform_character":
        limits = ["skinning linéaire 2 os sur grille synthétique "
                  "déclarée (personnage schématique), pas un "
                  "maillage importé ni des poids peints"]
        cx = W / 2
        cols, rows = 8, 12
        grid = [(cx - 35 + 70 * i / (cols - 1),
                 25 + (H - 50) * j / (rows - 1))
                for j in range(rows) for i in range(cols)]
        hip_y = H - 25
        waist_y = H * 0.55
        disp_per_frame = []
        for k in range(n):
            bend = anim["bend_deg"] * ts(k)
            points = []
            for (x, y) in grid:
                w_up = min(1.0, max(0.0, (waist_y - y)
                                    / max(1.0, waist_y - 25)))
                points.append((x, y, [1 - w_up, w_up]))
            bones = [{"pivot": (cx, hip_y), "angle_deg": 0},
                     {"pivot": (cx, waist_y),
                      "angle_deg": bend}]
            deformed = deform_character(points, bones)
            disp = max(math.hypot(dx - x, dy - y)
                       for (dx, dy), (x, y) in zip(deformed, grid))
            disp_per_frame.append(round(disp, 2))
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 20, W, H], fill=(30, 41, 59, 255))
            for j in range(rows):
                d.line([deformed[j * cols + i]
                        for i in range(cols)],
                       fill=_rgb(color) + (255,), width=2)
            for i in range(cols):
                d.line([deformed[j * cols + i]
                        for j in range(rows)],
                       fill=_rgb(color) + (255,), width=2)
            frames.append(img)
        extra["points"] = len(grid)
        extra["max_displacement_per_frame_px"] = disp_per_frame
    elif op == "rig_validate":
        limits = ["validation structurelle (unicité, parent, "
                  "cycle) et dessin de l'arbre ; pas d'IK, pas "
                  "de contraintes, pas de maillage attaché"]
        bones = anim["bones"]
        info = validate_rig(bones)
        parent = {b["name"]: b["parent"] for b in bones}
        depth = {}
        for b in bones:
            dpth, cur = 0, b["name"]
            while parent[cur] is not None:
                cur = parent[cur]
                dpth += 1
            depth[b["name"]] = dpth
        children: dict[str, list] = {}
        for b in bones:
            children.setdefault(b["parent"], []).append(b["name"])
        # Disposition : feuilles réparties en x, y par profondeur.
        order: list[str] = []

        def walk(name):
            kids = children.get(name, [])
            if not kids:
                order.append(name)
            for kid in kids:
                walk(kid)

        for root_name in info["roots"]:
            walk(root_name)
        leaf_x = {name: (i + 0.5) * W / max(1, len(order))
                  for i, name in enumerate(order)}
        pos: dict[str, tuple] = {}

        def place(name):
            kids = children.get(name, [])
            if not kids:
                x = leaf_x[name]
            else:
                x = sum(place(k) for k in kids) / len(kids)
            max_d = max(depth.values()) or 1
            y = H - 30 - depth[name] * (H - 60) / max_d
            pos[name] = (x, y)
            return x

        for root_name in info["roots"]:
            place(root_name)
        extra["valid"] = True
        extra["bone_count"] = info["bones"]
        extra["roots"] = info["roots"]
        extra["max_depth"] = max(depth.values())
        extra["joints_px"] = {k: [round(x, 1), round(y, 1)]
                              for k, (x, y) in pos.items()}
        for k in range(n):
            sway = math.radians(6 * math.sin(ts(k) * math.pi))
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 20, W, H], fill=(30, 41, 59, 255))
            ox, oy = W / 2, H - 25

            def rot(p):
                dx, dy = p[0] - ox, p[1] - oy
                return (ox + dx * math.cos(sway)
                        - dy * math.sin(sway),
                        oy + dx * math.sin(sway)
                        + dy * math.cos(sway))

            for b in bones:
                if b["parent"] is not None:
                    d.line([rot(pos[b["parent"]]),
                            rot(pos[b["name"]])],
                           fill=_rgb(color) + (255,), width=4)
            for name, p in pos.items():
                px, py = rot(p)
                d.ellipse([px - 5, py - 5, px + 5, py + 5],
                          fill=(255, 209, 102, 255))
            frames.append(img)
    elif op == "skeleton_2d":
        limits = ["cinématique directe 2D (FK) seulement ; "
                  "pas d'IK ni de limites articulaires"]
        origin = (70.0, H - 30.0)
        start = fk_2d(anim["bone_lengths_px"], anim["angles_deg"],
                      origin=(0.0, 0.0))
        final = fk_2d(anim["bone_lengths_px"],
                      anim["angles_end_deg"], origin=(0.0, 0.0))

        def screen(pts):
            return [[round(origin[0] + x, 2),
                     round(origin[1] + y, 2)] for x, y in pts]

        extra["joints_start_px"] = screen(start)
        extra["joints_final_px"] = screen(final)
        extra["end_effector_start_px"] = screen(start)[-1]
        extra["end_effector_final_px"] = screen(final)[-1]
        for k in range(n):
            t = ts(k)
            angles = [a + t * (b - a) for a, b in zip(
                anim["angles_deg"], anim["angles_end_deg"])]
            joints = screen(fk_2d(anim["bone_lengths_px"], angles,
                                  origin=(0.0, 0.0)))
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 20, W, H], fill=(30, 41, 59, 255))
            d.line([tuple(p) for p in joints],
                   fill=_rgb(color) + (255,), width=5)
            for x, y in joints:
                d.ellipse([x - 6, y - 6, x + 6, y + 6],
                          fill=(255, 209, 102, 255))
            frames.append(img)
    elif op == "skeleton_3d":
        limits = ["cinématique directe 3D (FK yaw/pitch) avec "
                  "projection orthographique ajustée au cadre ; "
                  "pas d'IK, pas de rendu 3D éclairé"]
        lengths = anim["bone_lengths_px"]
        per_frame = []
        for k in range(n):
            t = ts(k)
            pairs = [[a[0] + t * (b[0] - a[0]),
                      a[1] + t * (b[1] - a[1])]
                     for a, b in zip(anim["yaw_pitch_deg"],
                                     anim["yaw_pitch_end_deg"])]
            per_frame.append(fk_3d(lengths, pairs))

        def project(p):
            x, y, z = p
            return (x - 0.45 * z, -(y) + 0.25 * z)

        projected = [[project(p) for p in joints]
                     for joints in per_frame]
        all_pts = [p for frame_pts in projected for p in frame_pts]
        minx = min(p[0] for p in all_pts)
        maxx = max(p[0] for p in all_pts)
        miny = min(p[1] for p in all_pts)
        maxy = max(p[1] for p in all_pts)
        scale = min((W - 40) / max(1.0, maxx - minx),
                    (H - 40) / max(1.0, maxy - miny))

        def fit(p):
            return [round(20 + (p[0] - minx) * scale, 2),
                    round(20 + (p[1] - miny) * scale, 2)]

        extra["joints3d_final"] = [
            [round(c, 3) for c in p] for p in per_frame[-1]]
        extra["joints_projected_final_px"] = [
            fit(p) for p in projected[-1]]
        extra["projection"] = "orthographique ajustée au cadre"
        for k in range(n):
            joints = [fit(p) for p in projected[k]]
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 20, W, H], fill=(30, 41, 59, 255))
            d.line([tuple(p) for p in joints],
                   fill=_rgb(color) + (255,), width=5)
            for x, y in joints:
                d.ellipse([x - 6, y - 6, x + 6, y + 6],
                          fill=(255, 209, 102, 255))
            frames.append(img)
    elif op == "path_follow":
        limits = ["suivi de polyligne par longueur d'arc avec "
                  "easing ; pas d'orientation automatique ni de "
                  "courbe de Bézier dans cette opération"]
        pts = [(p[0] * W, p[1] * H) for p in anim["points"]]
        total = sum(math.dist(pts[i], pts[i + 1])
                    for i in range(len(pts) - 1))
        positions = path_samples(pts, n, anim["easing"])
        extra["path_length_px"] = round(total, 2)
        extra["positions_px"] = [[round(x, 2), round(y, 2)]
                                 for x, y in positions]
        extra["arc_distance_per_frame_px"] = [
            round(ease(ts(k), anim["easing"]) * total, 2)
            for k in range(n)]
        for k, (x, y) in enumerate(positions):
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.line(pts, fill=(100, 116, 139, 255), width=2)
            if k:
                d.line([tuple(p) for p in positions[:k + 1]],
                       fill=_rgb(color) + (255,), width=3)
            _ball(d, x, y, 12, color)
            frames.append(img)
    elif op == "text_stagger":
        limits = ["animation par texte caractère par caractère "
                  "(opacité, décalage vertical, échelle mesurés "
                  "par caractère) ; complète animate_letters "
                  "(413) par la table de mesures par caractère"]
        text = anim["text"]
        size = 40
        try:
            font = Image.new("RGBA", (4, 4))
            from PIL import ImageDraw as _ID, ImageFont
            try:
                pil_font = ImageFont.load_default(size=size)
            except TypeError:
                pil_font = ImageFont.load_default()
            probe = _ID.Draw(font)
            widths = []
            for ch in text:
                box = probe.textbbox((0, 0), ch, font=pil_font)
                widths.append(box[2] - box[0] + 4)
        except Exception:
            pil_font = None
            widths = [size * 0.6] * len(text)
        def _chars(t):
            return [{"char": c["char"], "opacity": c["opacity"],
                     "y_offset_px": c["y_offset"]}
                    for c in text_stagger(text, t,
                                          anim["stagger"],
                                          anim["easing"])]

        extra["chars_mid"] = _chars(0.5)
        extra["chars_final"] = _chars(1.0)
        visible = []
        for k in range(n):
            t = ts(k)
            chars = text_stagger(text, t, anim["stagger"],
                                 anim["easing"])
            visible.append(sum(1 for c in chars
                               if c["opacity"] > 0))
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.line([(20, H - 35), (W - 20, H - 35)],
                   fill=(100, 116, 139, 255), width=2)
            x = (W - sum(widths)) / 2
            for c, wch in zip(chars, widths):
                if c["opacity"] > 0:
                    glyph = Image.new("RGBA", (int(wch) + 4,
                                               size + 12),
                                      (0, 0, 0, 0))
                    gd = ImageDraw.Draw(glyph)
                    gd.text((2, 2), c["char"], font=pil_font,
                            fill=_rgb(color) + (255,))
                    alpha = glyph.getchannel("A").point(
                        lambda v, o=c["opacity"]: int(v * o))
                    glyph.putalpha(alpha)
                    img.alpha_composite(
                        glyph,
                        (int(x), int(H / 2 - size / 2
                                     + c["y_offset"] * 1.5)))
                x += wch
            frames.append(img)
        extra["visible_chars_per_frame"] = visible

    out_dir = Path(root) / ".yourcut-anim" / clip["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    proof_frames = []
    for i, img in enumerate(frames):
        name = f"frame-{i:02d}.png"
        path = out_dir / name
        img.convert("RGB").save(path, format="PNG")
        proof_frames.append({
            "file": f".yourcut-anim/{clip['id']}/{name}",
            "sha256": hashlib.sha256(
                path.read_bytes()).hexdigest(),
            **_measure(img, anim["bg"])})
    return {"feature_id": WAVE3_FEATURES[op], "operation": op,
            "algorithm": algorithm, "ml": False, "limits": limits,
            "frames": proof_frames, **extra}
