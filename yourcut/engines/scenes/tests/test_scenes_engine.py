import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.scenes import (Detector, SceneJob, ScenesEngine,
                                    ScenesError, build_scenes)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
try:
    import scenedetect  # noqa: F401
    HAS_PYSCENE = True
except ImportError:
    HAS_PYSCENE = False


def make_three_color_video(path: Path):
    """3 plans synthétiques : rouge 1 s, bleu 1 s, vert 1 s, 10 i/s."""
    parts = []
    for i, color in enumerate(("red", "blue", "green")):
        part = path.with_name(f"part{i}.mp4")
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-y", "-f", "lavfi",
             "-i", f"color=c={color}:size=160x120:rate=10:duration=1",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             str(part)], check=True, capture_output=True)
        parts.append(part)
    listing = path.with_name("list.txt")
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-y", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", str(path)],
        check=True, capture_output=True)


class ValidationTests(unittest.TestCase):
    def test_path_traversal_ids_refused(self):
        for bad in ("../secret", "/etc/passwd", "a/b", "", 42, None):
            with self.assertRaises(ValueError):
                SceneJob(bad)

    def test_thresholds_validated(self):
        for kwargs in ({"content_threshold": 0}, {"content_threshold": 101},
                       {"ffmpeg_threshold": 0}, {"ffmpeg_threshold": 1},
                       {"ffmpeg_threshold": True},
                       {"min_scene_len_s": -1}, {"min_scene_len_s": 61},
                       {"detector": "auto"}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                SceneJob("asset1", **kwargs)

    def test_unknown_and_escaping_asset_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = ScenesEngine(tmp, tmp, {"evil": "../outside.mp4"})
            with self.assertRaises(ScenesError):
                engine.run(SceneJob("ghost"))
            with self.assertRaises(ScenesError):
                engine.run(SceneJob("evil"))


class BuildScenesTests(unittest.TestCase):
    def test_no_cut_single_scene(self):
        scenes = build_scenes([], 3.0, 10.0, 0.5)
        self.assertEqual(len(scenes), 1)
        self.assertEqual((scenes[0].start_s, scenes[0].end_s), (0.0, 3.0))
        self.assertEqual((scenes[0].start_frame, scenes[0].end_frame), (0, 30))

    def test_cuts_merged_and_bounds_dropped(self):
        scenes = build_scenes([0.0, 1.0, 1.2, 2.9, 3.0], 3.0, 10.0, 0.5)
        self.assertEqual([(s.start_s, s.end_s) for s in scenes],
                         [(0.0, 1.0), (1.0, 3.0)])

    def test_no_fps_frames_none(self):
        scenes = build_scenes([1.0], 2.0, None, 0.0)
        self.assertIsNone(scenes[0].start_frame)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class SyntheticVideoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_three_color_video(self.root / "clip.mp4")
        self.engine = ScenesEngine(self.root, self.root / "jobs",
                                   {"clip1": "clip.mp4"})

    def tearDown(self):
        self.tmp.cleanup()

    def assert_three_scenes(self, result):
        self.assertEqual(len(result.scenes), 3, result.to_dict())
        starts = [s.start_s for s in result.scenes]
        self.assertAlmostEqual(starts[0], 0.0, delta=0.05)
        self.assertAlmostEqual(starts[1], 1.0, delta=0.15)
        self.assertAlmostEqual(starts[2], 2.0, delta=0.15)
        self.assertAlmostEqual(result.scenes[-1].end_s, 3.0, delta=0.15)
        on_disk = json.loads(Path(result.output_path).read_text())
        self.assertEqual(on_disk["scene_count"], 3)
        self.assertEqual(on_disk["asset_id"], "clip1")
        self.assertEqual(on_disk["backend"], result.backend)

    def test_ffmpeg_backend(self):
        result = self.engine.run(SceneJob("clip1", Detector.FFMPEG))
        self.assertEqual(result.backend, "ffmpeg-scene")
        self.assertIsNone(result.fallback_reason)
        self.assert_three_scenes(result)

    def test_auto_backend(self):
        result = self.engine.run(SceneJob("clip1", Detector.AUTO))
        if HAS_PYSCENE:
            self.assertEqual(result.backend, "pyscenedetect")
        else:  # état réel machine Muse : repli prouvé, pas annoncé prêt
            self.assertEqual(result.backend, "ffmpeg-scene")
            self.assertEqual(result.fallback_reason,
                             "pyscenedetect_unavailable")
            self.assertTrue(result.warnings)
        self.assert_three_scenes(result)

    @unittest.skipIf(HAS_PYSCENE, "pyscenedetect installé")
    def test_strict_pyscenedetect_refused_when_absent(self):
        with self.assertRaises(ScenesError):
            self.engine.run(SceneJob("clip1", Detector.PYSCENEDETECT))

    def test_fake_worker_pyscenedetect_path(self):
        """Chemin sidecar prouvé sans installer PySceneDetect."""
        worker = self.root / "fake_worker.py"
        worker.write_text(
            "import json, sys\n"
            "req = json.load(sys.stdin)\n"
            "assert req['input_path'].endswith('clip.mp4')\n"
            "print(json.dumps({'ok': True, 'cuts_s': [1.0, 2.0],"
            " 'duration_s': 3.0}))\n")
        engine = ScenesEngine(self.root, self.root / "jobs",
                              {"clip1": "clip.mp4"}, worker_path=worker)
        result = engine.run(SceneJob("clip1", Detector.PYSCENEDETECT))
        self.assertEqual(result.backend, "pyscenedetect")
        self.assert_three_scenes(result)

    def test_fake_worker_unavailable_auto_falls_back(self):
        worker = self.root / "fake_worker.py"
        worker.write_text(
            "import json, sys\n"
            "json.load(sys.stdin)\n"
            "print(json.dumps({'ok': False,"
            " 'error': 'pyscenedetect_unavailable'}))\n"
            "sys.exit(3)\n")
        engine = ScenesEngine(self.root, self.root / "jobs",
                              {"clip1": "clip.mp4"}, worker_path=worker)
        result = engine.run(SceneJob("clip1", Detector.AUTO))
        self.assertEqual(result.backend, "ffmpeg-scene")
        self.assert_three_scenes(result)
        with self.assertRaises(ScenesError):
            engine.run(SceneJob("clip1", Detector.PYSCENEDETECT))


if __name__ == "__main__":
    unittest.main()
