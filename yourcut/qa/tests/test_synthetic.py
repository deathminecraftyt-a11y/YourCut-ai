"""Batterie synthétique t17-b : vidéos lavfi générées, verdicts assertés.
Lancer : python3 -m unittest yourcut.qa.tests.test_synthetic -v"""
import os
import subprocess
import tempfile
import unittest

from yourcut.qa import analyze

TMP = tempfile.mkdtemp(prefix="yourcut-qa-test-")


def make(name, video, audio, seconds=3):
    path = os.path.join(TMP, name)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", video,
         "-f", "lavfi", "-i", audio, "-t", str(seconds),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", path],
        check=True)
    return path


def codes(report, severity=None):
    return {c["code"] for c in report["checks"]
            if severity is None or c["severity"] == severity}


class SyntheticQa(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Sinus lavfi ≈ -21,75 LUFS ; +8 dB ≈ -13,75, dans la cible -14 ±1.
        sine_ok = "sine=frequency=440:sample_rate=48000,volume=8dB"
        cls.ok = make("ok.mp4", "testsrc2=size=1080x1920:rate=30", sine_ok)
        cls.black = make(
            "black.mp4",
            "color=c=blue:size=1080x1920:rate=30,drawbox=x=0:y=0:w=1080:h=1920:"
            "color=black:t=fill:enable='gte(t,1)'", sine_ok)
        cls.freeze = make("freeze.mp4", "color=c=red:size=1080x1920:rate=30",
                          "anullsrc=r=48000:cl=stereo")
        cls.clip = make("clip.mp4", "testsrc2=size=1080x1920:rate=30",
                        "sine=frequency=440:sample_rate=48000,volume=24dB")
        cls.wrong = make("wrong.mp4", "testsrc2=size=1280x720:rate=24", sine_ok)
        cls.corrupt = os.path.join(TMP, "corrupt.mp4")
        with open(cls.ok, "rb") as src, open(cls.corrupt, "wb") as dst:
            dst.write(src.read(2000))

    def test_ok_pass(self):
        report = analyze(self.ok, expected_duration_s=3)
        self.assertEqual(report["status"], "pass", report["checks"])
        self.assertAlmostEqual(report["loudness"]["integrated_lufs"], -14, delta=1.5)
        self.assertTrue(report["file_sha256"])
        self.assertTrue(report["unverified"])

    def test_black_fail(self):
        report = analyze(self.black)
        self.assertIn("black_interval", codes(report, "fail"))

    def test_black_intentional_ok(self):
        report = analyze(self.black, intentional=[
            {"kind": "FadeToBlack", "start_s": 1.0, "end_s": 3.0}])
        self.assertNotIn("black_interval", codes(report, "fail"))

    def test_freeze_silence(self):
        report = analyze(self.freeze)
        self.assertIn("freeze_interval", codes(report, "warn"))
        self.assertIn("silence", codes(report, "fail"))
        self.assertIsNone(report["loudness"]["integrated_lufs"])  # -inf géré

    def test_clip_true_peak_fail(self):
        report = analyze(self.clip)
        self.assertIn("true_peak", codes(report, "fail"))

    def test_wrong_format_fail(self):
        report = analyze(self.wrong)
        self.assertIn("resolution_mismatch", codes(report, "fail"))
        self.assertIn("fps_mismatch", codes(report, "fail"))

    def test_corrupt_fail(self):
        report = analyze(self.corrupt)
        self.assertEqual(report["status"], "fail")


if __name__ == "__main__":
    unittest.main()
