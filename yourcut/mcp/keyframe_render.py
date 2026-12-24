"""Rendu visuel des keyframes scale/rotation/opacity/x/y/mask.

Zone keyframes du rendu local (``yourcut.render_create``) : les
images-clés posées par ``yourcut.keyframe_set`` vivent dans le bundle
sous ``effects[].params.<propriété>.keyframes[]``
(``{ticks, value_milli, interpolation}``, ticks relatifs au début du
clip). Ce module les traduit en filtres FFmpeg réels, appliqués
après les effets statiques du clip, dans l'ordre
zoom -> translation x/y -> rotation -> opacité :

- ``scale`` : ``scale eval=frame`` sur l'expression interpolée,
  ``pad eval=frame`` centré sur un canevas noir borné, ``crop`` au
  format de sortie. scale < 1 = image réduite sur fond noir,
  scale > 1 = zoom centré. Les dimensions sont arrondies au pair
  inférieur (contrainte yuv420p). Le rendu local refuse
  scale > 4 (canevas intermédiaire démesuré) plutôt que de le
  tronquer en silence ; les moteurs Craft gardent la borne 10.
- ``x``/``y`` : translation en fraction de la largeur/hauteur du
  canvas (x>0 = image vers la droite, y>0 = vers le bas), via pad
  statique borné par le max |x|/|y| puis ``crop`` dont x/y sont
  évalués par frame (``pad`` n'a pas accès à ``t``) ; le fond révélé
  est noir, jamais un bord étiré.
- ``rotation`` : ``rotate`` d'angle interpolé (degrés, sens horaire
  positif à l'écran), sortie au format du clip, coins remplis en
  noir.
- ``opacity`` : opacité sur fond noir = gain RGB interpolé, émis en
  commandes ``sendcmd`` par image vers une instance nommée
  ``colorchannelmixer@<instance>`` (exact et rapide ; ``geq`` a été
  mesuré > 40 s pour 1 s en 540x960, écarté). Au-delà de
  ``_MAX_OPACITY_COMMANDS`` images échantillonnées, la valeur est
  échantillonnée toutes les N images (paliers), jamais inventée.

Sémantique d'interpolation (alignée sur
``craft_adapter_operations.sample_curve``) : l'interpolation portée
par un point gouverne le segment qui part de ce point ; ``hold``
tient la valeur, ``linear`` interpole, ``bezier`` sans points de
contrôle dans le modèle = alias legacy de ``ease_in_out``
(smoothstep ``u*u*(3-2u)``) ; ``ease_in`` = ``u*u`` (départ lent),
``ease_out`` = ``1-(1-u)*(1-u)`` (arrivée lente, pose « pop »).
Formules alignées sur ``effect_render._speed_at``. Avant le
premier point et après le dernier, la valeur d'extrémité est tenue.

Une propriété keyframée remplace l'effet statique correspondant
(``scale`` remplace ``zoom``, ``rotation`` remplace ``rotation``) :
scale = 1 signifie aucun zoom, sans le zoom statique d'intensité
hérité. Les autres propriétés keyframables du catalogue
(``intensity``/``gain_db``) sont refusées dès keyframe.set
(core) et explicitement ici pour les bundles legacy
au rendu local plutôt que perdues en silence.

Preuves : ``yourcut.mcp.tests.test_keyframes_render`` (frames
extraites de vrais rendus, pixels mesurés).
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Mapping, Sequence

__all__ = [
    "KeyframeRenderError", "parse_effect_keyframes",
    "sample_keyframes", "sample_color_keyframes", "sample_mask",
    "keyframe_expr", "keyframe_filters",
    "SUPPORTED_PROPERTIES", "MAX_RENDER_SCALE",
]

TICKS_PER_SECOND = 254_016_000_000

SUPPORTED_PROPERTIES = ("scale", "x", "y", "rotation", "opacity",
                        "color", "mask")  # candidates 356 + 357
# Bornes value_milli du bundle (core/bundle.py), par propriété.
_VALUE_MILLI_BOUNDS = {
    "scale": (10, 10_000), "rotation": (-360_000, 360_000),
    "opacity": (0, 1_000), "x": (-2_000, 2_000), "y": (-2_000, 2_000),
}
# Candidate 357 : masque circulaire animé (centre posé par
# l'appelant, pas le centre fixe du 300). Frame bundle
# {ticks, mask_milli, mask_mode, interpolation} ; bornes milli =
# core.operations / core.bundle. Rendu : carte de gain geq à
# résolution réduite (côté long <= 480) remontée en bilinear puis
# blend multiply — le geq plein format a été mesuré > 40 s pour
# 1 s en 540x960 (opacité) ; le feather, déjà doux, absorbe la
# réduction (prouvé au pixel par les tests 357). Extérieur noir en
# add, trou en subtract. Path arbitraire : non branché, refusé à
# la pose (core), jamais ignoré ici.
_MASK_MILLI_BOUNDS = {
    "cx": (0, 1_000), "cy": (0, 1_000), "radius": (1, 750),
    "feather": (0, 500), "opacity": (0, 1_000),
    "expansion": (-250, 250)}
_MASK_FIELDS = tuple(_MASK_MILLI_BOUNDS)
_MASK_MODES = ("add", "subtract")
_MASK_MAX_SIDE = 480
_INTERPOLATIONS = ("linear", "hold", "bezier",
                   "ease_in", "ease_out", "ease_in_out")
MAX_RENDER_SCALE = 4.0
_MAX_POINTS = 64
_MAX_OPACITY_COMMANDS = 900

# Point : (temps clip-local en secondes, valeur, interpolation sortante)
Point = tuple[float, float, str]


class KeyframeRenderError(Exception):
    """Refus typé, converti en JobError par jobs_render."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, message: str) -> KeyframeRenderError:
    return KeyframeRenderError(code, message)


