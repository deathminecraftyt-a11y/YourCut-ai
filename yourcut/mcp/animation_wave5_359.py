"""Lot wave5 animation359 (2026-12-27) — IDs matrice 359-364,
aucun nouvel outil (plafond 167).

Branchement : ``params.anim.operation`` sur ``yourcut.clip_create``
/ ``clip_update`` existants (dispatch ``anim_text``). PNG rendus
sous ``<racine>/.yourcut-anim/<clip>/``, mesurés (sha256, pixels
non-fond, luminance/centroïdes/valeurs), preuve persistée dans
``clip.params.anim_proof``.

359 lumière : source ponctuelle 2D à chute radiale déplacée,
intensité interpolée, luminance moyenne + centroïde clair mesurés
(pas d'ombres portées, pas d'éclairage 3D).
360 profondeur : perspective 2.5D scale=f/(f+z) + parallaxe de
couches (déplacement ∝ f/(f+z)), ordre du peintre ; pas de
géométrie 3D ni de tampon de profondeur.
361 procédurale / 362 expressions / 363 scripts / 364 particules :
réutilise la logique pure catalogue ``agent_042`` (procedural_value,
eval_expression AST whitelist sans eval/exec, DSL déclaratif,
apply_gravity ; particules intégrées ici avec durée de vie
par particule déterministe). Garde supplémentaire ici : AST borné (≤60
nœuds, exposant constant ≤4, aucun nœud hors liste), évaluation
d'essai sur la plage de temps, valeurs finies bornées — refus
typé avant approbation. Aucun code arbitraire exécuté.
"""
from __future__ import annotations

import ast
import hashlib
import math
from pathlib import Path
from typing import Any

from yourcut.catalogue.agent_042.animation import (
    apply_gravity, eval_expression, procedural_value,
    run_animation_script)

__all__ = ["WAVE5_FEATURES", "Wave5AnimError",
           "normalize_wave5", "render_wave5"]

WAVE5_FEATURES = {
    "light_animation": 359, "depth_animation": 360,
    "procedural_animation": 361, "expression_animation": 362,
    "script_animation": 363, "particles_animation": 364,
}
_KEYS = {
    "light_animation": {"from_x", "to_x", "y", "intensity_from",
                        "intensity_to", "radius_px", "light_color"},
    "depth_animation": {"depth_from", "depth_to", "focal_px",
                        "camera_dx_px", "layers"},
    "procedural_animation": {"kind", "seed", "amplitude_px",
                             "frequency", "duration_s"},
    "expression_animation": {"expression", "property",
                             "duration_s"},
    "script_animation": {"steps", "duration_s"},
    "particles_animation": {"count", "seed", "gravity_px_s2",
                            "spread_px_s", "life_s",
                            "duration_s"},
}
_COMMON = {"operation", "text", "color", "bg", "frames",
           "width", "height", "font_id"}
_PROPS = ("x_px", "y_px", "scale", "opacity")
_PROP_BOUNDS = {"x_px": (-320, 320), "y_px": (-180, 180),
                "scale": (0.05, 4), "opacity": (0, 1)}
_FUNCS = {"sin", "cos", "tan", "abs", "min", "max", "sqrt",
          "floor", "ceil", "clamp", "lerp"}
_VARS = {"time", "frame", "pi", "tau", "e"}


class Wave5AnimError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(msg: str) -> Wave5AnimError:
    return Wave5AnimError("invalid_argument",
                          f"params.anim : {msg}")


def _num(v, champ, mini, maxi, default):
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not mini <= v <= maxi:
        raise _bad(f"{champ} hors [{mini}, {maxi}]")
    return float(v)


def _int(v, champ, mini, maxi, default):
    return int(_num(v, champ, mini, maxi, default))


