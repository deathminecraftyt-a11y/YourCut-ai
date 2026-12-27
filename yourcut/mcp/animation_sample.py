"""Échantillonnage d'animation lot wave10 (IDs 356-365, sans 358).

Branché sur l'outil existant ``yourcut.timeline_analyze`` (lecture,
paramètre optionnel ``animation_sample``) : aucun nouvel outil, le
plafond du registre gelé (129/130) et les scopes sont inchangés.

Périmètre honnête : valeurs calculées à plusieurs temps pour une
animation décrite par l'appelant. Couleur (356) et masque (357)
réutilisent l'interpolation du rendu local (``keyframe_render``,
mêmes easings que ``yourcut.keyframe_set`` qui les pose et les rend
pour de vrai). Lumière (359), profondeur (360), procédural (361),
expressions (362), scripts déclaratifs (363), particules (364) et
physique (365) sont échantillonnés ici ; leur pose persistée et leur
rendu pixel restent à brancher (dit dans chaque résultat).

Sécurité : expressions par AST en liste blanche (aucun eval/exec,
aucun accès attribut, puissance et résultat bornés), scripts =
étapes déclaratives {property, expression}, toutes les entrées
bornées et les champs inconnus refusés.
"""
from __future__ import annotations

import ast
import math
import random
import re
from typing import Any, Mapping

from yourcut.core.operations import (
    normalize_keyframe_color, parse_mask_value)
from yourcut.mcp.keyframe_render import (
    sample_color_keyframes, sample_keyframes, sample_mask)

__all__ = ["AnimationSampleError", "validate_animation_sample",
           "sample_animation", "ANIMATION_KINDS"]

ANIMATION_KINDS = ("color", "mask", "light", "depth", "procedural",
                   "expression", "script", "particles", "physics")
_KIND_IDS = {"color": 356, "mask": 357, "light": 359, "depth": 360,
             "procedural": 361, "expression": 362, "script": 363,
             "particles": 364, "physics": 365}
_INTERPOLATIONS = ("linear", "hold", "bezier",
                   "ease_in", "ease_out", "ease_in_out")
_WAVEFORMS = ("sine", "noise", "bounce", "pulse")
_MAX_TIMES = 32
_MAX_TIME_MS = 3_600_000
_PROP_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class AnimationSampleError(ValueError):
    def __init__(self, message: str):
        super().__init__(message)
        self.code = "invalid_argument"
        self.message_fr = message


def _err(message: str) -> AnimationSampleError:
    return AnimationSampleError(message)


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise _err(f"animation_sample.{name} : nombre fini "
                   f"dans [{lo}, {hi}] requis.")
    return float(value)


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise _err(f"animation_sample.{name} : entier "
                   f"dans [{lo}, {hi}] requis.")
    return value


def _round(value: float) -> float:
    return round(float(value), 6)


def _check_keys(obj: Mapping, allowed: set, where: str) -> None:
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise _err(f"animation_sample.{where} : champ(s) inconnu(s) "
                   + ", ".join(unknown))


def _rgb(value: Any, name: str) -> tuple:
    hex_value = normalize_keyframe_color(value)
    if hex_value is None:
        raise _err(f"animation_sample.{name} : couleur #RRGGBB ou "
                   "[R,G,B] entiers 0..255 requise.")
    return tuple(int(hex_value[i:i + 2], 16) for i in (1, 3, 5))


# ---------------------------------------------------------------------------
# Validation (avant tout calcul, refus typés)
# ---------------------------------------------------------------------------