def parse_effect_keyframes(params: Mapping, effect_id: str,
                           clip_duration_ticks: int) -> dict[str, list[Point]]:
    """params d'un effet bundle -> {propriété: points triés}.

    Toute forme illisible ou hors zone refuse le rendu : une
    image-clé ne doit jamais disparaître en silence.
    """
    parsed: dict[str, list[Point]] = {}
    for prop, param in params.items():
        if not isinstance(param, dict) or "keyframes" not in param:
            continue
        if prop not in SUPPORTED_PROPERTIES:
            raise _err(
                "render_not_supported",
                f"Effet {effect_id} : keyframes {prop!r} non rendues "
                f"localement (zone : {', '.join(SUPPORTED_PROPERTIES)})"
                " ; refus plutôt que perte silencieuse.")
        raw = param["keyframes"]
        if not isinstance(raw, list) or not raw \
                or len(raw) > _MAX_POINTS:
            raise _err(
                "invalid_bundle",
                f"Effet {effect_id} : keyframes {prop} liste de "
                f"1 à {_MAX_POINTS} points requise.")
        if prop == "mask":
            parsed[prop] = _parse_mask_keyframes(
                raw, effect_id, clip_duration_ticks)
            continue
        lo, hi = _VALUE_MILLI_BOUNDS.get(prop, (0, 0))
        points: list = []
        seen_ticks: set[int] = set()
        for frame in raw:
            if not isinstance(frame, dict):
                raise _err("invalid_bundle",
                           f"Effet {effect_id} : keyframe {prop} "
                           "objet requis.")
            if "mask_milli" in frame or "mask_mode" in frame:
                raise _err(
                    "invalid_bundle",
                    f"Effet {effect_id} : mask_milli/mask_mode "
                    f"réservés à mask, pas {prop}.")
            ticks = frame.get("ticks")
            value_milli = frame.get("value_milli")
            color_rgb = frame.get("color_rgb")
            interpolation = frame.get("interpolation", "linear")
            if isinstance(ticks, bool) or not isinstance(ticks, int) \
                    or not 0 <= ticks <= clip_duration_ticks:
                raise _err(
                    "invalid_bundle",
                    f"Effet {effect_id} : keyframe {prop} ticks "
                    "hors du clip.")
            if ticks in seen_ticks:
                raise _err(
                    "invalid_bundle",
                    f"Effet {effect_id} : keyframe {prop} dupliquée "
                    f"à {ticks} ticks.")
            seen_ticks.add(ticks)
            if prop == "color":
                if "value_milli" in frame or not (
                        isinstance(color_rgb, list)
                        and len(color_rgb) == 3 and all(
                            isinstance(c, int)
                            and not isinstance(c, bool)
                            and 0 <= c <= 255 for c in color_rgb)):
                    raise _err(
                        "invalid_bundle",
                        f"Effet {effect_id} : keyframe color "
                        "color_rgb [R,G,B] 0..255 requis, "
                        "value_milli interdit.")
            elif isinstance(value_milli, bool) \
                    or not isinstance(value_milli, int) \
                    or not lo <= value_milli <= hi \
                    or "color_rgb" in frame:
                raise _err(
                    "invalid_bundle",
                    f"Effet {effect_id} : keyframe {prop} "
                    f"value_milli hors [{lo}, {hi}].")
            if interpolation not in _INTERPOLATIONS:
                raise _err(
                    "invalid_bundle",
                    f"Effet {effect_id} : keyframe {prop} "
                    f"interpolation {interpolation!r} inconnue.")
            if prop == "color":
                points.append((ticks / TICKS_PER_SECOND,
                               tuple(color_rgb), interpolation))
                continue
            value = value_milli / 1000.0
            if prop == "scale" and value > MAX_RENDER_SCALE:
                raise _err(
                    "render_not_supported",
                    f"Effet {effect_id} : scale keyframé {value:g} "
                    f"> {MAX_RENDER_SCALE:g} non rendu localement "
                    "(canevas intermédiaire démesuré) ; refus "
                    "explicite, pas de troncature silencieuse.")
            points.append((ticks / TICKS_PER_SECOND, value,
                           interpolation))
        points.sort(key=lambda p: p[0])
        parsed[prop] = points
    return parsed


