"""Tests réels tâche 7e : fichiers générés par ffmpeg, aucun mock."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.tache07e_qc.qc_tools import (
    check_legal_color_ranges,
    check_video_levels,
    compare_with_reference,
    detect_audio_dropouts,
    pre_export_gate,
)


def _gen(args: list[str]) -> None:
    out = subprocess.run(["ffmpeg", "-y", "-v", "error", *args],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-500:])


class TestQcTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.good = d / "good.mp4"      # gris plage limitée + sinus
        _gen(["-f", "lavfi", "-i", "color=c=gray:s=160x90:r=10:d=2",
              "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2",
              "-vf", "format=yuv420p", "-c:v", "libx264", "-color_range", "tv",
              "-c:a", "aac", "-shortest", str(cls.good)])
        cls.illegal = d / "illegal.mp4"  # blanc pleine plage (Y=255)
        _gen(["-f", "lavfi", "-i", "color=c=white:s=160x90:r=10:d=2",
              "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2",
              "-vf", "format=yuvj420p", "-c:v", "libx264", "-color_range", "pc",
              "-c:a", "aac", "-shortest", str(cls.illegal)])
        cls.black = d / "black.mp4"
        _gen(["-f", "lavfi", "-i", "color=c=black:s=160x90:r=10:d=2",
              "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2",
              "-vf", "format=yuv420p", "-c:v", "libx264",
              "-c:a", "aac", "-shortest", str(cls.black)])
        cls.video_only = d / "video_only.mp4"
        _gen(["-f", "lavfi", "-i", "color=c=gray:s=160x90:r=10:d=1",
              "-vf", "format=yuv420p", "-c:v", "libx264", str(cls.video_only)])
        cls.clean_wav = d / "clean.wav"
        _gen(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2",
              "-c:a", "pcm_s16le", str(cls.clean_wav)])
        cls.dropout_wav = d / "dropout.wav"  # trou intérieur 0,8-1,0 s
        _gen(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:d=2",
              "-af", "volume=enable='between(t,0.8,1.0)':volume=0",
              "-c:a", "pcm_s16le", str(cls.dropout_wav)])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_1152_video_levels(self):
        legal = check_video_levels(self.good)
        self.assertTrue(legal["legal"], legal)
        self.assertGreaterEqual(legal["frames_sampled"], 5)
        illegal = check_video_levels(self.illegal)
        self.assertFalse(illegal["legal"])
        self.assertEqual(illegal["levels"]["Y"]["max"], 255)
        self.assertTrue(any(v.startswith("Y ") for v in illegal["violations"]))
        # Même fichier, norme pleine plage : légal.
        self.assertTrue(check_video_levels(self.illegal, standard="full")["legal"])
        with self.assertRaises(ValueError):
            check_video_levels(self.good, standard="cinema")

    def test_1160_legal_color_ranges(self):
        legal = check_legal_color_ranges(self.good)
        self.assertTrue(legal["legal"], legal)
        self.assertEqual(legal["out_of_range_ratio_max"], 0.0)
        illegal = check_legal_color_ranges(self.illegal)
        self.assertFalse(illegal["legal"])
        self.assertGreater(illegal["out_of_range_ratio_max"], 0.9)
        self.assertEqual(illegal["declared_color_range"], "pc")
        self.assertGreater(illegal["frames_over_threshold"], 0)

    def test_1158_audio_dropouts(self):
        clean = detect_audio_dropouts(self.clean_wav)
        self.assertEqual(clean["dropout_count"], 0, clean)
        hit = detect_audio_dropouts(self.dropout_wav)
        self.assertEqual(hit["dropout_count"], 1, hit)
        drop = hit["dropouts"][0]
        self.assertAlmostEqual(drop["start_s"], 0.8, delta=0.1)
        self.assertAlmostEqual(drop["duration_s"], 0.2, delta=0.1)
        with self.assertRaises(RuntimeError):
            detect_audio_dropouts(self.video_only)
        with self.assertRaises(ValueError):
            detect_audio_dropouts(self.clean_wav, window_ms=5)

    def test_1255_compare_with_reference(self):
        same = compare_with_reference(self.good, self.good)
        self.assertGreaterEqual(same["ssim"], 0.999)
        self.assertTrue(same["visually_identical"])
        self.assertTrue(same["same_resolution"])
        self.assertAlmostEqual(same["duration_delta_s"], 0.0, delta=0.05)
        self.assertIsNotNone(same["file"]["volume"])
        diff = compare_with_reference(self.black, self.good)
        self.assertLess(diff["ssim"], 0.9)
        self.assertFalse(diff["visually_identical"])

    def test_1256_pre_export_gate(self):
        preset = {"width": 160, "height": 90, "fps": 10, "max_duration_s": 5,
                  "require_audio": True, "max_black_ratio": 0.1,
                  "mean_volume_db_range": [-40, -5]}
        ok = pre_export_gate(self.good, preset)
        self.assertTrue(ok["passed"], ok)
        self.assertEqual(ok["failed"], [])
        bad_levels = pre_export_gate(self.illegal, preset)
        self.assertFalse(bad_levels["passed"])
        self.assertIn("video_levels_legal", bad_levels["failed"])
        bad_black = pre_export_gate(self.black, preset)
        self.assertIn("black_segments", bad_black["failed"])
        bad_preset = pre_export_gate(
            self.good, {"width": 1920, "height": 1080,
                        "require_subtitles": True})
        self.assertIn("resolution", bad_preset["failed"])
        self.assertIn("subtitles_present", bad_preset["failed"])
        with self.assertRaises(ValueError):
            pre_export_gate(self.good, {"bitrate": 8000})
        with self.assertRaises(FileNotFoundError):
            pre_export_gate(Path(self.tmp.name) / "absent.mp4", preset)


if __name__ == "__main__":
    unittest.main()