def _validate_keyframes(raw: Any, kind: str) -> list:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 64:
        raise _err("animation_sample.keyframes : liste de 1 à 64 "
                   "images-clés requise pour ce kind.")
    frames, seen = [], set()
    mask_mode = None
    for frame in raw:
        if not isinstance(frame, dict):
            raise _err("animation_sample.keyframes : objets requis.")
        _check_keys(frame, {"at_ms", "value", "interpolation"},
                    "keyframes")
        at_ms = _int(frame.get("at_ms"), "keyframes.at_ms",
                     0, _MAX_TIME_MS)
        if at_ms in seen:
            raise _err(f"animation_sample.keyframes : at_ms dupliqué "
                       f"{at_ms}.")
        seen.add(at_ms)
        interpolation = frame.get("interpolation", "linear")
        if interpolation not in _INTERPOLATIONS:
            raise _err("animation_sample.keyframes.interpolation : "
                       f"une de {_INTERPOLATIONS} requise.")
        if "value" not in frame:
            raise _err("animation_sample.keyframes.value requis.")
        value = frame["value"]
        if kind == "color":
            value = _rgb(value, "keyframes.value")
        elif kind == "mask":
            try:
                value = parse_mask_value(value)
            except ValueError as exc:
                raise _err(f"animation_sample.keyframes.value : "
                           f"{exc}") from None
            if mask_mode is None:
                mask_mode = value["mode"]
            elif value["mode"] != mask_mode:
                raise _err("animation_sample.keyframes : mode masque "
                           "constant sur la piste requis.")
        elif kind == "light":
            if not isinstance(value, dict):
                raise _err("animation_sample.keyframes.value : objet "
                           "lumière requis.")
            _check_keys(value, {"intensity", "color", "cone_deg",
                                "x", "y"}, "keyframes.value")
            value = {
                "intensity": _num(value.get("intensity", 1.0),
                                  "light.intensity", 0, 4),
                "color": _rgb(value.get("color", "#FFFFFF"),
                              "light.color"),
                "cone_deg": _num(value.get("cone_deg", 90),
                                 "light.cone_deg", 1, 180),
                "x": _num(value.get("x", 0.5), "light.x", 0, 1),
                "y": _num(value.get("y", 0.5), "light.y", 0, 1)}
        elif kind == "depth":
            if isinstance(value, dict):
                _check_keys(value, {"z", "focus_z"}, "keyframes.value")
                z, focus = value.get("z"), value.get("focus_z", 0.0)
            else:
                z, focus = value, 0.0
            value = {"z": _num(z, "depth.z", -5, 50),
                     "focus_z": _num(focus, "depth.focus_z", -5, 50)}
        frames.append({"at_ms": at_ms, "value": value,
                       "interpolation": interpolation})
    return sorted(frames, key=lambda f: f["at_ms"])


def _validate_expression(expr: Any, name: str) -> str:
    if not isinstance(expr, str) or not 1 <= len(expr) <= 500:
        raise _err(f"animation_sample.{name} : expression de 1 à "
                   "500 caractères requise.")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise _err(f"animation_sample.{name} : syntaxe invalide.") \
            from None
    if len(list(ast.walk(tree))) > 100:
        raise _err(f"animation_sample.{name} : expression trop "
                   "complexe (100 nœuds max).")
    # Évaluation d'essai à t=0 : refuse dès la validation les
    # variables/fonctions interdites, avant tout échantillonnage.
    _eval_expression(expr, 0.0)
    return expr


