"""Lot wave07 (2026-12-27) — transformation 209/210/213/214/215/
217/219/220/221 prouvée par appel MCP réel + mesure pixel.

Kind existant scale_position étendu (aucun nouvel outil) :
209 ancrage anchor_x/y, 210 pivot pivot_x/y +
transform_rotation_deg, 213 déformation warp_mode/warp_strength,
214 perspective perspective_h/v, 215 correction
perspective_correct_h/v (manuelle), 217 3D rotate_3d_x/y_deg,
219 fusion blend_mode/blend_opacity (calque = copie miroir),
220 PIP pip_scale/pip_corner/pip_margin (même clip), 221 écran
partagé split_mode/split_ratio (même clip des deux côtés).
Chemin complet : plan_preview -> approbation -> yourcut.effect_add
(MCP) -> rendu RenderEngine -> frame mesurée contre le neutre.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
# Fond gris, boîte blanche centrale, barre rouge à gauche, bleue à
# droite : asymétrique, chaque transformation se mesure.
SOURCE = (
    "color=c=0x606060:s=160x160:r=10:d=1,"
    "drawbox=x=60:y=60:w=40:h=40:color=white:t=fill,"
    "drawbox=x=0:y=0:w=12:h=160:color=red:t=fill,"
    "drawbox=x=148:y=0:w=12:h=160:color=blue:t=fill")

CASES = [
    (209, {"scale_factor": 0.5, "anchor_x": 0.0, "anchor_y": 0.0}),
    (210, {"transform_rotation_deg": 90.0, "pivot_x": 0.0,
           "pivot_y": 0.0}),
    (213, {"warp_mode": "twirl", "warp_strength": 1.0}),
    (214, {"perspective_h": 1.0}),
    (215, {"perspective_correct_h": 1.0}),
    (217, {"rotate_3d_y_deg": 45.0}),
    (219, {"blend_mode": "multiply", "blend_opacity": 1.0}),
    (220, {"pip_scale": 0.25, "pip_corner": "bottom_right",
           "pip_margin": 0.03}),
    (221, {"split_mode": "vertical", "split_ratio": 0.5}),
]


class _Ctx:
    job_id = "job_wave07"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", SOURCE,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=1",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave07", "revision": 1,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": TICKS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def _frame(path):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", "select='eq(n\\,5)',format=rgb24",
         "-frames:v", "1", "-f", "rawvideo", "-"],
        check=True, capture_output=True)
    assert len(proc.stdout) == 160 * 160 * 3, len(proc.stdout)
    return proc.stdout


def _render(root, bundle):
    from yourcut.mcp.jobs_render import RenderEngine
    doc = json.loads((bundle / "yourcut.json").read_text(
        encoding="utf-8"))
    result = RenderEngine(root).render(_Ctx(), {
        "project_id": "yc_demo",
        "preset_id": "yourcut-apercu-rapide",
        "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
        "include_before_after": False,
        "expected_revision": doc["revision"]})
    return bundle / "exports" / (
        result["artifact"]["render_id"] + ".mp4")


def _pixel(frame, x, y):
    i = (y * 160 + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


def _white_centroid_x(frame):
    total = count = 0
    for y in range(160):
        for x in range(160):
            r, g, b = _pixel(frame, x, y)
            if r > 200 and g > 200 and b > 200:
                total += x
                count += 1
    return total / count if count else -1


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave07TransformTest(unittest.TestCase):
    def _call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def _render_case(self, fid, params):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            srv = McpServer(root, scopes=[
                "quantum:yourcut:read", "quantum:yourcut:write"])
            srv.handle({"jsonrpc": "2.0", "id": 0,
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18"}})
            ops = [{"op": "effect.add", "params": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "effect_kind": "scale_position", "intensity": 0.5,
                **params}}]
            preview, err = self._call(
                srv, "yourcut.plan_preview", {
                    "project_id": "yc_demo", "expected_revision": 1,
                    "operations": ops,
                    "summary_fr": f"Wave07 {fid}"})
            self.assertFalse(err, preview)
            srv.approve_plan(preview["plan_id"],
                             expected_hash=preview["plan_hash"])
            done, err = self._call(
                srv, "yourcut.effect_add", {
                    "project_id": "yc_demo", "effect_id": "fx_1",
                    "clip_id": "clip_1",
                    "effect_kind": "scale_position",
                    "intensity": 0.5, **params,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": 1,
                    "idempotency_key": f"wave07-{fid}"})
            self.assertFalse(err, done)
            srv.close()
            return _frame(_render(root, bundle))

    def test_neuf_transformations_appel_mcp_reel_pixel(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            plain = _frame(_render(root, bundle))
        frames = {}
        mesures = {}
        for fid, params in CASES:
            frame = self._render_case(fid, params)
            frames[fid] = frame
            diff = sum(abs(x - y) for x, y in zip(plain, frame)) \
                / len(plain)
            mesures[fid] = round(diff, 3)
            self.assertGreater(diff, 0.5, f"{fid}: diff {diff}")
        # 209 ancrage 0/0 : image moitié calée haut-gauche, le
        # centroïde blanc part à gauche du centre (80).
        self.assertLess(_white_centroid_x(frames[209]), 55)
        # 209 bis : ancrage 1 déplace le centroïde à droite.
        frame_r = self._render_case(
            2091, {"scale_factor": 0.5, "anchor_x": 1.0,
                   "anchor_y": 1.0})
        self.assertGreater(_white_centroid_x(frame_r), 105)
        # 210 pivot coin + rotation 90 : la boîte blanche quitte
        # le centre (centroïde x loin de 80 ou boîte hors cadre).
        cx210 = _white_centroid_x(frames[210])
        self.assertTrue(cx210 < 0 or abs(cx210 - 80) > 15, cx210)
        # 214 perspective_h=1 : coin haut-gauche noir (trapèze),
        # plain y est rouge.
        self.assertLess(sum(_pixel(frames[214], 4, 4)), 90)
        self.assertGreater(_pixel(plain, 4, 4)[0], 150)
        # 215 correction : haut repoussé hors cadre, la boîte
        # blanche est élargie (rangée y=95, mesuré 52 vs 40).
        def white_row(frame, y):
            return sum(1 for x in range(160)
                       if min(_pixel(frame, x, y)) > 200)
        self.assertGreater(white_row(frames[215], 95),
                           white_row(plain, 95) + 5)
        # 217 3D rotY 45 : coin haut-gauche noir (plan tourné).
        self.assertLess(sum(_pixel(frames[217], 2, 2)), 120)
        # 219 multiply avec miroir : barre rouge x bleu miroir =
        # quasi noir en (6,80), plain rouge franc.
        self.assertLess(_pixel(frames[219], 6, 80)[0], 60)
        self.assertGreater(_pixel(plain, 6, 80)[0], 150)
        # 220 PIP bas-droite : bord gauche de l'incrustation =
        # barre rouge du clip réduit, bordure blanche juste avant.
        r, g, b = _pixel(frames[220], 117, 135)
        self.assertGreater(r, g + 60, (r, g, b))
        self.assertGreater(_pixel(frames[220], 114, 135)[0], 180)
        # 221 split vertical : la barre rouge se répète dans la
        # moitié droite (x=82), plain y est gris/blanc.
        r, g, b = _pixel(frames[221], 82, 20)
        self.assertGreater(r, g + 60, (r, g, b))
        print("Wave07 diffs pixel moyens:", mesures)

    def test_bornes_et_schema(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        for bad in ({"anchor_x": 1.5}, {"warp_mode": "libre"},
                    {"blend_mode": "libre"},
                    {"rotate_3d_y_deg": 90.0},
                    {"transform_rotation_deg": 200.0},
                    {"split_ratio": 0.05}, {"pip_scale": 0.95}):
            with self.assertRaises(OperationValidationError, msg=bad):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": "scale_position",
                    "intensity": 0.5, **bad})
        # Paramètre hors kind refusé (pas d'ignoré silencieux).
        from yourcut.core.operations import validate_effect_params
        with self.assertRaises(ValueError):
            validate_effect_params("color", {"anchor_x": 0.5})
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.effect_add")
        props = spec["inputSchema"]["properties"]
        for key in ("anchor_x", "pivot_y", "warp_mode",
                    "perspective_h", "perspective_correct_h",
                    "rotate_3d_y_deg", "blend_mode", "pip_scale",
                    "split_mode"):
            self.assertIn(key, props)
        self.assertIn("multiply", props["blend_mode"]["enum"])


if __name__ == "__main__":
    unittest.main()
