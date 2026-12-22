"""Tests QA sync P0-3 : appariement, beats, rendu synthétique réel.

Le cas d'acceptation Gojo v2 (52/52 frame exacte) est prouvé hors
suite sur le vrai rendu (voir docs/cli/TEST.md) ; ici un rendu
synthétique lavfi à cuts connus verrouille le comportement.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.qa.sync import (QaSyncError, compare_to_beats,
                             freeze_check, match_cuts, qa_sync)

FFMPEG = shutil.which("ffmpeg")


def make_video(path: Path, segments=("black", "white", "red"),
               segment_s=1.0, fps=30):
    inputs, filters = [], []
    for i, color in enumerate(segments):
        inputs += ["-f", "lavfi", "-i",
                   f"color={color}:s=160x90:r={fps}:d={segment_s}"]
        filters.append(f"[{i}:v]")
    graph = ("".join(filters)
             + f"concat=n={len(segments)}:v=1:a=0[out]")
    subprocess.run(
        [FFMPEG, "-v", "error", "-y", *inputs,
         "-filter_complex", graph, "-map", "[out]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True, timeout=120)


class MatchCutsTest(unittest.TestCase):
    def test_exact_within_one_frame_extra_reported(self):
        result = match_cuts([1.0, 2.0], [1.0, 1.5, 2.033], fps=30)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["within_tolerance"], 2)
        self.assertEqual(result["extra_detected_s"], [1.5])
        self.assertEqual(result["verdict"], "pass")
        self.assertAlmostEqual(result["stats"]["max_abs_ms"], 33.0,
                               delta=0.1)

    def test_unmatched_is_fail_and_beyond_tolerance_warn(self):
        missing = match_cuts([1.0, 2.0], [1.0], fps=30)
        self.assertEqual(missing["verdict"], "fail")
        self.assertEqual(missing["unmatched_planned_s"], [2.0])
        late = match_cuts([1.0], [1.08], fps=30)
        self.assertEqual(late["matched"], 1)
        self.assertEqual(late["within_tolerance"], 0)
        self.assertEqual(late["verdict"], "warn")

    def test_nearest_global_no_stealing(self):
        # 1.04 est plus proche de 1.05 que de 1.00 : l'appariement
        # global doit laisser 1.00 sans détection plutôt que voler.
        result = match_cuts([1.0, 1.05], [1.04], fps=30)
        rows = {r["planned_s"]: r["detected_s"]
                for r in result["rows"]}
        self.assertIsNone(rows[1.0])
        self.assertEqual(rows[1.05], 1.04)

    def test_compare_beats_offset_and_half(self):
        result = compare_to_beats(
            [0.0, 0.312, 0.633], [0.078, 0.702, 1.326], fps=30,
            music_offset_s=0.078, include_half_beats=True)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual([r["kind"] for r in result["rows"]],
                         ["beat", "demi-beat", "beat"])
        off = compare_to_beats([0.2], [0.078], fps=30,
                               music_offset_s=0.078)
        self.assertEqual(off["verdict"], "warn")

    def test_qa_sync_requires_beats_or_render(self):
        with self.assertRaises(QaSyncError):
            qa_sync([1.0])
        with self.assertRaises(QaSyncError):
            qa_sync([])
        beats_only = qa_sync([0.0, 0.624], beats_s=[0.078, 0.702],
                             music_offset_s=0.078, fps=30)
        self.assertEqual(beats_only["status"], "pass")
        json.dumps(beats_only, allow_nan=False)


@unittest.skipUnless(FFMPEG, "ffmpeg absent")
class RenderQaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.video = cls.root / "cuts.mp4"
        make_video(cls.video)
        cls.frozen = cls.root / "frozen.mp4"
        make_video(cls.frozen, segments=("red",), segment_s=2.0)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_qa_sync_real_render_cuts(self):
        result = qa_sync([1.0, 2.0], render_path=self.video, fps=30)
        section = result["planned_vs_render"]
        self.assertEqual(section["matched"], 2)
        self.assertEqual(section["within_tolerance"], 2)
        self.assertLessEqual(section["stats"]["max_abs_ms"], 33.4)
        self.assertEqual(section["verdict"], "pass")

    def test_freeze_check(self):
        frozen = freeze_check(self.frozen)
        self.assertEqual(frozen["status"], "warn")
        self.assertGreaterEqual(frozen["freeze_count"], 1)
        moving = freeze_check(self.video, min_duration_s=1.5)
        self.assertEqual(moving["freeze_count"], 0)
        self.assertEqual(moving["status"], "pass")

    def test_tools_via_registry_and_confinement(self):
        from yourcut.mcp.registry_tools import (CanonicalToolError,
                                                CanonicalTools)
        tools = CanonicalTools(self.root)
        sync = tools.call("yourcut.qa_sync", {
            "planned_cuts_s": [1.0, 2.0], "render_file": "cuts.mp4"})
        self.assertEqual(sync["planned_vs_render"]["matched"], 2)
        freeze = tools.call("yourcut.qa_freeze_check",
                            {"file": "frozen.mp4"})
        self.assertGreaterEqual(freeze["freeze_count"], 1)
        sheet = tools.call("yourcut.qa_contact_sheet_generate",
                           {"file": "cuts.mp4", "interval_s": 1,
                            "columns": 3})
        self.assertEqual(sheet["kind"], "contact_sheet")
        self.assertTrue(sheet["sheet"]["sha256"])
        self.assertTrue(sheet["unverified"])
        produced = (self.root / ".yourcut-qa" / "contact-sheets"
                    / sheet["artifact_file"])
        self.assertTrue(produced.is_file())
        with self.assertRaises(CanonicalToolError):
            tools.call("yourcut.qa_freeze_check",
                       {"file": "../outside.mp4"})
        with self.assertRaises(CanonicalToolError):
            tools.call("yourcut.qa_sync",
                       {"planned_cuts_s": [1.0]})


if __name__ == "__main__":
    unittest.main()
