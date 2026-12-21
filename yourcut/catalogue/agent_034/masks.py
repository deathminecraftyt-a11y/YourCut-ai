"""Agent 34 — logique pure masques (stdlib). Aucun shell, asset_id seulement.
Géométrie normalisée [0,1] : rect/cercle/ellipse/polygone/Bézier/main levée.
Le rendu réel reste FilmCraft/EffectCraft (masks.* / layer.addMask), à prouver via MCP.
"""
import math

SHAPES = ("rectangle", "circle", "ellipse", "polygon", "freehand", "bezier")
MODES = ("add", "subtract", "intersect", "lighten", "darken", "difference")

def _pt(p):
    x, y = float(p[0]), float(p[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("point non fini")
    return (x, y)

def validate_mask(shape, params):
    if shape not in SHAPES:
        raise ValueError(f"shape inconnue: {shape}")
    if not isinstance(params, dict):
        raise ValueError("params dict requis")
    feather = float(params.get("feather", 0.0)); opacity = float(params.get("opacity", 1.0))
    expansion = float(params.get("expansion", 0.0)); mode = params.get("mode", "add")
    if not 0 <= feather <= 0.5: raise ValueError("feather hors [0,0.5]")
    if not 0 <= opacity <= 1: raise ValueError("opacity hors [0,1]")
    if not -0.5 <= expansion <= 0.5: raise ValueError("expansion hors [-0.5,0.5]")
    if mode not in MODES: raise ValueError("mode invalide")
    out = {"shape": shape, "feather": feather, "opacity": opacity,
           "expansion": expansion, "mode": mode, "inverted": bool(params.get("inverted", False))}
    if shape == "rectangle":
        x, y, w, h = (float(params[k]) for k in ("x", "y", "width", "height"))
        if w <= 0 or h <= 0: raise ValueError("width/height > 0")
        out.update(x=x, y=y, width=w, height=h, corner_radius=float(params.get("corner_radius", 0.0)))
    elif shape in ("circle", "ellipse"):
        cx, cy = _pt(params["center"]); rx = float(params["radius_x"])
        ry = rx if shape == "circle" else float(params["radius_y"])
        if rx <= 0 or ry <= 0: raise ValueError("rayons > 0")
        out.update(center=[cx, cy], radius_x=rx, radius_y=ry)
    elif shape in ("polygon", "freehand"):
        pts = [_pt(p) for p in params["points"]]
        if len(pts) < 3: raise ValueError(">=3 points")
        if shape == "freehand":
            pts = simplify_freehand(pts, float(params.get("tolerance", 0.002)))
            if len(pts) < 3: raise ValueError("main levée dégénérée après simplification")
        out["points"] = [list(p) for p in pts]
    else:  # bezier: vertices [{anchor, in, out}]
        verts = []
        for v in params["vertices"]:
            verts.append({"anchor": list(_pt(v["anchor"])),
                          "in": list(_pt(v.get("in", v["anchor"]))),
                          "out": list(_pt(v.get("out", v["anchor"])))})
        if len(verts) < 3: raise ValueError(">=3 vertices")
        out["vertices"] = verts
    return out

def _cubic(p0, p1, p2, p3, t):
    u = 1 - t
    return (u**3*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t**3*p3[0],
            u**3*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t**3*p3[1])

def flatten(mask, segments=24):
    """Contour polygonal approché du masque validé."""
    s = mask["shape"]
    if s == "rectangle":
        x, y, w, h = mask["x"], mask["y"], mask["width"], mask["height"]
        return [(x, y), (x+w, y), (x+w, y+h), (x, y+h)]
    if s in ("circle", "ellipse"):
        cx, cy = mask["center"]
        return [(cx + mask["radius_x"]*math.cos(2*math.pi*i/segments),
                 cy + mask["radius_y"]*math.sin(2*math.pi*i/segments)) for i in range(segments)]
    if s in ("polygon", "freehand"):
        return [tuple(p) for p in mask["points"]]
    pts, verts = [], mask["vertices"]
    for i, v in enumerate(verts):
        nxt = verts[(i+1) % len(verts)]
        for j in range(segments // 4 or 1):
            pts.append(_cubic(v["anchor"], v["out"], nxt["in"], nxt["anchor"], j/(segments//4 or 1)))
    return pts

def contains(mask, point):
    """Point-dans-masque (expansion ignorée, feather non appliqué : couverture binaire)."""
    x, y = _pt(point); s = mask["shape"]
    if s == "rectangle":
        inside = mask["x"] <= x <= mask["x"]+mask["width"] and mask["y"] <= y <= mask["y"]+mask["height"]
    elif s in ("circle", "ellipse"):
        cx, cy = mask["center"]
        inside = ((x-cx)/mask["radius_x"])**2 + ((y-cy)/mask["radius_y"])**2 <= 1.0
    else:
        poly, inside, n = flatten(mask), False, 0
        n = len(poly); j = n - 1
        for i in range(n):
            xi, yi = poly[i]; xj, yj = poly[j]
            if (yi > y) != (yj > y) and x < (xj-xi)*(y-yi)/(yj-yi) + xi:
                inside = not inside
            j = i
    return (not inside) if mask.get("inverted") else inside

def simplify_freehand(points, tolerance=0.002):
    """Douglas-Peucker itératif : trait main levée -> polygone fermable."""
    pts = [_pt(p) for p in points]
    if len(pts) <= 2 or tolerance <= 0:
        return pts
    keep = [False]*len(pts); keep[0] = keep[-1] = True; stack = [(0, len(pts)-1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]; bx, by = pts[b]; dx, dy = bx-ax, by-ay
        norm = math.hypot(dx, dy) or 1e-12; worst, wi = tolerance, -1
        for i in range(a+1, b):
            d = abs(dy*pts[i][0] - dx*pts[i][1] + bx*ay - by*ax) / norm
            if d > worst: worst, wi = d, i
        if wi >= 0:
            keep[wi] = True; stack += [(a, wi), (wi, b)]
    return [p for p, k in zip(pts, keep) if k]

def plan_mask(asset_id, shape, params):
    if not isinstance(asset_id, str) or not asset_id or "/" in asset_id or "\\" in asset_id:
        raise ValueError("asset_id opaque requis (aucun chemin)")
    return {"asset_id": asset_id, "mask": validate_mask(shape, params),
            "approval_required": True, "engine": "filmcraft_masks_or_effectcraft_layer_addMask",
            "render_proven": False}
