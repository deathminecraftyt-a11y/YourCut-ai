"""Contrat simulé « masques formes pour IA » — logique pure, aucun rendu.

But : définir ce qu'une IA déclare pour créer un masque de forme
(rectangle arrondi, ellipse/cercle, polygone) et ce qu'elle reçoit en
aperçu AVANT tout branchement moteur (FilmCraft/EffectCraft ont déjà
des masques ; rien ici ne les appelle, ne rend de pixel d'image et
n'expose d'outil MCP — le MCP reste la dernière étape).

Modèle :
- géométrie en coordonnées normalisées du cadre déclaré
  (x, y ∈ [0, 1] = cadre ; débord partiel toléré dans [-0.25, 1.25],
  forme entièrement hors cadre = refus) ;
- feather_px (contour progressif) et expansion_px (dilatation > 0 /
  érosion < 0) en pixels du cadre déclaré, bornés ;
- keyframes DÉCLARÉS : temps strictement croissants dans la durée,
  interpolation « hold » ou « linear » vers le keyframe suivant,
  forme de même nature (et même nombre de sommets) sinon refus ;
- aperçu = grille d'échantillonnage bornée (≤ 64×64) évaluée par
  distance signée analytique (SDF) aux centres de cellules :
  agrégats + niveaux quantifiés 0-9, jamais une image. La couverture
  est une ESTIMATION à la résolution de grille déclarée.

Alpha de référence : d = distance signée (px, négative dedans) ;
feather = 0 → alpha ∈ {0, 1} selon d ≤ expansion ;
feather > 0 → alpha = clamp(0.5 + (expansion - d) / feather, 0, 1).
inverted retourne la couverture avant opacité.

Règles fail-closed : schéma fermé (clé inconnue = refus), aucun
défaut implicite pour les champs requis, NaN/Inf/booléen/chaîne =
refus, polygone auto-intersectant ou d'aire quasi nulle = refus,
toute valeur hors bornes = refus de toute la demande (pas de
clamp silencieux, sauf l'alpha calculé qui est borné par définition).
Voir docs/catalogue/mask-shape-sim.md.
"""

from __future__ import annotations

import math

SCHEMA = "yourcut.mask-shape/1"
PREVIEW_SCHEMA = "yourcut.mask-shape-preview/1"

SHAPE_KINDS = ("rectangle", "ellipse", "polygon")
MODES = ("add", "subtract", "intersect", "difference")
INTERPOLATIONS = ("hold", "linear")

MIN_FRAME = 16
MAX_FRAME = 8192
COORD_MIN = -0.25
COORD_MAX = 1.25
MAX_FEATHER_PX = 512.0
MAX_EXPANSION_PX = 512.0
MAX_POLYGON_POINTS = 64
MIN_POLYGON_AREA = 1e-6  # en unités normalisées²
MAX_KEYFRAMES = 128
MAX_DURATION_S = 3600.0
MAX_GRID = 64
HIST_BINS = 8

_REQUEST_KEYS = {"schema", "frame", "duration_s", "mask", "keyframes",
                 "preview"}
_FRAME_KEYS = {"width", "height"}
_MASK_KEYS = {"shape", "feather_px", "expansion_px", "opacity",
              "inverted", "mode"}
_SHAPE_KEYS = {
    "rectangle": {"kind", "x", "y", "width", "height", "corner_radius_px"},
    "ellipse": {"kind", "cx", "cy", "rx", "ry"},
    "polygon": {"kind", "points"},
}
_KEYFRAME_KEYS = {"time_s", "interpolation", "shape", "feather_px",
                  "expansion_px", "opacity"}
_PREVIEW_KEYS = {"grid_width", "grid_height", "time_s"}


class MaskShapeError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise MaskShapeError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result  # normalise -0.0


