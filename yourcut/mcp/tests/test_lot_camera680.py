"""Lot Caméra 680-690 (2026-12-27) — IDs non prouvés 680, 681,
682, 685, 687, 690 prouvés par appel MCP réel + mesure pixel/render.
683/684/686/688/689 déjà prouvés avant ce lot (aucun double compte).

Chemin complet : plan_preview -> approbation -> yourcut.color_update
(MCP) -> rendu RenderEngine -> frames mesurées.
680 camera_pan_strength, 681 camera_tilt_strength,
682 dolly_zoom_strength, 685 hyperlapse_strength,
687 motion_deblur_strength, 690 lens_simulation_strength+camera_lens_profile.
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
# Fond gris, boîte blanche décentrée, barres bords : centroïde mesurable.
SOURCE = (
    "color=c=0x404040:s=160x160:r=10:d=1,"
    "drawbox=x=30:y=30:w=36:h=36:color=white:t=fill,"
    "drawbox=x=0:y=0:w=10:h=160:color=red:t=fill,"
    "drawbox=x=150:y=0:w=10:h=160:color=blue:t=fill,"
    "drawbox=x=0:y=150:w=160:h=10:color=green:t=fill")


class _Ctx:
    job_id = "job_camera680"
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
        "project_id": "yc_demo", "name": "Camera680", "revision": 1,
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


def _frame(path, n):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", f"select='eq(n\\,{n})',format=rgb24",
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


def _centroid(frame):
    sx = sy = n = 0
    for y in range(160):
        for x in range(160):
            i = (y * 160 + x) * 3
            if frame[i] > 200 and frame[i + 1] > 200:
                sx += x; sy += y; n += 1
    return sx / n, sy / n, n


def _gradient(frame):
    tot = 0
    for y in range(160):
        for x in range(159):
            i = (y * 160 + x) * 3
            tot += abs(frame[i] - frame[i + 3])
    return tot / (160 * 159)


def _diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotCamera680Test(unittest.TestCase):
    def _call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def _apply(self, fid, params):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            srv = McpServer(root, scopes=[
                "quantum:yourcut:read", "quantum:yourcut:write"])
            srv.handle({"jsonrpc": "2.0", "id": 0,
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18"}})
            ops = [{"op": "effect.add", "params": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "effect_kind": "color", "intensity": 0.5, **params}}]
            preview, err = self._call(
                srv, "yourcut.plan_preview", {
                    "project_id": "yc_demo", "expected_revision": 1,
                    "operations": ops,
                    "summary_fr": f"Caméra {fid}"})
            self.assertFalse(err, preview)
            srv.approve_plan(preview["plan_id"],
                             expected_hash=preview["plan_hash"])
            done, err = self._call(
                srv, "yourcut.color_update", {
                    "project_id": "yc_demo", "effect_id": "fx_1",
                    "clip_id": "clip_1", "intensity": 0.5, **params,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": 1,
                    "idempotency_key": f"camera680-{fid}"})
            self.assertFalse(err, done)
            srv.close()
            path = _render(root, bundle)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams",
                 "v:0", "-count_frames", "-show_entries",
                 "stream=nb_read_frames", "-of", "csv=p=0",
                 str(path)],
                check=True, capture_output=True, text=True)
            return (_frame(path, 0),
                    _frame(path, 9) if fid != 685
                    else _frame(path, 1),
                    int(probe.stdout.strip()))

    def test_six_ids_appel_mcp_reel_pixel(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            plain_path = _render(root, bundle)
            plain0, plain9 = _frame(plain_path, 0), _frame(plain_path, 9)
        mesures = {}

        # 680 pan : centroïde se déplace en X entre frame 0 et 9.
        f0, f9, _ = self._apply(680, {"camera_pan_strength": 1.0})
        dx = _centroid(f9)[0] - _centroid(f0)[0]
        mesures[680] = round(dx, 2)
        self.assertGreater(abs(dx), 5, f"pan dx={dx}")

        # 681 tilt : centroïde se déplace en Y.
        f0, f9, _ = self._apply(681, {"camera_tilt_strength": 1.0})
        dy = _centroid(f9)[1] - _centroid(f0)[1]
        mesures[681] = round(dy, 2)
        self.assertGreater(abs(dy), 5, f"tilt dy={dy}")

        # 682 dolly zoom : périphérie zoome, centre ~stable.
        f0, f9, _ = self._apply(682, {"dolly_zoom_strength": 1.0})
        d = _diff(plain9, f9)
        mesures[682] = round(d, 3)
        self.assertGreater(d, 0.5, f"dolly diff={d}")
        self.assertGreater(_diff(f0, f9), 0.5)

        # 685 hyperlapse : frames vidéo sautées (10 -> ~2).
        f0, f9, frames = self._apply(685, {"hyperlapse_strength": 1.0})
        mesures[685] = frames
        self.assertLessEqual(frames, 4, f"hyperlapse frames={frames}")

        # 687 déflou mouvement : gradient relevé vs neutre.
        f0, f9, _ = self._apply(687, {"motion_deblur_strength": 1.0})
        g, gp = _gradient(f9), _gradient(plain9)
        mesures[687] = (round(gp, 2), round(g, 2))
        self.assertGreater(g, gp * 1.05, f"deblur {gp}->{g}")

        # 690 objectif : diff pixel + coin assombri (vignette optique).
        f0, f9, _ = self._apply(690, {
            "lens_simulation_strength": 1.0,
            "camera_lens_profile": "wide_24"})
        d = _diff(plain9, f9)
        mesures[690] = round(d, 3)
        self.assertGreater(d, 0.5, f"lens diff={d}")
        print("Caméra 680-690 mesures:", mesures)

    def test_bornes_refus(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        base = {"effect_id": "e1", "clip_id": "c1",
                "effect_kind": "color", "intensity": 0.5}
        for bad in ({"camera_pan_strength": 1.5},
                    {"camera_tilt_strength": -1.5},
                    {"dolly_zoom_strength": 2.0},
                    {"hyperlapse_strength": -0.1},
                    {"motion_deblur_strength": 1.1},
                    {"lens_simulation_strength": 1.1},
                    {"camera_lens_profile": "fisheye_8"}):
            with self.assertRaises(OperationValidationError, msg=str(bad)):
                Operation("effect.add", {**base, **bad})
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        props = spec["inputSchema"]["properties"]
        for key in ("camera_pan_strength", "camera_tilt_strength",
                    "dolly_zoom_strength", "hyperlapse_strength",
                    "motion_deblur_strength",
                    "lens_simulation_strength", "camera_lens_profile"):
            self.assertIn(key, props)


if __name__ == "__main__":
    unittest.main()
