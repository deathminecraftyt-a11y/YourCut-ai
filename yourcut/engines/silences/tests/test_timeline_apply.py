"""Silences appliqués timeline : lot ripple prouvé sur
AtomicHistory (état final exact), refus fail-closed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.core.operations import AtomicHistory, Operation  # noqa: E402
from yourcut.engines.silences import (  # noqa: E402
    TimelineApplyError, apply_approved_silences)


def state():
    return {"clips": {
        "clip1": {"track_id": "v1", "asset_id": "asset1",
                  "start_ms": 1000, "duration_ms": 10000,
                  "gain_db": -3.0},
        "clip2": {"track_id": "v1", "asset_id": "asset2",
                  "start_ms": 11000, "duration_ms": 4000,
                  "gain_db": 0.0},
        "other_track": {"track_id": "a1", "asset_id": "asset3",
                        "start_ms": 11000, "duration_ms": 4000,
                        "gain_db": 0.0}},
        "captions": {}, "effects": {}}


def report():
    return {"asset_id": "asset1", "proposals": [
        {"proposal_id": "cut_001", "kind": "remove_silence",
         "start_ms": 2000, "end_ms": 3500},
        {"proposal_id": "cut_002", "kind": "remove_silence",
         "start_ms": 6000, "end_ms": 7000},
        {"proposal_id": "cut_003", "kind": "remove_silence",
         "start_ms": 0, "end_ms": 500}]}


class SilencesTimelineTests(unittest.TestCase):
    def test_ripple_applied_exact_state(self):
        result = apply_approved_silences(
            state(), "clip1", report(),
            approved_proposal_ids=["cut_001", "cut_002"])
        history = AtomicHistory(state())
        history.apply_batch("silences", list(result.operations))
        clips = history.state["clips"]
        # clip1 [1000,3000) source[0,2000); tail1 [3000,5500)
        # source[3500,6000); tail2 [5500,8500) source[7000,10000)
        self.assertEqual(
            (clips["clip1"]["start_ms"], clips["clip1"]["duration_ms"]),
            (1000, 2000))
        self.assertEqual(
            (clips["clip1_t001"]["start_ms"],
             clips["clip1_t001"]["duration_ms"]), (3000, 2500))
        self.assertEqual(
            (clips["clip1_t002"]["start_ms"],
             clips["clip1_t002"]["duration_ms"]), (5500, 3000))
        # Ripple du clip suivant même piste, autre piste intacte.
        self.assertEqual(clips["clip2"]["start_ms"], 11000 - 2500)
        self.assertEqual(clips["other_track"]["start_ms"], 11000)
        self.assertEqual(result.removed_ms, 2500)
        self.assertEqual(
            [(s["source_start_ms"], s["source_end_ms"],
              s["timeline_start_ms"]) for s in result.segment_map],
            [(0, 2000, 1000), (3500, 6000, 3000), (7000, 10000, 5500)])

    def test_leading_cut_trims_and_ripples(self):
        result = apply_approved_silences(
            state(), "clip1", report(),
            approved_proposal_ids=["cut_003", "cut_001"])
        history = AtomicHistory(state())
        history.apply_batch("silences", list(result.operations))
        clips = history.state["clips"]
        self.assertEqual(
            (clips["clip1"]["start_ms"], clips["clip1"]["duration_ms"]),
            (1000, 1500))  # source[500,2000)
        self.assertEqual(clips["clip2"]["start_ms"], 11000 - 2000)
        self.assertEqual(result.segment_map[0]["source_start_ms"], 500)

    def test_fail_closed(self):
        for ids in ([], ["cut_999"], ["cut_001", "cut_001"]):
            with self.assertRaises(TimelineApplyError):
                apply_approved_silences(
                    state(), "clip1", report(),
                    approved_proposal_ids=ids)
        wrong = report()
        wrong["asset_id"] = "autre"
        with self.assertRaises(TimelineApplyError):
            apply_approved_silences(
                state(), "clip1", wrong,
                approved_proposal_ids=["cut_001"])
        with self.assertRaises(TimelineApplyError):
            apply_approved_silences(
                state(), "inconnu", report(),
                approved_proposal_ids=["cut_001"])

    def test_undo_restores(self):
        result = apply_approved_silences(
            state(), "clip1", report(),
            approved_proposal_ids=["cut_001"])
        history = AtomicHistory(state())
        history.apply_batch("silences", list(result.operations))
        history.undo()
        self.assertEqual(history.state, state())


if __name__ == "__main__":
    unittest.main()
