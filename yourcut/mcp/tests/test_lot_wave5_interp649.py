"""Lot wave5 interp649 (2026-12-27) — IDs 649/650 interpolation.

649 Interpolation d'images : yourcut.frame_interpolation_create
convertit un asset vidéo du bundle vers un fps cible supérieur par
interpolation de mouvement réelle (ffmpeg minterpolate, mode
optical_flow) ou frame blending (filtre framerate), fichier MP4
publié dans le bundle, fps/nombre d'images/durée mesurés par ffprobe.
650 Génération d'images intermédiaires :
yourcut.inbetween_frame_generate génère ``count`` images PNG aux
timestamps intermédiaires entre start_ms et end_ms par le même
moteur, centroïde de l'objet mobile mesuré entre les extrémités.

Limites honnêtes : pas de modèle IA type RIFE (method=ai_model
refusée typée engine_unavailable avant approbation), moteur local
ffmpeg (pas l'optical flow FilmCraft Rust, non exposé en CLI),
bornes anti-abus (durée, ratio fps, images de sortie), aucun envoi
réseau, non testé tablette/appareil réel.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TOOLS = ["yourcut.frame_interpolation_create",
         "yourcut.inbetween_frame_generate"]


def make_bundle(root):
    """Bundle + asset vidéo synthétique : carré blanc mobile
    160x90, 10 fps, 1 s (x du carré = 10 + 11*image)."""
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    from PIL import Image, ImageDraw
    frames = Path(root) / "frames"
    frames.mkdir()
    for i in range(10):
        im = Image.new("RGB", (160, 90), "black")
        x = 10 + i * 11
        ImageDraw.Draw(im).rectangle([x, 35, x + 19, 54],
                                     fill="white")
        im.save(frames / f"f{i:03d}.png")
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", "-v", "error",
         "-framerate", "10", "-i", str(frames / "f%03d.png"),
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(bundle / "media" / "rush.mp4")], check=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 3,
        "settings": {"width": 160, "height": 90,
                     "fps": {"num": 10, "den": 1}},
        "assets": [{"id": "asset_1", "kind": "video",
                    "paths": ["media/rush.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principal",
                       "clips": []}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def centroid_x(png_path):
    """Centroïde x des pixels clairs, décodé par ffmpeg (raw gray)."""
    raw = subprocess.run(
        ["ffmpeg", "-hide_banner", "-v", "error", "-i",
         str(png_path), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True).stdout
    w, h = 160, 90
    assert len(raw) == w * h, len(raw)
    total = weighted = 0
    for y in range(h):
        row = raw[y * w:(y + 1) * w]
        for x, v in enumerate(row):
            if v > 128:
                total += 1
                weighted += x
    assert total > 100, total
    return weighted / total


@unittest.skipUnless(shutil.which("ffmpeg")
                     and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave5Interp649Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-interp649-")
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args):
        self.n += 1
        args = {"project_id": "yc_demo", "asset_id": "asset_1",
                "expected_revision": 3,
                "idempotency_key": f"interp649-{self.n}", **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def refuse(self, name, args, code):
        self.n += 1
        args = {"project_id": "yc_demo", "asset_id": "asset_1",
                "expected_revision": 3,
                "idempotency_key": f"interp649-r{self.n}", **args}
        out = self.call(name, args)
        self.assertEqual((out.get("error") or {}).get("code"), code,
                         f"{name} {args}: {out}")
        return out

    def test_tools_list_169(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                             "method": "tools/list", "params": {}})
        names = [t["name"] for t in r["result"]["tools"]]
        for tool in TOOLS:
            self.assertIn(tool, names)
        self.assertEqual(len(names), 169)  # 167 + 2 interp649

    def test_649_optical_flow_fps_cible_mesure(self):
        out = self.write("yourcut.frame_interpolation_create", {
            "target_fps": 30, "method": "optical_flow"})
        self.assertEqual(out["feature_id"], 649)
        self.assertEqual(out["method"], "optical_flow")
        self.assertAlmostEqual(out["source"]["fps"], 10.0, places=2)
        self.assertAlmostEqual(out["output"]["fps"], 30.0, places=2)
        self.assertEqual(out["output"]["frames"], 30)
        self.assertAlmostEqual(out["output"]["duration_s"], 1.0,
                               places=2)
        self.assertEqual((out["output"]["width"],
                          out["output"]["height"]), (160, 90))
        path = self.bundle / out["file"]
        self.assertTrue(path.is_file(), out)
        data = path.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         out["sha256"])
        self.assertEqual(len(data), out["size_bytes"])
        self.assertGreater(out["size_bytes"], 1000)

    def test_649_frame_blending(self):
        out = self.write("yourcut.frame_interpolation_create", {
            "target_fps": 20, "method": "frame_blending"})
        self.assertEqual(out["method"], "frame_blending")
        self.assertAlmostEqual(out["output"]["fps"], 20.0, places=2)
        self.assertEqual(out["output"]["frames"], 20)

    def test_650_images_intermediaires_mesurees(self):
        out = self.write("yourcut.inbetween_frame_generate", {
            "start_ms": 0, "end_ms": 1000, "count": 3,
            "method": "optical_flow"})
        self.assertEqual(out["feature_id"], 650)
        self.assertEqual(out["count"], 3)
        self.assertEqual([f["timestamp_ms"] for f in out["frames"]],
                         [250.0, 500.0, 750.0])
        centroids = []
        for f in out["frames"]:
            path = self.bundle / f["file"]
            self.assertTrue(path.is_file(), f)
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             f["sha256"])
            centroids.append(centroid_x(path))
        # Carré source : centroïde 19.5 à t=0, 118.5 à t=900 ms.
        # Les images générées sont entre les deux, strictement
        # croissantes, et proches de la position interpolée.
        self.assertTrue(all(19.5 < c < 118.5 for c in centroids),
                        centroids)
        self.assertEqual(centroids, sorted(centroids))
        for c, attendu in zip(centroids, [47.0, 74.5, 102.0]):
            self.assertAlmostEqual(c, attendu, delta=6.0)

    def test_refus_avant_approbation(self):
        # RIFE / modèle IA absent : refus typé, jamais simulé.
        self.refuse("yourcut.frame_interpolation_create",
                    {"target_fps": 30, "method": "ai_model"},
                    "engine_unavailable")
        self.refuse("yourcut.inbetween_frame_generate",
                    {"start_ms": 0, "end_ms": 1000, "count": 3,
                     "method": "ai_model"}, "engine_unavailable")
        # fps cible <= fps source mesuré (10) : pas une interpolation.
        self.refuse("yourcut.frame_interpolation_create",
                    {"target_fps": 10}, "invalid_argument")
        self.refuse("yourcut.frame_interpolation_create",
                    {"target_fps": 999}, "invalid_argument")
        self.refuse("yourcut.frame_interpolation_create",
                    {"target_fps": 30, "method": "magique"},
                    "invalid_argument")
        self.refuse("yourcut.frame_interpolation_create",
                    {"target_fps": 30, "asset_id": "absent"},
                    "asset_not_found")
        self.refuse("yourcut.inbetween_frame_generate",
                    {"start_ms": 500, "end_ms": 500, "count": 1},
                    "invalid_argument")
        self.refuse("yourcut.inbetween_frame_generate",
                    {"start_ms": 0, "end_ms": 1000, "count": 0},
                    "invalid_argument")
        self.refuse("yourcut.inbetween_frame_generate",
                    {"start_ms": 0, "end_ms": 5000, "count": 3},
                    "invalid_argument")
        self.refuse("yourcut.frame_interpolation_create",
                    {"target_fps": 30, "expected_revision": 99},
                    "revision_conflict")


if __name__ == "__main__":
    unittest.main()