def _check_expression(expr, champ="expression"):
    """AST borné avant toute évaluation (anti-DoS 9**9**9)."""
    if not isinstance(expr, str) or not 1 <= len(expr) <= 200:
        raise _bad(f"{champ} : chaîne 1..200 caractères")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise _bad(f"{champ} : syntaxe invalide") from None
    nodes = list(ast.walk(tree))
    if len(nodes) > 60:
        raise _bad(f"{champ} : trop complexe (>60 nœuds)")
    for node in nodes:
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) \
                    or node.func.id not in _FUNCS \
                    or node.keywords or len(node.args) > 3:
                raise _bad(f"{champ} : fonction non autorisée")
        elif isinstance(node, ast.Name):
            if node.id not in _VARS and node.id not in _FUNCS:
                raise _bad(f"{champ} : variable inconnue "
                           f"{node.id}")
        elif isinstance(node, ast.BinOp) \
                and isinstance(node.op, ast.Pow):
            exp = node.right
            if isinstance(exp, ast.UnaryOp):
                exp = exp.operand
            if not isinstance(exp, ast.Constant) \
                    or not isinstance(exp.value, (int, float)) \
                    or abs(exp.value) > 4:
                raise _bad(f"{champ} : exposant constant "
                           "borné [-4, 4] seulement")
        elif isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)) \
                    or isinstance(node.value, bool) \
                    or abs(node.value) > 1e6:
                raise _bad(f"{champ} : constante hors bornes")
        elif not isinstance(node, (ast.Expression, ast.BinOp,
                                   ast.UnaryOp, ast.Load,
                                   ast.Add, ast.Sub, ast.Mult,
                                   ast.Div, ast.Mod, ast.Pow,
                                   ast.USub, ast.UAdd)):
            raise _bad(f"{champ} : nœud "
                       f"{type(node).__name__} interdit")
    return expr


def _eval_bounded(expr, t, champ="expression"):
    try:
        v = eval_expression(expr, {"time": t, "frame": t * 30})
    except Exception as exc:
        raise _bad(f"{champ} : évaluation refusée ({exc})") \
            from None
    if not math.isfinite(v) or abs(v) > 1e5:
        raise _bad(f"{champ} : valeur non finie ou trop grande")
    return float(v)


def _check_property_values(prop, values):
    lo, hi = _PROP_BOUNDS[prop]
    for v in values:
        if not lo <= v <= hi:
            raise _bad(f"{prop} : valeur {round(v, 3)} hors "
                       f"[{lo}, {hi}] sur la plage")


def _sample_times(duration_s, value, out):
    """21 points uniformes + temps d'image exacts du rendu.

    Sans les temps d'image, un pic étroit entre deux échantillons
    (ex. 0.001/(1e-6+(time-3/11)**2)) passait la normalisation
    puis produisait une valeur hors bornes à l'image rendue.
    """
    try:
        n = int(out.get("frames", value.get("frames", 5)))
    except (TypeError, ValueError):
        n = 5
    n = max(1, min(12, n))
    times = {duration_s * i / 20 for i in range(21)}
    times.update(duration_s * (k / (n - 1) if n > 1 else 1.0)
                 for k in range(n))
    return sorted(times)