def _finite_number(value, code, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse(code, f"{what}: nombre attendu, reçu {type(value).__name__}")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        _refuse(code, f"{what}: valeur non représentable")
    if not math.isfinite(number):
        _refuse("nan_or_inf", f"{what}: NaN/Inf refusé")
    return number


def _bounded(value, low, high, code, what):
    number = _finite_number(value, code, what)
    if number < low or number > high:
        _refuse(code, f"{what}: {number} hors [{low}, {high}]")
    return number


def _check_keys(obj, allowed, what):
    if not isinstance(obj, dict):
        _refuse("invalid_type", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys", f"{what}: clés inconnues {sorted(unknown)}")


def _required(obj, key, what):
    if key not in obj:
        _refuse("missing_field", f"{what}.{key}: champ requis absent")
    return obj[key]


# ---------------------------------------------------------------- formes

def _validate_shape(shape, frame, what="mask.shape"):
    if not isinstance(shape, dict):
        _refuse("invalid_type", f"{what}: objet attendu")
    kind = shape.get("kind")
    if kind not in SHAPE_KINDS:
        _refuse("unknown_shape_kind", f"{what}.kind inconnu: {kind!r}")
    _check_keys(shape, _SHAPE_KEYS[kind], what)
    width_px, height_px = frame
    if kind == "rectangle":
        x = _bounded(_required(shape, "x", what), COORD_MIN, COORD_MAX,
                     "coord_out_of_bounds", f"{what}.x")
        y = _bounded(_required(shape, "y", what), COORD_MIN, COORD_MAX,
                     "coord_out_of_bounds", f"{what}.y")
        w = _bounded(_required(shape, "width", what), 1e-6, 1.5,
                     "size_out_of_bounds", f"{what}.width")
        h = _bounded(_required(shape, "height", what), 1e-6, 1.5,
                     "size_out_of_bounds", f"{what}.height")
        radius = _bounded(shape.get("corner_radius_px", 0.0), 0.0,
                          MAX_FEATHER_PX, "corner_radius_out_of_bounds",
                          f"{what}.corner_radius_px")
        max_radius = min(w * width_px, h * height_px) / 2.0
        if radius > max_radius:
            _refuse("corner_radius_out_of_bounds",
                    f"{what}.corner_radius_px {radius} > {max_radius} "
                    "(moitié du plus petit côté)")
        result = {"kind": kind, "x": x, "y": y, "width": w, "height": h,
                  "corner_radius_px": radius}
        bbox = (x, y, x + w, y + h)
    elif kind == "ellipse":
        cx = _bounded(_required(shape, "cx", what), COORD_MIN, COORD_MAX,
                      "coord_out_of_bounds", f"{what}.cx")
        cy = _bounded(_required(shape, "cy", what), COORD_MIN, COORD_MAX,
                      "coord_out_of_bounds", f"{what}.cy")
        rx = _bounded(_required(shape, "rx", what), 1e-6, 1.0,
                      "size_out_of_bounds", f"{what}.rx")
        ry = _bounded(_required(shape, "ry", what), 1e-6, 1.0,
                      "size_out_of_bounds", f"{what}.ry")
        result = {"kind": kind, "cx": cx, "cy": cy, "rx": rx, "ry": ry,
                  "is_circle": abs(rx * width_px - ry * height_px) < 0.5}
        bbox = (cx - rx, cy - ry, cx + rx, cy + ry)
    else:
        points = _required(shape, "points", what)
        if not isinstance(points, list) or not (
                3 <= len(points) <= MAX_POLYGON_POINTS):
            _refuse("polygon_points_invalid",
                    f"{what}.points: 3..{MAX_POLYGON_POINTS} sommets")
        parsed = []
        for index, point in enumerate(points):
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                _refuse("polygon_points_invalid",
                        f"{what}.points[{index}]: paire [x, y] attendue")
            px = _bounded(point[0], COORD_MIN, COORD_MAX,
                          "coord_out_of_bounds", f"{what}.points[{index}][0]")
            py = _bounded(point[1], COORD_MIN, COORD_MAX,
                          "coord_out_of_bounds", f"{what}.points[{index}][1]")
            parsed.append([px, py])
        for index in range(len(parsed)):
            if parsed[index] == parsed[(index + 1) % len(parsed)]:
                _refuse("polygon_points_invalid",
                        f"{what}.points: sommet dupliqué à l'indice {index}")
        if _polygon_self_intersects(parsed):
            _refuse("polygon_self_intersecting",
                    f"{what}.points: polygone auto-intersectant refusé")
        area = abs(_signed_area(parsed))
        if area < MIN_POLYGON_AREA:
            _refuse("polygon_area_too_small",
                    f"{what}.points: aire {area} < {MIN_POLYGON_AREA}")
        result = {"kind": kind, "points": parsed}
        xs = [p[0] for p in parsed]
        ys = [p[1] for p in parsed]
        bbox = (min(xs), min(ys), max(xs), max(ys))
    if bbox[2] <= 0.0 or bbox[3] <= 0.0 or bbox[0] >= 1.0 or bbox[1] >= 1.0:
        _refuse("shape_outside_frame",
                f"{what}: forme entièrement hors cadre refusée")
    result["bbox"] = [_round(v) for v in bbox]
    return result


def _signed_area(points):
    total = 0.0
    for index in range(len(points)):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % len(points)]
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _segments_cross(a, b, c, d):
    """Intersection franche OU contact (sommet sur arête, colinéaire)."""
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def on_segment(p, q, r):  # q colinéaire à pr : entre p et r ?
        return min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) \
            and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])

    o1, o2, o3, o4 = (orient(a, b, c), orient(a, b, d),
                      orient(c, d, a), orient(c, d, b))
    if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)) \
            and o1 != 0 and o2 != 0 and o3 != 0 and o4 != 0:
        return True
    return (o1 == 0 and on_segment(a, c, b)) \
        or (o2 == 0 and on_segment(a, d, b)) \
        or (o3 == 0 and on_segment(c, a, d)) \
        or (o4 == 0 and on_segment(c, b, d))


