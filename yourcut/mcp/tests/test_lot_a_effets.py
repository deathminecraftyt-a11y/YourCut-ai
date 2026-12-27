"""Lot A (2026-12-27) — effets 247-255 + 266 prouvés par appel
MCP réel + mesure pixel avant/après.

Chaque effet passe par le chemin complet : plan_preview ->
approbation humaine embarquée -> yourcut.color_update (MCP) ->
rendu RenderEngine -> frame mesurée contre le rendu sans effet.
247 bruit digital_noise_strength, 248 distorsion
distortion_strength, 249 aberration
chromatic_aberration_strength, 250 vignettage
vignette_strength (nouveau dans color_update), 251 glow
effect_glow_strength, 252 bloom bloom_strength, 253 lens flare
lens_flare_strength, 254 lumière light_effects_strength,
255 particules particles_strength, 266 VHS vhs_strength.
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
# Source : fond gris, boîte blanche centrale (glow/bloom/flare),
# barres rouge/bleue aux bords (aberration/VHS).
SOURCE = (
    "color=c=0x606060:s=160x160:r=10:d=1,"
    "drawbox=x=60:y=60:w=40:h=40:color=white:t=fill,"
    "drawbox=x=0:y=0:w=12:h=160:color=red:t=fill,"
    "drawbox=x=148:y=0:w=12:h=160:color=blue:t=fill")

EFFETS = [
    (247, "digital_noise_strength", 1.0),
    (248, "distortion_strength", 1.0),
    (249, "chromatic_aberration_strength", 1.0),
    (250, "vignette_strength", 1.0),
    (251, "effect_glow_strength", 1.0),
    (252, "bloom_strength", 1.0),
    (253, "lens_flare_strength", 1.0),
    (254, "light_effects_strength", 1.0),
    (255, "particles_strength", 1.0),
    (266, "vhs_strength", 1.0),
]


class _Ctx:
    job_id = "job_lot_a"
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
        "project_id": "yc_demo", "name": "LotA", "revision": 1,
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


def _mean_abs_diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def _pixel(frame, x, y):
    i = (y * 160 + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotAEffetsTest(unittest.TestCase):
    def _call(self, srv, name, args):
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def test_dix_effets_appel_mcp_reel_pixel(self):
        # Rendu sans effet (référence avant).
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            plain = _frame(_render(root, bundle))
        mesures = {}
        for fid, param, value in EFFETS:
            with tempfile.TemporaryDirectory() as root:
                bundle = _bundle(root)
                srv = McpServer(root, scopes=[
                    "quantum:yourcut:read",
                    "quantum:yourcut:write"])
                srv.handle({"jsonrpc": "2.0", "id": 0,
                            "method": "initialize",
                            "params": {
                                "protocolVersion": "2025-06-18"}})
                ops = [{"op": "effect.add", "params": {
                    "effect_id": "fx_1", "clip_id": "clip_1",
                    "effect_kind": "color", "intensity": 0.5,
                    param: value}}]
                preview, err = self._call(
                    srv, "yourcut.plan_preview", {
                        "project_id": "yc_demo",
                        "expected_revision": 1,
                        "operations": ops,
                        "summary_fr": f"Lot A {fid}"})
                self.assertFalse(err, preview)
                srv.approve_plan(
                    preview["plan_id"],
                    expected_hash=preview["plan_hash"])
                done, err = self._call(
                    srv, "yourcut.color_update", {
                        "project_id": "yc_demo",
                        "effect_id": "fx_1", "clip_id": "clip_1",
                        "intensity": 0.5, param: value,
                        "plan_id": preview["plan_id"],
                        "plan_hash": preview["plan_hash"],
                        "expected_revision": 1,
                        "idempotency_key": f"lot-a-{fid}"})
                self.assertFalse(err, done)
                srv.close()
                frame = _frame(_render(root, bundle))
                diff = _mean_abs_diff(plain, frame)
                mesures[fid] = round(diff, 3)
                self.assertGreater(
                    diff, 0.5,
                    f"{fid} {param}: diff pixel {diff}")
                if fid == 250:  # vignettage : coin assombri
                    self.assertLess(_pixel(frame, 20, 20)[0],
                                    _pixel(plain, 20, 20)[0] - 10)
                if fid == 247:  # bruit : variance locale relevée
                    vals = [frame[i] for i in range(
                        0, len(frame), 3 * 160)]
                    self.assertGreater(max(vals) - min(vals), 40)
        print("Lot A diffs pixel moyens:", mesures)

    def test_vignette_bornes_refus(self):
        from yourcut.core.operations import (
            Operation, OperationValidationError)
        Operation("effect.add", {
            "effect_id": "e1", "clip_id": "c1",
            "effect_kind": "color", "intensity": 0.5,
            "vignette_strength": 0.8})
        for bad in ({"vignette_strength": 1.5},
                    {"vignette_strength": -0.1}):
            with self.assertRaises(OperationValidationError):
                Operation("effect.add", {
                    "effect_id": "e1", "clip_id": "c1",
                    "effect_kind": "color", "intensity": 0.5,
                    **bad})
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.color_update")
        prop = spec["inputSchema"]["properties"][
            "vignette_strength"]
        self.assertEqual(prop["maximum"], 1.0)


if __name__ == "__main__":
    unittest.main()
