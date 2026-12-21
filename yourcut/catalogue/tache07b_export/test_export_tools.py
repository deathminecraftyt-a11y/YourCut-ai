"""Tests réels tâche 7b : fichiers générés par ffmpeg, aucun mock.

Lancer : python3 -m unittest yourcut.catalogue.tache07b_export.test_export_tools -v
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.tache07b_export import export_tools as et


def _ffmpeg(args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
                   check=True, timeout=120)


def _frame_rgb(video: Path, at: float = 0.6) -> tuple[int, int, bytes]:
    data = et.probe(video)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    w, h = v["width"], v["height"]
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(at),
         "-i", str(video), "-frames:v", "1", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True, timeout=60)
    assert len(out.stdout) == w * h * 3, (len(out.stdout), w, h)
    return w, h, out.stdout


class ExportToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="yourcut-7b-")
        cls.dir = Path(cls.tmp.name)
        cls.src = cls.dir / "source.mp4"
        # Vidéo réelle 640x360 + sinus 440 Hz, 1,2 s.
        _ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=15:duration=1.2",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                 "-shortest", str(cls.src)])
        cls.wm = cls.dir / "filigrane.png"
        _ffmpeg(["-f", "lavfi", "-i", "color=red:size=80x80", "-frames:v", "1",
                 str(cls.wm)])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_589_export_ass(self):
        dst = self.dir / "subs.ass"
        res = et.export_ass(
            [et.Cue(0.1, 1.0, "Bonjour {\\pos(0,0)} le monde\nDeuxième ligne"),
             et.Cue(61.5, 62.25, "Fin.")], dst)
        text = dst.read_text(encoding="utf-8")
        self.assertEqual(res["cues"], 2)
        self.assertIn("[V4+ Styles]", text)
        self.assertIn("Dialogue: 0,0:00:00.10,0:00:01.00,Default", text)
        self.assertIn("Dialogue: 0,0:01:01.50,0:01:02.25,Default", text)
        self.assertNotIn("{\\pos", text)          # override neutralisé
        self.assertIn("\\N", text)                # retour ligne ASS
        with self.assertRaises(FileExistsError):  # pas d'écrasement silencieux
            et.export_ass([et.Cue(0, 1, "x")], dst)
        with self.assertRaises(ValueError):
            et.export_ass([et.Cue(1, 1, "x")], self.dir / "bad.ass")

    def test_591_burn_subtitles_changes_pixels(self):
        ass = self.dir / "burn.ass"
        et.export_ass([et.Cue(0.0, 1.2, "SOUS-TITRE INCRUSTE")], ass,
                      play_res=(640, 360), font_size=42)
        dst = self.dir / "burned.mp4"
        res = et.burn_subtitles(self.src, ass, dst)
        self.assertGreater(res["bytes"], 0)
        w, h, burned = _frame_rgb(dst)
        _, _, plain = _frame_rgb(self.src)
        # Bande basse (zone sous-titres) : différence moyenne nette.
        start = int(h * 0.75) * w * 3
        diff = sum(abs(a - b) for a, b in zip(burned[start:], plain[start:]))
        mean = diff / max(1, len(burned) - start)
        self.assertGreater(mean, 2.0, f"incrustation invisible (mean={mean})")

    def test_804_export_720p_exact(self):
        dst = self.dir / "out720.mp4"
        res = et.export_720p(self.src, dst)
        v = next(s for s in res["streams"] if s["codec_type"] == "video")
        a = next(s for s in res["streams"] if s["codec_type"] == "audio")
        self.assertEqual((v["codec_name"], v["width"], v["height"]),
                         ("h264", 1280, 720))
        self.assertEqual(a["codec_name"], "aac")

    def test_832_export_mov_prores(self):
        dst = self.dir / "out.mov"
        res = et.export_mov_prores(self.src, dst)
        v = next(s for s in res["streams"] if s["codec_type"] == "video")
        a = next(s for s in res["streams"] if s["codec_type"] == "audio")
        self.assertEqual(v["codec_name"], "prores")
        self.assertEqual(a["codec_name"], "pcm_s24le")

    def test_835_export_gif_caps(self):
        dst = self.dir / "out.gif"
        res = et.export_gif(self.src, dst, width=320, fps=10)
        self.assertTrue(dst.read_bytes()[:6] in (b"GIF89a", b"GIF87a"))
        v = res["streams"][0]
        self.assertEqual((v["codec_name"], v["width"]), ("gif", 320))
        with self.assertRaises(ValueError):
            et.export_gif(self.src, self.dir / "big.gif", width=1920)
        with self.assertRaises(ValueError):
            et.export_gif(self.src, self.dir / "fast.gif", fps=60)

    def test_884_watermark_optin_pixels(self):
        dst = self.dir / "wm.mp4"
        et.export_watermark(self.src, self.wm, dst, position="top-left",
                            opacity=1.0, width=80)
        w, h, frame = _frame_rgb(dst)
        # Pixel au centre du filigrane rouge (coin haut-gauche, ~40,40).
        i = (40 * w + 40) * 3
        r, g, b = frame[i], frame[i + 1], frame[i + 2]
        self.assertGreater(r, 180, f"filigrane absent : rgb=({r},{g},{b})")
        self.assertLess(g, 90)
        self.assertLess(b, 90)
        with self.assertRaises(ValueError):
            et.export_watermark(self.src, self.wm, self.dir / "x.mp4",
                                opacity=2.0)
        with self.assertRaises(ValueError):
            et.export_watermark(self.src, self.wm, self.dir / "y.mp4",
                                position="partout")


if __name__ == "__main__":
    unittest.main()