def normalize_wave5(value: dict, out: dict) -> dict:
    op = value["operation"]
    unknown = sorted(set(value) - _COMMON - _KEYS[op])
    if unknown:
        raise _bad(f"{op} : paramètre(s) non autorisé(s) "
                   + ", ".join(unknown))
    if "frames" not in value:
        out["frames"] = 5
    a = value
    if op == "light_animation":
        out["from_x"] = _num(a.get("from_x"), "from_x", 0, 1, 0.2)
        out["to_x"] = _num(a.get("to_x"), "to_x", 0, 1, 0.8)
        out["y"] = _num(a.get("y"), "y", 0, 1, 0.5)
        out["intensity_from"] = _num(
            a.get("intensity_from"), "intensity_from", 0, 1, 0.3)
        out["intensity_to"] = _num(
            a.get("intensity_to"), "intensity_to", 0, 1, 1.0)
        out["radius_px"] = _num(a.get("radius_px"), "radius_px",
                                10, 320, 90)
        lc = a.get("light_color", "#ffd166")
        if not isinstance(lc, str) or len(lc) != 7 \
                or lc[0] != "#" or any(
                    c not in "0123456789abcdefABCDEF"
                    for c in lc[1:]):
            raise _bad("light_color : #rrggbb requis")
        out["light_color"] = lc.lower()
        if out["from_x"] == out["to_x"] and \
                out["intensity_from"] == out["intensity_to"]:
            raise _bad("light_animation : ni déplacement ni "
                       "changement d'intensité")
    elif op == "depth_animation":
        out["depth_from"] = _num(a.get("depth_from"),
                                 "depth_from", 0, 1000, 0)
        out["depth_to"] = _num(a.get("depth_to"), "depth_to",
                               0, 1000, 300)
        out["focal_px"] = _num(a.get("focal_px"), "focal_px",
                               20, 1000, 200)
        out["camera_dx_px"] = _num(a.get("camera_dx_px"),
                                   "camera_dx_px", -200, 200, 60)
        out["layers"] = _int(a.get("layers"), "layers", 2, 8, 4)
        if out["depth_from"] == out["depth_to"] \
                and out["camera_dx_px"] == 0:
            raise _bad("depth_animation : profondeur et caméra "
                       "fixes, aucune animation")
    elif op == "procedural_animation":
        kind = a.get("kind", "sine")
        if kind not in ("sine", "noise", "bounce", "pulse"):
            raise _bad("kind : sine|noise|bounce|pulse")
        out["kind"] = kind
        out["seed"] = _int(a.get("seed"), "seed", 0, 999999, 0)
        out["amplitude_px"] = _num(a.get("amplitude_px"),
                                   "amplitude_px", 1, 160, 40)
        out["frequency"] = _num(a.get("frequency"), "frequency",
                                0.05, 10, 1)
        out["duration_s"] = _num(a.get("duration_s"),
                                 "duration_s", 0.1, 10, 1)
    elif op == "expression_animation":
        out["expression"] = _check_expression(
            a.get("expression", "40*sin(2*pi*time)"))
        prop = a.get("property", "y_px")
        if prop not in _PROPS:
            raise _bad(f"property : {'|'.join(_PROPS)}")
        out["property"] = prop
        out["duration_s"] = _num(a.get("duration_s"),
                                 "duration_s", 0.1, 10, 1)
        samples = [_eval_bounded(out["expression"], t)
                   for t in _sample_times(out["duration_s"],
                                          value, out)]
        _check_property_values(prop, samples)
    elif op == "script_animation":
        steps = a.get("steps")
        if steps is None:
            steps = [{"property": "x_px",
                      "expression": "-60+120*time"},
                     {"property": "y_px",
                      "expression": "30*sin(2*pi*time)"}]
        if not isinstance(steps, list) \
                or not 1 <= len(steps) <= 4:
            raise _bad("steps : 1..4 étapes déclaratives")
        out["duration_s"] = _num(a.get("duration_s"),
                                 "duration_s", 0.1, 10, 1)
        norm, seen = [], set()
        for s in steps:
            if not isinstance(s, dict) \
                    or set(s) - {"property", "expression"}:
                raise _bad("steps[] : clés property/expression "
                           "seulement (DSL déclaratif)")
            prop = s.get("property")
            if prop not in _PROPS or prop in seen:
                raise _bad(f"steps[].property : "
                           f"{'|'.join(_PROPS)}, sans doublon")
            seen.add(prop)
            expr = _check_expression(s.get("expression"),
                                     "steps[].expression")
            samples = [_eval_bounded(
                expr, t, "steps[].expression")
                for t in _sample_times(out["duration_s"],
                                       value, out)]
            _check_property_values(prop, samples)
            norm.append({"property": prop, "expression": expr})
        out["steps"] = norm
    elif op == "particles_animation":
        out["count"] = _int(a.get("count"), "count", 1, 500, 120)
        out["seed"] = _int(a.get("seed"), "seed", 0, 999999, 0)
        out["gravity_px_s2"] = _num(a.get("gravity_px_s2"),
                                    "gravity_px_s2", -2000, 2000,
                                    500)
        out["spread_px_s"] = _num(a.get("spread_px_s"),
                                  "spread_px_s", 0, 400, 90)
        out["life_s"] = _num(a.get("life_s"), "life_s",
                             0.05, 10, 0.5)
        out["duration_s"] = _num(a.get("duration_s"),
                                 "duration_s", 0.1, 10, 1)
    return out


