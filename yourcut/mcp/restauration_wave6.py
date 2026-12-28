"""Lot wave6 restauration (2026-12-27) — IDs 330, 331, 332, 343,
643, 645, 647, 648 exécutés pour de vrai, en NON-IA honnête.

Aucun nouvel outil MCP : branché sur ``yourcut.media_organize``
existant via ``production.restauration_execute`` (écriture
approuvée). Moteur réel local : ffmpeg (delogo, overlay, scale
lanczos, hqdn3d/deflicker/eq) + traitement d'images stdlib
(colorisation par palette, rendu 3D par projection perspective de
primitives). Chaque exécution rend un fichier confiné au bundle et
retourne des mesures de pixels décodés avant/après, jamais un plan.

Limites honnêtes (``ai_used=false`` partout, aucun modèle IA) :
330/332 remplacent/insèrent un élément FOURNI par l'appelant
(composite), pas de génération ; 331/643 effacent une zone
rectangulaire par interpolation des bords (delogo) — 643 n'est donc
PAS un remplissage génératif, ``matrix_promotable=false`` ; 343
anime des primitives 3D (cube/pyramide) projetées en stdlib, pas
Blender ni maillage importé ; 645 upscale lanczos classique, pas
super-résolution IA ; 647 pipeline classique débruitage/déflicker/
contraste, pas restauration IA ; 648 colorisation par palette
appliquée à la luma, pas colorisation IA sémantique.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.mcp.immersive360_wave5 import (
    Immersive360Error, _asset_path, _ffmpeg, _frame, _probe,
    _run_ffmpeg)

__all__ = ["RestaurationError", "normalize_restauration",
           "execute_restauration", "KINDS"]

KINDS = {
    "scene_element_replace": 330, "object_remove": 331,
    "object_insert": 332, "animation_3d": 343,
    "generative_fill": 643, "video_upscale": 645,
    "old_video_restore": 647, "colorize_bw": 648,
}
# 643 : interpolation non générative, jamais promu comme génératif.
_NON_PROMOTABLE = {"generative_fill"}
_METHODS = {
    "scene_element_replace": "composite élément fourni (overlay) "
                             "sur zone effacée delogo, non-IA",
    "object_remove": "effacement zone rectangulaire par "
                     "interpolation des bords (ffmpeg delogo), non-IA",
    "object_insert": "insertion composite d'un élément fourni "
                     "(overlay + ombre), non génératif, non-IA",
    "animation_3d": "primitives 3D projetées en perspective "
                    "(stdlib, faces ombrées), pas Blender, non-IA",
    "generative_fill": "remplissage par interpolation des bords "
                       "(delogo) — NON génératif, aucun modèle IA",
    "video_upscale": "upscale classique lanczos + unsharp léger, "
                     "pas super-résolution IA",
    "old_video_restore": "pipeline classique tmix temporel + "
                         "hqdn3d + deflicker + eq contraste, non-IA "
                         "(fantôme de mouvement possible)",
    "colorize_bw": "colorisation par palette appliquée à la luma "
                   "(gradient map), pas colorisation IA sémantique",
}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_KEYS = {"asset_id", "element_asset_id", "region", "factor",
         "width", "height", "shape", "rotation_deg", "duration_s",
         "palette", "strength"}
_REGION_KINDS = {"scene_element_replace", "object_remove",
                 "object_insert", "generative_fill"}
_ELEMENT_KINDS = {"scene_element_replace", "object_insert"}
_PALETTES = {
    # (luma 0..255, (r,g,b)) — interpolation linéaire, luma proche.
    "sepia": [(0, (20, 12, 6)), (128, (160, 110, 70)),
              (255, (255, 240, 214))],
    "teal_orange": [(0, (8, 40, 52)), (128, (96, 128, 116)),
                    (255, (255, 196, 128))],
    "naturel": [(0, (16, 24, 40)), (96, (70, 110, 80)),
                (180, (196, 170, 120)), (255, (252, 248, 236))],
}


class RestaurationError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> RestaurationError:
    return RestaurationError("invalid_argument", message)


def _num(value, name, lo, hi, default=None, integer=False):
    if value is None:
        if default is None:
            raise _bad(f"restauration_execute.{name} requis.")
        value = default
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not lo <= value <= hi:
        raise _bad(f"restauration_execute.{name} : nombre de "
                   f"{lo} à {hi} attendu.")
    return int(value) if integer else float(value)


def _asset_id(value, name, asset_ids):
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or value not in asset_ids:
        raise _bad(f"restauration_execute.{name} : asset du projet "
                   "attendu.")
    return value


def normalize_restauration(value, *, asset_ids) -> dict:
    """Valide le spec (schéma fermé) ; rien n'est écrit ici."""
    if not isinstance(value, dict) or not value:
        raise _bad("production.restauration_execute : objet attendu.")
    kind = value.get("kind")
    if kind not in KINDS:
        raise _bad("restauration_execute.kind : " +
                   "|".join(sorted(KINDS)) + " attendu.")
    unknown = sorted(set(value) - _KEYS - {"kind"})
    if unknown:
        raise _bad("restauration_execute : clé(s) inconnue(s) "
                   + ", ".join(unknown))
    out: dict[str, Any] = {"kind": kind, "id_matrice": KINDS[kind]}
    if kind == "animation_3d":
        if value.get("asset_id") is not None:
            out["asset_id"] = _asset_id(value["asset_id"],
                                        "asset_id", asset_ids)
    else:
        out["asset_id"] = _asset_id(value.get("asset_id"),
                                    "asset_id", asset_ids)
    if kind in _ELEMENT_KINDS:
        out["element_asset_id"] = _asset_id(
            value.get("element_asset_id"), "element_asset_id",
            asset_ids)
    if kind in _REGION_KINDS:
        region = value.get("region")
        if not isinstance(region, dict) \
                or set(region) != {"x", "y", "w", "h"}:
            raise _bad("restauration_execute.region : {x,y,w,h} "
                       "requis pour ce kind.")
        out["region"] = {
            "x": _num(region["x"], "region.x", 0, 7680, integer=True),
            "y": _num(region["y"], "region.y", 0, 4320, integer=True),
            "w": _num(region["w"], "region.w", 4, 7680, integer=True),
            "h": _num(region["h"], "region.h", 4, 4320, integer=True)}
    out["factor"] = _num(value.get("factor"), "factor", 1.25, 4, 2)
    out["width"] = _num(value.get("width"), "width", 64, 3840, 320,
                        integer=True)
    out["height"] = _num(value.get("height"), "height", 64, 2160,
                         240, integer=True)
    if out["width"] % 2 or out["height"] % 2:
        raise _bad("restauration_execute.width/height : pairs requis.")
    shape = value.get("shape") or "cube"
    if shape not in ("cube", "pyramid"):
        raise _bad("animation_3d.shape : cube|pyramid.")
    out["shape"] = shape
    out["rotation_deg"] = _num(value.get("rotation_deg"),
                               "rotation_deg", -720, 720, 180)
    out["duration_s"] = _num(value.get("duration_s"), "duration_s",
                              0.2, 10, 1)
    palette = value.get("palette") or "naturel"
    if palette not in _PALETTES:
        raise _bad("colorize_bw.palette : " +
                   "|".join(sorted(_PALETTES)) + ".")
    out["palette"] = palette
    out["strength"] = _num(value.get("strength"), "strength", 0, 1,
                           0.7)
    return out


