"""Lot wave35 (2026-12-27) — templates/3D/formats, procédural local.

IDs MATRICE a_creer faisables localement, branchés sur les outils
existants (aucun nouvel outil MCP) via ``params.wave35`` typé de
``yourcut.clip_create`` / ``yourcut.clip_update`` /
``yourcut.template_montage_create`` :

747 réfraction, 752 rigging 3D, 754 fluides, 755 fumée, 756 feu,
760 suivi de caméra, 761 reconstruction de scène,
769 rendu distribué, 770 prévisualisation 3D,
775 ProRes RAW (décodage seul), 778 CineForm, 780 MPEG-4 Part 2.

Honnêteté : tout est **procédural local étiqueté**
(``procedural_local``) — approximation 2D/particules déterministe
rendue en PNG (stdlib), FK de squelette, suivi par médiane de
déplacements, chunks « workers » simulés localement en séquentiel.
Ce n'est ni Blender/Cycles, ni Mantaflow, ni COLMAP/OpenCV, ni une
ferme de rendu réseau, ni un viewport temps réel. Les formats
778/780 passent par le FFmpeg système (cfhd / mpeg4 Part 2 réels,
vérifiés ffprobe) ; 775 est decode-only (aucun encodeur
prores_raw), import réel seulement si un échantillon ProRes RAW
est fourni sous la racine du serveur.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import random
import re
import shutil
import struct
import subprocess
import time
import zlib
from pathlib import Path
from typing import Any

__all__ = ["Wave35Error", "WAVE35_KINDS", "normalize_wave35",
           "execute_wave35", "format_capabilities"]

WAVE35_KINDS = {
    "refraction": 747, "rigging3d": 752, "fluid": 754,
    "smoke": 755, "fire": 756, "camera_track": 760,
    "scene_reconstruct": 761, "render_distributed": 769,
    "preview3d": 770, "prores_raw": 775, "cineform": 778,
    "mpeg4_part2": 780,
}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

# Clés autorisées par kind (schéma fermé, refus avant approbation).
_KEYS = {
    "refraction": {"ior", "bounces", "tint", "radius"},
    "rigging3d": {"preset", "bones", "pose"},
    "fluid": {"particles", "viscosity", "gravity"},
    "smoke": {"particles", "buoyancy", "turbulence"},
    "fire": {"particles", "buoyancy", "turbulence"},
    "camera_track": {"points"},
    "scene_reconstruct": {"points", "focal_px", "baseline_m"},
    "render_distributed": {"workers", "total_frames"},
    "preview3d": {"angles_deg", "objects"},
    "prores_raw": {"input_file"},
    "cineform": set(), "mpeg4_part2": set(),
}
_COMMON = {"kind", "width", "height", "frames", "seed"}


class Wave35Error(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> Wave35Error:
    return Wave35Error("invalid_argument", message)


def _num(value, champ, mini, maxi):
    if (isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise _bad(f"params.wave35.{champ} doit être un nombre fini.")
    if not mini <= value <= maxi:
        raise _bad(f"params.wave35.{champ} hors [{mini}, {maxi}].")
    return float(value)


def _int(value, champ, mini, maxi):
    if isinstance(value, bool) or not isinstance(value, int):
        raise _bad(f"params.wave35.{champ} doit être un entier.")
    if not mini <= value <= maxi:
        raise _bad(f"params.wave35.{champ} hors [{mini}, {maxi}].")
    return value


def _vec(value, champ, n=3, maxi=100.0):
    if (not isinstance(value, (list, tuple)) or len(value) != n):
        raise _bad(f"params.wave35.{champ} doit être [{n} nombres].")
    return [_num(v, champ, -maxi, maxi) for v in value]


def normalize_wave35(spec: Any, root: Path | None = None) -> dict:
    """Valide/normalise params.wave35 ; aucun rendu ici."""
    if not isinstance(spec, dict):
        raise _bad("params.wave35 doit être un objet.")
    kind = spec.get("kind")
    if kind not in WAVE35_KINDS:
        raise _bad(f"params.wave35.kind hors {sorted(WAVE35_KINDS)}.")
    unknown = sorted(set(spec) - _COMMON - _KEYS[kind])
    if unknown:
        raise _bad("params.wave35 clé(s) non autorisée(s) pour "
                   f"{kind} : {', '.join(unknown)}")
    small = kind in ("fluid", "smoke", "fire", "preview3d",
                     "render_distributed", "cineform",
                     "mpeg4_part2", "prores_raw")
    out: dict[str, Any] = {
        "kind": kind, "matrice_id": WAVE35_KINDS[kind],
        "label": "procedural_local",
        "width": _int(spec.get("width", 256), "width", 64,
                      320 if small else 640),
        "height": _int(spec.get("height", 144), "height", 64,
                       180 if small else 360),
        "frames": _int(spec.get("frames", 8), "frames", 1, 24),
        "seed": _int(spec.get("seed", 35), "seed", 0, 10 ** 9),
    }
    if kind == "refraction":
        tint = spec.get("tint", "#bfe3ff")
        if not isinstance(tint, str) or not _HEX.match(tint):
            raise _bad("params.wave35.tint doit être #rrggbb.")
        out.update(ior=_num(spec.get("ior", 1.5), "ior", 1.0, 2.5),
                   bounces=_int(spec.get("bounces", 2), "bounces",
                                0, 8),
                   tint=tint.lower(),
                   radius=_num(spec.get("radius", 0.34), "radius",
                               0.05, 0.48))
    elif kind == "rigging3d":
        out.update(_normalize_rig(spec))
    elif kind in ("fluid", "smoke", "fire"):
        out["particles"] = _int(spec.get("particles", 400),
                                "particles", 10, 2000)
        if kind == "fluid":
            out["viscosity"] = _num(spec.get("viscosity", 0.05),
                                    "viscosity", 0, 1)
            out["gravity"] = _num(spec.get("gravity", 9.8),
                                  "gravity", 0, 30)
        else:
            out["buoyancy"] = _num(spec.get("buoyancy", 1.0),
                                   "buoyancy", -5, 5)
            out["turbulence"] = _num(spec.get("turbulence", 0.4),
                                     "turbulence", 0, 2)
    elif kind == "camera_track":
        out["points"] = _normalize_track_points(spec.get("points"))
    elif kind == "scene_reconstruct":
        out["points"] = _normalize_scene_points(spec.get("points"))
        out["focal_px"] = _num(spec.get("focal_px", 400),
                               "focal_px", 50, 5000)
        out["baseline_m"] = _num(spec.get("baseline_m", 0.2),
                                 "baseline_m", 0.01, 10)
    elif kind == "render_distributed":
        out["workers"] = _int(spec.get("workers", 4), "workers",
                              2, 8)
        out["total_frames"] = _int(spec.get("total_frames", 24),
                                   "total_frames", 2, 96)
    elif kind == "preview3d":
        angles = spec.get("angles_deg", [0, 45, 90, 135])
        if not isinstance(angles, list) or not 1 <= len(angles) <= 8:
            raise _bad("params.wave35.angles_deg : 1 à 8 angles.")
        out["angles_deg"] = [_num(a, "angles_deg", -360, 360)
                             for a in angles]
        out["objects"] = _normalize_objects(spec.get("objects"))
    elif kind == "prores_raw":
        raw = spec.get("input_file")
        if raw is not None:
            if (not isinstance(raw, str) or not raw
                    or Path(raw).is_absolute()
                    or ".." in Path(raw).parts):
                raise _bad("params.wave35.input_file doit être un "
                           "chemin relatif confiné à la racine.")
            out["input_file"] = raw
            if root is not None and not (Path(root) / raw).is_file():
                raise Wave35Error(
                    "input_not_found",
                    f"Échantillon ProRes RAW introuvable : {raw}")
        _require_ffmpeg(kind)
    elif kind in ("cineform", "mpeg4_part2"):
        _require_ffmpeg(kind)
    return out


def _normalize_rig(spec) -> dict:
    preset = spec.get("preset", "humanoid_simple")
    if preset not in ("humanoid_simple", "chain", "custom"):
        raise _bad("params.wave35.preset invalide.")
    bones = spec.get("bones")
    if preset == "custom" and not bones:
        raise _bad("params.wave35.bones requis si preset=custom.")
    if bones is None:
        bones = _preset_bones(preset)
    if not isinstance(bones, list) or not 1 <= len(bones) <= 64:
        raise _bad("params.wave35.bones : 1 à 64 os.")
    seen, out = set(), []
    for i, bone in enumerate(bones):
        if not isinstance(bone, dict) \
                or set(bone) - {"name", "parent", "rest"}:
            raise _bad(f"params.wave35.bones[{i}] invalide.")
        name, parent = bone.get("name"), bone.get("parent")
        if not isinstance(name, str) or not _ID.match(name) \
                or name in seen:
            raise _bad(f"params.wave35.bones[{i}].name invalide/"
                       "dupliqué.")
        if parent is not None and parent not in seen:
            raise _bad(f"params.wave35.bones[{i}].parent doit "
                       "précéder l'os (hiérarchie acyclique).")
        seen.add(name)
        out.append({"name": name, "parent": parent,
                    "rest": _vec(bone.get("rest", [0, 0, 0]),
                                 f"bones[{i}].rest")})
    pose = spec.get("pose") or {}
    if not isinstance(pose, dict) or set(pose) - seen:
        raise _bad("params.wave35.pose : os inconnu.")
    return {"preset": preset, "bones": out,
            "pose": {k: _vec(v, f"pose.{k}", maxi=360)
                     for k, v in pose.items()}}


def _preset_bones(preset):
    if preset == "chain":
        return [{"name": f"seg{i}", "parent": f"seg{i-1}" if i else None,
                 "rest": [0, 0.4, 0]} for i in range(5)]
    return [
        {"name": "hips", "parent": None, "rest": [0, 0, 0]},
        {"name": "spine", "parent": "hips", "rest": [0, 0.5, 0]},
        {"name": "head", "parent": "spine", "rest": [0, 0.5, 0]},
        {"name": "arm_l", "parent": "spine", "rest": [-0.45, 0.35, 0]},
        {"name": "hand_l", "parent": "arm_l", "rest": [-0.4, -0.1, 0]},
        {"name": "arm_r", "parent": "spine", "rest": [0.45, 0.35, 0]},
        {"name": "hand_r", "parent": "arm_r", "rest": [0.4, -0.1, 0]},
        {"name": "leg_l", "parent": "hips", "rest": [-0.2, -0.6, 0]},
        {"name": "foot_l", "parent": "leg_l", "rest": [0, -0.6, 0.1]},
        {"name": "leg_r", "parent": "hips", "rest": [0.2, -0.6, 0]},
        {"name": "foot_r", "parent": "leg_r", "rest": [0, -0.6, 0.1]},
    ]


def _normalize_track_points(points):
    if points is None:
        return None  # entrée synthétique étiquetée à l'exécution
    if not isinstance(points, list) or not 1 <= len(points) <= 200:
        raise _bad("params.wave35.points : 1 à 200 points.")
    out = []
    for i, point in enumerate(points):
        if not isinstance(point, dict) \
                or set(point) - {"id", "observations"}:
            raise _bad(f"params.wave35.points[{i}] invalide.")
        obs = point.get("observations")
        if not isinstance(obs, list) or len(obs) < 2:
            raise _bad(f"params.wave35.points[{i}].observations "
                       ">= 2 requis.")
        rows = []
        for row in obs:
            if not isinstance(row, (list, tuple)) or len(row) != 3:
                raise _bad("observation = [frame, x, y].")
            rows.append([_int(row[0], "observation.frame", 0, 100000)
                         if isinstance(row[0], int) else
                         int(_num(row[0], "observation.frame",
                                  0, 100000)),
                         _num(row[1], "observation.x", -10000, 10000),
                         _num(row[2], "observation.y", -10000, 10000)])
        out.append({"id": str(point.get("id") or f"p{i+1}")[:64],
                    "observations": sorted(rows)})
    return out


def _normalize_scene_points(points):
    if points is None:
        return None
    if not isinstance(points, list) or not 1 <= len(points) <= 500:
        raise _bad("params.wave35.points : 1 à 500 points.")
    out = []
    for i, point in enumerate(points):
        if not isinstance(point, dict) \
                or set(point) - {"id", "x", "y", "disparity"}:
            raise _bad(f"params.wave35.points[{i}] invalide.")
        out.append({
            "id": str(point.get("id") or f"s{i+1}")[:64],
            "x": _num(point.get("x"), f"points[{i}].x", -10000, 10000),
            "y": _num(point.get("y"), f"points[{i}].y", -10000, 10000),
            "disparity": _num(point.get("disparity"),
                              f"points[{i}].disparity", 0.01, 10000)})
    return out


def _normalize_objects(objects):
    if objects is None:
        return [{"shape": "sphere", "position": [-0.6, 0, 0],
                 "size": 0.55, "color": "#93c5fd"},
                {"shape": "box", "position": [0.7, -0.1, 0.2],
                 "size": 0.7, "color": "#f59e0b"}]
    if not isinstance(objects, list) or not 1 <= len(objects) <= 16:
        raise _bad("params.wave35.objects : 1 à 16 objets.")
    out = []
    for i, obj in enumerate(objects):
        if not isinstance(obj, dict) \
                or set(obj) - {"shape", "position", "size", "color"} \
                or obj.get("shape") not in ("sphere", "box"):
            raise _bad(f"params.wave35.objects[{i}] invalide.")
        color = obj.get("color", "#93c5fd")
        if not isinstance(color, str) or not _HEX.match(color):
            raise _bad(f"params.wave35.objects[{i}].color #rrggbb.")
        out.append({"shape": obj["shape"],
                    "position": _vec(obj.get("position", [0, 0, 0]),
                                     f"objects[{i}].position"),
                    "size": _num(obj.get("size", 0.5),
                                 f"objects[{i}].size", 0.05, 3),
                    "color": color.lower()})
    return out


# ---------------------------------------------------------------- PNG stdlib
class Canvas:
    def __init__(self, width, height, bg=(12, 18, 38)):
        self.w, self.h = width, height
        self.px = bytearray(bytes(bg) * width * height)

    def set(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(rgb)

    def blend(self, x, y, rgb, alpha):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            for c in range(3):
                self.px[i + c] = int(self.px[i + c] * (1 - alpha)
                                     + rgb[c] * alpha)

    def rect(self, x0, y0, x1, y1, rgb):
        for y in range(max(0, y0), min(self.h, y1)):
            for x in range(max(0, x0), min(self.w, x1)):
                self.set(x, y, rgb)

    def disc(self, cx, cy, r, rgb, alpha=1.0):
        for y in range(int(cy - r), int(cy + r) + 1):
            for x in range(int(cx - r), int(cx + r) + 1):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    self.blend(x, y, rgb, alpha)

    def line(self, x0, y0, x1, y1, rgb, width=1):
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for s in range(steps + 1):
            x = round(x0 + (x1 - x0) * s / steps)
            y = round(y0 + (y1 - y0) * s / steps)
            self.disc(x, y, width, rgb)

    def png(self) -> bytes:
        raw = b"".join(b"\x00" + bytes(self.px[y * self.w * 3:
                                               (y + 1) * self.w * 3])
                       for y in range(self.h))

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data)
                                  & 0xFFFFFFFF))
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(
                    ">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6))
                + chunk(b"IEND", b""))


def _hex_rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def _gradient(canvas, top=(18, 32, 84), bottom=(8, 10, 28)):
    for y in range(canvas.h):
        t = y / max(1, canvas.h - 1)
        rgb = tuple(int(top[c] * (1 - t) + bottom[c] * t)
                    for c in range(3))
        canvas.rect(0, y, canvas.w, y + 1, rgb)


def _contact(frames: list[Canvas], cols=4) -> Canvas:
    rows = math.ceil(len(frames) / cols)
    sheet = Canvas(frames[0].w * cols, frames[0].h * rows)
    for idx, frame in enumerate(frames):
        ox, oy = (idx % cols) * frame.w, (idx // cols) * frame.h
        for y in range(frame.h):
            src = frame.px[y * frame.w * 3:(y + 1) * frame.w * 3]
            dst = ((oy + y) * sheet.w + ox) * 3
            sheet.px[dst:dst + len(src)] = src
    return sheet


def _artifact(root: Path, path: Path, kind: str) -> dict:
    data = path.read_bytes()
    return {"path": str(path.relative_to(root)), "kind": kind,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def _write(root, out_dir, name, data: bytes, kind, artifacts):
    path = out_dir / name
    path.write_bytes(data)
    artifacts.append(_artifact(root, path, kind))
    return path


# ---------------------------------------------------------------- exécution
def execute_wave35(root: Path, spec: dict, clip_id: str) -> dict:
    """Rend réellement (procédural local) et renvoie la preuve."""
    root = Path(root)
    kind = spec["kind"]
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", clip_id)[:64]
    out_dir = root / ".yourcut-wave35" / f"{safe}-{kind}"
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    handler = _HANDLERS[kind]
    artifacts: list[dict] = []
    metrics, limitations = handler(root, out_dir, spec, artifacts)
    return {
        "kind": kind, "matrice_id": WAVE35_KINDS[kind],
        "label": "procedural_local",
        "engine": metrics.pop("engine", "yourcut-procedural-stdlib"),
        "status": metrics.pop("status", "rendered"),
        "artifacts": artifacts, "metrics": metrics,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "limitations_fr": limitations,
    }


def _refraction(root, out_dir, spec, artifacts):
    w, h = spec["width"], spec["height"]
    cx, cy = w / 2, h / 2
    radius = spec["radius"] * min(w, h)
    tint = _hex_rgb(spec["tint"])
    canvas = Canvas(w, h)
    offsets = []
    for y in range(h):
        for x in range(w):
            # Fond damier + dégradé (échantillonné déformé).
            def bg(sx, sy):
                cell = 16
                checker = (int(sx // cell) + int(sy // cell)) % 2
                base = (235, 240, 255) if checker else (30, 64, 175)
                return tuple(int(c * (0.55 + 0.45 * sy / h))
                             for c in base)
            dx, dy = (x - cx) / radius, (y - cy) / radius
            r2 = dx * dx + dy * dy
            if r2 >= 1:
                canvas.set(x, y, bg(x, y))
                continue
            nz = math.sqrt(1 - r2)
            # Snell : vue (0,0,-1) -> milieu ior ; décalage UV
            # proportionnel à la composante réfractée transverse.
            eta = 1.0 / spec["ior"]
            cosi = nz
            k = 1 - eta * eta * (1 - cosi * cosi)
            factor = eta * cosi - math.sqrt(max(0.0, k))
            rx, ry = -factor * dx, -factor * dy
            strength = radius * (1 + 0.15 * spec["bounces"])
            sx, sy = x + rx * strength, y + ry * strength
            offsets.append(math.hypot(sx - x, sy - y))
            rgb = bg(sx, sy)
            fresnel = (1 - nz) ** 3
            rgb = tuple(int(rgb[c] * 0.82 + tint[c] * 0.18
                            + 255 * fresnel * 0.35) for c in range(3))
            canvas.set(x, y, tuple(min(255, c) for c in rgb))
    _write(root, out_dir, "refraction.png", canvas.png(), "png",
           artifacts)
    return ({"ior": spec["ior"], "bounces": spec["bounces"],
             "mean_offset_px": round(sum(offsets) / len(offsets), 2),
             "max_offset_px": round(max(offsets), 2)},
            "Approximation 2D Snell sur sphère procédurale ; "
            "pas de passe réfraction EffectCraft ni Cycles.")


def _rot(vec, angles_deg):
    x, y, z = vec
    for axis, deg in enumerate(angles_deg):
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        if axis == 0:
            y, z = y * c - z * s, y * s + z * c
        elif axis == 1:
            x, z = x * c + z * s, -x * s + z * c
        else:
            x, y = x * c - y * s, x * s + y * c
    return [x, y, z]


def _rigging(root, out_dir, spec, artifacts):
    world, rotations = {}, {}
    for bone in spec["bones"]:
        parent = bone["parent"]
        own = spec["pose"].get(bone["name"], [0, 0, 0])
        if parent is None:
            rotations[bone["name"]] = own
            world[bone["name"]] = list(bone["rest"])
        else:
            rotations[bone["name"]] = [
                rotations[parent][i] + own[i] for i in range(3)]
            offset = _rot(bone["rest"], rotations[parent])
            world[bone["name"]] = [world[parent][i] + offset[i]
                                   for i in range(3)]
    w, h = spec["width"], spec["height"]
    canvas = Canvas(w, h)
    _gradient(canvas)
    scale = min(w, h) * 0.32
    def proj(p):
        return (round(w / 2 + p[0] * scale),
                round(h / 2 - p[1] * scale))
    for bone in spec["bones"]:
        if bone["parent"]:
            x0, y0 = proj(world[bone["parent"]])
            x1, y1 = proj(world[bone["name"]])
            canvas.line(x0, y0, x1, y1, (147, 197, 253), 2)
    for p in world.values():
        x, y = proj(p)
        canvas.disc(x, y, 4, (245, 158, 11))
    _write(root, out_dir, "rig.png", canvas.png(), "png", artifacts)
    rig = {"label": "procedural_local", "bones": spec["bones"],
           "pose": spec["pose"],
           "joints_world": {k: [round(v, 4) for v in p]
                            for k, p in world.items()}}
    _write(root, out_dir, "rig.json",
           json.dumps(rig, ensure_ascii=False, indent=1).encode(),
           "json", artifacts)
    return ({"bone_count": len(spec["bones"]),
             "joints_world": rig["joints_world"]},
            "Rig FK procédural (hiérarchie + pose Euler) ; pas "
            "d'IK, weight-paint, auto-rig ni armature Blender.")


def _simulation(root, out_dir, spec, artifacts):
    kind, w, h = spec["kind"], spec["width"], spec["height"]
    rng = random.Random(spec["seed"])
    n = spec["particles"]
    parts = []
    for _ in range(n):
        if kind == "fluid":
            parts.append([rng.uniform(0.1, 0.9) * w,
                          rng.uniform(0.05, 0.45) * h,
                          rng.uniform(-8, 8), rng.uniform(0, 8),
                          rng.uniform(2, 4)])
        else:
            parts.append([w / 2 + rng.gauss(0, w * 0.06),
                          h * 0.92 + rng.uniform(-4, 4),
                          rng.gauss(0, 3), rng.uniform(-14, -6),
                          rng.uniform(3, 8 if kind == "smoke" else 5)])
    frames_canvas, stats = [], []
    dt = 1 / 12
    for frame in range(spec["frames"]):
        canvas = Canvas(w, h)
        _gradient(canvas)
        for p in parts:
            if kind == "fluid":
                p[3] += spec["gravity"] * 12 * dt
                damp = 1 - spec["viscosity"] * 0.4
                p[2] *= damp
                p[3] *= damp
            else:
                p[3] -= spec["buoyancy"] * 22 * dt
                p[2] += math.sin(frame * 0.7 + p[1] * 0.05) \
                    * spec["turbulence"] * 6 * dt
                if kind == "smoke":
                    p[4] = min(16, p[4] * 1.06)
                else:
                    p[4] = max(1.2, p[4] * 0.94)
            p[0] += p[2] * dt * 4
            p[1] += p[3] * dt * 4
            if kind == "fluid":
                if p[1] > h - 6:
                    p[1] = h - 6
                    p[3] *= -0.35
                    p[2] *= 0.8
                p[0] = min(w - 4, max(4, p[0]))
            elif p[1] < 4:  # recyclage émetteur (fumée/feu)
                p[0] = w / 2 + rng.gauss(0, w * 0.06)
                p[1] = h * 0.92
                p[3] = rng.uniform(-14, -6)
                p[4] = rng.uniform(3, 8 if kind == "smoke" else 5)
            if kind == "fluid":
                canvas.disc(p[0], p[1], p[4], (56, 150, 255), 0.75)
            elif kind == "smoke":
                canvas.disc(p[0], p[1], p[4], (170, 175, 185), 0.16)
            else:
                t = min(1, max(0, p[1] / h))
                rgb = (255, int(60 + 180 * t), int(20 + 120 * t * t))
                canvas.disc(p[0], p[1], p[4], rgb, 0.8)
        frames_canvas.append(canvas)
        stats.append({"frame": frame,
                      "mean_y": round(sum(p[1] for p in parts) / n, 2),
                      "mean_speed": round(
                          sum(math.hypot(p[2], p[3]) for p in parts)
                          / n, 2)})
        _write(root, out_dir, f"frame-{frame:03d}.png",
               canvas.png(), "png", artifacts)
    _write(root, out_dir, "contact-sheet.png",
           _contact(frames_canvas).png(), "png", artifacts)
    cache = {"label": "procedural_local", "kind": kind,
             "seed": spec["seed"], "particles": n, "stats": stats}
    _write(root, out_dir, "cache.json",
           json.dumps(cache, indent=1).encode(), "json", artifacts)
    return ({"particles": n, "frames": spec["frames"],
             "mean_y_first": stats[0]["mean_y"],
             "mean_y_last": stats[-1]["mean_y"], "stats": stats},
            "Particules procédurales déterministes étiquetées ; "
            "pas un solveur Mantaflow/volumétrique.")


def _synthetic_track_points(spec):
    rng = random.Random(spec["seed"])
    points = []
    for i in range(24):
        x, y = rng.uniform(20, spec["width"] - 20), \
            rng.uniform(20, spec["height"] - 20)
        obs = [[f, round(x - 3.0 * f, 2), round(y + 1.0 * f, 2)]
               for f in range(8)]
        points.append({"id": f"synth-{i+1}", "observations": obs})
    return points


def _camera_track(root, out_dir, spec, artifacts):
    synthetic = spec["points"] is None
    points = _synthetic_track_points(spec) if synthetic \
        else spec["points"]
    by_frame: dict[int, dict[str, tuple]] = {}
    for point in points:
        for frame, x, y in point["observations"]:
            by_frame.setdefault(frame, {})[point["id"]] = (x, y)
    frames = sorted(by_frame)
    steps, residuals = [], []
    for a, b in zip(frames, frames[1:]):
        common = set(by_frame[a]) & set(by_frame[b])
        if not common:
            continue
        dxs = sorted(by_frame[b][i][0] - by_frame[a][i][0]
                     for i in common)
        dys = sorted(by_frame[b][i][1] - by_frame[a][i][1]
                     for i in common)
        med = lambda v: v[len(v) // 2] if len(v) % 2 else \
            (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
        mdx, mdy = med(dxs), med(dys)
        steps.append({"from": a, "to": b,
                      "camera_dx": round(-mdx, 3),
                      "camera_dy": round(-mdy, 3),
                      "points": len(common)})
        residuals += [math.hypot(dx - mdx, dy - mdy)
                      for dx, dy in zip(dxs, dys)]
    if not steps:
        raise Wave35Error("track_insufficient",
                          "Aucune paire de frames commune à suivre.")
    w, h = spec["width"], spec["height"]
    canvas = Canvas(w, h)
    _gradient(canvas)
    for point in points:
        obs = point["observations"]
        for (_, x0, y0), (_, x1, y1) in zip(obs, obs[1:]):
            canvas.line(round(x0), round(y0), round(x1), round(y1),
                        (52, 211, 153), 1)
        canvas.disc(obs[-1][1], obs[-1][2], 2, (245, 158, 11))
    _write(root, out_dir, "camera-track.png", canvas.png(), "png",
           artifacts)
    track = {"label": "procedural_local", "synthetic_input": synthetic,
             "steps": steps}
    _write(root, out_dir, "camera-track.json",
           json.dumps(track, indent=1).encode(), "json", artifacts)
    return ({"synthetic_input": synthetic, "points": len(points),
             "steps": steps,
             "residual_rms_px": round(
                 math.sqrt(sum(r * r for r in residuals)
                           / len(residuals)), 3)},
            "Suivi 2D par médiane des déplacements fournis/"
            "synthétiques ; pas un tracker COLMAP/OpenCV ni "
            "solveur 3D.")


def _scene_reconstruct(root, out_dir, spec, artifacts):
    synthetic = spec["points"] is None
    if synthetic:
        rng = random.Random(spec["seed"])
        points = [{"id": f"synth-{i+1}",
                   "x": rng.uniform(-150, 150),
                   "y": rng.uniform(-80, 80),
                   "disparity": rng.uniform(8, 60)}
                  for i in range(60)]
    else:
        points = spec["points"]
    focal, base = spec["focal_px"], spec["baseline_m"]
    cloud = []
    for p in points:
        depth = focal * base / p["disparity"]
        cloud.append({"id": p["id"],
                      "x": round(p["x"] * depth / focal, 4),
                      "y": round(p["y"] * depth / focal, 4),
                      "z": round(depth, 4)})
    w, h = spec["width"], spec["height"]
    canvas = Canvas(w, h)
    _gradient(canvas)
    zmin = min(p["z"] for p in cloud)
    zmax = max(p["z"] for p in cloud) or zmin + 1
    for p in cloud:
        t = (p["z"] - zmin) / max(1e-9, zmax - zmin)
        rgb = (int(80 + 175 * t), int(200 - 120 * t), 255)
        canvas.disc(w * 0.25 + p["x"] * 40, h / 2 - p["y"] * 40,
                    2, rgb)  # vue frontale
        canvas.disc(w * 0.75 + p["x"] * 40,
                    h * 0.85 - p["z"] * (h * 0.7 / max(zmax, 1e-9)),
                    2, rgb)  # vue dessus (x,z)
    canvas.line(w // 2, 0, w // 2, h - 1, (100, 116, 139), 1)
    _write(root, out_dir, "scene-reconstruct.png", canvas.png(),
           "png", artifacts)
    _write(root, out_dir, "point-cloud.json",
           json.dumps({"label": "procedural_local",
                       "synthetic_input": synthetic,
                       "points": cloud}, indent=1).encode(),
           "json", artifacts)
    return ({"synthetic_input": synthetic, "points": len(cloud),
             "depth_min_m": zmin, "depth_max_m": zmax},
            "Triangulation procédurale par disparité fournie/"
            "synthétique ; pas SfM/MVS COLMAP.")


def _scene_frame(spec, frame, total):
    w, h = spec["width"], spec["height"]
    canvas = Canvas(w, h)
    _gradient(canvas)
    t = frame / max(1, total - 1)
    canvas.disc(w * (0.15 + 0.7 * t), h * (0.65 - 0.3 * math.sin(
        t * math.pi)), min(w, h) * 0.14, (147, 197, 253))
    canvas.rect(0, int(h * 0.82), w, h, (30, 41, 82))
    return canvas


def _distributed(root, out_dir, spec, artifacts):
    total, workers = spec["total_frames"], spec["workers"]
    manifest_path = out_dir / "manifest.json"
    previous = {}
    if manifest_path.is_file():
        try:
            previous = {f["frame"]: f["sha256"] for f in json.loads(
                manifest_path.read_text(encoding="utf-8"))["frames"]}
        except (ValueError, KeyError, TypeError):
            previous = {}
    chunks, start = [], 0
    for i in range(workers):
        size = total // workers + (1 if i < total % workers else 0)
        chunks.append({"worker": i, "start": start,
                       "end": start + size - 1, "frames": size})
        start += size
    frames_meta, canvases, reused = [], [], 0
    for chunk in chunks:  # workers simulés localement, séquentiel
        for frame in range(chunk["start"], chunk["end"] + 1):
            path = out_dir / f"frame-{frame:03d}.png"
            data = _scene_frame(spec, frame, total).png()
            digest = hashlib.sha256(data).hexdigest()
            if path.is_file() and previous.get(frame) == digest \
                    and hashlib.sha256(
                        path.read_bytes()).hexdigest() == digest:
                reused += 1
            else:
                path.write_bytes(data)
            artifacts.append(_artifact(root, path, "png"))
            frames_meta.append({"frame": frame,
                                "worker": chunk["worker"],
                                "sha256": digest})
            canvases.append(_scene_frame(spec, frame, total))
    coverage = [f["frame"] for f in frames_meta]
    assert coverage == list(range(total))  # exact, sans doublon
    _write(root, out_dir, "contact-sheet.png",
           _contact(canvases, cols=6).png(), "png", artifacts)
    manifest = {"label": "procedural_local",
                "workers_simulated_locally": workers,
                "chunks": chunks, "frames": frames_meta,
                "coverage_exact": True}
    _write(root, out_dir, "manifest.json",
           json.dumps(manifest, indent=1).encode(), "json", artifacts)
    return ({"workers": workers, "total_frames": total,
             "chunks": chunks, "coverage_exact": True,
             "reused_frames": reused},
            "Chunks déterministes rendus localement en séquentiel "
            "(workers simulés, reprise par hash) ; pas une ferme "
            "réseau.")


def _preview3d(root, out_dir, spec, artifacts):
    w, h = spec["width"], spec["height"]
    canvases = []
    started = time.perf_counter()
    for angle in spec["angles_deg"]:
        canvas = Canvas(w, h)
        _gradient(canvas)
        a = math.radians(angle)
        objs = []
        for obj in spec["objects"]:
            x, y, z = obj["position"]
            rx = x * math.cos(a) + z * math.sin(a)
            rz = -x * math.sin(a) + z * math.cos(a)
            objs.append((rz, rx, y, obj))
        for rz, rx, y, obj in sorted(objs, reverse=True):
            scale = min(w, h) * 0.34 / (1 + 0.18 * rz)
            cx, cy = w / 2 + rx * scale, h / 2 - y * scale
            size = obj["size"] * scale
            rgb = _hex_rgb(obj["color"])
            if obj["shape"] == "sphere":
                for yy in range(int(cy - size), int(cy + size) + 1):
                    for xx in range(int(cx - size),
                                    int(cx + size) + 1):
                        dx, dy = (xx - cx) / size, (yy - cy) / size
                        r2 = dx * dx + dy * dy
                        if r2 <= 1:
                            shade = 0.45 + 0.55 * math.sqrt(1 - r2)
                            canvas.set(xx, yy, tuple(
                                min(255, int(c * shade))
                                for c in rgb))
            else:
                s = int(size)
                canvas.rect(int(cx - s), int(cy - s),
                            int(cx + s), int(cy + s), rgb)
                canvas.line(int(cx - s), int(cy - s),
                            int(cx - s + s // 2), int(cy - s - s // 2),
                            rgb, 1)
                canvas.line(int(cx + s), int(cy - s),
                            int(cx + s + s // 2), int(cy - s - s // 2),
                            rgb, 1)
                canvas.line(int(cx - s + s // 2), int(cy - s - s // 2),
                            int(cx + s + s // 2), int(cy - s - s // 2),
                            rgb, 1)
        canvases.append(canvas)
    elapsed = max(1e-6, time.perf_counter() - started)
    _write(root, out_dir, "preview3d-contact-sheet.png",
           _contact(canvases, cols=4).png(), "png", artifacts)
    return ({"angles_deg": spec["angles_deg"],
             "objects": len(spec["objects"]),
             "proxy_width": w, "proxy_height": h,
             "measured_fps_estimate": round(
                 len(canvases) / elapsed, 1)},
            "Prévisualisation proxy procédurale multi-angles, fps "
            "mesuré localement ; pas un viewport temps réel "
            "EEVEE/WebGL.")


# ---------------------------------------------------------------- formats
@functools.lru_cache(maxsize=2)
def _ffmpeg_list(flag):
    exe = shutil.which("ffmpeg")
    if not exe:
        return set()
    try:
        out = subprocess.run([exe, "-hide_banner", flag],
                             capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    names = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 6:
            names.add(parts[1])
    return names


def format_capabilities() -> dict:
    encoders, decoders = _ffmpeg_list("-encoders"), \
        _ffmpeg_list("-decoders")
    return {
        "engine": "ffmpeg-systeme" if shutil.which("ffmpeg")
        else None,
        "cineform": {"matrice_id": 778, "codec": "cfhd",
                     "encoder": "cfhd" in encoders,
                     "decoder": "cfhd" in decoders},
        "mpeg4_part2": {"matrice_id": 780, "codec": "mpeg4",
                        "encoder": "mpeg4" in encoders,
                        "decoder": "mpeg4" in decoders,
                        "note_fr": "MPEG-4 Part 2, pas H.264/AVC."},
        "prores_raw": {"matrice_id": 775, "codec": "prores_raw",
                       "encoder": "prores_raw" in encoders,
                       "decoder": "prores_raw" in decoders,
                       "decode_only": True},
    }


def _require_ffmpeg(kind):
    caps = format_capabilities()
    if not caps["engine"] or not caps[kind][
            "decoder" if kind == "prores_raw" else "encoder"]:
        raise Wave35Error(
            "format_engine_unavailable",
            f"FFmpeg système sans codec requis pour {kind} ; "
            "rien n'a été rendu.")


def _run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=120)
    if proc.returncode != 0:
        raise Wave35Error("format_render_failed",
                          "FFmpeg a échoué : "
                          + (proc.stderr or "")[-400:])
    return proc


def _probe(path: Path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe:
        raise Wave35Error("format_engine_unavailable",
                          "ffprobe absent.")
    proc = subprocess.run(
        [exe, "-v", "error", "-select_streams", "v:0",
         "-show_entries",
         "stream=codec_name,width,height,r_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return {}  # illisible : l'appelant refuse typé
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    return streams[0] if streams else {}


def _format_encode(root, out_dir, spec, artifacts):
    kind = spec["kind"]
    for frame in range(spec["frames"]):
        canvas = _scene_frame(spec, frame, spec["frames"])
        (out_dir / f"src-{frame:03d}.png").write_bytes(canvas.png())
    if kind == "cineform":
        out = out_dir / "cineform.mov"
        codec_args = ["-c:v", "cfhd", "-pix_fmt", "yuv422p10le"]
    else:
        out = out_dir / "mpeg4-part2.avi"
        codec_args = ["-c:v", "mpeg4", "-pix_fmt", "yuv420p",
                      "-q:v", "3"]
    _run([shutil.which("ffmpeg"), "-y", "-framerate", "12",
          "-i", str(out_dir / "src-%03d.png"), *codec_args,
          str(out)])
    probe = _probe(out)
    expected = "cfhd" if kind == "cineform" else "mpeg4"
    if probe.get("codec_name") != expected:
        raise Wave35Error("format_render_failed",
                          f"Codec relu {probe.get('codec_name')} "
                          f"!= {expected}.")
    artifacts.append(_artifact(root, out, "video"))
    return ({"engine": "ffmpeg-systeme", "probe": probe,
             "source": "procedural_local"},
            "Source procédurale encodée par FFmpeg système et "
            "relue ffprobe ; pas un codec Craft natif.")


def _prores_raw(root, out_dir, spec, artifacts):
    caps = format_capabilities()["prores_raw"]
    raw = spec.get("input_file")
    if not raw:
        version = subprocess.run(
            [shutil.which("ffmpeg"), "-version"],
            capture_output=True, text=True, timeout=30)
        return ({"engine": "ffmpeg-systeme",
                 "ffmpeg_version": (version.stdout or "")
                 .splitlines()[0][:120] if version.stdout
                 else None,
                 "status": "decode_only_no_sample",
                 "decoded_frames": 0,
                 "decoder_present": caps["decoder"],
                 "encoder_present": caps["encoder"]},
                "Décodeur prores_raw présent, aucun encodeur ; "
                "import réel non prouvé sans échantillon ProRes "
                "RAW fourni (input_file confiné).")
    source = (root / raw).resolve()
    if root.resolve() not in source.parents:
        raise _bad("input_file hors racine refusé.")
    probe = _probe(source)
    if probe.get("codec_name") != "prores_raw":
        raise Wave35Error(
            "not_prores_raw",
            f"Fichier relu codec={probe.get('codec_name')} ; "
            "pas du ProRes RAW, rien importé.")
    # Wave6 775 : décodage réel mesuré frame par frame avant
    # tout transcode (ffprobe -count_frames décode chaque frame).
    counted = subprocess.run(
        [shutil.which("ffprobe"), "-v", "error",
         "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames",
         "-of", "json", str(source)],
        capture_output=True, text=True, timeout=300)
    frames = None
    if counted.returncode == 0:
        streams = json.loads(
            counted.stdout or "{}").get("streams") or []
        if streams:
            frames = int(streams[0].get("nb_read_frames") or 0)
    if not frames:
        raise Wave35Error(
            "prores_raw_decode_failed",
            "Échantillon étiqueté prores_raw mais aucune frame "
            "décodée par FFmpeg local : import refusé, rien "
            "n'est promis.")
    proxy = out_dir / "prores-raw-proxy.mp4"
    _run([shutil.which("ffmpeg"), "-y", "-i", str(source),
          "-c:v", "libx264", "-pix_fmt", "yuv420p", str(proxy)])
    artifacts.append(_artifact(root, proxy, "video"))
    return ({"engine": "ffmpeg-systeme", "probe": probe,
             "decoded_frames": frames,
             "proxy_probe": _probe(proxy),
             "decoder_present": True, "encoder_present": False},
            "Import decode-only + proxy ; ré-export ProRes RAW "
            "impossible (aucun encodeur).")


_HANDLERS = {
    "refraction": _refraction, "rigging3d": _rigging,
    "fluid": _simulation, "smoke": _simulation, "fire": _simulation,
    "camera_track": _camera_track,
    "scene_reconstruct": _scene_reconstruct,
    "render_distributed": _distributed, "preview3d": _preview3d,
    "prores_raw": _prores_raw, "cineform": _format_encode,
    "mpeg4_part2": _format_encode,
}