def _parse_mask_keyframes(raw, effect_id, clip_duration_ticks):
    """Frames mask bundle -> [(t_s, valeur dict, interpolation)]."""
    points = []
    seen_ticks: set[int] = set()
    mode = None
    for frame in raw:
        if not isinstance(frame, dict) or "value_milli" in frame:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask objet "
                       "mask_milli requis, value_milli interdit.")
        ticks = frame.get("ticks")
        interpolation = frame.get("interpolation", "ease_in_out")
        if isinstance(ticks, bool) or not isinstance(ticks, int) \
                or not 0 <= ticks <= clip_duration_ticks:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask ticks "
                       "hors du clip.")
        if ticks in seen_ticks:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask "
                       f"dupliquée à {ticks} ticks.")
        seen_ticks.add(ticks)
        if interpolation not in _INTERPOLATIONS:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask "
                       f"interpolation {interpolation!r} inconnue.")
        milli = frame.get("mask_milli")
        if not isinstance(milli, dict) \
                or set(milli) != set(_MASK_FIELDS) or any(
                    isinstance(milli[field], bool)
                    or not isinstance(milli[field], int)
                    or not _MASK_MILLI_BOUNDS[field][0]
                    <= milli[field] <= _MASK_MILLI_BOUNDS[field][1]
                    for field in _MASK_FIELDS) \
                or milli["radius"] + milli["expansion"] <= 10:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask "
                       "mask_milli borné requis.")
        frame_mode = frame.get("mask_mode")
        if frame_mode not in _MASK_MODES:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask "
                       "mask_mode add/subtract requis.")
        if mode is None:
            mode = frame_mode
        elif frame_mode != mode:
            raise _err("invalid_bundle",
                       f"Effet {effect_id} : keyframe mask mode "
                       "constant sur la piste requis.")
        value = {field: milli[field] / 1000 for field in _MASK_FIELDS}
        value["mode"] = frame_mode
        points.append((ticks / TICKS_PER_SECOND, value, interpolation))
    points.sort(key=lambda p: p[0])
    return points


def _ease(kind: str, u: float) -> float:
    if kind == "hold":
        return 0.0
    if kind == "ease_in":
        return u * u
    if kind == "ease_out":
        return 1.0 - (1.0 - u) * (1.0 - u)
    if kind in ("bezier", "ease_in_out"):
        return u * u * (3.0 - 2.0 * u)
    return u


def sample_keyframes(points: Sequence[Point], at_s: float) -> float:
    """Valeur interpolée à ``at_s`` (extrémités tenues)."""
    if at_s <= points[0][0]:
        return points[0][1]
    if at_s >= points[-1][0]:
        return points[-1][1]
    for (ta, va, kind), (tb, vb, _next) in zip(points, points[1:]):
        if ta <= at_s <= tb:
            u = (at_s - ta) / (tb - ta)
            return va + (vb - va) * _ease(kind, u)
    return points[-1][1]  # pragma: no cover


