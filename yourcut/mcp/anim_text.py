"""Lot wave50-31 (2026-12-27) — animation/texte, aucun nouvel outil.

Ids matrice a_creer : 305 suivi de visage, 318 détourage cheveux,
338 animation de vidéos, 339 animation de formes, 340 animation de
logos, 342 animation 2D, 391 annotations, 392 bulles de dialogue,
395 textes 3D, 397 import de polices, 409 déformation des
caractères, 410 texte sur trajectoire, 411 texte courbé, 413 texte
lettre par lettre, 419 bibliothèque de typographies.

Branchement : ``params.anim = {operation, ...}`` sur les outils
existants ``yourcut.clip_create`` / ``yourcut.clip_update`` (plafond
130 outils respecté). À l'écriture approuvée, les images sont
réellement rendues en PNG sous ``<racine>/.yourcut-anim/<clip>/``,
mesurées (pixels non-fond, bbox, centroïde, sha256 par image) et la
preuve est persistée dans ``clip.params.anim_proof`` (relue par
``yourcut.project_unified_get``).

Aucun faux ML : 305 = segmentation couleur de peau YCbCr classique
+ plus grande composante connexe, 318 = alpha par distance couleur
au fond (coins) ; les deux sont étiquetés algorithme local
déterministe sans ML, avec limites explicites. 395 = extrusion 2.5D
(couches décalées), pas un moteur 3D. Rendu Pillow ; sans Pillow,
refus typé ``render_unavailable`` (même patron que registry_tools).
Licences : code propre YourCut ; polices du catalogue = OFL (voir
LICENSES/OFL-*.txt du repo), aucun téléchargement.

Lot wave3-lot02 (2026-12-27) : opérations physique/squelette
365-374 déléguées à ``animation_wave3_lot02`` (même branchement,
0 nouvel outil). Lot wave5 animation359 (2026-12-27) : opérations
359-364 déléguées à ``animation_wave5_359`` (même branchement).
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import deque
from pathlib import Path
from typing import Any

from yourcut.mcp.animation_wave3_lot02 import (
    WAVE3_FEATURES, Wave3AnimError, normalize_wave3, render_wave3)
from yourcut.mcp.animation_wave5_359 import (
    WAVE5_FEATURES, Wave5AnimError, normalize_wave5, render_wave5)

__all__ = ["ANIM_FEATURES", "AnimError", "normalize_anim",
           "render_anim", "FONT_LIBRARY"]

ANIM_FEATURES = {
    "face_track": 305, "hair_matte": 318, "video_animation": 338,
    "shape_animation": 339, "logo_animation": 340,
    "animation_2d": 342, "annotation": 391, "speech_bubble": 392,
    "text_3d": 395, "font_import": 397, "warp_characters": 409,
    "text_on_path": 410, "text_curved": 411,
    "animate_letters": 413, "font_library": 419,
    **WAVE3_FEATURES,  # wave3-lot02 : 365-374
    **WAVE5_FEATURES,  # wave5 animation359 : 359-364
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_COMMON = {"operation", "text", "color", "bg", "frames",
           "width", "height", "font_id"}
_KEYS = {
    "face_track": {"frames_grid"},
    "hair_matte": {"frame_grid", "threshold", "feather"},
    "video_animation": {"from_x", "to_x", "from_scale", "to_scale",
                        "from_opacity", "to_opacity"},
    "shape_animation": {"shape_from", "shape_to"},
    "logo_animation": {"initials"},
    "animation_2d": {"bounces"},
    "annotation": {"anchor_x", "anchor_y"},
    "speech_bubble": {"anchor_x", "anchor_y", "shape"},
    "text_3d": {"depth", "angle_deg"},
    "font_import": {"filename", "license_declared"},
    "warp_characters": {"style", "amount"},
    "text_on_path": {"points"},
    "text_curved": {"radius", "arc_deg"},
    "animate_letters": {"stagger"},
    "font_library": set(),
}
# Catalogue 419 : polices libres déjà dans le repo (craft), OFL.
FONT_LIBRARY = [
    {"font_id": "inter", "family": "Inter", "license": "OFL-1.1",
     "file": "Inter-Regular.ttf", "license_file": "OFL-Inter.txt"},
    {"font_id": "inter-bold", "family": "Inter Bold",
     "license": "OFL-1.1", "file": "Inter-Bold.ttf",
     "license_file": "OFL-Inter.txt"},
    {"font_id": "jetbrains-mono", "family": "JetBrains Mono",
     "license": "OFL-1.1", "file": "JetBrainsMono-Regular.ttf",
     "license_file": "OFL-JetBrainsMono.txt"},
    {"font_id": "noto-serif", "family": "Noto Serif",
     "license": "OFL-1.1", "file": "NotoSerif-Regular.ttf",
     "license_file": "OFL-NotoSerif.txt"},
]


class AnimError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(msg: str) -> AnimError:
    return AnimError("invalid_argument", f"params.anim : {msg}")


def _num(v, champ, mini, maxi, default):
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not mini <= v <= maxi:
        raise _bad(f"{champ} hors [{mini}, {maxi}]")
    return float(v)


def _grid(v, champ):
    if not isinstance(v, list) or not 1 <= len(v) <= 48:
        raise _bad(f"{champ} : tableau de lignes (1..48)")
    w = None
    for row in v:
        if not isinstance(row, list) or not 1 <= len(row) <= 64:
            raise _bad(f"{champ} : ligne de 1..64 pixels")
        if w is None:
            w = len(row)
        elif len(row) != w:
            raise _bad(f"{champ} : lignes de largeurs différentes")
        for px in row:
            if not isinstance(px, str) or not _HEX.match(px):
                raise _bad(f"{champ} : pixel #rrggbb requis")
    return [[p.lower() for p in row] for row in v]


def normalize_anim(value: Any) -> dict:
    """Valide strictement params.anim ; lève AnimError typée."""
    if not isinstance(value, dict):
        raise _bad("objet requis")
    op = value.get("operation")
    if op not in ANIM_FEATURES:
        raise _bad(f"operation hors {sorted(ANIM_FEATURES)}")
    unknown = [] if op in WAVE3_FEATURES \
        or op in WAVE5_FEATURES else sorted(
        set(value) - _COMMON - _KEYS[op])
    if unknown:
        raise _bad(f"{op} : paramètre(s) non autorisé(s) "
                   + ", ".join(unknown))
    text = value.get("text", "YourCut")
    if not isinstance(text, str) or not text.strip() \
            or len(text) > 60:
        raise _bad("text : 1..60 caractères")
    out: dict[str, Any] = {
        "operation": op, "feature_id": ANIM_FEATURES[op],
        "text": text,
        "color": _color(value.get("color"), "#f8fafc", "color"),
        "bg": _color(value.get("bg"), "#0f2a63", "bg"),
        "frames": int(_num(value.get("frames"), "frames", 1, 12,
                           5 if op in ("video_animation",
                                       "shape_animation",
                                       "logo_animation",
                                       "animation_2d",
                                       "animate_letters") else 1)),
        "width": int(_num(value.get("width"), "width", 160, 640,
                          320)),
        "height": int(_num(value.get("height"), "height", 90, 360,
                           180)),
    }
    if value.get("font_id") is not None:
        fid = value["font_id"]
        if fid not in {f["font_id"] for f in FONT_LIBRARY}:
            raise _bad("font_id hors bibliothèque (419) ; "
                       "importe la police via font_import (397)")
        out["font_id"] = fid
    if op in WAVE3_FEATURES:  # wave3-lot02 : 365-374
        try:
            return normalize_wave3(value, out)
        except Wave3AnimError as exc:
            raise AnimError(exc.code, exc.message_fr) from None
    if op in WAVE5_FEATURES:  # wave5 animation359 : 359-364
        try:
            return normalize_wave5(value, out)
        except Wave5AnimError as exc:
            raise AnimError(exc.code, exc.message_fr) from None
    a = value
    if op == "face_track":
        grids = a.get("frames_grid")
        if not isinstance(grids, list) or not 1 <= len(grids) <= 12:
            raise _bad("frames_grid : 1..12 images")
        out["frames_grid"] = [_grid(g, "frames_grid[]")
                              for g in grids]
        out["frames"] = len(grids)
    elif op == "hair_matte":
        out["frame_grid"] = _grid(a.get("frame_grid"), "frame_grid")
        out["threshold"] = _num(a.get("threshold"), "threshold",
                                10, 300, 90)
        out["feather"] = _num(a.get("feather"), "feather", 0, 120,
                              40)
    elif op == "video_animation":
        for k, lo, hi, d in (("from_x", -1, 1, -0.3),
                             ("to_x", -1, 1, 0.3),
                             ("from_scale", 0.1, 3, 0.6),
                             ("to_scale", 0.1, 3, 1.2),
                             ("from_opacity", 0, 1, 0.2),
                             ("to_opacity", 0, 1, 1.0)):
            out[k] = _num(a.get(k), k, lo, hi, d)
    elif op == "shape_animation":
        for k, d in (("shape_from", "circle"),
                     ("shape_to", "star")):
            v = a.get(k, d)
            if v not in ("circle", "square", "star", "triangle"):
                raise _bad(f"{k} : circle|square|star|triangle")
            out[k] = v
        if out["shape_from"] == out["shape_to"]:
            raise _bad("shape_from == shape_to : aucun morphing")
    elif op == "logo_animation":
        ini = a.get("initials", "YC")
        if not isinstance(ini, str) or not 1 <= len(ini) <= 4:
            raise _bad("initials : 1..4 caractères")
        out["initials"] = ini
    elif op == "animation_2d":
        out["bounces"] = int(_num(a.get("bounces"), "bounces",
                                  1, 6, 2))
    elif op in ("annotation", "speech_bubble"):
        out["anchor_x"] = _num(a.get("anchor_x"), "anchor_x",
                               0, 1, 0.75)
        out["anchor_y"] = _num(a.get("anchor_y"), "anchor_y",
                               0, 1, 0.7)
        if op == "speech_bubble":
            shape = a.get("shape", "rounded")
            if shape not in ("rounded", "ellipse"):
                raise _bad("shape : rounded|ellipse")
            out["shape"] = shape
    elif op == "text_3d":
        out["depth"] = int(_num(a.get("depth"), "depth", 1, 40, 12))
        out["angle_deg"] = _num(a.get("angle_deg"), "angle_deg",
                                -80, 80, 35)
    elif op == "font_import":
        fn = a.get("filename")
        if not isinstance(fn, str) or "/" in fn or "\\" in fn \
                or not fn.lower().endswith((".ttf", ".otf")) \
                or len(fn) > 128:
            raise _bad("filename : nom simple .ttf/.otf déposé "
                       "dans .yourcut-fonts/ de la racine serveur")
        lic = a.get("license_declared")
        if lic not in ("OFL-1.1", "Apache-2.0", "MIT", "CC0",
                       "proprietary-declared"):
            raise _bad("license_declared requis : OFL-1.1|"
                       "Apache-2.0|MIT|CC0|proprietary-declared "
                       "(déclarée par l'utilisateur, non vérifiée)")
        out["filename"] = fn
        out["license_declared"] = lic
    elif op == "warp_characters":
        style = a.get("style", "wave")
        if style not in ("wave", "arc", "bulge", "skew"):
            raise _bad("style : wave|arc|bulge|skew")
        out["style"] = style
        out["amount"] = _num(a.get("amount"), "amount", 0, 1, 0.6)
    elif op == "text_on_path":
        pts = a.get("points")
        if not isinstance(pts, list) or not 2 <= len(pts) <= 32:
            raise _bad("points : 2..32 points [x,y] normalisés")
        norm = []
        for p in pts:
            if not isinstance(p, list) or len(p) != 2:
                raise _bad("points : chaque point est [x,y]")
            norm.append([_num(p[0], "points.x", 0, 1, 0),
                         _num(p[1], "points.y", 0, 1, 0)])
        out["points"] = norm
    elif op == "text_curved":
        out["radius"] = _num(a.get("radius"), "radius", 30, 400,
                             110)
        out["arc_deg"] = _num(a.get("arc_deg"), "arc_deg", 10, 320,
                              120)
    elif op == "animate_letters":
        out["stagger"] = _num(a.get("stagger"), "stagger",
                              0.01, 1, 0.25)
    return out


def _color(v, default, champ):
    if v is None:
        return default
    if not isinstance(v, str) or not _HEX.match(v):
        raise _bad(f"{champ} : #rrggbb requis")
    return v.lower()


def _rgb(hexv: str) -> tuple:
    return tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))


def _bundled_font_path(filename: str):
    here = Path(__file__).resolve()
    for base in (here.parents[2] / "craft" / "filmcraft" / "assets"
                 / "fonts",
                 here.parents[2] / "craft" / "effectcraft"
                 / "assets" / "fonts"):
        p = base / filename
        if p.is_file():
            return p
    return None


def _load_font(size: int, font_id=None, font_path=None):
    from PIL import ImageFont
    path = font_path
    if path is None and font_id:
        entry = next(f for f in FONT_LIBRARY
                     if f["font_id"] == font_id)
        path = _bundled_font_path(entry["file"])
    if path is not None:
        return ImageFont.truetype(str(path), size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # très vieux Pillow
        return ImageFont.load_default()


def _glyph(ch: str, size: int, color: str, font_id=None,
           font_path=None, scale_y=1.0, skew=0.0):
    from PIL import Image, ImageDraw
    font = _load_font(size, font_id, font_path)
    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    box = probe.textbbox((0, 0), ch, font=font)
    w = max(1, box[2] - box[0] + 4)
    h = max(1, box[3] - box[1] + 4)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((2 - box[0], 2 - box[1]), ch,
                             font=font, fill=_rgb(color) + (255,))
    if scale_y != 1.0:
        img = img.resize((w, max(1, int(h * scale_y))))
    if skew:
        img = img.transform(
            (w + int(abs(skew) * h), img.height),
            Image.AFFINE, (1, skew, -skew * h if skew > 0 else 0,
                           0, 1, 0), resample=Image.BILINEAR)
    return img


def _paste_center(canvas, img, cx, cy, angle=0.0, opacity=1.0):
    if opacity < 1.0:
        alpha = img.getchannel("A").point(
            lambda v: int(v * opacity))
        img = img.copy()
        img.putalpha(alpha)
    if angle:
        img = img.rotate(angle, expand=True,
                         resample=__import__("PIL.Image",
                                             fromlist=["x"]).BILINEAR)
    canvas.alpha_composite(
        img, (int(cx - img.width / 2), int(cy - img.height / 2)))


def _text_width(text, size, font_id=None, font_path=None):
    from PIL import Image, ImageDraw
    font = _load_font(size, font_id, font_path)
    box = ImageDraw.Draw(Image.new("RGBA", (4, 4))).textbbox(
        (0, 0), text, font=font)
    return box[2] - box[0]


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


def _skin(px: str) -> bool:
    r, g, b = _rgb(px)
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return 77 <= cb <= 127 and 133 <= cr <= 173 and r > g > b


def _largest_component(mask, w, h):
    seen = [[False] * w for _ in range(h)]
    best = []
    for y in range(h):
        for x in range(w):
            if not mask[y][x] or seen[y][x]:
                continue
            comp, queue = [], deque([(x, y)])
            seen[y][x] = True
            while queue:
                cx, cy = queue.popleft()
                comp.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy),
                               (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h \
                            and mask[ny][nx] and not seen[ny][nx]:
                        seen[ny][nx] = True
                        queue.append((nx, ny))
            if len(comp) > len(best):
                best = comp
    return best


def _shape_points(shape, cx, cy, r, n=48):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        if shape == "circle":
            rad = r
        elif shape == "star":
            rad = r if i % 2 == 0 else r * 0.45
            t = 2 * math.pi * i / n
        elif shape == "square":
            rad = r / max(abs(math.cos(t)), abs(math.sin(t))) \
                * 0.8
        else:  # triangle
            rad = r * (0.55 + 0.45 * math.cos(3 * t))
        pts.append((cx + rad * math.cos(t), cy + rad * math.sin(t)))
    return pts


def render_anim(root: Path, clip: dict, project: dict) -> dict:
    """Rend + mesure + persiste les PNG ; retourne la preuve."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        raise AnimError(
            "render_unavailable",
            "Rendu animation/texte indisponible : Pillow non "
            "installé côté serveur.") from None
    anim = clip["params"]["anim"]
    op, text = anim["operation"], anim["text"]
    if op in WAVE3_FEATURES:  # wave3-lot02 : 365-374
        try:
            return render_wave3(root, clip, project)
        except Wave3AnimError as exc:
            raise AnimError(exc.code, exc.message_fr) from None
    if op in WAVE5_FEATURES:  # wave5 animation359 : 359-364
        try:
            return render_wave5(root, clip, project)
        except Wave5AnimError as exc:
            raise AnimError(exc.code, exc.message_fr) from None
    W, H, n = anim["width"], anim["height"], anim["frames"]
    fid = anim.get("font_id")
    frames, extra = [], {}
    algorithm = "rendu local déterministe Pillow, aucun ML"
    limits: list[str] = []

    def ts(i):
        return i / (n - 1) if n > 1 else 1.0

    if op == "face_track":
        algorithm = ("segmentation couleur de peau YCbCr + plus "
                     "grande composante connexe, lissage "
                     "exponentiel — algorithme local déterministe, "
                     "aucun ML, aucune détection de visage apprise")
        limits = ["échoue si peau/fond proches, éclairage extrême "
                  "ou plusieurs peaux ; pas de landmarks"]
        tracks, prev = [], None
        for grid in anim["frames_grid"]:
            h, w = len(grid), len(grid[0])
            mask = [[_skin(grid[y][x]) for x in range(w)]
                    for y in range(h)]
            comp = _largest_component(mask, w, h)
            img = Image.new("RGBA", (w, h))
            img.putdata([_rgb(grid[y][x]) + (255,)
                         for y in range(h) for x in range(w)])
            img = img.resize((W, H), Image.NEAREST)
            draw = ImageDraw.Draw(img)
            if comp:
                xs = [c[0] for c in comp]
                ys = [c[1] for c in comp]
                cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
                if prev is not None:
                    cx = 0.6 * cx + 0.4 * prev[0]
                    cy = 0.6 * cy + 0.4 * prev[1]
                prev = (cx, cy)
                sx, sy = W / w, H / h
                draw.rectangle(
                    [min(xs) * sx, min(ys) * sy,
                     (max(xs) + 1) * sx, (max(ys) + 1) * sy],
                    outline=(255, 60, 60, 255), width=3)
                draw.ellipse([cx * sx - 4, cy * sy - 4,
                              cx * sx + 4, cy * sy + 4],
                             fill=(255, 60, 60, 255))
                tracks.append({
                    "centroid": [round(cx, 2), round(cy, 2)],
                    "bbox": [min(xs), min(ys), max(xs), max(ys)],
                    "skin_px": len(comp)})
            else:
                tracks.append({"centroid": None, "bbox": None,
                               "skin_px": 0})
            frames.append(img)
        extra["track"] = tracks
        extra["tracked_frames"] = sum(
            1 for t in tracks if t["centroid"])
    elif op == "hair_matte":
        algorithm = ("alpha par distance couleur au fond estimé "
                     "aux coins + feather — algorithme local "
                     "déterministe, aucun ML, pas de matting appris")
        limits = ["fond uni supposé ; cheveux de la couleur du "
                  "fond perdus ; brins fins seulement si contraste"]
        grid = anim["frame_grid"]
        h, w = len(grid), len(grid[0])
        corners = [grid[0][0], grid[0][-1], grid[-1][0],
                   grid[-1][-1]]
        bgc = tuple(sum(_rgb(c)[i] for c in corners) // 4
                    for i in range(3))
        rgba = Image.new("RGBA", (w, h))
        data, semi, opaque = [], 0, 0
        for y in range(h):
            for x in range(w):
                r, g, b = _rgb(grid[y][x])
                dist = math.sqrt((r - bgc[0]) ** 2
                                 + (g - bgc[1]) ** 2
                                 + (b - bgc[2]) ** 2)
                alpha = int(255 * min(1.0, max(0.0, (
                    dist - anim["threshold"] + anim["feather"])
                    / max(1.0, anim["feather"] * 2))))
                semi += 0 < alpha < 255
                opaque += alpha == 255
                data.append((r, g, b, alpha))
        rgba.putdata(data)
        rgba = rgba.resize((W, H), Image.NEAREST)
        img = Image.new("RGBA", (W, H), (240, 240, 240, 255))
        d = ImageDraw.Draw(img)
        for yy in range(0, H, 16):
            for xx in range(0, W, 16):
                if (xx // 16 + yy // 16) % 2:
                    d.rectangle([xx, yy, xx + 15, yy + 15],
                                fill=(190, 190, 190, 255))
        img.alpha_composite(rgba)
        frames.append(img)
        extra.update({"background_estimated": "#%02x%02x%02x" % bgc,
                      "semi_transparent_px": semi,
                      "opaque_px": opaque,
                      "alpha_coverage": round(
                          (semi + opaque) / (w * h), 4)})
    elif op == "video_animation":
        limits = ["source synthétique déclarée (dégradé + "
                  "marqueur) si aucun clip réel branché ; "
                  "transform/opacity keyframés rendus"]
        for i in range(n):
            t = ts(i)
            img = _canvas(anim)
            src = Image.new("RGBA", (120, 80))
            sd = ImageDraw.Draw(src)
            for yy in range(80):
                sd.line([(0, yy), (120, yy)],
                        fill=(30 + yy, 80, 200 - yy, 255))
            sd.ellipse([45, 25, 75, 55], fill=(255, 255, 255, 255))
            scale = anim["from_scale"] + t * (
                anim["to_scale"] - anim["from_scale"])
            opacity = anim["from_opacity"] + t * (
                anim["to_opacity"] - anim["from_opacity"])
            src = src.resize((max(1, int(120 * scale)),
                              max(1, int(80 * scale))))
            cx = W / 2 + (anim["from_x"] + t * (
                anim["to_x"] - anim["from_x"])) * W / 2
            _paste_center(img, src, cx, H / 2, opacity=opacity)
            frames.append(img)
    elif op == "shape_animation":
        for i in range(n):
            t = ts(i)
            img = _canvas(anim)
            a = _shape_points(anim["shape_from"], W / 2, H / 2, 60)
            b = _shape_points(anim["shape_to"], W / 2, H / 2, 60)
            pts = [(ax + t * (bx - ax), ay + t * (by - ay))
                   for (ax, ay), (bx, by) in zip(a, b)]
            ImageDraw.Draw(img).polygon(
                pts, fill=_rgb(anim["color"]) + (255,))
            frames.append(img)
        extra["morph"] = [anim["shape_from"], anim["shape_to"]]
    elif op == "logo_animation":
        for i in range(n):
            t = ts(i)
            img = _canvas(anim)
            logo = Image.new("RGBA", (140, 140), (0, 0, 0, 0))
            ld = ImageDraw.Draw(logo)
            ld.ellipse([5, 5, 135, 135],
                       fill=_rgb(anim["color"]) + (255,))
            font = _load_font(52, fid)
            box = ld.textbbox((0, 0), anim["initials"], font=font)
            ld.text(((140 - box[2] + box[0]) / 2 - box[0],
                     (140 - box[3] + box[1]) / 2 - box[1]),
                    anim["initials"], font=font,
                    fill=_rgb(anim["bg"]) + (255,))
            scale = 0.4 + 0.6 * t
            logo = logo.resize((max(1, int(140 * scale)),
                                max(1, int(140 * scale))))
            reveal = Image.new("L", logo.size, 0)
            ImageDraw.Draw(reveal).rectangle(
                [0, 0, logo.width * min(1.0, t * 1.2),
                 logo.height], fill=255)
            logo.putalpha(reveal)
            _paste_center(img, logo, W / 2, H / 2)
            frames.append(img)
    elif op == "animation_2d":
        trajectory = []
        for i in range(n):
            t = ts(i)
            img = _canvas(anim)
            d = ImageDraw.Draw(img)
            d.rectangle([0, H - 24, W, H], fill=(30, 41, 59, 255))
            phase = (t * anim["bounces"]) % 1.0
            height = 4 * phase * (1 - phase)  # parabole rebond
            cx = 30 + t * (W - 60)
            cy = (H - 24 - 18) - height * (H - 90)
            squash = 1.0 - 0.35 * max(0.0, 1 - height * 6) \
                if height < 0.17 else 1.0
            rx, ry = 18 / squash, 18 * squash
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                      fill=_rgb(anim["color"]) + (255,))
            trajectory.append([round(cx, 1), round(cy, 1)])
            frames.append(img)
        extra["bounces"] = anim["bounces"]
        extra["ball_trajectory"] = trajectory
    elif op == "annotation":
        img = _canvas(anim)
        d = ImageDraw.Draw(img)
        ax, ay = anim["anchor_x"] * W, anim["anchor_y"] * H
        bx, by = W * 0.08, H * 0.12
        tw = _text_width(text, 20, fid) + 16
        d.rounded_rectangle([bx, by, bx + tw, by + 34], 6,
                            fill=(248, 250, 252, 255))
        d.text((bx + 8, by + 7), text, font=_load_font(20, fid),
               fill=(15, 23, 42, 255))
        d.line([(bx + tw, by + 34), (ax, ay)],
               fill=_rgb(anim["color"]) + (255,), width=3)
        ang = math.atan2(ay - by - 34, ax - bx - tw)
        for da in (2.7, -2.7):
            d.line([(ax, ay),
                    (ax + 14 * math.cos(ang + da),
                     ay + 14 * math.sin(ang + da))],
                   fill=_rgb(anim["color"]) + (255,), width=3)
        d.ellipse([ax - 4, ay - 4, ax + 4, ay + 4],
                  fill=_rgb(anim["color"]) + (255,))
        frames.append(img)
        extra["anchor_px"] = [round(ax, 1), round(ay, 1)]
    elif op == "speech_bubble":
        img = _canvas(anim)
        d = ImageDraw.Draw(img)
        ax, ay = anim["anchor_x"] * W, anim["anchor_y"] * H
        box = [W * 0.12, H * 0.1, W * 0.78, H * 0.52]
        d.polygon([(box[2] - 40, box[3] - 4), (box[2] - 8,
                   box[3] - 4), (ax, ay)],
                  fill=(248, 250, 252, 255))
        if anim["shape"] == "ellipse":
            d.ellipse(box, fill=(248, 250, 252, 255))
        else:
            d.rounded_rectangle(box, 18, fill=(248, 250, 252, 255))
        font = _load_font(20, fid)
        tb = d.textbbox((0, 0), text, font=font)
        d.text(((box[0] + box[2] - tb[2] + tb[0]) / 2 - tb[0],
                (box[1] + box[3] - tb[3] + tb[1]) / 2 - tb[1]),
               text, font=font, fill=(15, 23, 42, 255))
        d.ellipse([ax - 4, ay - 4, ax + 4, ay + 4],
                  fill=_rgb(anim["color"]) + (255,))
        frames.append(img)
        extra["anchor_px"] = [round(ax, 1), round(ay, 1)]
    elif op == "text_3d":
        limits = ["extrusion 2.5D par couches décalées, pas un "
                  "moteur 3D ni éclairage réel"]
        img = _canvas(anim)
        depth, ang = anim["depth"], math.radians(anim["angle_deg"])
        dx, dy = math.cos(ang), math.sin(ang)
        size = 44
        while _text_width(text, size, fid) > W - depth - 30 \
                and size > 14:
            size -= 2
        tw = _text_width(text, size, fid)
        x0, y0 = (W - tw) / 2 - dx * depth / 2, H / 2 - size / 2
        d = ImageDraw.Draw(img)
        base = _rgb(anim["color"])
        for layer in range(depth, 0, -1):
            shade = tuple(int(c * (0.35 + 0.4 * (1 - layer
                                                 / depth)))
                          for c in base)
            d.text((x0 + dx * layer, y0 + dy * layer), text,
                   font=_load_font(size, fid), fill=shade + (255,))
        d.text((x0, y0), text, font=_load_font(size, fid),
               fill=base + (255,))
        frames.append(img)
        extra.update({"depth_layers": depth, "font_px": size})
    elif op == "font_import":
        limits = ["licence déclarée par l'utilisateur, non "
                  "vérifiée ; fichier lu seulement dans "
                  ".yourcut-fonts/ de la racine serveur"]
        path = Path(root) / ".yourcut-fonts" / anim["filename"]
        if not path.is_file():
            raise AnimError(
                "font_not_found",
                f"Police absente : dépose {anim['filename']} "
                "dans .yourcut-fonts/ de la racine serveur.")
        data = path.read_bytes()
        if len(data) > 20_000_000 or data[:4] not in (
                b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
            raise AnimError("font_invalid",
                            "Fichier police invalide (magic "
                            "TTF/OTF absent ou > 20 Mo).")
        digest = hashlib.sha256(data).hexdigest()
        try:
            font = _load_font(36, font_path=path)
        except Exception:
            raise AnimError("font_invalid",
                            "Police illisible par le moteur de "
                            "rendu.") from None
        img = _canvas(anim)
        d = ImageDraw.Draw(img)
        d.text((16, H / 2 - 24), text, font=font,
               fill=_rgb(anim["color"]) + (255,))
        frames.append(img)
        entry = {"font_id": "imported-" + digest[:10],
                 "filename": anim["filename"], "sha256": digest,
                 "bytes": len(data),
                 "license_declared": anim["license_declared"]}
        fonts = project.setdefault("fonts", [])
        fonts[:] = [f for f in fonts
                    if f.get("sha256") != digest] + [entry]
        extra["imported_font"] = entry
    elif op == "warp_characters":
        img = _canvas(anim)
        size, amount = 40, anim["amount"]
        widths = [_text_width(c, size, fid) + 2 for c in text]
        x = (W - sum(widths)) / 2
        for i, ch in enumerate(text):
            u = i / max(1, len(text) - 1)
            if anim["style"] == "wave":
                dy = math.sin(u * 2 * math.pi) * 26 * amount
                g = _glyph(ch, size, anim["color"], fid)
                _paste_center(img, g, x + widths[i] / 2,
                              H / 2 + dy)
            elif anim["style"] == "arc":
                dy = -math.sin(u * math.pi) * 34 * amount
                g = _glyph(ch, size, anim["color"], fid)
                _paste_center(img, g, x + widths[i] / 2,
                              H / 2 + dy,
                              angle=(0.5 - u) * 50 * amount)
            elif anim["style"] == "bulge":
                sy = 1 + amount * math.sin(u * math.pi)
                g = _glyph(ch, size, anim["color"], fid, scale_y=sy)
                _paste_center(img, g, x + widths[i] / 2, H / 2)
            else:  # skew
                g = _glyph(ch, size, anim["color"], fid,
                           skew=0.5 * amount)
                _paste_center(img, g, x + widths[i] / 2, H / 2)
            x += widths[i]
        frames.append(img)
        extra["style"] = anim["style"]
    elif op == "text_on_path":
        img = _canvas(anim)
        pts = [(p[0] * W, p[1] * H) for p in anim["points"]]
        ImageDraw.Draw(img).line(
            pts, fill=(100, 116, 139, 255), width=1)
        segs, total = [], 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            ln = math.hypot(x2 - x1, y2 - y1)
            segs.append((x1, y1, x2, y2, ln, total))
            total += ln
        size = 30
        widths = [_text_width(c, size, fid) + 2 for c in text]
        cursor = max(0.0, (total - sum(widths)) / 2)
        angles = []
        for i, ch in enumerate(text):
            s = cursor + widths[i] / 2
            seg = next(sg for sg in segs
                       if sg[5] + sg[4] >= s) if segs else None
            if seg is None:
                break
            x1, y1, x2, y2, ln, off = seg
            u = (s - off) / ln if ln else 0
            ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
            angles.append(round(ang, 1))
            g = _glyph(ch, size, anim["color"], fid)
            _paste_center(img, g, x1 + u * (x2 - x1),
                          y1 + u * (y2 - y1), angle=-ang)
            cursor += widths[i]
        frames.append(img)
        extra.update({"path_length_px": round(total, 1),
                      "glyph_angles_deg": angles})
    elif op == "text_curved":
        img = _canvas(anim)
        size, radius = 32, anim["radius"]
        arc = math.radians(anim["arc_deg"])
        cx, cy = W / 2, H / 2 + radius * 0.55
        for i, ch in enumerate(text):
            u = i / max(1, len(text) - 1)
            theta = -math.pi / 2 - arc / 2 + u * arc
            g = _glyph(ch, size, anim["color"], fid)
            _paste_center(img, g, cx + radius * math.cos(theta),
                          cy + radius * math.sin(theta),
                          angle=-(math.degrees(theta) + 90))
        frames.append(img)
        extra.update({"radius_px": radius,
                      "arc_deg": anim["arc_deg"]})
    elif op == "animate_letters":
        size = 40
        widths = [_text_width(c, size, fid) + 2 for c in text]
        visible = []
        for i in range(n):
            t = 0.08 + 0.92 * ts(i)
            img = _canvas(anim)
            x = (W - sum(widths)) / 2
            count = 0
            for j, ch in enumerate(text):
                start = j * anim["stagger"] / max(1, len(text))
                p = min(1.0, max(0.0, (t - start)
                                 / max(0.05, anim["stagger"])))
                if p > 0:
                    count += 1
                    g = _glyph(ch, size, anim["color"], fid)
                    _paste_center(img, g, x + widths[j] / 2,
                                  H / 2 + (1 - p) * 26,
                                  opacity=p)
                x += widths[j]
            visible.append(count)
            frames.append(img)
        extra["visible_letters_per_frame"] = visible
    elif op == "font_library":
        limits = ["catalogue fermé de polices libres du repo, "
                  "aucun téléchargement ; hash calculé sur le "
                  "fichier présent, sinon absent signalé"]
        img = _canvas(anim)
        d = ImageDraw.Draw(img)
        catalogue = []
        y = 12
        for entry in FONT_LIBRARY:
            path = _bundled_font_path(entry["file"])
            digest = (hashlib.sha256(path.read_bytes()).hexdigest()
                      if path else None)
            catalogue.append({**entry, "sha256": digest,
                              "present": path is not None})
            d.text((14, y), f"{entry['family']} — {text}",
                   font=_load_font(22, entry["font_id"]),
                   fill=_rgb(anim["color"]) + (255,))
            y += 40
        frames.append(img)
        extra["catalogue"] = catalogue
        extra["imported_fonts"] = project.get("fonts", [])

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
    return {"feature_id": ANIM_FEATURES[op], "operation": op,
            "algorithm": algorithm, "ml": False, "limits": limits,
            "frames": proof_frames, **extra}