# ---------------------------------------------------------------------------
# Mesures pixels décodés
# ---------------------------------------------------------------------------

def _region_mean(w, h, px, region):
    x0, y0 = region["x"], region["y"]
    x1, y1 = min(w, x0 + region["w"]), min(h, y0 + region["h"])
    totals, count = [0, 0, 0], 0
    for y in range(y0, y1):
        row = y * w * 3
        for x in range(x0, x1):
            i = row + x * 3
            for c in range(3):
                totals[c] += px[i + c]
            count += 1
    return [round(t / max(1, count), 2) for t in totals]


def _outside_mean(w, h, px, region):
    totals, count = [0, 0, 0], 0
    for y in range(h):
        row = y * w * 3
        for x in range(w):
            if region["x"] <= x < region["x"] + region["w"] \
                    and region["y"] <= y < region["y"] + region["h"]:
                continue
            i = row + x * 3
            for c in range(3):
                totals[c] += px[i + c]
            count += 1
    return [round(t / max(1, count), 2) for t in totals]


def _frame_stats(w, h, px) -> dict:
    n = w * h
    mean = [round(sum(px[c::3]) / n, 2) for c in range(3)]
    luma = sat = sharp = 0.0
    samples = 0
    for y in range(0, h, 2):
        row = y * w * 3
        for x in range(0, w - 1, 2):
            i = row + x * 3
            r, g, b = px[i], px[i + 1], px[i + 2]
            luma += 0.299 * r + 0.587 * g + 0.114 * b
            sat += max(r, g, b) - min(r, g, b)
            diff = px[i] - px[i + 3]
            sharp += diff * diff
            samples += 1
    colored = sum(1 for i in range(0, len(px), 3)
                  if max(px[i], px[i + 1], px[i + 2]) > 60
                  and max(px[i], px[i + 1], px[i + 2])
                  - min(px[i], px[i + 1], px[i + 2]) > 30)
    return {"mean_rgb": mean,
            "luma_mean": round(luma / max(1, samples), 2),
            "saturation_mean": round(sat / max(1, samples), 2),
            "sharpness": round(math.sqrt(sharp / max(1, samples)), 2),
            "colored_pixels": colored}