def validate_animation_sample(raw: Any) -> dict:
    """Valide complètement ; retourne la description figée."""
    if not isinstance(raw, dict):
        raise _err("animation_sample : objet requis.")
    _check_keys(raw, {"kind", "times_ms", "keyframes", "procedural",
                      "expression", "steps", "particles", "physics"},
                "")
    kind = raw.get("kind")
    if kind not in ANIMATION_KINDS:
        raise _err(f"animation_sample.kind : une de "
                   f"{ANIMATION_KINDS} requise.")
    times = raw.get("times_ms")
    if not isinstance(times, list) or not 1 <= len(times) <= _MAX_TIMES:
        raise _err(f"animation_sample.times_ms : liste de 1 à "
                   f"{_MAX_TIMES} temps requise.")
    times = [_int(t, "times_ms", 0, _MAX_TIME_MS) for t in times]
    clean: dict[str, Any] = {"kind": kind, "times_ms": times}
    if kind in ("color", "mask", "light", "depth"):
        clean["keyframes"] = _validate_keyframes(
            raw.get("keyframes"), kind)
    elif kind == "procedural":
        proc = raw.get("procedural") or {}
        if not isinstance(proc, dict):
            raise _err("animation_sample.procedural : objet requis.")
        _check_keys(proc, {"waveform", "amplitude", "frequency_hz",
                           "seed", "offset"}, "procedural")
        waveform = proc.get("waveform", "sine")
        if waveform not in _WAVEFORMS:
            raise _err(f"animation_sample.procedural.waveform : une "
                       f"de {_WAVEFORMS} requise.")
        clean["procedural"] = {
            "waveform": waveform,
            "amplitude": _num(proc.get("amplitude", 1.0),
                              "procedural.amplitude", -100, 100),
            "frequency_hz": _num(proc.get("frequency_hz", 1.0),
                                 "procedural.frequency_hz", 0, 30),
            "seed": _int(proc.get("seed", 0), "procedural.seed",
                         0, 999999),
            "offset": _num(proc.get("offset", 0.0),
                           "procedural.offset", -100, 100)}
    elif kind == "expression":
        clean["expression"] = _validate_expression(
            raw.get("expression"), "expression")
    elif kind == "script":
        steps = raw.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
            raise _err("animation_sample.steps : liste de 1 à 8 "
                       "étapes déclaratives requise.")
        clean_steps, seen = [], set()
        for step in steps:
            if not isinstance(step, dict):
                raise _err("animation_sample.steps : objets requis.")
            _check_keys(step, {"property", "expression"}, "steps")
            prop = step.get("property")
            if not isinstance(prop, str) or not _PROP_RE.match(prop) \
                    or prop in seen:
                raise _err("animation_sample.steps.property : nom "
                           "simple unique requis.")
            seen.add(prop)
            clean_steps.append({
                "property": prop,
                "expression": _validate_expression(
                    step.get("expression"), "steps.expression")})
        clean["steps"] = clean_steps
    elif kind == "particles":
        part = raw.get("particles") or {}
        if not isinstance(part, dict):
            raise _err("animation_sample.particles : objet requis.")
        _check_keys(part, {"count", "seed", "gravity", "spread",
                           "life_ms", "origin_x", "origin_y"},
                    "particles")
        clean["particles"] = {
            "count": _int(part.get("count", 50), "particles.count",
                          1, 200),
            "seed": _int(part.get("seed", 0), "particles.seed",
                         0, 999999),
            "gravity": _num(part.get("gravity", -9.81),
                            "particles.gravity", -50, 50),
            "spread": _num(part.get("spread", 1.0),
                           "particles.spread", 0, 10),
            "life_ms": _int(part.get("life_ms", 2000),
                            "particles.life_ms", 1, 60000),
            "origin_x": _num(part.get("origin_x", 0.0),
                             "particles.origin_x", -10, 10),
            "origin_y": _num(part.get("origin_y", 0.0),
                             "particles.origin_y", -10, 10)}
    elif kind == "physics":
        phys = raw.get("physics") or {}
        if not isinstance(phys, dict):
            raise _err("animation_sample.physics : objet requis.")
        _check_keys(phys, {"x", "y", "vx", "vy", "gravity",
                           "restitution", "radius", "bounds"},
                    "physics")
        bounds = phys.get("bounds")
        if bounds is not None:
            if not isinstance(bounds, dict):
                raise _err("animation_sample.physics.bounds : objet "
                           "requis.")
            _check_keys(bounds, {"min_x", "min_y", "max_x", "max_y"},
                        "physics.bounds")
            bounds = {k: _num(bounds.get(k), f"physics.bounds.{k}",
                              -100, 100)
                      for k in ("min_x", "min_y", "max_x", "max_y")}
            if bounds["min_x"] >= bounds["max_x"] \
                    or bounds["min_y"] >= bounds["max_y"]:
                raise _err("animation_sample.physics.bounds : min < "
                           "max requis.")
        clean["physics"] = {
            "x": _num(phys.get("x", 0.0), "physics.x", -100, 100),
            "y": _num(phys.get("y", 0.0), "physics.y", -100, 100),
            "vx": _num(phys.get("vx", 0.0), "physics.vx", -100, 100),
            "vy": _num(phys.get("vy", 0.0), "physics.vy", -100, 100),
            "gravity": _num(phys.get("gravity", -9.81),
                            "physics.gravity", -50, 50),
            "restitution": _num(phys.get("restitution", 0.8),
                                "physics.restitution", 0, 1),
            "radius": _num(phys.get("radius", 0.1),
                           "physics.radius", 0, 10),
            "bounds": bounds}
    return clean


