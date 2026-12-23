"""L16 multicam : sync forme d'onde + timeline aplatie + rendu pixel.

Fixtures déterministes locales (ffmpeg lavfi, aucun asset de
Nlox) : 3 angles rouge/vert/bleu, même bip 1 kHz à t=1,0/1,5/2,0 s
-> lags attendus 0/+500/+1000 ms (±25 ms, pas d'enveloppe).
Preuve bout en bout locale : validate_write_params (avant
approbation) -> execute_write (approuvé) -> multicam_get relu ->
RenderEngine réel -> couleur dominante avant/après chaque coupe.
Ce n'est pas une preuve déployée quantum-mcp ni un retest Claude.
"""

import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from yourcut.core.bundle import create_bundle
from yourcut.mcp.registry_tools import (
    CanonicalToolError, CanonicalTools, execute_write,
    validate_write_params)

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
TICKS_PER_MS = 254_016_000_000 // 1000


class _Ctx:
    job_id = "job_multicam_l16"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _angle(path, color, bip_at_ms):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"color={color}:s=320x180:r=25:d=4",
         "-f", "lavfi", "-i",
         "sine=frequency=1000:sample_rate=48000:duration=0.1",
         "-f", "lavfi", "-i",
         "anullsrc=channel_layout=stereo:sample_rate=48000:d=4",
         "-filter_complex",
         f"[1]adelay={bip_at_ms}|{bip_at_ms}[b];"
         "[2][b]amix=inputs=2:duration=first[a]",
         "-map", "0:v", "-map", "[a]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-t", "4", str(path)],
        check=True, capture_output=True)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class MulticamL16Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.bundle = self.root / "demo.yourcut"
        doc = create_bundle(
            self.bundle, "Multicam L16",
            settings={"width": 320, "height": 180,
                      "fps": {"num": 25, "den": 1}})
        self.project_id = doc["project_id"]
        self.revision = doc["revision"]
        assets = []
        for i, (color, bip) in enumerate(
                [("red", 1000), ("green", 1500), ("blue", 2000)]):
            rel = f"media/angle{i}.mp4"
            _angle(self.bundle / rel, color, bip)
            assets.append({
                "id": f"asset_angle{i}", "kind": "video",
                "sha256": hashlib.sha256(
                    (self.bundle / rel).read_bytes()).hexdigest(),
                "paths": [rel]})
        doc["assets"] = assets
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.tools = CanonicalTools(self.root)

    def _params(self, **over):
        params = {
            "project_id": self.project_id,
            "asset_ids": ["asset_angle0", "asset_angle1",
                          "asset_angle2"],
            "method": "audio",
            "cuts": [{"angle": 1, "at_ms": 1000},
                     {"angle": 2, "at_ms": 2000}],
            "expected_revision": self.revision,
            "idempotency_key": "mc-l16-1",
        }
        params.update(over)
        return params

    def test_create_sync_cuts_get_et_rendu_pixel(self):
        # Écriture directe refusée : approbation renforcée d'abord.
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.multicam_create", self._params())
        self.assertEqual(ctx.exception.code, "approval_required")

        clean = validate_write_params(
            "yourcut.multicam_create", self.root, self._params())
        self.assertEqual(clean["audio_mode"], "switch")
        result = execute_write(
            "yourcut.multicam_create", self.root, clean)
        mc = result["multicam"]
        self.assertEqual([a["lag_ms"] for a in mc["angles"]],
                         [0, 500, 1000])
        self.assertEqual([a["source_in_ms"] for a in mc["angles"]],
                         [0, 500, 1000])
        for angle in mc["angles"][1:]:
            self.assertGreaterEqual(angle["sync_score"], 0.9)
        self.assertEqual(mc["duration_ms"], 3000)
        self.assertEqual(
            [(s["angle"], s["start_ms"], s["duration_ms"])
             for s in mc["segments"]],
            [(0, 0, 1000), (1, 1000, 1000), (2, 2000, 1000)])
        self.assertEqual(result["result_revision"],
                         self.revision + 1)

        # Relecture indépendante via l'outil lecture.
        got = self.tools.call("yourcut.multicam_get", {
            "project_id": self.project_id,
            "timeline_id": result["timeline_id"], "at_ms": 1500})
        self.assertEqual(got["active_angle"], 1)
        self.assertEqual(got["multicam"]["angles"][2]["lag_ms"],
                         1000)

        # Clips relus dans le bundle : source_in synchronisés.
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        timeline = next(t for t in doc["timelines"]
                        if t["id"] == result["timeline_id"])
        self.assertEqual(
            [c["source_in_ticks"] // TICKS_PER_MS
             for c in timeline["clips"]],
            [0, 1500, 3000])

        # Rendu réel : rouge avant 1 s, vert 1-2 s, bleu après.
        from yourcut.mcp.jobs_render import RenderEngine
        rendered = RenderEngine(self.root).render(_Ctx(), {
            "project_id": self.project_id,
            "preset_id": "yourcut-apercu-rapide",
            "timeline_id": result["timeline_id"],
            "width": 320, "height": 180,
            "fps_num": 25, "fps_den": 1,
            "include_before_after": False,
            "expected_revision": result["result_revision"]})
        mp4 = self.bundle / "exports" / (
            rendered["artifact"]["render_id"] + ".mp4")
        self.assertTrue(mp4.is_file() and mp4.stat().st_size > 0)
        for at_s, channel in ((0.5, 0), (1.5, 1), (2.5, 2)):
            proc = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", str(at_s),
                 "-i", str(mp4), "-frames:v", "1",
                 "-vf", "scale=1:1,format=rgb24",
                 "-f", "rawvideo", "-"],
                check=True, capture_output=True)
            rgb = proc.stdout[:3]
            self.assertEqual(len(rgb), 3)
            self.assertGreater(
                rgb[channel], 100,  # green lavfi = 128
                f"à {at_s}s canal {channel} dominant attendu, "
                f"rgb={list(rgb)}")
            others = [rgb[i] for i in range(3) if i != channel]
            self.assertLess(max(others), 100)

    def test_refus_types_avant_approbation(self):
        cases = [
            # Angle dupliqué.
            ({"asset_ids": ["asset_angle0", "asset_angle0"]},
             "invalid_multicam"),
            # Coupe vers angle inconnu.
            ({"cuts": [{"angle": 7, "at_ms": 1000}]},
             "invalid_multicam"),
            # Coupe non croissante.
            ({"cuts": [{"angle": 1, "at_ms": 2000},
                       {"angle": 2, "at_ms": 1000}]},
             "invalid_multicam"),
            # Durée au-delà du recouvrement commun (3000 ms).
            ({"duration_ms": 3500}, "invalid_multicam"),
            # Asset inconnu.
            ({"asset_ids": ["asset_angle0", "asset_absent"]},
             "asset_not_found"),
        ]
        for over, code in cases:
            with self.subTest(code=code, over=over):
                with self.assertRaises(CanonicalToolError) as ctx:
                    validate_write_params(
                        "yourcut.multicam_create", self.root,
                        self._params(**over))
                self.assertEqual(ctx.exception.code, code)
        # Rien écrit : révision et timelines inchangées.
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["revision"], self.revision)
        self.assertEqual(doc["timelines"], [])

    def test_sync_non_fiable_refusee(self):
        # Angle 1 remplacé par un silence vidéo : pas d'offset
        # deviné, refus typé avant approbation.
        rel = "media/angle1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error",
             "-f", "lavfi", "-i", "color=green:s=320x180:r=25:d=4",
             "-f", "lavfi", "-i",
             "anullsrc=channel_layout=stereo:sample_rate=48000:d=4",
             "-map", "0:v", "-map", "1:a",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-t", "4", str(self.bundle / rel)],
            check=True, capture_output=True)
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        doc["assets"][1]["sha256"] = hashlib.sha256(
            (self.bundle / rel).read_bytes()).hexdigest()
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        with self.assertRaises(CanonicalToolError) as ctx:
            validate_write_params(
                "yourcut.multicam_create", self.root, self._params())
        self.assertEqual(ctx.exception.code,
                         "multicam_sync_unreliable")

    def test_method_in_audio_camera1(self):
        clean = validate_write_params(
            "yourcut.multicam_create", self.root, self._params(
                method="in", audio_mode="camera1",
                asset_ids=["asset_angle0", "asset_angle1"],
                cuts=[{"angle": 1, "at_ms": 1000}],
                duration_ms=2000, idempotency_key="mc-l16-2"))
        result = execute_write(
            "yourcut.multicam_create", self.root, clean)
        self.assertEqual(
            [a["lag_ms"] for a in result["multicam"]["angles"]],
            [0, 0])
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        timeline = next(t for t in doc["timelines"]
                        if t["id"] == result["timeline_id"])
        tracks = [(c["track"], c["gain_db"])
                  for c in timeline["clips"]]
        self.assertEqual(tracks,
                         [("V1", -60), ("V1", -60), ("A1", 0)])

    def test_get_inconnu_refus_type(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            self.tools.call("yourcut.multicam_get", {
                "project_id": self.project_id,
                "timeline_id": "tl_absente"})
        self.assertEqual(ctx.exception.code, "multicam_not_found")


if __name__ == "__main__":
    unittest.main()