def _rgb(hexv: str) -> tuple:
    return tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))


def _measure(img, bg_hex: str) -> dict:
    bg = bytes(_rgb(bg_hex))
    data = img.convert("RGB").tobytes()
    w = img.width
    count = sx = sy = 0
    lum_sum = 0.0
    bright = bx = by = 0
    minx = miny = 10 ** 9
    maxx = maxy = -1
    for i in range(0, len(data), 3):
        r, g, b = data[i], data[i + 1], data[i + 2]
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        lum_sum += lum
        x, y = (i // 3) % w, (i // 3) // w
        if lum > 140:
            bright += 1
            bx += x
            by += y
        if data[i:i + 3] != bg:
            count += 1
            sx += x
            sy += y
            minx, maxx = min(minx, x), max(maxx, x)
            miny, maxy = min(miny, y), max(maxy, y)
    total = w * img.height
    return {"non_bg_px": count,
            "bbox": ([minx, miny, maxx, maxy] if count else None),
            "centroid": ([round(sx / count, 2),
                          round(sy / count, 2)] if count else None),
            "mean_luminance": round(lum_sum / total, 3),
            "bright_centroid": (
                [round(bx / bright, 2), round(by / bright, 2)]
                if bright else None)}


def render_wave5(root: Path, clip: dict, project: dict) -> dict:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise Wave5AnimError(
            "render_unavailable",
            "Rendu animation 359-364 indisponible : Pillow non "
            "installé côté serveur.") from None
    anim = clip["params"]["anim"]
    op = anim["operation"]
    W, H, n = anim["width"], anim["height"], anim["frames"]
    color, bg = _rgb(anim["color"]), _rgb(anim["bg"])
    frames: list = []
    extra: dict[str, Any] = {}
    algorithm = ("moteur local déterministe (catalogue agent_042 "
                 "pour 361-364), aucun ML")
    limits: list[str] = []

    def ts(i):
        return i / (n - 1) if n > 1 else 1.0

    def canvas():
        return Image.new("RGBA", (W, H), bg + (255,))

    def ball(d, x, y, r, fill=None, alpha=255):
        d.ellipse([x - r, y - r, x + r, y + r],
                  fill=(fill or color) + (alpha,))

    if op == "light_animation":
        limits = ["source ponctuelle 2D à chute radiale sur "
                  "scène plane ; pas d'ombres portées, pas "
                  "d'éclairage 3D ni de matériaux"]
        lc = _rgb(anim["light_color"])
        positions, intensities = [], []
        for k in range(n):
            t = ts(k)
            lx = (anim["from_x"] + t * (anim["to_x"]
                  - anim["from_x"])) * W
            ly = anim["y"] * H
            inten = anim["intensity_from"] + t * (
                anim["intensity_to"] - anim["intensity_from"])
            positions.append([round(lx, 2), round(ly, 2)])
            intensities.append(round(inten, 4))
            img = canvas()
            px = img.load()
            rad = anim["radius_px"]
            for yy in range(H):
                for xx in range(W):
                    dist = math.hypot(xx - lx, yy - ly)
                    fall = max(0.0, 1.0 - dist / rad) ** 2
                    add = inten * fall
                    px[xx, yy] = tuple(
                        min(255, int(bg[c] + add * lc[c]))
                        for c in range(3)) + (255,)
            d = ImageDraw.Draw(img)
            d.rectangle([W * 0.35, H * 0.55, W * 0.65, H * 0.9],
                        fill=(30, 41, 59, 255))
            ball(d, lx, ly, 6, fill=lc)
            frames.append(img)
        extra["light_positions_px"] = positions
        extra["intensity_per_frame"] = intensities
    elif op == "depth_animation":
        limits = ["profondeur 2.5D : échelle perspective "
                  "f/(f+z) et parallaxe de couches, ordre du "
                  "peintre ; pas de géométrie 3D, pas de "
                  "tampon de profondeur, pas d'occultation "
                  "réelle"]
        f = anim["focal_px"]
        layer_z = [i * 150.0 for i in range(anim["layers"])]
        layer_shift = [round(anim["camera_dx_px"] * f / (f + z), 3)
                       for z in layer_z]
        extra["layer_depths"] = layer_z
        extra["layer_shift_px"] = layer_shift
        scales, radii = [], []
        palette = [(71, 85, 105), (100, 116, 139),
                   (148, 163, 184), (203, 213, 225),
                   (226, 232, 240), (241, 245, 249),
                   (248, 250, 252), (255, 255, 255)]
        for k in range(n):
            t = ts(k)
            z = anim["depth_from"] + t * (anim["depth_to"]
                                          - anim["depth_from"])
            scale = f / (f + z)
            scales.append(round(scale, 4))
            radii.append(round(36 * scale, 3))
            img = canvas()
            d = ImageDraw.Draw(img)
            for i, lz in reversed(list(enumerate(layer_z))):
                shift = anim["camera_dx_px"] * t * f / (f + lz)
                y0 = H * (0.25 + 0.13 * i)
                d.rectangle([20 + shift, y0, W - 20 + shift,
                             y0 + 14],
                            fill=palette[i % len(palette)]
                            + (255,))
            ball(d, W / 2, H / 2, max(2.0, 36 * scale))
            frames.append(img)
        extra["subject_scale_per_frame"] = scales
        extra["subject_radius_px_per_frame"] = radii
        extra["depth_per_frame"] = [
            round(anim["depth_from"] + ts(k)
                  * (anim["depth_to"] - anim["depth_from"]), 3)
            for k in range(n)]
    elif op == "procedural_animation":
        limits = ["fonction procédurale 1D (sinus/bruit de "
                  "valeur déterministe/rebond/impulsion) "
                  "appliquée à la position verticale ; pas de "
                  "génération de contenu"]
        values = []
        for k in range(n):
            t = ts(k) * anim["duration_s"]
            v = procedural_value(anim["kind"], t,
                                 seed=anim["seed"],
                                 amplitude=anim["amplitude_px"],
                                 frequency=anim["frequency"])
            values.append(round(float(v), 4))
            img = canvas()
            d = ImageDraw.Draw(img)
            d.line([(20, H / 2), (W - 20, H / 2)],
                   fill=(100, 116, 139, 255), width=2)
            x = 30 + ts(k) * (W - 60)
            ball(d, x, H / 2 - v, 12)
            frames.append(img)
        extra["values_px"] = values
        extra["kind"] = anim["kind"]
        extra["seed"] = anim["seed"]
    elif op in ("expression_animation", "script_animation"):
        limits = ["expressions AST whitelist sans eval/exec, "
                  "DSL déclaratif borné ; aucun code arbitraire, "
                  "aucun accès fichier/réseau"]
        if op == "expression_animation":
            steps = [{"property": anim["property"],
                      "expression": anim["expression"]}]
        else:
            steps = anim["steps"]
        times = [ts(k) * anim["duration_s"] for k in range(n)]
        script_frames = run_animation_script(steps, times)
        for fr in script_frames:  # défense : bornes au rendu aussi
            for prop in _PROPS:
                if prop in fr:
                    _check_property_values(prop, [fr[prop]])
        rounded = [{k2: (round(v, 4) if isinstance(v, float)
                         else v)
                    for k2, v in fr.items()}
                   for fr in script_frames]
        extra["script_frames"] = rounded
        if op == "expression_animation":
            extra["values"] = [fr[anim["property"]]
                               for fr in rounded]
            extra["expression"] = anim["expression"]
            extra["property"] = anim["property"]
        for fr in script_frames:
            img = canvas()
            d = ImageDraw.Draw(img)
            d.line([(20, H / 2), (W - 20, H / 2)],
                   fill=(100, 116, 139, 255), width=2)
            x = W / 2 + fr.get("x_px", 0)
            y = H / 2 - fr.get("y_px", 0)
            r = 14 * fr.get("scale", 1)
            ball(d, x, y, max(2.0, r),
                 alpha=int(255 * fr.get("opacity", 1)))
            frames.append(img)
    elif op == "particles_animation":
        limits = ["particules ponctuelles balistiques (gravité, "
                  "dispersion, durée de vie) ; pas de collision "
                  "entre particules, pas de fluide, pas de "
                  "rendu volumétrique"]
        steps_total = max(1, int(anim["duration_s"] * 60))
        dt = anim["duration_s"] / steps_total
        # y vers le haut, gravité négative = chute (apply_gravity
        # agent_042) ; durée de vie par particule déterministe
        # (0,5..1,5 x life_s) : mort progressive mesurée.
        import random as _random
        rng = _random.Random(anim["seed"])
        parts = [{
            "p": (0.0, 0.0),
            "v": (rng.uniform(-anim["spread_px_s"],
                              anim["spread_px_s"]),
                  rng.uniform(0, anim["spread_px_s"])),
            "age": 0.0,
            "life": anim["life_s"] * rng.uniform(0.5, 1.5),
        } for _ in range(anim["count"])]
        sim = [{"positions": [q["p"] for q in parts]}]
        for _step in range(steps_total):
            alive_parts = []
            for q in parts:
                q["age"] += dt
                if q["age"] >= q["life"]:
                    continue
                q["v"] = apply_gravity(
                    q["v"], -anim["gravity_px_s2"], dt)
                q["p"] = (q["p"][0] + q["v"][0] * dt,
                          q["p"][1] + q["v"][1] * dt)
                alive_parts.append(q)
            parts = alive_parts
            sim.append({"positions": [q["p"] for q in parts]})
        idx = [round(i * (len(sim) - 1) / (n - 1))
               if n > 1 else len(sim) - 1 for i in range(n)]
        alive, centroids = [], []
        for k, si in enumerate(idx):
            positions = sim[si]["positions"]
            alive.append(len(positions))
            img = canvas()
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 16, W, H], fill=(30, 41, 59, 255))
            pts = [(W / 2 + px, H * 0.35 - py)
                   for px, py in positions]
            if pts:
                centroids.append([
                    round(sum(p[0] for p in pts) / len(pts), 2),
                    round(sum(p[1] for p in pts) / len(pts), 2)])
            else:
                centroids.append(None)
            for x, y in pts:
                if 0 <= x < W and 0 <= y < H:
                    d.ellipse([x - 2, y - 2, x + 2, y + 2],
                              fill=color + (255,))
            frames.append(img)
        extra["alive_per_frame"] = alive
        extra["centroid_px_per_frame"] = centroids
        extra["steps_simulated"] = steps_total
        extra["seed"] = anim["seed"]
        extra["count"] = anim["count"]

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
    if op == "light_animation":
        extra["mean_luminance_per_frame"] = [
            fr["mean_luminance"] for fr in proof_frames]
    return {"feature_id": WAVE5_FEATURES[op], "operation": op,
            "algorithm": algorithm, "ml": False, "limits": limits,
            "frames": proof_frames, **extra}
