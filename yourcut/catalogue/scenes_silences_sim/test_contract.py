"""Tests du contrat scènes/silences : fixture, refus, porte d'approbation."""

import copy
import json
import math
import unittest

from .contract import (
    APPROVED_PLAN_SCHEMA,
    SCHEMA,
    DetectionContractError,
    SceneThresholds,
    SilenceThresholds,
    apply_cut_proposal,
    propose_cuts,
    simulate_detection,
    validate_segments,
)
from .fixtures import FIXTURE_EXPECTED_SEGMENTS, FIXTURE_REQUEST


def req(**over):
    base = copy.deepcopy(FIXTURE_REQUEST)
    base.update(over)
    return base


class FixtureDetection(unittest.TestCase):
    def test_fixture_segments_exact(self):
        out = simulate_detection(req())
        self.assertEqual(out["segments"], FIXTURE_EXPECTED_SEGMENTS)
        self.assertEqual(out["counts"],
                         {"scene": 3, "silence": 2,
                          "dropped_below_confidence": 0})
        self.assertFalse(out["applied"])
        self.assertTrue(out["simulated"])
        json.dumps(out)  # sérialisable tel quel pour une IA

    def test_deterministic(self):
        self.assertEqual(simulate_detection(req()),
                         simulate_detection(req()))

    def test_scenes_partition_duration(self):
        scenes = [s for s in simulate_detection(req())["segments"]
                  if s["kind"] == "scene"]
        self.assertEqual(scenes[0]["start_s"], 0.0)
        self.assertEqual(scenes[-1]["end_s"], 20.0)
        for a, b in zip(scenes, scenes[1:]):
            self.assertEqual(a["end_s"], b["start_s"])

    def test_confidence_min_filters(self):
        out = simulate_detection(req(confidence_min=0.9))
        kinds = [(s["kind"], s["start_s"]) for s in out["segments"]]
        # Coupes 0.667 (5 s), 0.769 (pic 5,4 s, redevenu éligible car
        # la coupe de 5 s est écartée), 0.75 (12 s) et silence 0.825
        # écartés ; reste la scène unique [0,20] et le silence 0.95.
        self.assertEqual(kinds, [("scene", 0.0), ("silence", 2.0)])
        self.assertEqual(out["counts"]["dropped_below_confidence"], 4)

    def test_silence_until_end_and_single_signal(self):
        out = simulate_detection(req(
            frame_scores=[],
            audio_levels_db=[[0.0, -20.0], [18.0, -80.0]]))
        self.assertEqual(out["segments"],
                         [{"kind": "silence", "start_s": 18.0,
                           "end_s": 20.0, "confidence": 0.99}])

    def test_threshold_equality_counts(self):
        out = simulate_detection(req(
            frame_scores=[[0.0, 0.0], [10.0, 27.0]],
            audio_levels_db=[[0.0, -50.0], [3.0, -10.0]]))
        scenes = [s for s in out["segments"] if s["kind"] == "scene"]
        silences = [s for s in out["segments"] if s["kind"] == "silence"]
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[1]["confidence"], 0.5)
        self.assertEqual([(s["start_s"], s["end_s"]) for s in silences],
                         [(0.0, 3.0)])