def _polygon_self_intersects(points):
    count = len(points)
    for i in range(count):
        a, b = points[i], points[(i + 1) % count]
        for j in range(i + 1, count):
            if j == i + 1 or (i == 0 and j == count - 1):
                continue  # arêtes adjacentes : sommet partagé normal
            c, d = points[j], points[(j + 1) % count]
            if _segments_cross(a, b, c, d):
                return True
    return False


# ------------------------------------------------------------ distance SDF

def _signed_distance_px(shape, frame, px, py):
    """Distance signée en pixels (négative dedans). Ellipse : approx."""
    width_px, height_px = frame
    kind = shape["kind"]
    if kind == "rectangle":
        cx = (shape["x"] + shape["width"] / 2.0) * width_px
        cy = (shape["y"] + shape["height"] / 2.0) * height_px
        hx = shape["width"] * width_px / 2.0
        hy = shape["height"] * height_px / 2.0
        radius = shape["corner_radius_px"]
        qx = abs(px - cx) - (hx - radius)
        qy = abs(py - cy) - (hy - radius)
        outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
        inside = min(max(qx, qy), 0.0)
        return outside + inside - radius
    if kind == "ellipse":
        cx, cy = shape["cx"] * width_px, shape["cy"] * height_px
        rx, ry = shape["rx"] * width_px, shape["ry"] * height_px
        # Approximation de distance (gradient de l'implicite) :
        # exacte sur les axes, approchée ailleurs — documentée comme telle.
        nx, ny = (px - cx) / rx, (py - cy) / ry
        implicit = math.hypot(nx, ny) - 1.0
        grad = math.hypot(nx / rx, ny / ry)
        if grad == 0.0:
            return -min(rx, ry)
        return implicit / grad
    points = [(p[0] * width_px, p[1] * height_px) for p in shape["points"]]
    distance = min(_segment_distance(px, py, points[i],
                                     points[(i + 1) % len(points)])
                   for i in range(len(points)))
    return -distance if _point_in_polygon(px, py, points) else distance