def sample_color_keyframes(points, at_s: float):
    """Couleur interpolée sRGB (floats 0..255), extrémités tenues.

    Même sémantique d'easing que sample_keyframes : le point
    gouverne le segment sortant.
    """
    if at_s <= points[0][0]:
        return tuple(float(c) for c in points[0][1])
    if at_s >= points[-1][0]:
        return tuple(float(c) for c in points[-1][1])
    for (ta, ca, kind), (tb, cb, _n) in zip(points, points[1:]):
        if ta <= at_s <= tb:
            eased = _ease(kind, (at_s - ta) / (tb - ta))
            return tuple(ca[i] + (cb[i] - ca[i]) * eased
                         for i in range(3))
    return tuple(float(c) for c in points[-1][1])  # pragma: no cover


def sample_mask(points, at_s: float) -> dict:
    """Valeur masque interpolée à ``at_s`` (extrémités tenues)."""
    if at_s <= points[0][0]:
        return dict(points[0][1])
    if at_s >= points[-1][0]:
        return dict(points[-1][1])
    for (ta, va, kind), (tb, vb, _next) in zip(points, points[1:]):
        if ta <= at_s <= tb:
            eased = _ease(kind, (at_s - ta) / (tb - ta))
            out = {field: va[field] + (vb[field] - va[field]) * eased
                   for field in _MASK_FIELDS}
            out["mode"] = va["mode"]
            return out
    return dict(points[-1][1])  # pragma: no cover


def _num(value: float) -> str:
    return f"{value:.6f}"


def keyframe_expr(points: Sequence[Point], var: str = "t") -> str:
    """Expression FFmpeg en ``var`` (secondes clip-locales).

    ``t`` pour scale/rotation/crop, ``T`` pour geq (masque).
    """
    if len(points) == 1:
        return _num(points[0][1])
    # De la fin vers le début : if(lt(t,tb), segment, suite).
    expr = _num(points[-1][1])
    for (ta, va, kind), (tb, vb, _next) in reversed(
            list(zip(points, points[1:]))):
        if kind == "hold" or va == vb:
            segment = _num(va)
        else:
            u = f"(({var}-{_num(ta)})/{_num(tb - ta)})"
            eased = {
                "bezier": f"({u}*{u}*(3-2*{u}))",
                "ease_in_out": f"({u}*{u}*(3-2*{u}))",
                "ease_in": f"({u}*{u})",
                "ease_out": f"(1-(1-{u})*(1-{u}))",
            }.get(kind, u)
            segment = f"({_num(va)}+{_num(vb - va)}*{eased})"
        expr = f"if(lt({var},{_num(tb)}),{segment},{expr})"
    # Avant le premier point : valeur d'extrémité tenue (le premier
    # segment extrapolerait sinon).
    if points[0][0] > 0:
        expr = (f"if(lt({var},{_num(points[0][0])}),"
                f"{_num(points[0][1])},{expr})")
    return expr


def _even_ceil(value: float) -> int:
    return max(2, math.ceil(value / 2.0) * 2)


def _mask_filter(points, width: int, height: int,
                 instance: str) -> str:
    """Carte de gain masque réduite + blend multiply (357).

    Élément de chaîne contenant un sous-graphe split/blend : les
    labels sont préfixés par ``instance`` (unique par segment).
    Ordre : après scale/x/y/rotation, avant opacity (le gain
    d'opacité s'applique ensuite à tout le cadre).
    """
    def field_expr(field: str) -> str:
        return keyframe_expr(
            [(t, value[field], kind) for t, value, kind in points],
            var="T")

    cx, cy = field_expr("cx"), field_expr("cy")
    radius, feather = field_expr("radius"), field_expr("feather")
    opacity, expansion = field_expr("opacity"), field_expr("expansion")
    dist = (f"sqrt((X-({cx})*(W-1))*(X-({cx})*(W-1))"
            f"+(Y-({cy})*(H-1))*(Y-({cy})*(H-1)))")
    r_eff = f"(({radius})+({expansion}))*if(lt(W,H),W,H)"
    feather_px = f"max(({feather})*if(lt(W,H),W,H),1)"
    cover = f"clip((({r_eff})-({dist}))/({feather_px})+0.5,0,1)"
    alpha = f"(({opacity})*({cover}))"
    gain = alpha if points[0][1]["mode"] == "add" else f"(1-{alpha})"
    factor = max(1, math.ceil(max(width, height) / _MASK_MAX_SIDE))
    reduced_w = max(2, round(width / factor))
    reduced_h = max(2, round(height / factor))
    return (
        f"split=2[{instance}ma][{instance}mb];"
        f"[{instance}mb]scale={reduced_w}:{reduced_h},format=gray,"
        f"geq=lum='255*({gain})',"
        f"scale={width}:{height}:flags=bilinear,format=rgb24"
        f"[{instance}mm];"
        f"[{instance}ma]format=rgb24[{instance}mf];"
        f"[{instance}mf][{instance}mm]blend=all_mode=multiply")