class ProposalAndApprovalGate(unittest.TestCase):
    def setUp(self):
        self.result = simulate_detection(req())
        self.proposal = propose_cuts(self.result,
                                     {"pad_s": 0.25, "min_cut_s": 0.2})

    def test_proposal_never_applied(self):
        p = self.proposal
        self.assertFalse(p["applied"])
        self.assertEqual(p["status"], "pending_approval")
        self.assertTrue(p["requires_approved_plan"])
        self.assertEqual(
            [(c["start_s"], c["end_s"]) for c in p["cuts"]],
            [(2.25, 3.75), (14.25, 16.75)])
        self.assertEqual(p["scene_splits_s"], [5.0, 12.0])
        self.assertEqual(p["keep_segments"],
                         [{"start_s": 0.0, "end_s": 2.25},
                          {"start_s": 3.75, "end_s": 14.25},
                          {"start_s": 16.75, "end_s": 20.0}])
        # Id déterministe : même entrée, même proposition.
        again = propose_cuts(self.result,
                             {"pad_s": 0.25, "min_cut_s": 0.2})
        self.assertEqual(again["proposal_id"], p["proposal_id"])

    def test_short_silence_skipped_not_cut(self):
        result = simulate_detection(req(
            frame_scores=[],
            audio_levels_db=[[0.0, -20.0], [5.0, -60.0], [5.6, -20.0]]))
        p = propose_cuts(result, {"pad_s": 0.25, "min_cut_s": 0.2})
        self.assertEqual(p["cuts"], [])
        self.assertEqual(p["skipped"][0]["reason"],
                         "below_min_cut_after_padding")
        self.assertEqual(p["keep_segments"],
                         [{"start_s": 0.0, "end_s": 20.0}])

    def plan(self, **over):
        base = {"schema": APPROVED_PLAN_SCHEMA, "plan_id": "plan_001",
                "asset_id": self.proposal["asset_id"],
                "proposal_id": self.proposal["proposal_id"],
                "approved": True}
        base.update(over)
        return base

    def test_apply_refused_without_approved_plan(self):
        for bad in (None, {}, self.plan(approved=False),
                    self.plan(approved="yes"),
                    self.plan(proposal_id="prop_autre"),
                    self.plan(asset_id="asset_autre"),
                    self.plan(extra=1)):
            with self.assertRaises(DetectionContractError) as ctx:
                apply_cut_proposal(self.proposal, bad)
            self.assertIn(ctx.exception.code,
                          ("plan_not_approved", "plan_mismatch"))

    def test_apply_with_approved_plan_still_simulated(self):
        out = apply_cut_proposal(self.proposal, self.plan())
        self.assertEqual(out["status"],
                         "approved_for_application_simulated")
        self.assertFalse(out["applied"])  # prototype : rien touché
        self.assertEqual([op["op"] for op in out["operations"]],
                         ["remove_range", "remove_range",
                          "split_at", "split_at"])

    def test_forged_proposal_with_recomputed_id_refused(self):
        # Id recalculé cohérent, mais coupe hors durée : refus quand
        # même (l'id prouve l'intégrité, pas la sanité du contenu).
        from .contract import _proposal_id
        forged = copy.deepcopy(self.proposal)
        forged["cuts"] = [{"kind": "remove_silence", "start_s": 18.0,
                           "end_s": 99.0, "confidence": 0.9}]
        payload = {k: forged[k] for k in
                   ("schema", "asset_id", "duration_s", "pad_s",
                    "min_cut_s", "cuts", "scene_splits_s",
                    "keep_segments", "skipped")}
        forged["proposal_id"] = _proposal_id(payload)
        plan = self.plan(proposal_id=forged["proposal_id"])
        with self.assertRaises(DetectionContractError) as ctx:
            apply_cut_proposal(forged, plan)
        self.assertEqual(ctx.exception.code, "proposal_invalid")

    def test_tampered_proposal_refused(self):
        forged = copy.deepcopy(self.proposal)
        forged["cuts"][0]["end_s"] = 9.0
        with self.assertRaises(DetectionContractError) as ctx:
            apply_cut_proposal(forged, self.plan())
        self.assertEqual(ctx.exception.code, "proposal_tampered")


