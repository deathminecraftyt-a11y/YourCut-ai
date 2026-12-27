"""Lot wave2-z10 (2026-12-27) — fallbacks locaux réels, IDs
736,737,757,758,759,762,763,764,765,766,767,802,857,859.

Aucun nouvel outil MCP, aucun Blender, aucun GPU, aucune licence
tierce : 3D procédurale locale rendue par un rasterizer CPU
stdlib (import OBJ texte borné, aperçu multi-angles, simulations
verlet tissus/cheveux, collisions sphères, projection texture
projective, projection d'une vraie frame vidéo du bundle,
compositing alpha, import de scène JSON allowlistée persistée,
rendu CPU mesuré) via ``yourcut.scene3d_render_create``
paramètre ``fallback`` ; audio spatial 5.1 local mesuré par canal
via ``yourcut.audio_bounce_create`` ``source_kind=spatial``.

Honnêteté : ce n'est ni Blender/Cycles/EEVEE, ni un moteur de
simulation industriel (verlet simple borné), ni Dolby Atmos
(5.1 sans objets ni canaux hauteur, jamais étiqueté Atmos),
ni un encodage GPU/matériel (refus typés, fallback CPU libx264).
Formats binaires propriétaires (.blend/FBX/USD) et scripts dans
les scènes importées sont refusés avant approbation.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import shutil
import struct
import subprocess
import time
import wave
import zlib
from pathlib import Path
from typing import Any

__all__ = ["FallbackError", "FALLBACK_KINDS", "normalize_fallback",
           "execute_fallback", "spatialize_51", "MATRIX_PROMOTABLE"]

FALLBACK_KINDS = {
    "model_import": 736, "model_preview": 737, "cloth": 757,
    "hair": 758, "collisions": 759, "texture_projection": 762,
    "video_projection": 763, "composite_3d": 764,
    "scene_import": 765, "render_cpu": 766, "render_gpu": 767,
}
# Promouvable en matrice = le fallback rend réellement la fonction
# (limites dites) ; GPU/Atmos/matériel restent non promouvables.
MATRIX_PROMOTABLE = {
    736: True, 737: True, 757: True, 758: True, 759: True,
    762: True, 763: True, 764: True, 765: True, 766: True,
    767: False, 802: False, 857: False, 859: False,
}
_KEYS = {
    "model_import": {"obj_text", "color", "rotation_y_deg"},
    "model_preview": {"obj_text", "color", "angles_deg"},
    "cloth": {"grid", "steps", "wind", "color"},
    "hair": {"strands", "segments", "steps", "wind", "color"},
    "collisions": {"count", "steps", "seed", "restitution"},
    "texture_projection": {"pattern", "color_a", "color_b",
                           "scale", "rotation_y_deg"},
    "video_projection": {"asset_id", "at_ms", "rotation_y_deg"},
    "composite_3d": {"background_color", "color", "opacity",
                     "rotation_y_deg"},
    "scene_import": {"scene"},
    "render_cpu": set(),
    "render_gpu": set(),
}
_LIMITES = {
    736: "Import OBJ texte borné seulement (sommets/faces) ; "
         "glTF binaire, FBX, USD et .blend refusés, pas de "
         "matériaux/skinning Blender.",
    737: "Aperçu rasterizer CPU multi-angles, pas un viewport "
         "temps réel ni EEVEE.",
    757: "Tissu verlet simple borné (grille épinglée en haut), "
         "pas de solveur industriel ni auto-collision.",
    758: "Cheveux = chaînes verlet bornées, pas de grooming ni "
         "rendu volumique.",
    759: "Collisions sphères/sol à impulsions, pas de rigid-body "
         "général ni maillages concaves.",
    762: "Projection projective procédurale sur cube, pas "
         "d'UV unwrap Blender.",
    763: "Frame vidéo réelle du bundle projetée sur cube ; pas "
         "de mapping sur maillage arbitraire.",
    764: "Compositing alpha CPU d'un objet 3D sur fond, pas de "
         "nœuds compositor Blender.",
    765: "Scène JSON allowlistée (primitives/objets bornés) ; "
         ".blend et scripts refusés.",
    766: "Rendu rasterizer CPU déterministe, pas Cycles/EEVEE.",
    767: "Rendu GPU non promouvable : aucun GPU branché ; "
         "fallback CPU 766 seulement.",
}


class FallbackError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(msg: str):
    raise FallbackError("invalid_argument", msg)


def _num(v, field, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not lo <= v <= hi:
        _bad(f"fallback.{field} hors bornes [{lo}, {hi}].")
    return float(v)


def _int(v, field, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int) \
            or not lo <= v <= hi:
        _bad(f"fallback.{field} entier [{lo}, {hi}] requis.")
    return v


def _color(v, field):
    if not isinstance(v, str) or len(v) != 7 or v[0] != "#" or any(
            c not in "0123456789abcdefABCDEF" for c in v[1:]):
        _bad(f"fallback.{field} doit être #rrggbb.")
    return v.lower()


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) / 255.0
                 for i in (1, 3, 5))


def _parse_obj(text):
    if not isinstance(text, str) or not text.strip() \
            or len(text) > 200_000:
        _bad("fallback.obj_text : texte OBJ 1..200000 caractères.")
    if "\x00" in text or text.lstrip().startswith("BLENDER"):
        _bad("fallback.obj_text : format binaire/.blend refusé ; "
             "OBJ texte seulement (736, sans Blender).")
    verts, faces = [], []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "v" and len(parts) >= 4:
            try:
                verts.append(tuple(float(x) for x in parts[1:4]))
            except ValueError:
                _bad("fallback.obj_text : sommet non numérique.")
            if len(verts) > 5000:
                _bad("fallback.obj_text : 5000 sommets max.")
        elif parts[0] == "f" and len(parts) >= 4:
            try:
                idx = [int(p.split("/")[0]) for p in parts[1:]]
            except ValueError:
                _bad("fallback.obj_text : face non numérique.")
            idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
            if any(i < 0 or i >= len(verts) for i in idx):
                _bad("fallback.obj_text : indice de face hors "
                     "sommets.")
            for k in range(1, len(idx) - 1):
                faces.append((idx[0], idx[k], idx[k + 1]))
            if len(faces) > 10000:
                _bad("fallback.obj_text : 10000 faces max.")
        elif parts[0] in ("mtllib", "usemtl", "o", "g", "s",
                          "vn", "vt", "#"):
            continue
        else:
            _bad(f"fallback.obj_text : directive {parts[0]!r} non "
                 "allowlistée (v/f seulement).")
    if len(verts) < 3 or not faces:
        _bad("fallback.obj_text : au moins 3 sommets et 1 face.")
    if any(not math.isfinite(c) or abs(c) > 1000
           for v in verts for c in v):
        _bad("fallback.obj_text : coordonnées hors bornes.")
    return verts, faces


def _validate_scene(scene):
    if not isinstance(scene, dict) or set(scene) - {"objects"}:
        _bad("fallback.scene : objet {objects:[...]} seulement.")
    objects = scene.get("objects")
    if not isinstance(objects, list) or not 1 <= len(objects) <= 16:
        _bad("fallback.scene.objects : 1..16 objets.")
    out = []
    for obj in objects:
        if not isinstance(obj, dict) or set(obj) - {
                "object_id", "position", "rotation_deg", "scale",
                "color"}:
            _bad("fallback.scene.objects[] : clés allowlistées "
                 "object_id/position/rotation_deg/scale/color ; "
                 "scripts et formats externes refusés (765).")
        oid = obj.get("object_id")
        if not isinstance(oid, str) or not oid or len(oid) > 64 \
                or any(not (c.isalnum() or c in "_.-") for c in oid):
            _bad("fallback.scene.objects[].object_id invalide.")

        def vec(field, default, lo, hi):
            v = obj.get(field) or default
            if not isinstance(v, dict) or set(v) != {"x", "y", "z"}:
                _bad(f"fallback.scene {field} doit être {{x,y,z}}.")
            return {a: _num(v[a], field, lo, hi) for a in "xyz"}

        out.append({
            "object_id": oid,
            "position": vec("position", {"x": 0, "y": 0, "z": 0},
                            -100, 100),
            "rotation_deg": vec("rotation_deg",
                                {"x": 0, "y": 0, "z": 0},
                                -3600, 3600),
            "scale": vec("scale", {"x": 1, "y": 1, "z": 1},
                         0.01, 100),
            "color": _color(obj.get("color") or "#cc3333", "color"),
        })
    if len({o["object_id"] for o in out}) != len(out):
        _bad("fallback.scene : object_id dupliqués.")
    return {"objects": out}


def normalize_fallback(spec: Any) -> dict:
    """Validation fermée avant approbation ; aucun rendu ici."""
    if not isinstance(spec, dict):
        _bad("fallback doit être un objet {kind, ...}.")
    kind = spec.get("kind")
    if kind not in FALLBACK_KINDS:
        _bad(f"fallback.kind hors {sorted(FALLBACK_KINDS)}.")
    unknown = sorted(set(spec) - {"kind"} - _KEYS[kind])
    if unknown:
        _bad(f"fallback clé(s) non autorisée(s) pour {kind} : "
             + ", ".join(unknown))
    if kind == "render_gpu":
        raise FallbackError(
            "engine_unavailable",
            "Rendu par GPU (MATRICE 767) : aucun GPU/EEVEE branché "
            "localement, refus typé non promouvable, aucune "
            "approbation demandée. Fallback local réel : "
            "fallback.kind=render_cpu (766, rasterizer CPU "
            "procédural mesuré) ou scene3d_render_create sans "
            "fallback.")
    out: dict[str, Any] = {"kind": kind}
    a = spec
    if kind in ("model_import", "model_preview"):
        _parse_obj(a.get("obj_text"))  # validation seulement
        out["obj_text"] = a["obj_text"]
        out["color"] = _color(a.get("color") or "#cc8844", "color")
    if kind == "model_import":
        out["rotation_y_deg"] = _num(
            a.get("rotation_y_deg", 25), "rotation_y_deg", -360, 360)
    if kind == "model_preview":
        angles = a.get("angles_deg") or [0, 90, 180, 270]
        if not isinstance(angles, list) \
                or not 2 <= len(angles) <= 4:
            _bad("fallback.angles_deg : 2..4 angles.")
        out["angles_deg"] = [
            _num(x, "angles_deg", -360, 360) for x in angles]
    if kind == "cloth":
        out.update(grid=_int(a.get("grid", 12), "grid", 4, 24),
                   steps=_int(a.get("steps", 90), "steps", 1, 240),
                   wind=_num(a.get("wind", 1.0), "wind", -10, 10),
                   color=_color(a.get("color") or "#3366cc",
                                "color"))
    if kind == "hair":
        out.update(
            strands=_int(a.get("strands", 60), "strands", 1, 200),
            segments=_int(a.get("segments", 10), "segments", 2, 24),
            steps=_int(a.get("steps", 90), "steps", 1, 240),
            wind=_num(a.get("wind", 1.0), "wind", -10, 10),
            color=_color(a.get("color") or "#442200", "color"))
    if kind == "collisions":
        out.update(count=_int(a.get("count", 6), "count", 2, 12),
                   steps=_int(a.get("steps", 180), "steps", 1, 600),
                   seed=_int(a.get("seed", 7), "seed", 0, 999999),
                   restitution=_num(a.get("restitution", 0.6),
                                    "restitution", 0, 1))
    if kind == "texture_projection":
        pattern = a.get("pattern") or "checker"
        if pattern not in ("checker", "stripes", "dots"):
            _bad("fallback.pattern : checker|stripes|dots.")
        out.update(pattern=pattern,
                   color_a=_color(a.get("color_a") or "#ff0000",
                                  "color_a"),
                   color_b=_color(a.get("color_b") or "#0000ff",
                                  "color_b"),
                   scale=_num(a.get("scale", 4), "scale", 0.5, 16),
                   rotation_y_deg=_num(
                       a.get("rotation_y_deg", 25),
                       "rotation_y_deg", -360, 360))
    if kind == "video_projection":
        aid = a.get("asset_id")
        if not isinstance(aid, str) or not aid or len(aid) > 128:
            _bad("fallback.asset_id requis (asset vidéo du bundle).")
        out.update(asset_id=aid,
                   at_ms=_int(a.get("at_ms", 0), "at_ms",
                              0, 3600000),
                   rotation_y_deg=_num(
                       a.get("rotation_y_deg", 0),
                       "rotation_y_deg", -360, 360))
    if kind == "composite_3d":
        out.update(
            background_color=_color(
                a.get("background_color") or "#101010",
                "background_color"),
            color=_color(a.get("color") or "#ffcc00", "color"),
            opacity=_num(a.get("opacity", 0.85), "opacity", 0.05, 1),
            rotation_y_deg=_num(a.get("rotation_y_deg", 25),
                                "rotation_y_deg", -360, 360))
    if kind == "scene_import":
        out["scene"] = _validate_scene(a.get("scene"))
    return out


# ------------------------------------------------------------------
# Rasterizer CPU minimal (triangles/lignes/points, profondeur)
# ------------------------------------------------------------------

class _Canvas:
    def __init__(self, width, height, bg=(0.08, 0.08, 0.12)):
        self.w, self.h = width, height
        self.bg = bytes(int(c * 255) for c in bg)
        self.px = bytearray(self.bg * (width * height))
        self.depth = [1e9] * (width * height)
        self.eye = (0.0, 0.6, 6.0)
        self.focal = (height / 2) / math.tan(math.radians(25))

    def project(self, p):
        d = (p[0] - self.eye[0], p[1] - self.eye[1],
             p[2] - self.eye[2])
        z = -d[2]
        if z <= 0.1:
            return None
        return (self.w / 2 + d[0] * self.focal / z,
                self.h / 2 - d[1] * self.focal / z, z)

    def _set(self, x, y, z, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = y * self.w + x
            if z < self.depth[i]:
                self.depth[i] = z
                o = i * 3
                self.px[o:o + 3] = bytes(
                    max(0, min(255, int(c * 255))) for c in rgb)

    def triangle(self, pts3, color_fn):
        proj = [self.project(p) for p in pts3]
        if not all(proj):
            return
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = proj
        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-9:
            return
        for y in range(max(0, int(min(y0, y1, y2))),
                       min(self.h - 1, int(max(y0, y1, y2))) + 1):
            for x in range(max(0, int(min(x0, x1, x2))),
                           min(self.w - 1,
                               int(max(x0, x1, x2))) + 1):
                w0 = ((y1 - y2) * (x - x2)
                      + (x2 - x1) * (y - y2)) / denom
                w1 = ((y2 - y0) * (x - x2)
                      + (x0 - x2) * (y - y2)) / denom
                w2 = 1 - w0 - w1
                if w0 < -0.01 or w1 < -0.01 or w2 < -0.01:
                    continue
                world = tuple(w0 * pts3[0][i] + w1 * pts3[1][i]
                              + w2 * pts3[2][i] for i in range(3))
                self._set(x, y, w0 * z0 + w1 * z1 + w2 * z2,
                          color_fn(world, (w0, w1, w2)))

    def line(self, p0, p1, rgb, thick=1):
        a, b = self.project(p0), self.project(p1)
        if not a or not b:
            return
        steps = max(2, int(max(abs(b[0] - a[0]),
                               abs(b[1] - a[1]))))
        for i in range(steps + 1):
            t = i / steps
            x = int(a[0] + (b[0] - a[0]) * t)
            y = int(a[1] + (b[1] - a[1]) * t)
            z = a[2] + (b[2] - a[2]) * t
            for dy in range(-thick, thick + 1):
                for dx in range(-thick, thick + 1):
                    self._set(x + dx, y + dy, z, rgb)

    def disc(self, center, radius, rgb):
        proj = self.project(center)
        if not proj:
            return
        r = max(2, int(self.focal * radius / proj[2]))
        for y in range(int(proj[1]) - r, int(proj[1]) + r + 1):
            for x in range(int(proj[0]) - r, int(proj[0]) + r + 1):
                d2 = ((x - proj[0]) / r) ** 2 \
                    + ((y - proj[1]) / r) ** 2
                if d2 <= 1:
                    shade = 0.55 + 0.45 * math.sqrt(1 - d2)
                    self._set(x, y, proj[2] - radius
                              * math.sqrt(1 - d2),
                              tuple(c * shade for c in rgb))

    def stats(self):
        total = self.w * self.h
        non_bg = sum(1 for i in range(total)
                     if self.px[i * 3:i * 3 + 3] != self.bg)
        return {"non_background_ratio": round(non_bg / total, 4),
                "mean_rgb": [round(sum(self.px[i::3]) / total, 2)
                             for i in range(3)]}


def _png(pixels: bytes, width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + pixels[y * width * 3:
                                     (y + 1) * width * 3]
                   for y in range(height))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)
                              & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                         8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def _rot_y(p, deg):
    a = math.radians(deg)
    return (p[0] * math.cos(a) + p[2] * math.sin(a), p[1],
            -p[0] * math.sin(a) + p[2] * math.cos(a))


def _shade(base, normal):
    light = (0.45, 0.8, 0.6)
    n = math.sqrt(sum(c * c for c in normal)) or 1.0
    diff = max(0.0, sum(normal[i] * light[i] for i in range(3))
               / n)
    k = 0.35 + 0.75 * diff
    return tuple(min(1.0, c * k) for c in base)


def _draw_mesh(canvas, verts, faces, color, rot_y=0.0,
               offset=(0.0, 0.0, 0.0), scale=1.0, color_fn=None):
    pts = []
    for v in verts:
        p = _rot_y(tuple(c * scale for c in v), rot_y)
        pts.append(tuple(p[i] + offset[i] for i in range(3)))
    base = _rgb(color)
    for face in faces:
        tri = [pts[i] for i in face]
        u = tuple(tri[1][i] - tri[0][i] for i in range(3))
        v = tuple(tri[2][i] - tri[0][i] for i in range(3))
        normal = (u[1] * v[2] - u[2] * v[1],
                  u[2] * v[0] - u[0] * v[2],
                  u[0] * v[1] - u[1] * v[0])
        if color_fn is not None:
            canvas.triangle(tri, color_fn)
        else:
            shaded = _shade(base, normal)
            canvas.triangle(tri, lambda w, b, c=shaded: c)
    return pts


_CUBE_V = [(-.7, -.7, -.7), (.7, -.7, -.7), (.7, .7, -.7),
           (-.7, .7, -.7), (-.7, -.7, .7), (.7, -.7, .7),
           (.7, .7, .7), (-.7, .7, .7)]
_CUBE_F = [(4, 5, 6), (4, 6, 7), (1, 0, 3), (1, 3, 2),
           (5, 1, 2), (5, 2, 6), (0, 4, 7), (0, 7, 3),
           (7, 6, 2), (7, 2, 3), (0, 1, 5), (0, 5, 4)]


def _fit_scale(verts):
    size = max(max(v[i] for v in verts) - min(v[i] for v in verts)
               for i in range(3)) or 1.0
    center = tuple((max(v[i] for v in verts)
                    + min(v[i] for v in verts)) / 2
                   for i in range(3))
    return 2.2 / size, center


# ------------------------------------------------------------------
# Simulations verlet / collisions (mesurées, bornées)
# ------------------------------------------------------------------

def _sim_cloth(grid, steps, wind):
    n = grid
    rest = 2.4 / (n - 1)
    pos = [[-1.2 + i * rest, 1.2 - j * rest, 0.0]
           for j in range(n) for i in range(n)]
    prev = [p[:] for p in pos]
    start = [p[:] for p in pos]
    dt = 1 / 60
    for step in range(steps):
        gust = wind * (0.7 + 0.3 * math.sin(step * 0.11))
        for idx, p in enumerate(pos):
            if idx < n:  # rangée du haut épinglée
                continue
            vel = [(p[i] - prev[idx][i]) * 0.98 for i in range(3)]
            prev[idx] = p[:]
            p[0] += vel[0]
            p[1] += vel[1] - 4.5 * dt * dt
            p[2] += vel[2] + gust * dt * dt * 3.0
        for _ in range(3):
            for j in range(n):
                for i in range(n):
                    for di, dj in ((1, 0), (0, 1)):
                        if i + di >= n or j + dj >= n:
                            continue
                        a, b = j * n + i, (j + dj) * n + i + di
                        delta = [pos[b][k] - pos[a][k]
                                 for k in range(3)]
                        dist = math.sqrt(sum(c * c for c in delta)) \
                            or 1e-9
                        diff = (dist - rest) / dist * 0.5
                        for k in range(3):
                            if a >= n:
                                pos[a][k] += delta[k] * diff
                            if b >= n:
                                pos[b][k] -= delta[k] * diff
    max_disp = max(math.dist(pos[i], start[i])
                   for i in range(len(pos)))
    max_stretch = 0.0
    for j in range(n):
        for i in range(n):
            for di, dj in ((1, 0), (0, 1)):
                if i + di < n and j + dj < n:
                    d = math.dist(pos[j * n + i],
                                  pos[(j + dj) * n + i + di])
                    max_stretch = max(max_stretch, d / rest)
    stable = all(math.isfinite(c) for p in pos for c in p) \
        and max_stretch < 2.0
    return pos, {"grid": n, "steps": steps, "wind": wind,
                 "max_displacement": round(max_disp, 4),
                 "max_stretch_ratio": round(max_stretch, 4),
                 "stable": stable}


def _sim_hair(strands, segments, steps, wind):
    rng = random.Random(42)
    seg_len = 1.6 / segments
    chains = []
    for s in range(strands):
        x = -1.0 + 2.0 * (s % 20) / 19 if strands > 1 else 0.0
        z = -0.3 + 0.6 * rng.random()
        chains.append([[x, 1.3 - k * seg_len, z]
                       for k in range(segments + 1)])
    prev = [[p[:] for p in chain] for chain in chains]
    start_tips = [chain[-1][:] for chain in chains]
    dt = 1 / 60
    for step in range(steps):
        gust = wind * (0.7 + 0.3 * math.sin(step * 0.13))
        for ci, chain in enumerate(chains):
            for k in range(1, len(chain)):
                p = chain[k]
                vel = [(p[i] - prev[ci][k][i]) * 0.97
                       for i in range(3)]
                prev[ci][k] = p[:]
                p[0] += vel[0] + gust * dt * dt * 2.0 * (
                    0.7 + 0.6 * ((ci * 37) % 10) / 9)
                p[1] += vel[1] - 4.5 * dt * dt
                p[2] += vel[2]
            for _ in range(3):
                for k in range(1, len(chain)):
                    a, b = chain[k - 1], chain[k]
                    delta = [b[i] - a[i] for i in range(3)]
                    dist = math.sqrt(sum(c * c for c in delta)) \
                        or 1e-9
                    diff = (dist - seg_len) / dist
                    if k == 1:
                        for i in range(3):
                            b[i] -= delta[i] * diff
                    else:
                        for i in range(3):
                            a[i] += delta[i] * diff * 0.5
                            b[i] -= delta[i] * diff * 0.5
    tips = [math.dist(chains[i][-1], start_tips[i])
            for i in range(strands)]
    stable = all(math.isfinite(c) for chain in chains
                 for p in chain for c in p)
    return chains, {
        "strands": strands, "segments": segments, "steps": steps,
        "wind": wind,
        "tip_displacement_mean": round(sum(tips) / len(tips), 4),
        "tip_displacement_max": round(max(tips), 4),
        "stable": stable}


def _sim_collisions(count, steps, seed, restitution):
    rng = random.Random(seed)
    balls = []
    for i in range(count):
        balls.append({
            "p": [-1.5 + 3.0 * i / max(1, count - 1),
                  0.8 + 0.45 * (i % 3), rng.uniform(-0.3, 0.3)],
            "v": [rng.uniform(-0.8, 0.8), 0.0,
                  rng.uniform(-0.3, 0.3)],
            "r": 0.32})
    floor_y = -1.1
    dt = 1 / 60
    collisions = 0
    max_pen = 0.0
    for _ in range(steps):
        for b in balls:
            b["v"][1] -= 5.0 * dt
            for i in range(3):
                b["p"][i] += b["v"][i] * dt
            if b["p"][1] - b["r"] < floor_y:
                max_pen = max(max_pen,
                              floor_y - (b["p"][1] - b["r"]))
                b["p"][1] = floor_y + b["r"]
                if b["v"][1] < 0:
                    b["v"][1] = -b["v"][1] * restitution
                    collisions += 1
            for axis, lim in ((0, 1.9), (2, 1.2)):
                if abs(b["p"][axis]) + b["r"] > lim:
                    b["p"][axis] = math.copysign(lim - b["r"],
                                                 b["p"][axis])
                    b["v"][axis] = -b["v"][axis] * restitution
                    collisions += 1
        for i in range(count):
            for j in range(i + 1, count):
                a, b = balls[i], balls[j]
                delta = [b["p"][k] - a["p"][k] for k in range(3)]
                dist = math.sqrt(sum(c * c for c in delta))
                min_dist = a["r"] + b["r"]
                if 1e-9 < dist < min_dist:
                    max_pen = max(max_pen, min_dist - dist)
                    nvec = [c / dist for c in delta]
                    push = (min_dist - dist) / 2
                    for k in range(3):
                        a["p"][k] -= nvec[k] * push
                        b["p"][k] += nvec[k] * push
                    rel = sum((b["v"][k] - a["v"][k]) * nvec[k]
                              for k in range(3))
                    if rel < 0:
                        impulse = -(1 + restitution) * rel / 2
                        for k in range(3):
                            a["v"][k] -= impulse * nvec[k]
                            b["v"][k] += impulse * nvec[k]
                        collisions += 1
    # Pénétration résiduelle mesurée après résolution.
    residual = 0.0
    for i in range(count):
        residual = max(residual, floor_y
                       - (balls[i]["p"][1] - balls[i]["r"]))
        for j in range(i + 1, count):
            residual = max(residual, balls[i]["r"] + balls[j]["r"]
                           - math.dist(balls[i]["p"],
                                       balls[j]["p"]))
    kinetic = sum(0.5 * sum(c * c for c in b["v"]) for b in balls)
    stable = all(math.isfinite(c) for b in balls
                 for c in b["p"] + b["v"])
    return balls, {
        "count": count, "steps": steps, "seed": seed,
        "restitution": restitution, "collisions": collisions,
        "max_penetration": round(max(0.0, residual), 5),
        "penetration_before_resolve_max": round(max_pen, 5),
        "kinetic_energy": round(kinetic, 4), "stable": stable}


def _asset_frame(bundle: Path, doc: dict, asset_id: str,
                 at_ms: int, width=160, height=90):
    asset = next((x for x in doc.get("assets") or []
                  if str(x.get("id")) == asset_id), None)
    if asset is None:
        raise FallbackError(
            "asset_not_found",
            f"Asset introuvable dans le projet : {asset_id}. "
            "Voir yourcut.asset_list.")
    rel = next((p for p in asset.get("paths") or []
                if isinstance(p, str)), None)
    src = (bundle / rel).resolve() if rel else None
    if src is None or bundle.resolve() not in src.parents \
            or not src.is_file() or src.is_symlink():
        raise FallbackError(
            "asset_file_missing",
            "Fichier de l'asset absent du bundle (hors-ligne).")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FallbackError(
            "ffmpeg_absent",
            "ffmpeg absent : projection vidéo impossible, dit "
            "honnêtement.")
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
         "-ss", str(at_ms / 1000), "-i", str(src),
         "-frames:v", "1", "-vf", f"scale={width}:{height}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, timeout=60)
    if proc.returncode != 0 or len(proc.stdout) < width * height * 3:
        raise FallbackError(
            "asset_undecodable",
            "Frame vidéo illisible à at_ms (ffmpeg).")
    return proc.stdout[:width * height * 3], width, height


def execute_fallback(bundle: Path, doc: dict, scene: dict,
                     spec: dict, width: int, height: int,
                     render_scene_fn) -> dict:
    """Exécute le fallback approuvé ; écrit le PNG dans renders/."""
    kind = spec["kind"]
    matrice_id = FALLBACK_KINDS[kind]
    t0 = time.perf_counter()
    measurements: dict[str, Any] = {}
    imported_objects = None

    if kind == "render_cpu":
        pixels, stats = render_scene_fn(scene, width, height, 0)
        canvas_stats = stats
        png = _png(pixels, width, height)
        measurements = {"objects": stats["objects"],
                        "lights": stats["lights"],
                        "triangles_approx": stats["objects"] * 12}
    else:
        bg = _rgb(spec["background_color"]) \
            if kind == "composite_3d" else (0.08, 0.08, 0.12)
        canvas = _Canvas(width, height, bg)
        if kind in ("model_import", "model_preview"):
            verts, faces = _parse_obj(spec["obj_text"])
            scale, center = _fit_scale(verts)
            centered = [tuple((v[i] - center[i]) for i in range(3))
                        for v in verts]
            bbox = [round(max(v[i] for v in verts)
                          - min(v[i] for v in verts), 4)
                    for i in range(3)]
            if kind == "model_import":
                _draw_mesh(canvas, centered, faces, spec["color"],
                           rot_y=spec["rotation_y_deg"], scale=scale)
                measurements = {"vertices": len(verts),
                                "faces": len(faces),
                                "bbox_size": bbox}
            else:
                angles = spec["angles_deg"]
                hashes = []
                cols = len(angles)
                for ci, angle in enumerate(angles):
                    sub = _Canvas(width // cols, height)
                    _draw_mesh(sub, centered, faces, spec["color"],
                               rot_y=angle, scale=scale * 0.8)
                    hashes.append(hashlib.sha256(
                        bytes(sub.px)).hexdigest()[:12])
                    for y in range(height):
                        src_row = y * sub.w * 3
                        dst = (y * width + ci * sub.w) * 3
                        canvas.px[dst:dst + sub.w * 3] = \
                            sub.px[src_row:src_row + sub.w * 3]
                measurements = {
                    "vertices": len(verts), "faces": len(faces),
                    "bbox_size": bbox, "views": cols,
                    "angles_deg": angles,
                    "view_hashes_distinct": len(set(hashes))}
        elif kind == "cloth":
            pos, measurements = _sim_cloth(
                spec["grid"], spec["steps"], spec["wind"])
            n = spec["grid"]
            base = _rgb(spec["color"])
            for j in range(n - 1):
                for i in range(n - 1):
                    quad = [tuple(pos[j * n + i]),
                            tuple(pos[j * n + i + 1]),
                            tuple(pos[(j + 1) * n + i + 1]),
                            tuple(pos[(j + 1) * n + i])]
                    shade = 0.55 + 0.45 * ((i + j) % 2)
                    rgb = tuple(c * shade for c in base)
                    canvas.triangle(quad[:3],
                                    lambda w, b, c=rgb: c)
                    canvas.triangle([quad[0], quad[2], quad[3]],
                                    lambda w, b, c=rgb: c)
        elif kind == "hair":
            chains, measurements = _sim_hair(
                spec["strands"], spec["segments"], spec["steps"],
                spec["wind"])
            rgb = _rgb(spec["color"])
            rgb = tuple(min(1.0, c * 1.8 + 0.08) for c in rgb)
            for chain in chains:
                for k in range(len(chain) - 1):
                    canvas.line(tuple(chain[k]),
                                tuple(chain[k + 1]), rgb, thick=0)
            # Tête repère pour situer les racines.
            canvas.disc((0, 1.45, 0), 0.35, (0.85, 0.7, 0.55))
        elif kind == "collisions":
            balls, measurements = _sim_collisions(
                spec["count"], spec["steps"], spec["seed"],
                spec["restitution"])
            palette = ["#e74c3c", "#3498db", "#2ecc71", "#f39c12",
                       "#9b59b6", "#1abc9c"]
            # Sol.
            canvas.triangle([(-2.2, -1.1, -1.2), (2.2, -1.1, -1.2),
                             (2.2, -1.1, 1.2)],
                            lambda w, b: (0.3, 0.3, 0.35))
            canvas.triangle([(-2.2, -1.1, -1.2), (2.2, -1.1, 1.2),
                             (-2.2, -1.1, 1.2)],
                            lambda w, b: (0.3, 0.3, 0.35))
            for i, ball in enumerate(balls):
                canvas.disc(tuple(ball["p"]), ball["r"],
                            _rgb(palette[i % len(palette)]))
        elif kind == "texture_projection":
            ca, cb = _rgb(spec["color_a"]), _rgb(spec["color_b"])
            scale = spec["scale"]
            pattern = spec["pattern"]

            def proj_fn(world, bary):
                # Projection projective depuis l'axe du projecteur
                # (plan x/y monde) : la texture suit la surface.
                u = (world[0] / 1.4 + 0.5) * scale
                v = (world[1] / 1.4 + 0.5) * scale
                if pattern == "checker":
                    hit = (int(u) + int(v)) % 2 == 0
                elif pattern == "stripes":
                    hit = int(u) % 2 == 0
                else:
                    du, dv = u % 1 - 0.5, v % 1 - 0.5
                    hit = du * du + dv * dv < 0.09
                return ca if hit else cb

            _draw_mesh(canvas, _CUBE_V, _CUBE_F, "#ffffff",
                       rot_y=spec["rotation_y_deg"],
                       color_fn=proj_fn)
            measurements = {"pattern": pattern, "scale": scale,
                            "color_a": spec["color_a"],
                            "color_b": spec["color_b"]}
        elif kind == "video_projection":
            frame, fw, fh = _asset_frame(
                bundle, doc, spec["asset_id"], spec["at_ms"])

            def video_fn(world, bary):
                u = min(0.999, max(0.0, world[0] / 1.4 + 0.5))
                v = min(0.999, max(0.0, 0.5 - world[1] / 1.4))
                o = (int(v * fh) * fw + int(u * fw)) * 3
                return tuple(frame[o + i] / 255.0
                             for i in range(3))

            _draw_mesh(canvas, _CUBE_V, _CUBE_F, "#ffffff",
                       rot_y=spec["rotation_y_deg"],
                       color_fn=video_fn)
            measurements = {
                "source_asset_id": spec["asset_id"],
                "at_ms": spec["at_ms"],
                "frame_size": [fw, fh],
                "frame_sha256": hashlib.sha256(frame).hexdigest()}
        elif kind == "composite_3d":
            layer = _Canvas(width, height, (0, 0, 0))
            _draw_mesh(layer, _CUBE_V, _CUBE_F, spec["color"],
                       rot_y=spec["rotation_y_deg"])
            opacity = spec["opacity"]
            covered = 0
            total = width * height
            for i in range(total):
                if layer.depth[i] < 1e8:
                    covered += 1
                    o = i * 3
                    for c in range(3):
                        canvas.px[o + c] = int(
                            layer.px[o + c] * opacity
                            + canvas.px[o + c] * (1 - opacity))
            measurements = {
                "opacity": opacity,
                "background_color": spec["background_color"],
                "alpha_coverage_ratio": round(covered / total, 4),
                "background_preserved_ratio": round(
                    1 - covered / total, 4)}
        elif kind == "scene_import":
            imported_objects = spec["scene"]["objects"]
            for obj in imported_objects:
                verts = [tuple(v[i] * obj["scale"]["xyz"[i]]
                               for i in range(3))
                         for v in _CUBE_V]
                # Rotation Y appliquée (x/z ignorées au rendu
                # fallback, persistées telles quelles).
                _draw_mesh(
                    canvas, verts, _CUBE_F, obj["color"],
                    rot_y=obj["rotation_deg"]["y"],
                    offset=tuple(obj["position"][a] for a in "xyz"))
            measurements = {
                "objects_imported": len(imported_objects),
                "object_ids": [o["object_id"]
                               for o in imported_objects]}
        canvas_stats = canvas.stats()
        png = _png(bytes(canvas.px), width, height)

    measurements["render_ms"] = round(
        (time.perf_counter() - t0) * 1000, 2)
    digest = hashlib.sha256(png).hexdigest()
    out_dir = bundle / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"fallback-{kind}-{digest[:12]}.png"
    (out_dir / name).write_bytes(png)
    result = {
        "file": f"renders/{name}", "sha256": digest,
        "size_bytes": len(png), "width": width, "height": height,
        "matrice_id": matrice_id, "fallback_kind": kind,
        "engine": "procedural_local_cpu",
        "blender_used": False, "gpu_used": False,
        "matrix_promotable": MATRIX_PROMOTABLE[matrice_id],
        "limite_fr": _LIMITES[matrice_id],
        "measurements": measurements,
        **{k: canvas_stats[k] for k in
           ("non_background_ratio", "mean_rgb")
           if k in canvas_stats},
    }
    if imported_objects is not None:
        result["_imported_objects"] = imported_objects
    return result


# ------------------------------------------------------------------
# Audio spatial 5.1 local mesuré (802, jamais Atmos)
# ------------------------------------------------------------------

_SPEAKERS = (("FL", -30.0), ("FR", 30.0), ("FC", 0.0),
             ("LFE", None), ("SL", -110.0), ("SR", 110.0))


def spatialize_51(source: Path, out: Path, azimuth_deg: float,
                  elevation_deg: float, distance_m: float,
                  duration_s: float) -> dict:
    """Spatialise une source mono/stéréo en WAV 5.1 mesuré.

    Gains par cosinus d'angle vers chaque enceinte (azimut),
    élévation repliée en balance avant/arrière (aucun canal
    hauteur en 5.1, dit honnêtement), atténuation 1/distance,
    LFE = passe-bas moyenne mobile. Ce n'est pas Dolby Atmos :
    aucun objet, aucune métadonnée, aucune licence.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FallbackError(
            "ffmpeg_absent",
            "ffmpeg absent : audio spatial impossible, dit "
            "honnêtement.")
    rate = 48000
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-v", "error",
         "-i", str(source), "-t", str(duration_s),
         "-ac", "1", "-ar", str(rate),
         "-f", "f32le", "-"],
        capture_output=True, timeout=120)
    if proc.returncode != 0 or len(proc.stdout) < 4:
        raise FallbackError(
            "asset_undecodable",
            "Source audio illisible pour la spatialisation.")
    n = len(proc.stdout) // 4
    samples = struct.unpack(f"<{n}f", proc.stdout[:n * 4])
    # Normalisation douce anti-clip avant gains.
    peak = max((abs(s) for s in samples), default=0.0) or 1.0
    norm = min(1.0, 0.9 / peak)
    atten = 1.0 / max(0.5, distance_m)
    el = math.radians(elevation_deg)
    gains = {}
    for name, angle in _SPEAKERS:
        if angle is None:
            gains[name] = 0.5 * atten
            continue
        diff = math.radians(azimuth_deg - angle)
        g = max(0.0, math.cos(diff)) ** 2
        if name in ("FL", "FR", "FC"):
            g *= math.cos(el) ** 2
        else:
            g = g * (0.6 + 0.4 * abs(math.sin(el))) \
                + 0.15 * abs(math.sin(el)) * max(
                    0.0, math.cos(diff))
        gains[name] = g * atten
    total_gain = math.sqrt(sum(g * g for g in gains.values())) or 1.0
    gains = {k: v / total_gain for k, v in gains.items()}
    # LFE passe-bas (moyenne mobile 48 échantillons ~1 kHz).
    lfe = []
    acc = 0.0
    window = 48
    for i, s in enumerate(samples):
        acc += s
        if i >= window:
            acc -= samples[i - window]
        lfe.append(acc / min(i + 1, window))
    order = [name for name, _ in _SPEAKERS]
    frames = bytearray()
    sums = {name: 0.0 for name in order}
    for i, s in enumerate(samples):
        for name in order:
            value = (lfe[i] if name == "LFE" else s) \
                * gains[name] * norm
            value = max(-1.0, min(1.0, value))
            sums[name] += value * value
            frames += struct.pack("<h", int(value * 32767))
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(6)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(frames))
    rms_db = {}
    for name in order:
        rms = math.sqrt(sums[name] / max(1, n))
        rms_db[name] = round(20 * math.log10(rms), 2) \
            if rms > 1e-9 else -120.0
    return {
        "matrice_id": 802, "atmos": False,
        "matrix_promotable": False,
        "layout": "5.1 (FL FR FC LFE SL SR)",
        "channels": 6, "sample_rate_hz": rate,
        "duration_s": round(n / rate, 3),
        "azimuth_deg": azimuth_deg,
        "elevation_deg": elevation_deg,
        "distance_m": distance_m,
        "speaker_gains": {k: round(v, 4)
                          for k, v in gains.items()},
        "channel_rms_db": rms_db,
        "limite_fr": "Audio spatial 5.1 local mesuré, PAS Dolby "
                     "Atmos : aucun objet audio, aucun canal "
                     "hauteur (élévation repliée avant/arrière), "
                     "aucune licence Dolby ; 802 reste non "
                     "promouvable en Atmos.",
    }