def _temporal_noise(path: Path) -> float:
    """Écart moyen entre frames consécutives décodées (bruit)."""
    probe = _probe(path)
    w, h = probe["width"], probe["height"]
    raw = subprocess.run(
        [_ffmpeg(), "-v", "error", "-i", str(path), "-f", "rawvideo",
         "-pix_fmt", "gray", "-"], capture_output=True)
    size = w * h
    frames = [raw.stdout[i:i + size]
              for i in range(0, len(raw.stdout) - size + 1, size)][:30]
    if len(frames) < 2:
        return 0.0
    total, count = 0.0, 0
    for a, b in zip(frames, frames[1:]):
        total += sum(abs(x - y) for x, y in zip(a[::37], b[::37]))
        count += len(a[::37])
    return round(total / max(1, count), 3)


# ---------------------------------------------------------------------------
# Traitement stdlib : colorisation palette + rendu 3D primitives
# ---------------------------------------------------------------------------

def _process_frames(src: Path, dst: Path, transform) -> int:
    probe = _probe(src)
    w, h, fps = probe["width"], probe["height"], probe["fps"] or 10
    if w * h > 1920 * 1080:
        raise _bad("Source trop grande pour le traitement local "
                   "(max 1920x1080).")
    decoder = subprocess.Popen(
        [_ffmpeg(), "-v", "error", "-i", str(src), "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    encoder = subprocess.Popen(
        [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
         "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(dst)], stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    size, index = w * h * 3, 0
    try:
        while index < 600:
            frame = decoder.stdout.read(size)
            if len(frame) < size:
                break
            encoder.stdin.write(transform(bytearray(frame), w, h))
            index += 1
    finally:
        decoder.stdout.close()
        decoder.wait()
        encoder.stdin.close()
        err = encoder.stderr.read().decode("utf-8", "replace")
        encoder.stderr.close()
        encoder.wait()
    if encoder.returncode != 0 or index == 0:
        raise RestaurationError("engine_failed",
                                "Traitement local échoué : "
                                + err[-300:])
    return index


def _palette_lut(palette: str, strength: float) -> list:
    stops = _PALETTES[palette]
    lut = []
    for luma in range(256):
        for (l0, c0), (l1, c1) in zip(stops, stops[1:]):
            if l0 <= luma <= l1:
                t = (luma - l0) / max(1, l1 - l0)
                rgb = [c0[c] + (c1[c] - c0[c]) * t for c in range(3)]
                break
        else:
            rgb = list(stops[-1][1])
        # Mélange avec le gris d'origine selon strength.
        lut.append(tuple(round(luma * (1 - strength)
                               + rgb[c] * strength)
                         for c in range(3)))
    return lut


def _colorize_frame(px, w, h, lut):
    for i in range(0, len(px), 3):
        luma = int(0.299 * px[i] + 0.587 * px[i + 1]
                   + 0.114 * px[i + 2])
        px[i], px[i + 1], px[i + 2] = lut[luma]
    return px


_SHAPES = {
    "cube": (
        [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)],
        [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6),
         (1, 2, 6, 5), (0, 3, 7, 4)]),
    "pyramid": (
        [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (0, 0, 1.2)],
        [(0, 1, 2, 3), (0, 1, 4), (1, 2, 4), (2, 3, 4),
         (3, 0, 4)]),
}
_FACE_RGB = [(200, 60, 60), (60, 200, 90), (70, 110, 230),
             (235, 190, 60), (180, 80, 220), (60, 200, 210)]


def _render_3d(dst: Path, spec, background: Optional[Path]) -> int:
    """Rotation réelle d'une primitive : projection perspective,
    tri des faces par profondeur, remplissage scanline ombré."""
    w, h = spec["width"], spec["height"]
    fps, frames = 10, max(2, round(spec["duration_s"] * 10))
    vertices, faces = _SHAPES[spec["shape"]]
    bg = None
    if background is not None:
        tmp_bg = dst.with_suffix(".bg.png")
        _run_ffmpeg(["-i", str(background), "-frames:v", "1",
                     "-vf", f"scale={w}:{h}", str(tmp_bg)])
        bw, bh, bg = _frame(tmp_bg)
        tmp_bg.unlink(missing_ok=True)
    encoder = subprocess.Popen(
        [_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
         "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(dst)], stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for index in range(frames):
            angle = math.radians(spec["rotation_deg"]
                                 * index / max(1, frames - 1))
            tilt = 0.5
            ca, sa = math.cos(angle), math.sin(angle)
            ct, st = math.cos(tilt), math.sin(tilt)
            projected = []
            for x, y, z in vertices:
                rx, rz = x * ca - y * sa, x * sa + y * ca
                ry, rz2 = z * ct - rz * st, z * st + rz * ct
                depth = 4.0 + rz2
                scale = min(w, h) * 0.42 * 4.0 / depth
                projected.append((w / 2 + rx * scale,
                                  h / 2 - ry * scale, depth))
            px = bytearray(bg) if bg else bytearray(
                bytes((24, 24, 32)) * (w * h))
            order = sorted(
                range(len(faces)),
                key=lambda f: -sum(projected[v][2]
                                   for v in faces[f]))
            for fi in order:
                pts = [projected[v] for v in faces[fi]]
                shade = 0.55 + 0.45 * abs(math.cos(
                    angle + fi * 1.1))
                rgb = tuple(round(c * shade)
                            for c in _FACE_RGB[fi % len(_FACE_RGB)])
                ys = [p[1] for p in pts]
                for yy in range(max(0, int(min(ys))),
                                min(h, int(max(ys)) + 1)):
                    xs = []
                    for (x0, y0, _), (x1, y1, _) in zip(
                            pts, pts[1:] + pts[:1]):
                        if (y0 <= yy < y1) or (y1 <= yy < y0):
                            xs.append(x0 + (yy - y0)
                                      * (x1 - x0) / (y1 - y0))
                    if len(xs) >= 2:
                        row = yy * w * 3
                        for xx in range(max(0, int(min(xs))),
                                        min(w, int(max(xs)) + 1)):
                            i = row + xx * 3
                            px[i], px[i + 1], px[i + 2] = rgb
            encoder.stdin.write(px)
    finally:
        encoder.stdin.close()
        err = encoder.stderr.read().decode("utf-8", "replace")
        encoder.stderr.close()
        encoder.wait()
    if encoder.returncode != 0:
        raise RestaurationError("engine_failed",
                                "Rendu 3D échoué : " + err[-300:])
    return frames


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def execute_restauration(bundle_root: Path, doc: Mapping,
                         spec: Mapping) -> dict:
    kind = spec["kind"]
    try:
        _ffmpeg()
    except Immersive360Error as exc:
        raise RestaurationError(exc.code, exc.message_fr) from None
    out_dir = bundle_root / "media" / "restauration"
    if out_dir.is_symlink():
        raise _bad("media/restauration est un symlink : refusé.")
    out_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(json.dumps(
        spec, sort_keys=True).encode()).hexdigest()[:12]
    rel = f"media/restauration/{kind}-{digest}.mp4"
    dst = bundle_root / rel
    tmp = out_dir / f".tmp-{kind}-{digest}.mp4"
    src = None
    if spec.get("asset_id"):
        src = _asset_path(bundle_root, doc, spec["asset_id"])
    region = spec.get("region")
    if region and src is not None:
        probe_src = _probe(src)
        if region["x"] + region["w"] > probe_src["width"] \
                or region["y"] + region["h"] > probe_src["height"]:
            raise _bad("restauration_execute.region hors cadre "
                       f"({probe_src['width']}x"
                       f"{probe_src['height']}).")
    extra: dict[str, Any] = {}
    try:
        if kind in ("object_remove", "generative_fill"):
            r = region
            _run_ffmpeg(["-i", str(src), "-vf",
                         f"delogo=x={r['x']}:y={r['y']}:"
                         f"w={r['w']}:h={r['h']}:show=0",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
        elif kind in ("scene_element_replace", "object_insert"):
            element = _asset_path(bundle_root, doc,
                                  spec["element_asset_id"])
            r = region
            base = (f"[0]delogo=x={r['x']}:y={r['y']}:w={r['w']}:"
                    f"h={r['h']}:show=0[base];"
                    if kind == "scene_element_replace"
                    else "[0]null[base];")
            _run_ffmpeg([
                "-i", str(src), "-loop", "1", "-i", str(element),
                "-filter_complex",
                base
                + f"[1]scale={r['w']}:{r['h']},split[el][sh];"
                f"[sh]format=rgba,colorchannelmixer=rr=0:gg=0:"
                f"bb=0:aa=0.45[shadow];"
                f"[base][shadow]overlay=x={r['x'] + 6}:"
                f"y={r['y'] + 6}:shortest=1[withshadow];"
                f"[withshadow][el]overlay=x={r['x']}:y={r['y']}:"
                f"shortest=1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an",
                str(tmp)])
        elif kind == "animation_3d":
            extra["frames_rendered"] = _render_3d(tmp, spec, src)
            extra["shape"] = spec["shape"]
        elif kind == "video_upscale":
            probe_src = _probe(src)
            tw = round(probe_src["width"] * spec["factor"]) // 2 * 2
            th = round(probe_src["height"] * spec["factor"]) // 2 * 2
            if tw > 7680 or th > 4320:
                raise _bad("video_upscale : sortie > 7680x4320 "
                           "refusée.")
            _run_ffmpeg(["-i", str(src), "-vf",
                         f"scale={tw}:{th}:flags=lanczos,"
                         "unsharp=5:5:0.4:5:5:0",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
            extra["factor"] = spec["factor"]
            extra["source_width"] = probe_src["width"]
            extra["source_height"] = probe_src["height"]
        elif kind == "old_video_restore":
            s = spec["strength"]
            _run_ffmpeg(["-i", str(src), "-vf",
                         f"tmix=frames={3 + round(4 * s)},"
                         f"hqdn3d={4 + 8 * s}:{3 + 6 * s}:"
                         f"{6 + 10 * s}:{4 + 8 * s},deflicker,"
                         f"eq=contrast={1 + 0.15 * s}:"
                         f"brightness={0.03 * s}:"
                         f"saturation={1 + 0.1 * s}",
                         "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         "-an", str(tmp)])
        elif kind == "colorize_bw":
            lut = _palette_lut(spec["palette"], spec["strength"])
            extra["frames_processed"] = _process_frames(
                src, tmp, lambda px, w, h: _colorize_frame(
                    px, w, h, lut))
            extra["palette"] = spec["palette"]
        else:  # pragma: no cover - kind déjà validé
            raise _bad(f"kind non exécuté : {kind}")
    except Immersive360Error as exc:
        tmp.unlink(missing_ok=True)
        raise RestaurationError(exc.code, exc.message_fr) from None

    os.replace(tmp, dst)
    probe = _probe(dst)
    fw, fh, px = _frame(dst)
    measurements: dict[str, Any] = dict(extra)
    measurements.update(_frame_stats(fw, fh, px))
    if src is not None and kind != "animation_3d":
        sw, sh, spx = _frame(src)
        before = _frame_stats(sw, sh, spx)
        measurements["mean_rgb_before"] = before["mean_rgb"]
        measurements["luma_mean_before"] = before["luma_mean"]
        measurements["saturation_mean_before"] = \
            before["saturation_mean"]
        measurements["sharpness_before"] = before["sharpness"]
        if region:
            measurements["region_mean_rgb_before"] = _region_mean(
                sw, sh, spx, region)
            measurements["region_mean_rgb_after"] = _region_mean(
                fw, fh, px, region)
            measurements["outside_mean_rgb_before"] = _outside_mean(
                sw, sh, spx, region)
            measurements["outside_mean_rgb_after"] = _outside_mean(
                fw, fh, px, region)
        if kind == "old_video_restore":
            measurements["temporal_noise_before"] = \
                _temporal_noise(src)
            measurements["temporal_noise_after"] = \
                _temporal_noise(dst)
    if kind == "animation_3d":
        _, _, last = _frame(dst, max(0.0, probe["duration_s"] - 0.15))
        last_stats = _frame_stats(fw, fh, last)
        measurements["colored_pixels_first"] = \
            measurements["colored_pixels"]
        measurements["colored_pixels_last"] = \
            last_stats["colored_pixels"]
        measurements["mean_rgb_last"] = last_stats["mean_rgb"]
    return {
        "kind": kind, "id_matrice": KINDS[kind],
        "output_file": rel,
        "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(),
        "size_bytes": dst.stat().st_size,
        "probe": probe, "measurements": measurements,
        "engine": "ffmpeg (delogo/overlay/lanczos/hqdn3d) + "
                  "stdlib local",
        "ai_used": False,
        "method_fr": _METHODS[kind],
        "matrix_promotable": kind not in _NON_PROMOTABLE,
        "note_fr": "Rendu réel confiné au bundle, mesures de pixels "
                   "décodés avant/après ; méthode non-IA étiquetée, "
                   "non testé tablette/appareil réel.",
    }