class NegativeCases(unittest.TestCase):
    def assertRefused(self, code, fn, *args):
        with self.assertRaises(DetectionContractError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)

    def test_nan_and_inf_everywhere(self):
        for mutate in (
                lambda r: r.update(duration_s=math.nan),
                lambda r: r["scene"].update(threshold=math.inf),
                lambda r: r["silence"].update(noise_db=math.nan),
                lambda r: r.update(confidence_min=math.nan),
                lambda r: r.update(frame_scores=[[1.0, math.nan]]),
                lambda r: r.update(audio_levels_db=[[1.0, -math.inf]])):
            bad = req()
            mutate(bad)
            self.assertRefused("nan_or_inf", simulate_detection, bad)

    def test_thresholds_out_of_bounds(self):
        cases = [
            ({"method": "content", "threshold": 0.5,
              "min_scene_len_s": 1.0}, "scene"),
            ({"method": "content", "threshold": 101.0,
              "min_scene_len_s": 1.0}, "scene"),
            ({"method": "adaptive", "threshold": 27.0,
              "min_scene_len_s": 1.0}, "scene"),  # borne par méthode
            ({"method": "content", "threshold": 27.0,
              "min_scene_len_s": 0.0}, "scene"),
            ({"noise_db": 0.0, "min_silence_s": 0.5}, "silence"),
            ({"noise_db": -91.0, "min_silence_s": 0.5}, "silence"),
            ({"noise_db": -50.0, "min_silence_s": -1.0}, "silence"),
            ({"noise_db": -50.0, "min_silence_s": 21.0}, "silence"),
        ]
        for value, key in cases:
            self.assertRefused("threshold_out_of_bounds",
                               simulate_detection, req(**{key: value}))
        self.assertRefused("threshold_out_of_bounds", simulate_detection,
                           req(confidence_min=1.5))
        self.assertRefused("scene_method_unknown", simulate_detection,
                           req(scene={"method": "magique",
                                      "threshold": 27.0,
                                      "min_scene_len_s": 1.0}))

    def test_typed_thresholds_direct(self):
        self.assertEqual(SceneThresholds("adaptive", 3.0, 0.5).threshold,
                         3.0)
        self.assertRefused("threshold_invalid", SceneThresholds,
                           "content", True, 1.0)  # booléen refusé
        self.assertRefused("threshold_invalid", SilenceThresholds,
                           "-50", 0.5)  # chaîne refusée
        self.assertRefused("scene_method_unknown", SceneThresholds,
                           ["content"], 27.0, 1.0)  # non-texte, pas crash

    def test_negative_and_zero_duration(self):
        for duration in (-5.0, 0.0, -0.0):
            self.assertRefused("duration_invalid", simulate_detection,
                               req(duration_s=duration))

    def test_asset_id_only_no_paths(self):
        for asset in ("/tmp/video.mp4", "../secret", "a/b",
                      "https://x.test/v", "", None, "a..b", "-x",
                      "abc\n", "abc\r\n", "a b"):
            self.assertRefused("asset_id_invalid", simulate_detection,
                               req(asset_id=asset))
        self.assertRefused("unknown_keys", simulate_detection,
                           req(path="/tmp/video.mp4"))
        self.assertRefused("unknown_keys", simulate_detection,
                           req(url="https://x.test/v.mp4"))

    def test_schema_and_missing_thresholds(self):
        self.assertRefused("schema_invalid", simulate_detection,
                           req(schema="autre/1"))
        bad = req()
        del bad["scene"]["threshold"]  # aucun défaut implicite
        self.assertRefused("threshold_invalid", simulate_detection, bad)
        self.assertRefused("signal_invalid", simulate_detection,
                           req(frame_scores=[], audio_levels_db=[]))

    def test_signal_not_monotone_and_out_of_range(self):
        self.assertRefused(
            "signal_not_monotone", simulate_detection,
            req(frame_scores=[[5.0, 1.0], [5.0, 2.0]]))
        self.assertRefused(
            "signal_invalid", simulate_detection,
            req(frame_scores=[[21.0, 1.0]]))
        self.assertRefused(
            "signal_invalid", simulate_detection,
            req(audio_levels_db=[[1.0, 99.0]]))

    def test_segment_validation(self):
        def seg(kind, start, end, conf=0.9):
            return {"kind": kind, "start_s": start, "end_s": end,
                    "confidence": conf}
        # Chevauchement même type : invalide.
        self.assertRefused("segments_overlap", validate_segments,
                           [seg("silence", 1, 4), seg("silence", 3, 6)],
                           20.0)
        # Non monotone même type.
        self.assertRefused("segments_not_monotone", validate_segments,
                           [seg("scene", 5, 10), seg("scene", 0, 5)],
                           20.0)
        # Durée négative / nulle, hors bornes, confiance hors [0,1].
        self.assertRefused("segment_duration_invalid", validate_segments,
                           [seg("scene", 5, 3)], 20.0)
        self.assertRefused("segment_duration_invalid", validate_segments,
                           [seg("scene", 5, 5)], 20.0)
        self.assertRefused("segment_out_of_bounds", validate_segments,
                           [seg("scene", -1, 5)], 20.0)
        self.assertRefused("segment_out_of_bounds", validate_segments,
                           [seg("scene", 15, 21)], 20.0)
        self.assertRefused("confidence_out_of_bounds", validate_segments,
                           [seg("scene", 0, 5, conf=1.2)], 20.0)
        self.assertRefused("nan_or_inf", validate_segments,
                           [seg("scene", 0, 5, conf=math.nan)], 20.0)
        # Adjacence + silence dans une scène : valides.
        ok = validate_segments(
            [seg("scene", 0, 10), seg("scene", 10, 20),
             seg("silence", 2, 4)], 20.0)
        self.assertEqual(len(ok), 3)

    def test_proposal_options_bounded(self):
        result = simulate_detection(req())
        self.assertRefused("threshold_out_of_bounds", propose_cuts,
                           result, {"pad_s": -0.1})
        self.assertRefused("threshold_out_of_bounds", propose_cuts,
                           result, {"min_cut_s": 0.0})
        self.assertRefused("unknown_keys", propose_cuts, result,
                           {"apply_now": True})


if __name__ == "__main__":
    unittest.main()
