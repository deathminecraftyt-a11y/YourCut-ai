"""Lot wave5 deg360 — IDs 1174-1190, exécution réelle ffmpeg.

Aucun nouvel outil : production.immersive360_execute sur
yourcut.media_organize existant (approbation signée). Chaque kind
rend un fichier réel confiné au bundle et retourne des mesures
(ffprobe + pixels/RMS décodés), jamais un plan seul.
1190 : prévisualisation plate + WebXR générés, aucun casque
connecté revendiqué, matrix_promotable=false.
Non testé tablette/casque/caméra 360 réelle.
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


def _run(args):
    subprocess.run([FFMPEG, "-y", "-v", "error", *args],
                   check=True, capture_output=True)


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave5Deg360Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        media = self.bundle / "media"
        media.mkdir(parents=True)
        # Pano équirect : fond noir, boîte blanche au centre (320,160).
        _run(["-f", "lavfi", "-i", "color=black:s=640x320:r=10:d=1",
              "-vf", "drawbox=x=300:y=140:w=40:h=40:color=white:t=fill",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "pano.mp4")])
        # Dual-fisheye synthétique : gauche rouge, droite bleue.
        _run(["-f", "lavfi", "-i", "color=red:s=320x320:r=10:d=1",
              "-f", "lavfi", "-i", "color=blue:s=320x320:r=10:d=1",
              "-filter_complex", "[0][1]hstack",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "dual.mp4")])
        _run(["-f", "lavfi", "-i", "color=red:s=320x320:r=10:d=1",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "fish1.mp4")])
        _run(["-f", "lavfi", "-i", "color=blue:s=320x320:r=10:d=1",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "fish2.mp4")])
        # Couture franche : bord gauche blanc, bord droit noir.
        _run(["-f", "lavfi", "-i", "color=gray:s=640x320:r=10:d=1",
              "-vf", "drawbox=x=0:y=0:w=24:h=320:color=white:t=fill",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "seam.mp4")])
        # Tremblement : boîte blanche oscillant +-80 px en x, 2 s.
        _run(["-f", "lavfi", "-i", "color=black:s=640x320:r=10:d=2",
              "-f", "lavfi", "-i", "color=white:s=40x40:r=10:d=2",
              "-filter_complex",
              "[0][1]overlay=x='300+80*sin(2*PI*t)':y=140",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "shake.mp4")])
        # SBS : gauche rouge boîte blanche x=140, droite bleue x=480.
        _run(["-f", "lavfi", "-i", "color=red:s=320x320:r=10:d=1",
              "-f", "lavfi", "-i", "color=blue:s=320x320:r=10:d=1",
              "-filter_complex",
              "[0]drawbox=x=120:y=140:w=40:h=40:color=white:t=fill[l];"
              "[1]drawbox=x=160:y=140:w=40:h=40:color=white:t=fill[r];"
              "[l][r]hstack",
              "-c:v", "libx264", "-pix_fmt", "yuv420p",
              str(media / "sbs.mp4")])
        _run(["-f", "lavfi", "-i",
              "sine=frequency=440:sample_rate=48000:duration=1",
              "-ac", "1", str(media / "tone.wav")])
        _run(["-f", "lavfi", "-i", "color=green:s=80x80:d=0.1",
              "-frames:v", "1", str(media / "overlay.png")])

        def asset(aid, kind, rel):
            return {"id": aid, "kind": kind,
                    "sha256": _sha(media / rel),
                    "paths": [f"media/{rel}"], "probe": {}}

        self.revision = 3
        doc = create_bundle(self.bundle, "Démo deg360", settings={
            "width": 640, "height": 320,
            "fps": {"num": 10, "den": 1}})
        doc["project_id"] = "yc_demo"
        doc["revision"] = self.revision
        doc["assets"] = [
            asset("asset_pano", "video", "pano.mp4"),
            asset("asset_dual", "video", "dual.mp4"),
            asset("asset_fish1", "video", "fish1.mp4"),
            asset("asset_fish2", "video", "fish2.mp4"),
            asset("asset_seam", "video", "seam.mp4"),
            asset("asset_shake", "video", "shake.mp4"),
            asset("asset_sbs", "video", "sbs.mp4"),
            asset("asset_tone", "audio", "tone.wav"),
            asset("asset_overlay", "image", "overlay.png"),
        ]
        doc["timelines"] = [{"id": "tl_main", "name": "Principale",
                             "sequence_id": "tl_main", "clips": [{
                                 "id": "clip1", "track": "V1",
                                 "asset": "asset_pano",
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

    def execute360(self, spec):
        self._n += 1
        args = {"project_id": "yc_demo", "asset_id": "asset_pano",
                "expected_revision": self.revision,
                "idempotency_key": f"deg360-{self._n}",
                "production": {"immersive360_execute": spec}}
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
        result = done["production"]["immersive360_result"]
        out = self.bundle / result["output_file"]
        self.assertTrue(out.is_file(), result)
        self.assertEqual(_sha(out), result["sha256"])
        return result

    def test_1174_1175_stitch_et_correction(self):
        r = self.execute360({"kind": "stitch",
                             "asset_ids": ["asset_fish1",
                                           "asset_fish2"],
                             "width": 640, "height": 320})
        self.assertEqual(r["id_matrice"], 1175)
        self.assertEqual((r["probe"]["width"],
                          r["probe"]["height"]), (640, 320))
        # Les deux caméras sont présentes dans l'équirect rendu.
        self.assertGreater(r["measurements"]["mean_rgb"][0], 20)
        self.assertGreater(r["measurements"]["mean_rgb"][2], 20)
        c = self.execute360({"kind": "stitch_correct",
                             "asset_id": "asset_pano",
                             "yaw_offset_deg": 90})
        self.assertEqual(c["id_matrice"], 1174)
        # Boîte blanche déplacée d'environ +160 px (90°/360*640).
        cx = c["measurements"]["bright_centroid"]["x"]
        self.assertGreater(cx, 400, c["measurements"])

    def test_1176_1177_couture_et_stabilisation(self):
        r = self.execute360({"kind": "seam_correct",
                             "asset_id": "asset_seam",
                             "feather_px": 32})
        self.assertEqual(r["id_matrice"], 1176)
        m = r["measurements"]
        self.assertLess(m["seam_diff_after"],
                        m["seam_diff_before"] * 0.6, m)
        samples = [{"t_ms": int(t * 100),
                    "yaw_deg": round(45 * __import__("math").sin(
                        2 * __import__("math").pi * t / 10), 3),
                    "pitch_deg": 0, "roll_deg": 0}
                   for t in range(20)]
        s = self.execute360({"kind": "stabilize",
                             "asset_id": "asset_shake",
                             "gyro_samples": samples})
        self.assertEqual(s["id_matrice"], 1177)
        m = s["measurements"]
        self.assertLess(m["centroid_x_std_after"],
                        m["centroid_x_std_before"] * 0.6, m)

    def test_1178_1183_vue_titres_overlay_effets(self):
        # 1178 recentrage : pitch source +30 annulé, boîte recentrée.
        r = self.execute360({"kind": "recenter",
                             "asset_id": "asset_pano",
                             "pitch_deg": 30, "roll_deg": 0})
        self.assertEqual(r["id_matrice"], 1178)
        self.assertIn("probe", r)
        # 1179 orientation : vue plate vers la boîte (yaw 0).
        r = self.execute360({"kind": "orientation",
                             "asset_id": "asset_pano", "yaw_deg": 0,
                             "pitch_deg": 0, "fov_deg": 90,
                             "width": 320, "height": 180})
        self.assertEqual(r["id_matrice"], 1179)
        self.assertGreater(r["measurements"]["center_rgb"][0], 150)
        # 1180 caméra virtuelle animée yaw 0 -> 90.
        r = self.execute360({"kind": "camera_keyframes",
                             "asset_id": "asset_pano",
                             "keyframes": [
                                 {"at_ms": 0, "yaw_deg": 0},
                                 {"at_ms": 1000, "yaw_deg": 90}],
                             "width": 320, "height": 180})
        self.assertEqual(r["id_matrice"], 1180)
        m = r["measurements"]
        self.assertGreater(m["first_center_rgb"][0], 100)
        self.assertLess(m["last_center_rgb"][0], 80)
        # 1181 titre 360 rendu dans l'équirect.
        r = self.execute360({"kind": "title360",
                             "asset_id": "asset_pano",
                             "text": "ROYALIS", "yaw_deg": 0,
                             "pitch_deg": 0})
        self.assertEqual(r["id_matrice"], 1181)
        self.assertGreater(
            r["measurements"]["bright_pixels_after"],
            r["measurements"]["bright_pixels_before"])
        # 1182 effet wrap-aware : flou, couture non aggravée.
        r = self.execute360({"kind": "effect360",
                             "asset_id": "asset_seam",
                             "effect": "blur", "strength": 8})
        self.assertEqual(r["id_matrice"], 1182)
        m = r["measurements"]
        self.assertLessEqual(m["seam_diff_after"],
                             m["seam_diff_before"])
        self.assertLess(m["sharpness_after"], m["sharpness_before"])
        # 1183 incrustation verte au centre.
        r = self.execute360({"kind": "overlay360",
                             "asset_id": "asset_pano",
                             "overlay_asset_id": "asset_overlay",
                             "yaw_deg": 0, "pitch_deg": 0})
        self.assertEqual(r["id_matrice"], 1183)
        c = r["measurements"]["center_rgb"]
        self.assertGreater(c[1], 100)
        self.assertLess(c[0], 80)

    def test_1184_1189_audio_stereo_vr(self):
        r = self.execute360({"kind": "spatial_audio",
                             "asset_id": "asset_tone",
                             "azimuth_deg": 90})
        self.assertEqual(r["id_matrice"], 1184)
        rms = r["measurements"]["channel_rms"]
        self.assertEqual(len(rms), 2)
        self.assertGreater(rms[1], rms[0] * 3, rms)
        r = self.execute360({"kind": "ambisonic",
                             "asset_id": "asset_tone",
                             "azimuth_deg": 90, "elevation_deg": 0})
        self.assertEqual(r["id_matrice"], 1185)
        self.assertEqual(r["probe"]["channels"], 4)
        rms = r["measurements"]["channel_rms"]
        self.assertGreater(rms[1], rms[3] * 3, rms)  # Y > X à 90°
        r = self.execute360({"kind": "stereo",
                             "asset_id": "asset_pano",
                             "disparity_px": 16})
        self.assertEqual(r["id_matrice"], 1186)
        self.assertEqual(r["probe"]["width"], 1280)
        r = self.execute360({"kind": "video3d",
                             "asset_id": "asset_sbs"})
        self.assertEqual(r["id_matrice"], 1187)
        m = r["measurements"]["mean_rgb"]
        self.assertGreater(m[0], 20)
        self.assertGreater(m[2], 20)
        r = self.execute360({"kind": "stereo_depth",
                             "asset_id": "asset_sbs",
                             "disparity_px": 24})
        self.assertEqual(r["id_matrice"], 1188)
        self.assertAlmostEqual(
            r["measurements"]["disparity_measured_px"], 24,
            delta=6)
        r = self.execute360({"kind": "vr_export",
                             "asset_id": "asset_pano",
                             "target": "youtube360"})
        self.assertEqual(r["id_matrice"], 1189)
        self.assertEqual(r["probe"]["width"],
                         2 * r["probe"]["height"])
        sidecar = self.bundle / r["sidecar_file"]
        self.assertIn("equirectangular",
                      sidecar.read_text(encoding="utf-8"))

    def test_1190_vr_preview_honnete_et_refus(self):
        r = self.execute360({"kind": "vr_preview",
                             "asset_id": "asset_pano",
                             "yaw_deg": 0, "pitch_deg": 0})
        self.assertEqual(r["id_matrice"], 1190)
        self.assertFalse(r["headset_connected"])
        self.assertFalse(r["matrix_promotable"])
        html = (self.bundle / r["sidecar_file"]).read_text(
            encoding="utf-8")
        self.assertIn("immersive-vr", html)
        # Refus avant approbation : kind inconnu, asset inconnu,
        # paramètre hors bornes, clé inconnue.
        for spec in ({"kind": "nope", "asset_id": "asset_pano"},
                     {"kind": "stitch", "asset_ids": ["asset_x"]},
                     {"kind": "orientation",
                      "asset_id": "asset_pano", "fov_deg": 999},
                     {"kind": "orientation",
                      "asset_id": "asset_pano", "evil": 1}):
            bad = self.call("yourcut.media_organize", {
                "project_id": "yc_demo", "asset_id": "asset_pano",
                "expected_revision": self.revision,
                "idempotency_key": f"bad-{spec['kind']}-"
                                   f"{len(str(spec))}",
                "production": {"immersive360_execute": spec}})
            self.assertEqual((bad.get("error") or {}).get("code"),
                             "invalid_argument", f"{spec}: {bad}")


if __name__ == "__main__":
    unittest.main()
