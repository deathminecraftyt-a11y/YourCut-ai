"""P2-9 asset_scene_list : scènes/meilleurs segments (synthétique).

Pack réel Gojo (clips protégés, test local seulement, rien publié) :
vérifié hors dépôt — 36 scènes, 34 utilisables, popup ≥65,97 s
exclu, meilleur segment max fin 63,9 s. Ici : preuves synthétiques
reproductibles sans clip protégé.
"""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.scenes.analyze import (  # noqa: E402
    ScenesAnalyzeError, analyze_frames, analyze_scenes)

try:
    import numpy as np
except ImportError:
    np = None

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _moving(base, n, h=96, w=96, seed=0):
    """Frames animées : fond base + carré clair qui se déplace."""
    rng = np.random.default_rng(seed)
    frames = np.full((n, h, w), base, dtype=np.float32)
    frames += rng.normal(0, 2, frames.shape)
    for i in range(n):
        x = 5 + (i * 3) % (w - 30)
        frames[i, 30:60, x:x + 25] = base + 90
    return np.clip(frames, 0, 255)


def _popup(n, h=96, w=96):
    """Écran noir + dialogue statique bas (popup système)."""
    frame = np.zeros((h, w), dtype=np.float32)
    frame[62:90, 10:86] = 45          # boîte dialogue
    frame[66:70, 16:50] = 200         # texte
    frame[80:84, 40:58] = 200         # bouton
    return np.repeat(frame[None], n, axis=0)


@unittest.skipIf(np is None, "numpy requis")
class AnalyzeFramesTests(unittest.TestCase):
    def test_cuts_motion_and_best_segments(self):
        frames = np.concatenate([
            _moving(40, 20, seed=1), _moving(140, 20, seed=2),
            _moving(80, 20, seed=3)])
        result = analyze_frames(frames, sample_fps=10)
        self.assertEqual(result["schema"], "yourcut.asset_scenes/1")
        self.assertEqual(result["counts"],
                         {"scenes": 3, "usable": 3, "excluded": 0})
        self.assertEqual([s["s"] for s in result["scenes"]],
                         [0.0, 2.0, 4.0])
        for scene in result["scenes"]:
            self.assertTrue(scene["use"])
            self.assertGreater(scene["mot"], 0)
            self.assertIsNotNone(scene["best"])
            self.assertGreaterEqual(scene["best"]["s"], scene["s"])
            self.assertLessEqual(scene["best"]["e"], scene["e"])
        self.assertEqual(len(result["best_segments"]), 3)
        scores = [b["score"] for b in result["best_segments"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_popup_end_excluded_and_previous_scene_safety(self):
        # Même forme que le pack Gojo : scènes animées puis popup
        # noir statique en fin ; la scène juste avant est écartée
        # par sécurité (fin réelle inconnue), réintégrable en option.
        frames = np.concatenate([
            _moving(40, 20, seed=1), _moving(140, 20, seed=2),
            _popup(30)])
        result = analyze_frames(frames, sample_fps=10)
        self.assertEqual(result["counts"]["scenes"], 3)
        self.assertEqual(result["counts"]["usable"], 1)
        self.assertEqual(result["counts"]["excluded"], 1)
        self.assertEqual(result["excluded"][0]["reason"], "ui_popup")
        self.assertEqual(result["excluded"][0]["s"], 4.0)
        last, popup = result["scenes"][1], result["scenes"][2]
        self.assertIn("ui_truncated_safety", last["flags"])
        self.assertFalse(last["use"])
        self.assertIn("ui_popup", popup["flags"])
        self.assertIsNone(popup["best"])
        # Aucun meilleur segment ne touche le popup.
        for seg in result["best_segments"]:
            self.assertLessEqual(seg["e"], 4.0)
        opted = analyze_frames(frames, sample_fps=10,
                               include_ui_truncated=True)
        self.assertEqual(opted["counts"]["usable"], 2)
        for seg in opted["best_segments"]:
            self.assertLessEqual(seg["e"], 4.0 - 0.3 + 0.11)

    def test_freeze_and_static_not_usable(self):
        still = np.repeat(_moving(90, 1, seed=4), 30, axis=0)
        frames = np.concatenate([_moving(40, 20, seed=1), still])
        result = analyze_frames(frames, sample_fps=10)
        frozen = result["scenes"][-1]
        self.assertIn("freeze", frozen["flags"])
        self.assertFalse(frozen["use"])
        self.assertGreaterEqual(frozen["frz"], 0.6)

    def test_text_ui_suspect_band(self):
        frames = _moving(70, 30, seed=5)
        frames[:, 82:94, :] = 20                 # bandeau bas figé
        frames[:, 85:88, 10:80:6] = 220          # texte du bandeau
        result = analyze_frames(frames, sample_fps=10)
        self.assertEqual(result["counts"]["scenes"], 1)
        self.assertIn("text_ui_suspect", result["scenes"][0]["flags"])
        # Signalé, pas bloquant seul.
        self.assertTrue(result["scenes"][0]["use"])

    def test_invalid_params_typed(self):
        frames = _moving(40, 10)
        for kwargs in ({"threshold": 2}, {"sample_fps": 0},
                       {"max_segments": "x"}, {"ui_safety_s": -1}):
            with self.assertRaises(ScenesAnalyzeError) as ctx:
                analyze_frames(frames, **kwargs)
            self.assertEqual(ctx.exception.code, "invalid_argument")


@unittest.skipUnless(HAS_FFMPEG and np is not None, "ffmpeg+numpy requis")
class AnalyzeScenesFileTests(unittest.TestCase):
    def test_synthetic_video_file_with_popup_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synth.mp4"
            # 2 s animé (testsrc) + 2 s popup noir/dialogue statique.
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-y",
                 "-f", "lavfi", "-i",
                 "testsrc=size=160x160:rate=10:duration=2",
                 "-f", "lavfi", "-i",
                 "color=c=black:size=160x160:rate=10:duration=2,"
                 "drawbox=x=15:y=105:w=130:h=45:color=gray:t=fill,"
                 "drawbox=x=25:y=112:w=60:h=6:color=white:t=fill",
                 "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                 "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast",
                 "-pix_fmt", "yuv420p", str(path)],
                check=True, capture_output=True)
            result = analyze_scenes(path)
            self.assertEqual(result["src"]["width"], 160)
            self.assertGreaterEqual(result["counts"]["excluded"], 1)
            self.assertEqual(result["excluded"][-1]["reason"], "ui_popup")
            self.assertGreaterEqual(result["excluded"][-1]["s"], 1.9)
            for seg in result["best_segments"]:
                self.assertLess(seg["e"], result["excluded"][-1]["s"])

    def test_cli_scenes_analyze(self):
        from yourcut.cli.main import main as cli_main
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip.mp4"
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-y", "-f", "lavfi", "-i",
                 "testsrc=size=160x160:rate=10:duration=2",
                 "-c:v", "libx264", "-preset", "ultrafast",
                 "-pix_fmt", "yuv420p", str(path)],
                check=True, capture_output=True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["scenes", "analyze", str(path)])
            self.assertEqual(code, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["schema"],
                             "yourcut.asset_scenes/1")
            self.assertGreaterEqual(payload["counts"]["scenes"], 1)

    def test_missing_file_typed(self):
        with self.assertRaises(ScenesAnalyzeError) as ctx:
            analyze_scenes("/nonexistent/video.mp4")
        self.assertEqual(ctx.exception.code, "scenes_not_found")


if __name__ == "__main__":
    unittest.main()
