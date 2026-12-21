"""Captions branchées : ASS style skill, burn-in ffmpeg réel sur
vidéo synthétique (pixels vérifiés), refus fail-closed."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.captions import (  # noqa: E402
    BurnInJob, CaptionSpan, CaptionsEngine, CaptionsError,
    TranscribeJob, build_ass)

FFMPEG = shutil.which("ffmpeg")


class AssTests(unittest.TestCase):
    def test_shorts_style(self):
        ass = build_ass([CaptionSpan(0, 1000, "Bonjour le monde")],
                        1080, 1920)
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn(r"\pos(540,1373)", ass)  # 71,5 % de 1920
        self.assertIn("BONJOUR LE MONDE", ass)
        self.assertIn(",61,", ass)  # 3,2 % de 1920 ≈ 61 px

    def test_ass_injection_neutralised(self):
        ass = build_ass(
            [CaptionSpan(0, 1000, r"{\pos(0,0)}hack\N")], 640, 480)
        self.assertNotIn(r"{\pos(0,0)}", ass.split("Dialogue:")[1]
                         .split(r"\pos(320,343)")[1])


@unittest.skipUnless(FFMPEG, "ffmpeg absent")
class BurnInTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.assets = root / "assets"
        self.assets.mkdir()
        subprocess.run(
            [FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi",
             "-i", "color=c=0x1D4ED8:s=540x960:r=30:d=3",
             "-f", "lavfi", "-i", "sine=frequency=440:d=3",
             "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-y", str(self.assets / "video.mp4")],
            check=True)
        self.engine = CaptionsEngine(
            self.assets, root / "jobs", {"video1": "video.mp4"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_burn_in_real_pixels(self):
        result = self.engine.burn_in(BurnInJob(
            video_asset_id="video1",
            captions=(CaptionSpan(200, 2800, "YourCut AI"),)))
        self.assertTrue(Path(result.output_path).is_file())
        self.assertEqual((result.width, result.height), (540, 960))
        self.assertAlmostEqual(result.duration_s, 3.0, delta=0.2)
        # Image à 1 s : des pixels blancs (texte) près de 71,5 %.
        frame = Path(self.tmp.name) / "frame.png"
        subprocess.run(
            [FFMPEG, "-nostdin", "-v", "error", "-ss", "1",
             "-i", result.output_path, "-frames:v", "1",
             "-y", str(frame)], check=True)
        raw = subprocess.run(
            [FFMPEG, "-nostdin", "-v", "error", "-i", str(frame),
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            check=True, capture_output=True).stdout
        w, h = 540, 960
        band = raw[int(h * 0.66) * w * 3:int(h * 0.78) * w * 3]
        white = sum(1 for i in range(0, len(band), 3)
                    if band[i] > 240 and band[i + 1] > 240
                    and band[i + 2] > 240)
        self.assertGreater(white, 200)

    def test_confinement_and_refusals(self):
        with self.assertRaises(CaptionsError):
            self.engine.burn_in(BurnInJob(
                video_asset_id="inconnu",
                captions=(CaptionSpan(0, 1000, "x"),)))
        escape = CaptionsEngine(
            self.assets, Path(self.tmp.name) / "jobs2",
            {"evil": "../video.mp4"})
        with self.assertRaises(CaptionsError):
            escape.burn_in(BurnInJob(
                video_asset_id="evil",
                captions=(CaptionSpan(0, 1000, "x"),)))
        with self.assertRaises(CaptionsError):  # venv non provisionné
            self.engine.transcribe(TranscribeJob(asset_id="video1"))


if __name__ == "__main__":
    unittest.main()
