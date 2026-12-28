"""Lot wave6 restauration — IDs 330,331,332,343,643,645,647,648.

Aucun nouvel outil : production.restauration_execute sur
yourcut.media_organize existant (approbation signée). Chaque kind
rend un fichier réel confiné au bundle et retourne des mesures de
pixels décodés avant/après. Méthodes NON-IA étiquetées
(ai_used=false) ; 643 remplissage par interpolation, pas génératif,
matrix_promotable=false. Non testé tablette/appareil réel.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from yourcut.core.bundle import create_bundle
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
TICKS_MS = 254_016_000_000 // 1000
REGION = {"x": 140, "y": 100, "w": 40, "h": 40}


def _run(args):
    subprocess.run([FFMPEG, "-y", "-v", "error", *args],
                   check=True, capture_output=True)


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave6RestaurationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        media = self.bundle / "media"
        media.mkdir(parents=True)
        # Scène : fond gris 128, objet blanc 40x40 en (140,100).
        _run(["-f", "lavfi", "-i", "color=gray:s=320x240:r=10:d=1",
              "-vf", "drawbox=x=140:y=100:w=40:h=40:color=white:t=fill",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "scene.mp4")])
        _run(["-f", "lavfi", "-i", "color=green:s=40x40:d=0.1",
              "-frames:v", "1", str(media / "element.png")])
        # N&B : trois bandes de gris (saturation ~0).
        _run(["-f", "lavfi", "-i", "color=black:s=320x240:r=10:d=1",
              "-vf", "drawbox=x=107:y=0:w=106:h=240:color=gray:t=fill,"
                     "drawbox=x=213:y=0:w=107:h=240:color=white:t=fill",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "bw.mp4")])
        # Ancienne vidéo : bruit temporel fort sur fond gris.
        _run(["-f", "lavfi", "-i", "color=gray:s=320x240:r=10:d=1",
              "-vf", "noise=alls=45:allf=t",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "old.mp4")])
        _run(["-f", "lavfi", "-i", "testsrc2=s=160x120:r=10:d=1",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "small.mp4")])

        def asset(aid, kind, rel):
            return {"id": aid, "kind": kind,
                    "sha256": _sha(media / rel),
                    "paths": [f"media/{rel}"], "probe": {}}

        self.revision = 3
        doc = create_bundle(self.bundle, "Démo restauration",
                            settings={"width": 320, "height": 240,
                                      "fps": {"num": 10, "den": 1}})
        doc["project_id"] = "yc_demo"
        doc["revision"] = self.revision
        doc["assets"] = [
            asset("asset_scene", "video", "scene.mp4"),
            asset("asset_element", "image", "element.png"),
            asset("asset_bw", "video", "bw.mp4"),
            asset("asset_old", "video", "old.mp4"),
            asset("asset_small", "video", "small.mp4"),
        ]
        doc["timelines"] = [{"id": "tl_main", "name": "Principale",
                             "sequence_id": "tl_main", "clips": [{
                                 "id": "clip1", "track": "V1",
                                 "asset": "asset_scene",
                                 "start_ticks": 0,
                                 "source_in_ticks": 0,
                                 "duration_ticks": 1000 * TICKS_MS}]}]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device.key"
        env = mock.patch.dict(os.environ, {
            "YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self._n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return r["result"]["structuredContent"]

    def execute(self, spec):
        self._n += 1
        args = {"project_id": "yc_demo", "asset_id": "asset_scene",
                "expected_revision": self.revision,
                "idempotency_key": f"restauration-{self._n}",
                "production": {"restauration_execute": spec}}
        first = self.call("yourcut.media_organize", args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{spec}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call("yourcut.media_organize",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{spec}: {done}")
        self.revision = done["revision"]
        result = done["production"]["restauration_result"]
        out = self.bundle / result["output_file"]
        self.assertTrue(out.is_file(), result)
        self.assertEqual(_sha(out), result["sha256"])
        self.assertFalse(result["ai_used"], result)
        return result

    def test_331_643_suppression_et_remplissage_non_ia(self):
        r = self.execute({"kind": "object_remove",
                          "asset_id": "asset_scene",
                          "region": REGION})
        self.assertEqual(r["id_matrice"], 331)
        self.assertTrue(r["matrix_promotable"])
        m = r["measurements"]
        # Objet blanc (255) effacé : zone revenue près du fond gris.
        self.assertGreater(m["region_mean_rgb_before"][0], 220)
        self.assertLess(m["region_mean_rgb_after"][0], 170, m)
        # Hors zone quasi inchangé.
        self.assertAlmostEqual(m["outside_mean_rgb_after"][0],
                               m["outside_mean_rgb_before"][0],
                               delta=12)
        r = self.execute({"kind": "generative_fill",
                          "asset_id": "asset_scene",
                          "region": REGION})
        self.assertEqual(r["id_matrice"], 643)
        # Honnête : interpolation, pas génératif, non promouvable.
        self.assertFalse(r["matrix_promotable"])
        self.assertIn("NON génératif", r["method_fr"])
        self.assertLess(
            r["measurements"]["region_mean_rgb_after"][0], 170)

    def test_330_332_remplacement_et_insertion(self):
        r = self.execute({"kind": "object_insert",
                          "asset_id": "asset_scene",
                          "element_asset_id": "asset_element",
                          "region": {"x": 30, "y": 30, "w": 40,
                                     "h": 40}})
        self.assertEqual(r["id_matrice"], 332)
        m = r["measurements"]
        # Élément vert inséré sur fond gris.
        self.assertGreater(m["region_mean_rgb_after"][1], 90, m)
        self.assertLess(m["region_mean_rgb_after"][0], 80, m)
        self.assertAlmostEqual(m["outside_mean_rgb_after"][0],
                               m["outside_mean_rgb_before"][0],
                               delta=15)
        r = self.execute({"kind": "scene_element_replace",
                          "asset_id": "asset_scene",
                          "element_asset_id": "asset_element",
                          "region": REGION})
        self.assertEqual(r["id_matrice"], 330)
        m = r["measurements"]
        # Blanc remplacé par le vert fourni.
        self.assertGreater(m["region_mean_rgb_before"][0], 220)
        self.assertGreater(m["region_mean_rgb_after"][1], 90, m)
        self.assertLess(m["region_mean_rgb_after"][0], 80, m)

    def test_343_animation_3d_primitives(self):
        r = self.execute({"kind": "animation_3d", "shape": "cube",
                          "width": 320, "height": 240,
                          "rotation_deg": 180, "duration_s": 1})
        self.assertEqual(r["id_matrice"], 343)
        self.assertEqual((r["probe"]["width"],
                          r["probe"]["height"]), (320, 240))
        m = r["measurements"]
        self.assertEqual(m["frames_rendered"], 10)
        # Cube coloré visible, et la rotation change l'image.
        self.assertGreater(m["colored_pixels_first"], 2000, m)
        self.assertGreater(m["colored_pixels_last"], 2000, m)
        self.assertNotEqual(m["mean_rgb"], m["mean_rgb_last"])
        r = self.execute({"kind": "animation_3d", "shape": "pyramid",
                          "asset_id": "asset_scene",
                          "width": 320, "height": 240,
                          "rotation_deg": 90, "duration_s": 0.5})
        self.assertGreater(
            r["measurements"]["colored_pixels_first"], 500)

    def test_645_647_648_upscale_restauration_colorisation(self):
        r = self.execute({"kind": "video_upscale",
                          "asset_id": "asset_small", "factor": 2})
        self.assertEqual(r["id_matrice"], 645)
        self.assertEqual((r["probe"]["width"],
                          r["probe"]["height"]), (320, 240))
        self.assertEqual(r["measurements"]["source_width"], 160)
        r = self.execute({"kind": "old_video_restore",
                          "asset_id": "asset_old", "strength": 0.8})
        self.assertEqual(r["id_matrice"], 647)
        m = r["measurements"]
        self.assertLess(m["temporal_noise_after"],
                        m["temporal_noise_before"] * 0.7, m)
        r = self.execute({"kind": "colorize_bw",
                          "asset_id": "asset_bw",
                          "palette": "naturel", "strength": 0.9})
        self.assertEqual(r["id_matrice"], 648)
        m = r["measurements"]
        self.assertLess(m["saturation_mean_before"], 5, m)
        self.assertGreater(m["saturation_mean"], 20, m)
        # Luma globalement préservée par la palette.
        self.assertAlmostEqual(m["luma_mean"],
                               m["luma_mean_before"], delta=35)

    def test_refus_avant_approbation(self):
        for spec in ({"kind": "nope", "asset_id": "asset_scene"},
                     {"kind": "object_remove",
                      "asset_id": "asset_x", "region": REGION},
                     {"kind": "object_remove",
                      "asset_id": "asset_scene"},
                     {"kind": "video_upscale",
                      "asset_id": "asset_small", "factor": 99},
                     {"kind": "colorize_bw", "asset_id": "asset_bw",
                      "palette": "magique"},
                     {"kind": "object_insert",
                      "asset_id": "asset_scene",
                      "region": REGION},
                     {"kind": "object_remove",
                      "asset_id": "asset_scene", "region": REGION,
                      "evil": 1}):
            bad = self.call("yourcut.media_organize", {
                "project_id": "yc_demo", "asset_id": "asset_scene",
                "expected_revision": self.revision,
                "idempotency_key": f"bad-{spec['kind']}-"
                                   f"{len(str(spec))}",
                "production": {"restauration_execute": spec}})
            self.assertEqual((bad.get("error") or {}).get("code"),
                             "invalid_argument", f"{spec}: {bad}")


if __name__ == "__main__":
    unittest.main()
