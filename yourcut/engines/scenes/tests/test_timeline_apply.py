"""Scènes appliquées timeline : split par plan, retrait ripple,
refus fail-closed. État final prouvé sur AtomicHistory."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.core.operations import AtomicHistory  # noqa: E402
from yourcut.engines.scenes import (  # noqa: E402
    TimelineApplyError, apply_scenes_remove, apply_scenes_split)
from yourcut.engines.silences.tests.test_timeline_apply import state  # noqa: E402


def result():
    return {"asset_id": "asset1", "scenes": [
        {"index": 0, "start_s": 0.0, "end_s": 3.0},
        {"index": 1, "start_s": 3.0, "end_s": 6.5},
        {"index": 2, "start_s": 6.5, "end_s": 10.0}]}


class ScenesTimelineTests(unittest.TestCase):
    def test_split_one_clip_per_scene(self):
        applied = apply_scenes_split(state(), "clip1", result())
        history = AtomicHistory(state())
        history.apply_batch("scènes", list(applied.operations))
        clips = history.state["clips"]
        self.assertEqual(
            [(clips[c]["start_ms"], clips[c]["duration_ms"])
             for c in ("clip1", "clip1_s001", "clip1_s002")],
            [(1000, 3000), (4000, 3500), (7500, 3500)])
        self.assertEqual(clips["clip2"]["start_ms"], 11000)

    def test_remove_scene_ripples(self):
        applied = apply_scenes_remove(
            state(), "clip1", result(), remove_scene_indexes=[1])
        history = AtomicHistory(state())
        history.apply_batch("scènes", list(applied.operations))
        clips = history.state["clips"]
        self.assertEqual(
            (clips["clip1"]["start_ms"], clips["clip1"]["duration_ms"]),
            (1000, 3000))
        self.assertEqual(
            (clips["clip1_t001"]["start_ms"],
             clips["clip1_t001"]["duration_ms"]), (4000, 3500))
        self.assertEqual(clips["clip2"]["start_ms"], 11000 - 3500)
        self.assertEqual(applied.removed_ms, 3500)

    def test_fail_closed(self):
        with self.assertRaises(TimelineApplyError):
            apply_scenes_remove(state(), "clip1", result(),
                                remove_scene_indexes=[])
        with self.assertRaises(TimelineApplyError):
            apply_scenes_remove(state(), "clip1", result(),
                                remove_scene_indexes=[0, 1, 2])
        with self.assertRaises(TimelineApplyError):
            apply_scenes_remove(state(), "clip1", result(),
                                remove_scene_indexes=[9])
        single = {"asset_id": "asset1", "scenes": [
            {"index": 0, "start_s": 0.0, "end_s": 10.0}]}
        with self.assertRaises(TimelineApplyError):
            apply_scenes_split(state(), "clip1", single)


if __name__ == "__main__":
    unittest.main()