def keyframe_filters(keyframes: Mapping[str, list[Point]],
                     width: int, height: int, duration_s: float,
                     fps: Fraction, instance: str) -> list[str]:
    """Filtres FFmpeg zoom -> rotation -> opacité pour un segment."""
    chain: list[str] = []
    scale_points = keyframes.get("scale")
    if scale_points:
        expr = keyframe_expr(scale_points)
        max_scale = max(1.0, max(p[1] for p in scale_points))
        canvas_w = _even_ceil(width * max_scale)
        canvas_h = _even_ceil(height * max_scale)
        chain.append(
            f"scale=w='trunc({width}*({expr})/2)*2'"
            f":h='trunc({height}*({expr})/2)*2':eval=frame")
        chain.append(
            f"pad=w={canvas_w}:h={canvas_h}:x='(ow-iw)/2'"
            ":y='(oh-ih)/2':eval=frame:color=black")
        chain.append(f"crop={width}:{height}")
    x_points = keyframes.get("x")
    y_points = keyframes.get("y")
    if x_points or y_points:
        max_x = max((abs(pt[1]) for pt in x_points or []), default=0.0)
        max_y = max((abs(pt[1]) for pt in y_points or []), default=0.0)
        pad_w = _even_ceil(width * (1 + 2 * max_x))
        pad_h = _even_ceil(height * (1 + 2 * max_y))
        x_expr = keyframe_expr(x_points) if x_points else "0"
        y_expr = keyframe_expr(y_points) if y_points else "0"
        chain.append(
            f"pad=w={pad_w}:h={pad_h}:x='(ow-iw)/2'"
            ":y='(oh-ih)/2':color=black")
        # Crop window moves opposite the image offset.
        chain.append(
            f"crop={width}:{height}"
            f":x='trunc((iw-ow)/2-({x_expr})*{width})'"
            f":y='trunc((ih-oh)/2-({y_expr})*{height})'")
    rotation_points = keyframes.get("rotation")
    if rotation_points:
        expr = keyframe_expr(rotation_points)
        chain.append(
            f"rotate=a='({expr})*PI/180':ow={width}:oh={height}"
            ":fillcolor=black")
    # Masque (357) avant opacité/couleur, comme codé par 357
    # (masque avant opacity) ; puis opacité et/ou couleur (356) :
    # UNE seule instance colorchannelmixer, gains multipliés
    # rr=opacity*R/255 etc. (teinte multiplicative : blanc ->
    # couleur, gris -> couleur proportionnelle, noir inchangé).
    # Deux instances = bug d'ordre.
    mask_points = keyframes.get("mask")
    if mask_points:
        chain.append(_mask_filter(mask_points, width, height,
                                  instance))
    opacity_points = keyframes.get("opacity")
    color_points = keyframes.get("color")
    if opacity_points or color_points:
        def gains(at_s: float):
            opacity = sample_keyframes(opacity_points, at_s) \
                if opacity_points else 1.0
            rgb = sample_color_keyframes(color_points, at_s) \
                if color_points else (255.0, 255.0, 255.0)
            return tuple(opacity * c / 255.0 for c in rgb)
        total_frames = max(1, math.ceil(duration_s * float(fps)))
        step = max(1, math.ceil(total_frames / _MAX_OPACITY_COMMANDS))
        commands = []
        for frame_index in range(0, total_frames, step):
            at_s = frame_index / float(fps)
            for channel, gain in zip(("rr", "gg", "bb"), gains(at_s)):
                commands.append(
                    f"{at_s:.4f} colorchannelmixer@{instance} "
                    f"{channel} {gain:.6f}")
        initial = gains(0.0)
        chain.append("sendcmd=c='" + ";".join(commands) + "'")
        chain.append("format=rgb24")
        chain.append(
            f"colorchannelmixer@{instance}=rr={initial[0]:.6f}"
            f":gg={initial[1]:.6f}:bb={initial[2]:.6f}")
    if mask_points and not (opacity_points or color_points): chain.append("format=rgb24")
    return chain
