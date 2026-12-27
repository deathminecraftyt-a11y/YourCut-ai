"""Lot wave2-z10 (2026-12-27) — IDs 736,737,757,758,759,762,763,
764,765,766,767,802,857,859 en fallback local réel.

3D procédurale locale rendue (rasterizer CPU stdlib, simulations
verlet tissus/cheveux/collisions, import OBJ/scène JSON bornés,
projections texture/vidéo, compositing alpha) via l'outil MCP
existant ``yourcut.scene3d_render_create`` paramètre ``fallback``
typé ; audio spatial 5.1 local mesuré via
``yourcut.audio_bounce_create`` ``source_kind=spatial`` (jamais
étiqueté Atmos, ``source_kind=atmos`` = refus licence typé) ;
rendu/encodage GPU et matériel = refus typés avant approbation,
fallback CPU libx264 mesuré via ``yourcut.render_create``.
0 nouvel outil MCP, aucun Blender/GPU/licence, limites dites.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W, H = 320, 180

# Tétraèdre OBJ réel (736/737).
OBJ = """# tetra
v 0 1 0
v -1 -0.6 0.6
v 1 -0.6 0.6
v 0 -0.6 -1
f 1 2 3
f 1 4 2
f 1 3 4
f 2 4 3
"""


def _asset(bundle, asset_id, kind, args, ext):
    rel = f"media/{asset_id}.{ext}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args,
                    str(bundle / rel)],
                   check=True, capture_output=True)
    return {"id": asset_id, "kind": kind, "name": asset_id,
            "sha256": hashlib.sha256(
                (bundle / rel).read_bytes()).hexdigest(),
            "paths": [rel]}


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets = [
        # Vidéo moitié rouge / moitié bleue (763 projection).
        _asset(bundle, "asset_vid", "video", [
            "-f", "lavfi", "-i",
            "color=c=red:s=80x90:r=10:d=1",
            "-f", "lavfi", "-i",
            "color=c=blue:s=80x90:r=10:d=1",
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-filter_complex", "[0][1]hstack",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest"], "mp4"),
        _asset(bundle, "asset_tone", "audio", [
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
            "-c:a", "pcm_s16le"], "wav"),
    ]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2Z10", "revision": 1,
        "settings": {"width": W, "height": H,
                     "fps": {"num": 10, "den": 1}},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq_main", "clips": [{
                           "id": "c1", "track": "V1",
                           "asset": "asset_vid", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 1000 * TICKS_MS,
                           "speed": 1, "effects": [],
                           "gain_db": 0}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Z10Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-z10-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"z10-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done, err = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(err, done)
        return done

    def refuse(self, name, args, code):
        """Refus typé avant approbation (pas d'approbation demandée)."""
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"z10-refus-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"], code, payload)
        return payload["error"]

    def fallback(self, spec):
        done = self.write("yourcut.scene3d_render_create", {
            "width": W, "height": H, "fallback": spec})
        self.assertEqual(done["engine"], "procedural_local_cpu")
        self.assertFalse(done["blender_used"])
        self.assertFalse(done["gpu_used"])
        path = self.bundle / done["file"]
        self.assertTrue(path.is_file(), done)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            done["sha256"])
        self.assertGreater(done["non_background_ratio"], 0.01, done)
        return done

    def pixels(self, done):
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i",
             str(self.bundle / done["file"]),
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        self.assertEqual(len(raw), W * H * 3)
        return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]

    def test_736_737_765_import_preview_scene(self):
        done = self.fallback({"kind": "model_import",
                              "obj_text": OBJ, "color": "#22cc66"})
        self.assertEqual(done["matrice_id"], 736)
        self.assertTrue(done["matrix_promotable"])
        m = done["measurements"]
        self.assertEqual((m["vertices"], m["faces"]), (4, 4))
        self.assertAlmostEqual(m["bbox_size"][1], 1.6, places=3)
        green = sum(1 for r, g, b in self.pixels(done)
                    if g > 90 and g > r + 30)
        self.assertGreater(green, 200)

        prev = self.fallback({"kind": "model_preview",
                              "obj_text": OBJ,
                              "angles_deg": [0, 90, 180, 270]})
        self.assertEqual(prev["matrice_id"], 737)
        self.assertEqual(prev["measurements"]["views"], 4)
        self.assertGreater(
            prev["measurements"]["view_hashes_distinct"], 1)

        scene = self.fallback({"kind": "scene_import", "scene": {
            "objects": [
                {"object_id": "cube_a",
                 "position": {"x": -1, "y": 0, "z": 0},
                 "color": "#ff8800"},
                {"object_id": "cube_b",
                 "position": {"x": 1, "y": 0.4, "z": 0},
                 "rotation_deg": {"x": 0, "y": 30, "z": 0},
                 "color": "#2288ff"}]}})
        self.assertEqual(scene["matrice_id"], 765)
        self.assertEqual(scene["measurements"]["objects_imported"], 2)
        got, err = self.call("yourcut.scene3d_scene_get",
                             {"project_id": "yc_demo"})
        self.assertFalse(err, got)
        self.assertIn("cube_a", got["scene"]["objects"])
        self.assertIn("cube_b", got["scene"]["objects"])

        # Formats/scripts refusés honnêtement, avant approbation.
        self.refuse("yourcut.scene3d_render_create", {
            "fallback": {"kind": "model_import",
                         "obj_text": "BLENDER-v280 binary"}},
            "invalid_argument")
        self.refuse("yourcut.scene3d_render_create", {
            "fallback": {"kind": "scene_import", "scene": {
                "objects": [{"object_id": "x",
                             "blend_file": "scene.blend"}]}}},
            "invalid_argument")

    def test_757_758_759_simulations(self):
        cloth = self.fallback({"kind": "cloth", "grid": 12,
                               "steps": 90, "wind": 2.0})
        self.assertEqual(cloth["matrice_id"], 757)
        m = cloth["measurements"]
        self.assertGreater(m["max_displacement"], 0.05)
        self.assertLess(m["max_stretch_ratio"], 1.6)
        self.assertTrue(m["stable"])

        hair = self.fallback({"kind": "hair", "strands": 60,
                              "segments": 10, "steps": 90,
                              "wind": 1.5})
        self.assertEqual(hair["matrice_id"], 758)
        self.assertGreater(
            hair["measurements"]["tip_displacement_mean"], 0.05)
        self.assertTrue(hair["measurements"]["stable"])

        col = self.fallback({"kind": "collisions", "count": 6,
                             "steps": 180, "seed": 7,
                             "restitution": 0.6})
        self.assertEqual(col["matrice_id"], 759)
        m = col["measurements"]
        self.assertGreater(m["collisions"], 0)
        self.assertLess(m["max_penetration"], 0.05)
        self.assertTrue(m["stable"])

    def test_762_763_764_projections_compositing(self):
        tex = self.fallback({"kind": "texture_projection",
                             "pattern": "checker",
                             "color_a": "#ff0000",
                             "color_b": "#0000ff", "scale": 4})
        self.assertEqual(tex["matrice_id"], 762)
        px = self.pixels(tex)
        red = sum(1 for r, g, b in px if r > 120 and r > b + 60)
        blue = sum(1 for r, g, b in px if b > 100 and b > r + 60)
        self.assertGreater(red, 200)
        self.assertGreater(blue, 200)

        vid = self.fallback({"kind": "video_projection",
                             "asset_id": "asset_vid", "at_ms": 100})
        self.assertEqual(vid["matrice_id"], 763)
        self.assertEqual(vid["measurements"]["source_asset_id"],
                         "asset_vid")
        px = self.pixels(vid)
        self.assertGreater(
            sum(1 for r, g, b in px if r > 110 and r > b + 50), 100)
        self.assertGreater(
            sum(1 for r, g, b in px if b > 90 and b > r + 50), 100)

        comp = self.fallback({"kind": "composite_3d",
                              "background_color": "#101010",
                              "color": "#ffcc00", "opacity": 0.85,
                              "rotation_y_deg": 25})
        self.assertEqual(comp["matrice_id"], 764)
        m = comp["measurements"]
        self.assertGreater(m["alpha_coverage_ratio"], 0.02)
        self.assertLess(m["alpha_coverage_ratio"], 0.9)
        self.assertGreater(m["background_preserved_ratio"], 0.5)

    def test_766_767_857_859_cpu_mesure_gpu_refus(self):
        cpu = self.fallback({"kind": "render_cpu"})
        self.assertEqual(cpu["matrice_id"], 766)
        self.assertTrue(cpu["matrix_promotable"])
        self.assertGreaterEqual(cpu["measurements"]["render_ms"], 0)

        err = self.refuse("yourcut.scene3d_render_create", {
            "fallback": {"kind": "render_gpu"}}, "engine_unavailable")
        self.assertIn("767", err["message"])
        self.assertIn("CPU", err["message"])

        for pref, mid in (("gpu", "859"), ("hardware", "857")):
            err = self.refuse("yourcut.render_create", {
                "preset_id": "yourcut-apercu-rapide",
                "encoder_preference": pref}, "engine_unavailable")
            self.assertIn(mid, err["message"])

        # Fallback encodage CPU réel mesuré (857/859 non promouvables
        # en matériel, le fichier CPU est prouvé ffprobe).
        payload = self.write("yourcut.render_create", {
            "preset_id": "yourcut-apercu-rapide",
            "include_before_after": False,
            "encoder_preference": "cpu"})
        deadline = time.time() + 300
        while time.time() < deadline:
            status, err = self.call("yourcut.job_status",
                                    {"job_id": payload["job_id"]})
            self.assertFalse(err, status)
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(status["status"], "succeeded", status)
        result = status["result"]
        path = self.bundle / "exports" / (
            result["artifact"]["render_id"] + "."
            + result["artifact"]["container"])
        streams = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of",
             "json", str(path)], check=True, capture_output=True,
            text=True).stdout)["streams"]
        video = next(s for s in streams
                     if s["codec_type"] == "video")
        self.assertEqual(video["codec_name"], "h264")

    def test_802_spatial_51_mesure_atmos_refus(self):
        err = self.refuse("yourcut.audio_bounce_create", {
            "source_kind": "atmos", "mode": "mix", "format": "wav"},
            "engine_unavailable")
        self.assertIn("802", err["message"])
        self.assertIn("spatial", err["message"])

        done = self.write("yourcut.audio_bounce_create", {
            "source_kind": "spatial", "mode": "mix",
            "format": "wav", "asset_id": "asset_tone",
            "spatial_azimuth_deg": -60,
            "spatial_elevation_deg": 20,
            "spatial_distance_m": 2.0, "duration_s": 1.0})
        m = done["measurements"]
        self.assertEqual(m["matrice_id"], 802)
        self.assertFalse(m["atmos"])
        self.assertFalse(m["matrix_promotable"])
        self.assertEqual(m["channels"], 6)
        rms = m["channel_rms_db"]
        # Source à gauche (-60°) : FL/SL nettement au-dessus de FR/SR.
        self.assertGreater(rms["FL"], rms["FR"] + 6, rms)
        self.assertGreater(rms["SL"], rms["SR"] + 6, rms)
        art = done["artifact"]
        path = self.bundle / "exports" / (
            art["artifact_id"] + "." + art["format"])
        streams = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of",
             "json", str(path)], check=True, capture_output=True,
            text=True).stdout)["streams"]
        audio = next(s for s in streams
                     if s["codec_type"] == "audio")
        self.assertEqual(audio["channels"], 6)


if __name__ == "__main__":
    unittest.main()