def _segment_distance(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    t = 0.0 if length_sq == 0 else max(
        0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _point_in_polygon(px, py, points):
    inside = False
    count = len(points)
    for i in range(count):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % count]
        if (y1 > py) != (y2 > py):
            x_cross = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_cross:
                inside = not inside
    return inside


# ------------------------------------------------------------------ contrat

def validate_mask(request):
    """Valide et normalise une demande complète, ou refuse (fail-closed)."""
    if not isinstance(request, dict):
        _refuse("invalid_type", "demande: objet attendu")
    _check_keys(request, _REQUEST_KEYS, "demande")
    if request.get("schema") != SCHEMA:
        _refuse("unknown_schema",
                f"schema attendu {SCHEMA!r}, reçu {request.get('schema')!r}")

    frame_obj = _required(request, "frame", "demande")
    _check_keys(frame_obj, _FRAME_KEYS, "frame")
    frame = []
    for key in ("width", "height"):
        value = _required(frame_obj, key, "frame")
        if isinstance(value, bool) or not isinstance(value, int) \
                or not (MIN_FRAME <= value <= MAX_FRAME):
            _refuse("frame_out_of_bounds",
                    f"frame.{key}: entier {MIN_FRAME}..{MAX_FRAME} attendu")
        frame.append(value)
    frame = tuple(frame)

    duration = _bounded(_required(request, "duration_s", "demande"),
                        1e-6, MAX_DURATION_S, "duration_out_of_bounds",
                        "duration_s")

    mask_obj = _required(request, "mask", "demande")
    _check_keys(mask_obj, _MASK_KEYS, "mask")
    shape = _validate_shape(_required(mask_obj, "shape", "mask"), frame)
    feather = _bounded(_required(mask_obj, "feather_px", "mask"), 0.0,
                       MAX_FEATHER_PX, "feather_out_of_bounds",
                       "mask.feather_px")
    expansion = _bounded(_required(mask_obj, "expansion_px", "mask"),
                         -MAX_EXPANSION_PX, MAX_EXPANSION_PX,
                         "expansion_out_of_bounds", "mask.expansion_px")
    opacity = _bounded(_required(mask_obj, "opacity", "mask"), 0.0, 1.0,
                       "opacity_out_of_bounds", "mask.opacity")
    inverted = _required(mask_obj, "inverted", "mask")
    if not isinstance(inverted, bool):
        _refuse("invalid_type", "mask.inverted: booléen strict attendu")
    mode = _required(mask_obj, "mode", "mask")
    if mode not in MODES:
        _refuse("unknown_mode", f"mask.mode inconnu: {mode!r}")

    keyframes = _validate_keyframes(request.get("keyframes", []), frame,
                                    duration, shape)
    return {
        "schema": SCHEMA,
        "frame": {"width": frame[0], "height": frame[1]},
        "duration_s": duration,
        "mask": {"shape": shape, "feather_px": feather,
                 "expansion_px": expansion, "opacity": opacity,
                 "inverted": inverted, "mode": mode},
        "keyframes": keyframes,
    }


def _validate_keyframes(raw, frame, duration, base_shape):
    if not isinstance(raw, list) or len(raw) > MAX_KEYFRAMES:
        _refuse("keyframes_invalid",
                f"keyframes: liste de 0..{MAX_KEYFRAMES} attendue")
    result = []
    previous_time = None
    for index, item in enumerate(raw):
        what = f"keyframes[{index}]"
        _check_keys(item, _KEYFRAME_KEYS, what)
        time_s = _bounded(_required(item, "time_s", what), 0.0, duration,
                          "keyframe_time_out_of_bounds", f"{what}.time_s")
        if previous_time is not None and time_s <= previous_time:
            _refuse("keyframe_times_not_increasing",
                    f"{what}.time_s: temps strictement croissants exigés")
        previous_time = time_s
        interpolation = _required(item, "interpolation", what)
        if interpolation not in INTERPOLATIONS:
            _refuse("unknown_interpolation",
                    f"{what}.interpolation inconnu: {interpolation!r}")
        entry = {"time_s": time_s, "interpolation": interpolation}
        if "shape" in item:
            shape = _validate_shape(item["shape"], frame, f"{what}.shape")
            if shape["kind"] != base_shape["kind"]:
                _refuse("keyframe_shape_kind_mismatch",
                        f"{what}.shape.kind != forme de base "
                        f"({base_shape['kind']}) : morphing refusé")
            if shape["kind"] == "polygon" and len(shape["points"]) \
                    != len(base_shape["points"]):
                _refuse("keyframe_shape_kind_mismatch",
                        f"{what}.shape: même nombre de sommets exigé")
            entry["shape"] = shape
        if "feather_px" in item:
            entry["feather_px"] = _bounded(
                item["feather_px"], 0.0, MAX_FEATHER_PX,
                "feather_out_of_bounds", f"{what}.feather_px")
        if "expansion_px" in item:
            entry["expansion_px"] = _bounded(
                item["expansion_px"], -MAX_EXPANSION_PX, MAX_EXPANSION_PX,
                "expansion_out_of_bounds", f"{what}.expansion_px")
        if "opacity" in item:
            entry["opacity"] = _bounded(
                item["opacity"], 0.0, 1.0, "opacity_out_of_bounds",
                f"{what}.opacity")
        if len(entry) == 2:
            _refuse("keyframe_empty",
                    f"{what}: au moins une propriété animée exigée")
        result.append(entry)
    return result


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_shape(a, b, t):
    kind = a["kind"]
    if kind == "rectangle":
        return {"kind": kind,
                "x": _lerp(a["x"], b["x"], t), "y": _lerp(a["y"], b["y"], t),
                "width": _lerp(a["width"], b["width"], t),
                "height": _lerp(a["height"], b["height"], t),
                "corner_radius_px": _lerp(a["corner_radius_px"],
                                          b["corner_radius_px"], t)}
    if kind == "ellipse":
        return {"kind": kind,
                "cx": _lerp(a["cx"], b["cx"], t),
                "cy": _lerp(a["cy"], b["cy"], t),
                "rx": _lerp(a["rx"], b["rx"], t),
                "ry": _lerp(a["ry"], b["ry"], t)}
    return {"kind": kind,
            "points": [[_lerp(pa[0], pb[0], t), _lerp(pa[1], pb[1], t)]
                       for pa, pb in zip(a["points"], b["points"])]}


def evaluate_at(validated, time_s):
    """État effectif du masque à time_s (keyframes déclarés appliqués).

    Hors plage des keyframes mais dans la durée : maintien de la
    valeur la plus proche, signalé par held=True (jamais extrapolé).
    Propriété absente d'un keyframe : elle garde sa valeur de base /
    du keyframe précédent qui la déclare.
    """
    duration = validated["duration_s"]
    t = _bounded(time_s, 0.0, duration, "time_out_of_bounds", "time_s")
    mask = validated["mask"]
    # Forme « nue » sans bbox/is_circle : ces métadonnées de validation
    # deviendraient périmées après interpolation.
    bare = {k: v for k, v in mask["shape"].items()
            if k not in ("bbox", "is_circle")}
    state = {"shape": bare, "feather_px": mask["feather_px"],
             "expansion_px": mask["expansion_px"],
             "opacity": mask["opacity"]}
    keyframes = validated["keyframes"]
    if not keyframes:
        return {**state, "time_s": t, "held": False,
                "interpolated": False}
    # Valeurs déclarées cumulées jusqu'à chaque keyframe.
    cumulative = []
    current = dict(state)
    for entry in keyframes:
        updates = {k: entry[k] for k in
                   ("feather_px", "expansion_px", "opacity") if k in entry}
        if "shape" in entry:
            updates["shape"] = {k: v for k, v in entry["shape"].items()
                                if k not in ("bbox", "is_circle")}
        current = {**current, **updates}
        cumulative.append(current)
    if t <= keyframes[0]["time_s"]:
        return {**cumulative[0], "time_s": t,
                "held": t < keyframes[0]["time_s"], "interpolated": False}
    if t >= keyframes[-1]["time_s"]:
        return {**cumulative[-1], "time_s": t,
                "held": t > keyframes[-1]["time_s"], "interpolated": False}
    for index in range(len(keyframes) - 1):
        start, end = keyframes[index], keyframes[index + 1]
        if start["time_s"] <= t < end["time_s"]:
            if start["interpolation"] == "hold":
                return {**cumulative[index], "time_s": t, "held": True,
                        "interpolated": False}
            ratio = (t - start["time_s"]) / (end["time_s"] - start["time_s"])
            a, b = cumulative[index], cumulative[index + 1]
            return {
                "shape": _lerp_shape(a["shape"], b["shape"], ratio),
                "feather_px": _lerp(a["feather_px"], b["feather_px"], ratio),
                "expansion_px": _lerp(a["expansion_px"],
                                      b["expansion_px"], ratio),
                "opacity": _lerp(a["opacity"], b["opacity"], ratio),
                "time_s": t, "held": False, "interpolated": True,
            }
    _refuse("time_out_of_bounds", "time_s hors keyframes")  # inatteignable


def preview_mask(request):
    """Aperçu borné : agrégats + grille quantifiée, aucun rendu d'image."""
    validated = validate_mask(request)
    preview_obj = request.get("preview")
    if preview_obj is None:
        _refuse("missing_field", "preview: champ requis pour l'aperçu")
    _check_keys(preview_obj, _PREVIEW_KEYS, "preview")
    grid = []
    for key in ("grid_width", "grid_height"):
        value = _required(preview_obj, key, "preview")
        if isinstance(value, bool) or not isinstance(value, int) \
                or not (1 <= value <= MAX_GRID):
            _refuse("grid_out_of_bounds",
                    f"preview.{key}: entier 1..{MAX_GRID} attendu")
        grid.append(value)
    grid_w, grid_h = grid
    time_s = _required(preview_obj, "time_s", "preview")
    state = evaluate_at(validated, time_s)
    frame = (validated["frame"]["width"], validated["frame"]["height"])
    mask = validated["mask"]
    feather, expansion = state["feather_px"], state["expansion_px"]

    rows = []
    total = 0.0
    full = partial = 0
    weighted_x = weighted_y = 0.0
    histogram = [0] * HIST_BINS
    bbox = None
    for row in range(grid_h):
        ny = (row + 0.5) / grid_h
        line = []
        for col in range(grid_w):
            nx = (col + 0.5) / grid_w
            distance = _signed_distance_px(state["shape"], frame,
                                           nx * frame[0], ny * frame[1])
            if feather == 0.0:
                alpha = 1.0 if distance <= expansion else 0.0
            else:
                alpha = min(1.0, max(0.0, 0.5 + (expansion - distance)
                                     / feather))
            if mask["inverted"]:
                alpha = 1.0 - alpha
            alpha *= state["opacity"]
            total += alpha
            if alpha > 0.99:
                full += 1
            elif alpha > 0.001:
                partial += 1
            weighted_x += alpha * nx
            weighted_y += alpha * ny
            histogram[min(HIST_BINS - 1, int(alpha * HIST_BINS))] += 1
            if alpha > 0.001:
                cell = [col / grid_w, row / grid_h,
                        (col + 1) / grid_w, (row + 1) / grid_h]
                bbox = cell if bbox is None else [
                    min(bbox[0], cell[0]), min(bbox[1], cell[1]),
                    max(bbox[2], cell[2]), max(bbox[3], cell[3])]
            line.append(str(min(9, int(alpha * 10))))
        rows.append("".join(line))
    cells = grid_w * grid_h
    return {
        "schema": PREVIEW_SCHEMA,
        "estimate": True,
        "grid": {"width": grid_w, "height": grid_h},
        "time_s": _round(state["time_s"]),
        "held": state["held"],
        "interpolated": state["interpolated"],
        "mode": mask["mode"],
        "inverted": mask["inverted"],
        "effective": {
            "feather_px": _round(feather),
            "expansion_px": _round(expansion),
            "opacity": _round(state["opacity"]),
        },
        "coverage_mean": _round(total / cells),
        "coverage_full_fraction": _round(full / cells),
        "coverage_partial_fraction": _round(partial / cells),
        "centroid": None if total == 0 else {
            "x": _round(weighted_x / total),
            "y": _round(weighted_y / total)},
        "bbox": None if bbox is None else [_round(v) for v in bbox],
        "alpha_histogram": [_round(c / cells) for c in histogram],
        "grid_levels": rows,
    }
