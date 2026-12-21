"""Mire alpha Effets -> Montage : straight passe, premultiplied et
black_rgb produisent un bord noir détecté et mesuré.
Lancer : python3 -m unittest yourcut.qa.tests.test_alpha_mire -v"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.qa.alpha_mire import run_alpha_mire
from yourcut.qa.runner import Runner

REPO_ROOT = Path(__file__).resolve().parents[3]


class AlphaMire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="yourcut-alpha-mire-test-")
        cls.verdict = run_alpha_mire(out_dir=cls.tmp)
        cls.variants = cls.verdict["variants"]

    def test_ffmpeg_used_when_present(self):
        if shutil.which("ffmpeg"):
            self.assertTrue(self.verdict["ffmpeg_present"])
            self.assertEqual(self.verdict["composite_method"],
                             "ffmpeg_overlay")
            for variant in self.variants.values():
                self.assertTrue(variant["file"].endswith(".png"))
                self.assertTrue(
                    os.path.isfile(os.path.join(self.tmp, variant["file"])))
        else:
            self.assertFalse(self.verdict["ffmpeg_present"])
            self.assertEqual(self.verdict["composite_method"],
                             "analytic_python")

    def test_straight_passes_handoff(self):
        straight = self.variants["straight"]
        self.assertEqual(straight["classification"], "straight")
        self.assertTrue(straight["handoff_ok"])
        self.assertLessEqual(straight["darkening"]["mean"], 2.0)
        self.assertLessEqual(straight["darkening"]["frac_gt_16"], 0.01)
        self.assertGreater(straight["edge_pixels"], 1000)

    def test_premultiplied_black_fringe_detected(self):
        premult = self.variants["premultiplied"]
        self.assertEqual(premult["classification"], "premultiplied")
        self.assertFalse(premult["handoff_ok"])
        # Bord noir mesuré au composite overlay, pas seulement classifié.
        self.assertGreater(premult["darkening"]["mean"], 16.0)
        self.assertGreater(premult["darkening"]["frac_gt_16"], 0.5)

    def test_black_rgb_detected(self):
        black = self.variants["black_rgb"]
        self.assertEqual(black["classification"], "black_rgb")
        self.assertFalse(black["handoff_ok"])
        self.assertGreater(black["darkening"]["mean"], 64.0)
        self.assertGreater(black["darkening"]["frac_gt_16"], 0.5)

    def test_converse_bright_halo_measurable(self):
        # Straight lu en premultiplié = halo clair ; premultiplié lu en
        # premultiplié = correct. Le détecteur voit les deux sens.
        self.assertGreater(
            self.variants["straight"]
            ["brightening_if_read_as_premultiplied_mean"], 16.0)
        self.assertLess(
            self.variants["premultiplied"]
            ["brightening_if_read_as_premultiplied_mean"], 2.0)

    def test_overall_verdict_json(self):
        self.assertEqual(self.verdict["status"], "pass", self.verdict["checks"])
        self.assertTrue(self.verdict["unverified"])
        for variant in self.variants.values():
            self.assertEqual(len(variant["sha256"]), 64)
        roundtrip = json.loads(json.dumps(self.verdict))
        self.assertEqual(roundtrip["status"], "pass")

    def test_fallback_without_ffmpeg(self):
        verdict = run_alpha_mire(
            out_dir=tempfile.mkdtemp(prefix="yourcut-alpha-mire-nof-"),
            runner=Runner(ffmpeg="ffmpeg-absent-pour-test"))
        self.assertFalse(verdict["ffmpeg_present"])
        self.assertEqual(verdict["composite_method"], "analytic_python")
        self.assertEqual(verdict["status"], "pass", verdict["checks"])
        self.assertTrue(any("FFmpeg absent" in item
                            for item in verdict["unverified"]))

    def test_cli_exit_zero_and_json(self):
        out_dir = tempfile.mkdtemp(prefix="yourcut-alpha-mire-cli-")
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.qa.alpha_mire", out_dir],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(verdict["kind"], "alpha_mire")


if __name__ == "__main__":
    unittest.main()
