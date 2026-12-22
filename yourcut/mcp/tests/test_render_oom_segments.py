"""§8 : budget mémoire, rendu segmenté checkpoint, reprise après OOM.

Lancer : python3 -m unittest yourcut.mcp.tests.test_render_oom_segments -v

Le test e2e rend 53 clips + effets sous budget mémoire contraint,
injecte un vrai SIGKILL (-9, comme l'OOM Gojo à 57 %) au 3e segment
via un wrapper ffmpeg, vérifie le rapport d'échec (cause + reprise,
jamais silencieux) et le checkpoint conservé, puis relance les mêmes
paramètres : les segments finis sont réutilisés (hash vérifié), le
rendu termine et publie l'artefact.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.jobs import JobError
from yourcut.mcp.jobs_render import RenderEngine, validate_render_params
from yourcut.mcp.render_budget import (classify_ffmpeg_failure,
                                       plan_render_budget)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
CLIPS = 53
CLIP_S = 0.4  # 12 frames exactes à 30 fps


class BudgetPlanTest(unittest.TestCase):
    def test_53_clips_effects_small_ram_segmented_with_warning(self):
        plan = plan_render_budget(
            width=1080, height=1920, segment_count=53,
            effect_kinds=["shake", "punch_zoom", "blur"] * 18,
            ram_available=1024 * 1024 * 1024, cpu_count=4)
        self.assertTrue(plan.segmented)
        self.assertLess(plan.segment_clips, 53)
        self.assertGreater(plan.estimated_single_pass_bytes,
                           plan.budget_bytes)
        self.assertLessEqual(plan.estimated_segment_bytes,
                             plan.budget_bytes)
        self.assertTrue(any("Avertissement budget" in w
                            for w in plan.warnings_fr))

    def test_large_ram_single_pass(self):
        plan = plan_render_budget(
            width=1080, height=1920, segment_count=3,
            effect_kinds=["color"], ram_available=32 * 1024**3,
            cpu_count=8)
        self.assertFalse(plan.segmented)
        self.assertEqual(plan.budget_bytes, 4 * 1024**3)  # plafond

    def test_tighten_after_failure_reduces_budget_and_segments(self):
        base = plan_render_budget(
            width=1080, height=1920, segment_count=53,
            effect_kinds=["shake"] * 53,
            ram_available=4 * 1024**3, cpu_count=4)
        retry = plan_render_budget(
            width=1080, height=1920, segment_count=53,
            effect_kinds=["shake"] * 53,
            ram_available=4 * 1024**3, cpu_count=4, tighten_level=1)
        self.assertLess(retry.budget_bytes, base.budget_bytes)
        self.assertLessEqual(retry.segment_clips, base.segment_clips)
        self.assertTrue(retry.segmented)

    def test_explicit_budget_and_over_budget_single_clip(self):
        plan = plan_render_budget(
            width=3840, height=2160, segment_count=10,
            effect_kinds=["blur"] * 10, memory_budget_mb=64,
            cpu_count=4)
        self.assertEqual(plan.budget_bytes, 64 * 1024 * 1024)
        self.assertTrue(plan.over_budget_single_clip)
        self.assertEqual(plan.threads, 1)
        self.assertEqual(plan.segment_clips, 1)
        self.assertTrue(any("risque OOM" in w
                            for w in plan.warnings_fr))

    def test_classify_oom_never_silent(self):
        failure = classify_ffmpeg_failure(-9)
        self.assertEqual(failure["cause"], "oom_killed")
        self.assertIn("SIGKILL", failure["cause_fr"])
        self.assertIn("checkpoint", failure["resume_fr"])
        self.assertEqual(classify_ffmpeg_failure(137)["cause"],
                         "oom_killed")

    def test_validate_memory_budget_mb(self):
        clean = validate_render_params({
            "project_id": "yc_x", "preset_id": "yourcut-shorts",
            "expected_revision": 0, "memory_budget_mb": 256})
        self.assertEqual(clean["memory_budget_mb"], 256)
        with self.assertRaises(JobError):
            validate_render_params({
                "project_id": "yc_x", "preset_id": "yourcut-shorts",
                "expected_revision": 0, "memory_budget_mb": 10})


class FakeCtx:
    def __init__(self, job_id):
        self.job_id = job_id
        self.cancelled = False
        self.messages = []

    def progress(self, value, message_fr=None):
        self.messages.append((value, message_fr))

    def check_cancelled(self):
        pass


def make_bundle_53(root: Path) -> Path:
    bundle = root / "gojo53.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "src.mp4"
    duration = CLIPS * CLIP_S + 1
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"testsrc2=size=270x480:rate=30:duration={duration}",
         "-f", "lavfi", "-i",
         f"sine=frequency=330:sample_rate=48000:duration={duration}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    kinds = ["shake", "punch_zoom", "blur", "color"]
    effects, clips = [], []
    for i in range(CLIPS):
        effect_id = f"fx_{i}"
        effects.append({"id": effect_id,
                        "effect_kind": kinds[i % len(kinds)],
                        "intensity": 0.6, "params": {}})
        clips.append({
            "id": f"clip_{i}", "track": "V1", "asset": "asset_1",
            "start_ticks": int(i * CLIP_S * TICKS),
            "source_in_ticks": int(i * CLIP_S * TICKS),
            "duration_ticks": int(CLIP_S * TICKS),
            "speed": 1, "effects": [effect_id], "gain_db": 0})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_gojo53", "name": "53 clips", "revision": 1,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 270, "height": 480,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr",
                     "export_preset": "yourcut-shorts"},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video", "sha256": sha,
                    "paths": ["media/src.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": effects,
        "captions": [{"id": "cap_1", "language": "fr", "cues": [
            {"id": "cue_1", "start_ticks": int(0.2 * TICKS),
             "end_ticks": int(2.0 * TICKS), "text": "Checkpoint"}]}],
        "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class SegmentedOomResumeTest(unittest.TestCase):
    def test_53_clips_killed_oom_then_resume_completes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = make_bundle_53(root)
            # Wrapper ffmpeg : SIGKILL réel au segment 3, une seule
            # fois (simulation OOM §8), sinon vrai ffmpeg.
            marker = root / "killed-once"
            wrapper = root / "ffmpeg-killer"
            wrapper.write_text(
                "#!/usr/bin/env python3\n"
                "import os, signal, sys\n"
                f"marker = {str(marker)!r}\n"
                "if any('.seg-0002.tmp.' in a for a in sys.argv) "
                "and not os.path.exists(marker):\n"
                "    open(marker, 'w').write('killed')\n"
                "    os.kill(os.getpid(), signal.SIGKILL)\n"
                f"os.execv({shutil.which('ffmpeg')!r}, "
                "['ffmpeg', *sys.argv[1:]])\n", encoding="utf-8")
            wrapper.chmod(0o755)
            params = {"project_id": "yc_gojo53",
                      "preset_id": "yourcut-shorts",
                      "width": 270, "height": 480,
                      "expected_revision": 1,
                      "memory_budget_mb": 96,
                      "include_before_after": False}

            engine = RenderEngine(root, ffmpeg=str(wrapper))
            with self.assertRaises(JobError) as caught:
                engine.render(FakeCtx("job_oom1"), params)
            error = caught.exception
            self.assertEqual(error.code, "render_oom_killed")
            self.assertIn("SIGKILL", error.message)
            self.assertIn("Reprise", error.message)

            exports = bundle / "exports"
            failure = json.loads(
                (exports / "render_oom1.failure.json").read_text(
                    encoding="utf-8"))
            self.assertEqual(failure["cause"], "oom_killed")
            self.assertEqual(failure["ffmpeg_returncode"], -9)
            self.assertFalse(failure["artifact_published"])
            self.assertTrue(failure["checkpoint"]["kept"])
            done = failure["checkpoint"]["segments_done"]
            total = failure["checkpoint"]["segments_total"]
            self.assertGreaterEqual(done, 2)
            self.assertGreater(total, done)
            self.assertEqual(list(exports.glob("render_*.mp4")), [])

            # Relance mêmes paramètres : reprise checkpoint + budget
            # resserré, termine et publie.
            engine2 = RenderEngine(root, ffmpeg=str(wrapper))
            result = engine2.render(FakeCtx("job_oom2"), params)
            self.assertEqual(result["segments"]["mode"],
                             "segments_checkpoint")
            self.assertGreaterEqual(
                result["segments"]["reused_from_checkpoint"], 2)
            self.assertEqual(result["segments"]["resumed_after_failures"],
                             1)
            self.assertEqual(
                result["segments"]["reused_from_checkpoint"]
                + result["segments"]["rendered"],
                result["segments"]["total"])
            artifact = exports / (
                result["artifact"]["render_id"] + ".mp4")
            self.assertTrue(artifact.is_file())
            self.assertAlmostEqual(result["artifact"]["duration_s"],
                                   CLIPS * CLIP_S, delta=0.5)
            self.assertIn(result["qa"]["status"], ("pass", "warn"))
            self.assertTrue(any("Avertissement budget" in w
                                or "Reprise après échec" in w
                                for w in result["warnings"]))
            self.assertIsNotNone(
                result["memory_budget"]["peak_rss_mb_measured"])
            # Checkpoint nettoyé après succès, rapport d'échec gardé.
            checkpoints = exports / ".checkpoints"
            leftovers = (list(checkpoints.iterdir())
                         if checkpoints.exists() else [])
            self.assertEqual(leftovers, [])
            self.assertTrue(
                (exports / "render_oom1.failure.json").is_file())
            print(f"\n[§8] segments total={total} checkpointés avant "
                  f"OOM={done} réutilisés="
                  f"{result['segments']['reused_from_checkpoint']} "
                  f"rendus à la reprise={result['segments']['rendered']} "
                  f"budget={result['memory_budget']['budget_mb']} Mio "
                  f"threads={result['memory_budget']['threads']} "
                  f"pic RSS mesuré="
                  f"{result['memory_budget']['peak_rss_mb_measured']} "
                  f"Mio durée={result['artifact']['duration_s']}s "
                  f"estimation={result['estimate']}")


def make_bundle_titles(root: Path, with_captions: bool) -> Path:
    """4 clips + titre ASS (+ captions) : assemblage segmenté forcé
    par un budget de 64 Mio (1 clip/segment à 270x480)."""
    bundle = root / "titres-segments.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "src.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "color=c=0x2040C0:size=270x480:rate=30:duration=2.4",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2.4",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    clips = [{
        "id": f"clip_{i}", "track": "V1", "asset": "asset_1",
        "start_ticks": int(i * 0.5 * TICKS),
        "source_in_ticks": int(i * 0.5 * TICKS),
        "duration_ticks": int(0.5 * TICKS),
        "speed": 1, "effects": [], "gain_db": 0} for i in range(4)]
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_titres_segments", "name": "Titres segments",
        "revision": 1,
        "settings": {"width": 270, "height": 480,
                     "fps": {"num": 30, "den": 1}},
        "assets": [{"id": "asset_1", "kind": "video",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/src.mp4"]}],
        "timelines": [{"id": "tl_1", "clips": clips}],
        "effects": [],
        "captions": ([{"id": "cap_1", "language": "fr", "cues": [
            {"id": "cue_1", "start_ticks": int(0.2 * TICKS),
             "end_ticks": int(1.8 * TICKS),
             "text": "Caption assemblee"}]}]
            if with_captions else []),
        "texts": [{"id": "t1", "track": "T1",
                   "start_ticks": int(0.2 * TICKS),
                   "end_ticks": int(1.8 * TICKS), "text": "IMPACT",
                   "template": "title-royal-center"}],
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class SegmentedTitlesCaptionsAssemblyTest(unittest.TestCase):
    """Régression FFmpeg 234 : titres à l'assemblage segmenté.

    ``_assemble_segmented`` réutilisait le label ``-map`` ``0:v``
    (sans crochets) dans le ``filter_complex`` des titres, soit
    ``0:vass=titles.ass…`` invalide. Les captions brûlées masquaient
    le bug (label intermédiaire ``[vcap]``) ; les titres seuls — et
    le repli sans captions après échec subtitles — échouaient.
    """

    def _render(self, with_captions):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = make_bundle_titles(root, with_captions)
        result = RenderEngine(root).render(FakeCtx("job_titres_seg"), {
            "project_id": "yc_titres_segments",
            "preset_id": "yourcut-shorts", "width": 270, "height": 480,
            "expected_revision": 1, "memory_budget_mb": 64,
            "include_before_after": False})
        video = (bundle / "exports"
                 / f"{result['artifact']['render_id']}.mp4")
        return result, video

    def _assert_titre_visible(self, video):
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", "1.0", "-i", str(video),
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-"], check=True, capture_output=True).stdout
        self.assertEqual(len(raw), 270 * 480 * 3)
        bright = sum(1 for i in range(0, len(raw), 3)
                     if raw[i] > 170 and raw[i + 1] > 170
                     and raw[i + 2] > 170)
        self.assertGreater(bright, 100, "titre absent de la frame")

    def test_segmented_titles_without_captions(self):
        result, video = self._render(with_captions=False)
        self.assertEqual(result["segments"]["mode"],
                         "segments_checkpoint")
        self.assertEqual(result["segments"]["total"], 4)
        self.assertEqual(result["titles"]["count"], 1)
        self.assertTrue(result["titles"]["rendered"])
        self.assertTrue(video.is_file())
        self._assert_titre_visible(video)

    def test_segmented_titles_with_captions(self):
        result, video = self._render(with_captions=True)
        self.assertEqual(result["segments"]["mode"],
                         "segments_checkpoint")
        self.assertEqual(result["segments"]["total"], 4)
        self.assertEqual(result["titles"]["count"], 1)
        self.assertTrue(result["titles"]["rendered"])
        self.assertTrue(result["captions_sidecar"]["burned_in"])
        self.assertTrue(video.is_file())
        self._assert_titre_visible(video)


if __name__ == "__main__":
    unittest.main()