# ---------------------------------------------------------------------------
# Expressions (AST liste blanche, aucun eval)
# ---------------------------------------------------------------------------

_FUNCS = {"sin": math.sin, "cos": math.cos, "tan": math.tan,
          "abs": abs, "sqrt": math.sqrt, "floor": math.floor,
          "ceil": math.ceil}
_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
        ast.Mod: lambda a, b: a % b}


def _eval_expression(expr: str, at_s: float) -> float:
    variables = {"time": at_s, "t": at_s, "frame": at_s * 30.0,
                 "pi": math.pi, "tau": math.tau, "e": math.e}
    tree = ast.parse(expr, mode="eval")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) \
                and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in variables:
            return variables[node.id]
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Pow):
                base, exp = ev(node.left), ev(node.right)
                if abs(exp) > 10 or abs(base) > 1000:
                    raise _err("expression : puissance bornée "
                               "(|exposant| <= 10, |base| <= 1000).")
                return base ** exp
            if type(node.op) in _OPS:
                return _OPS[type(node.op)](ev(node.left),
                                           ev(node.right))
        if isinstance(node, ast.UnaryOp) \
                and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = ev(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.Call) \
                and isinstance(node.func, ast.Name) \
                and not node.keywords:
            name = node.func.id
            args = [ev(a) for a in node.args]
            if name in _FUNCS and len(args) == 1:
                return float(_FUNCS[name](args[0]))
            if name in ("min", "max") and 1 <= len(args) <= 8:
                return float(min(args) if name == "min" else max(args))
            if name == "clamp" and len(args) == 3:
                return float(max(args[1], min(args[2], args[0])))
            if name == "lerp" and len(args) == 3:
                return float(args[0] + (args[1] - args[0]) * args[2])
        raise _err("expression : élément interdit (variables time/t/"
                   "frame, fonctions sin/cos/tan/abs/sqrt/floor/"
                   "ceil/min/max/clamp/lerp seulement).")

    try:
        result = float(ev(tree))
    except AnimationSampleError:
        raise
    except (ArithmeticError, ValueError, OverflowError):
        raise _err("expression : calcul impossible à ce temps "
                   "(division par zéro, racine négative…).") from None
    if not math.isfinite(result) or abs(result) > 1e12:
        raise _err("expression : résultat hors bornes.")
    return result


# ---------------------------------------------------------------------------
# Échantillonnage
# ---------------------------------------------------------------------------

def _points(frames: list, field: str | None = None) -> list:
    return [(f["at_ms"] / 1000.0,
             f["value"][field] if field else f["value"],
             f["interpolation"]) for f in frames]


def _sample_keyframed(kind: str, frames: list, at_s: float) -> dict:
    if kind == "color":
        rgb = sample_color_keyframes(_points(frames), at_s)
        return {"rgb": [_round(c) for c in rgb],
                "hex": "#%02X%02X%02X" % tuple(
                    round(c) for c in rgb)}
    if kind == "mask":
        value = sample_mask(_points(frames), at_s)
        return {k: (_round(v) if isinstance(v, float) else v)
                for k, v in value.items()}
    if kind == "light":
        out = {field: _round(sample_keyframes(
            _points(frames, field), at_s))
            for field in ("intensity", "cone_deg", "x", "y")}
        rgb = sample_color_keyframes(_points(frames, "color"), at_s)
        out["rgb"] = [_round(c) for c in rgb]
        out["gain_rgb"] = [_round(out["intensity"] * c / 255.0)
                           for c in rgb]
        return out
    # depth : z>0 = plus loin ; échelle perspective 10/(10+z),
    # flou de profondeur borné selon l'écart au plan de netteté.
    z = sample_keyframes(_points(frames, "z"), at_s)
    focus = sample_keyframes(_points(frames, "focus_z"), at_s)
    return {"z": _round(z), "focus_z": _round(focus),
            "perspective_scale": _round(10.0 / (10.0 + z)),
            "blur_px": _round(min(20.0, abs(z - focus) * 2.0))}


def _procedural_value(proc: Mapping, at_s: float) -> float:
    waveform, amplitude = proc["waveform"], proc["amplitude"]
    frequency = proc["frequency_hz"]
    if waveform == "sine":
        value = amplitude * math.sin(2 * math.pi * frequency * at_s)
    elif waveform == "bounce":
        value = amplitude * abs(math.sin(math.pi * frequency * at_s))
    elif waveform == "pulse":
        value = amplitude * (1.0 if (at_s * frequency) % 1 < 0.5
                             else 0.0)
    else:  # noise : bruit de valeur déterministe, smoothstep
        x = at_s * frequency
        i, frac = math.floor(x), x - math.floor(x)
        u = frac * frac * (3 - 2 * frac)
        def level(k):
            return random.Random(
                proc["seed"] * 1000003 + k).uniform(-1, 1)
        value = amplitude * (level(i) * (1 - u) + level(i + 1) * u)
    return proc["offset"] + value


def _sample_particles(part: Mapping, at_s: float) -> dict:
    rng = random.Random(part["seed"])
    velocities = [(rng.uniform(-part["spread"], part["spread"]),
                   rng.uniform(0, part["spread"]))
                  for _ in range(part["count"])]
    if at_s * 1000 >= part["life_ms"]:
        return {"alive": 0, "positions": []}
    positions = [[
        _round(part["origin_x"] + vx * at_s),
        _round(part["origin_y"] + vy * at_s
               + 0.5 * part["gravity"] * at_s * at_s)]
        for vx, vy in velocities]
    return {"alive": len(positions), "positions": positions}


def _sample_physics(phys: Mapping, times_ms: list) -> dict:
    """Intégration pas fixe 1/240 s, collisions bornées avec rebond."""
    dt = 1.0 / 240.0
    x, y = phys["x"], phys["y"]
    vx, vy = phys["vx"], phys["vy"]
    bounds, radius = phys["bounds"], phys["radius"]
    out, current = {}, 0.0
    for at_ms in sorted(set(times_ms)):
        target = at_ms / 1000.0
        while current < target - 1e-12:
            step = min(dt, target - current)
            vy += phys["gravity"] * step
            x, y = x + vx * step, y + vy * step
            if bounds:
                if x - radius < bounds["min_x"]:
                    x = bounds["min_x"] + radius
                    vx = abs(vx) * phys["restitution"]
                elif x + radius > bounds["max_x"]:
                    x = bounds["max_x"] - radius
                    vx = -abs(vx) * phys["restitution"]
                if y - radius < bounds["min_y"]:
                    y = bounds["min_y"] + radius
                    vy = abs(vy) * phys["restitution"]
                elif y + radius > bounds["max_y"]:
                    y = bounds["max_y"] - radius
                    vy = -abs(vy) * phys["restitution"]
            current += step
        out[at_ms] = {"position": [_round(x), _round(y)],
                      "velocity": [_round(vx), _round(vy)]}
    return out


def sample_animation(clean: Mapping) -> dict:
    kind, times = clean["kind"], clean["times_ms"]
    physics = _sample_physics(clean["physics"], times) \
        if kind == "physics" else {}
    samples = []
    for at_ms in times:
        at_s = at_ms / 1000.0
        if kind in ("color", "mask", "light", "depth"):
            value = _sample_keyframed(kind, clean["keyframes"], at_s)
        elif kind == "procedural":
            value = {"value": _round(
                _procedural_value(clean["procedural"], at_s))}
        elif kind == "expression":
            value = {"value": _round(
                _eval_expression(clean["expression"], at_s))}
        elif kind == "script":
            value = {step["property"]: _round(_eval_expression(
                step["expression"], at_s)) for step in clean["steps"]}
        elif kind == "particles":
            value = _sample_particles(clean["particles"], at_s)
        else:
            value = physics[at_ms]
        samples.append({"at_ms": at_ms, "value": value})
    rendered = kind in ("color", "mask")
    return {
        "kind": kind, "matrice_id": _KIND_IDS[kind],
        "samples": samples,
        "note_fr": (
            "Valeurs échantillonnées aux temps demandés ; couleur et "
            "masque se posent et se rendent aussi pour de vrai via "
            "yourcut.keyframe_set (property=color/mask)."
            if rendered else
            "Valeurs échantillonnées aux temps demandés (analyse) ; "
            "pose persistée et rendu pixel de ce kind pas encore "
            "branchés, rien n'est modifié dans le projet."),
    }
