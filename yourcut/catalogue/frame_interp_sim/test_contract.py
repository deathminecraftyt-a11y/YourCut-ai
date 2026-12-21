"""Tests du contrat interpolation d'images / ralenti IA (logique pure)."""

import copy
import json
import re
import unittest

from yourcut.catalogue.frame_interp_sim.contract import (
    FrameInterpError,
    apply_interp,
    propose_interp,
)


def r(num, den=1):
    return {"num": num, "den": den}


def base_request(**over):
    req = {
        "schema": "yourcut.frame-interp/1",
        "clip_id": "clip_01",
        "mode": "fps_boost",
        "method": "optical_flow",
        "source_fps": r(24),
        "factor": r(5, 2),
        "source_frame_count": 49,
        "width": 1920,
        "height": 1080,
        "scene_cut_count": 0,
    }
    req.update(over)
    return req


def plan_for(proposal, **over):
    plan = {
        "schema": "yourcut.frame-interp-plan/1",
        "proposal_id": proposal["proposal_id"],
        "decision": "approved",
        "approver": "Nlox",
        "approved_factor": copy.deepcopy(proposal["request"]["factor"]),
        "approved_method": proposal["request"]["method"],
    }
    plan.update(over)
    return plan


class TestGridExact(unittest.TestCase):
    def test_fps_boost_24_to_60_exact(self):
        p = propose_interp(base_request())
        self.assertEqual(p["verdict"], "safe")
        self.assertEqual(p["uncertainty_reasons"], [])
        self.assertEqual(p["grid"]["total_output_frames"], 121)
        self.assertEqual(p["grid"]["coincident_source_frames"], 49)
        self.assertEqual(p["grid"]["generated_frames"], 72)
        self.assertEqual(p["grid"]["output_fps"], r(60))
        self.assertEqual(p["grid"]["effective_speed"], r(1))
        self.assertEqual(p["grid"]["source_span_seconds"], r(2))
        self.assertEqual(p["grid"]["output_span_seconds"], r(2))
        self.assertEqual(p["grid"]["tail_gap_seconds"], r(0))
        self.assertIs(p["applied"], False)
        self.assertIs(p["rendered"], False)
        self.assertIs(p["model_executed"], False)
        self.assertIs(p["requires_approved_plan"], True)

    def test_cost_estimate_exact_rational(self):
        p = propose_interp(base_request())
        # 72 images générées * 1920*1080 / 10^6 * 12 = 1119744/625
        self.assertEqual(p["estimate"]["cost_units"], r(1119744, 625))
        self.assertEqual(p["estimate"]["cost_coefficient"], r(12))
        self.assertIs(p["estimate"]["measured"], False)
        self.assertEqual(p["estimate"]["working_set_bytes"], 24883200)
        self.assertEqual(p["estimate"]["raw_output_bytes"], 1003622400)

    def test_preview_manifest_exact(self):
        p = propose_interp(base_request())
        frames = p["preview_frames"]
        self.assertEqual(len(frames), 12)
        self.assertEqual(
            [f["output_index"] for f in frames],
            [0, 10, 21, 32, 43, 54, 65, 76, 87, 98, 109, 120],
        )
        self.assertEqual(frames[0]["origin"], "source")
        self.assertEqual(frames[1]["origin"], "source")  # j=10 -> pos 4
        self.assertEqual(frames[-1]["origin"], "source")
        f21 = frames[2]
        self.assertEqual(f21["origin"], "generated")
        self.assertEqual(f21["source_interval"], [8, 9])
        self.assertEqual(f21["blend_t"], r(2, 5))
        self.assertEqual(f21["output_time_seconds"], r(7, 20))
        self.assertEqual(f21["source_time_seconds"], r(7, 20))
        # j=0,10,65,120 coïncident avec la source : 8 générées sur 12,
        # coût d'aperçu = 8/72 du coût total
        self.assertEqual(
            sum(1 for f in frames if f["origin"] == "generated"), 8)
        self.assertEqual(p["estimate"]["preview_cost_units"], r(124416, 625))

    def test_slow_motion_ai_model_exact(self):
        p = propose_interp(base_request(
            mode="slow_motion", method="ai_model", model_id="rife_v4",
            source_fps=r(24000, 1001), factor=r(4),
            source_frame_count=25, width=1280, height=720,
        ))
        self.assertEqual(p["verdict"], "safe")  # facteur 4 = borne sûre
        self.assertEqual(p["grid"]["total_output_frames"], 97)
        self.assertEqual(p["grid"]["generated_frames"], 72)
        self.assertEqual(p["grid"]["output_fps"], r(24000, 1001))
        self.assertEqual(p["grid"]["effective_speed"], r(1, 4))
        self.assertEqual(p["grid"]["source_span_seconds"], r(1001, 1000))
        self.assertEqual(p["grid"]["output_span_seconds"], r(1001, 250))
        # 72 * 1280*720 / 10^6 * 60 = 497664/125
        self.assertEqual(p["estimate"]["cost_units"], r(497664, 125))
        f8 = p["preview_frames"][1]
        self.assertEqual(f8["output_index"], 8)
        self.assertEqual(f8["origin"], "source")
        self.assertEqual(f8["output_time_seconds"], r(1001, 3000))
        self.assertEqual(f8["source_time_seconds"], r(1001, 12000))

    def test_tail_truncation_exact_and_uncertain(self):
        p = propose_interp(base_request(
            source_fps=r(25), factor=r(3, 2), source_frame_count=10,
        ))
        self.assertEqual(p["grid"]["total_output_frames"], 14)
        self.assertEqual(p["grid"]["coincident_source_frames"], 9)
        self.assertEqual(p["grid"]["generated_frames"], 5)
        self.assertEqual(p["grid"]["tail_gap_seconds"], r(1, 75))
        self.assertEqual(p["verdict"], "uncertain")
        self.assertEqual(p["uncertainty_reasons"], ["tail_truncation"])

    def test_unreduced_rationals_normalized(self):
        p = propose_interp(base_request(factor=r(10, 4), source_fps=r(48, 2)))
        self.assertEqual(p["request"]["factor"], r(5, 2))
        self.assertEqual(p["request"]["source_fps"], r(24))

    def test_no_float_anywhere_in_proposal_json(self):
        p = propose_interp(base_request())
        text = json.dumps(p)
        self.assertIsNone(re.search(r"\d\.\d", text))

    def test_proposal_id_deterministic(self):
        a = propose_interp(base_request())
        b = propose_interp(base_request())
        self.assertEqual(a["proposal_id"], b["proposal_id"])
        self.assertRegex(a["proposal_id"], r"^[0-9a-f]{64}$")


    def test_factor_barely_above_one(self):
        # 2 images, facteur 1000001/1000000 : 1 image générée,
        # queue non nulle -> uncertain, aperçu de 2 images distinctes
        p = propose_interp(base_request(
            factor=r(1000001, 1000000), source_frame_count=2))
        self.assertEqual(p["grid"]["total_output_frames"], 2)
        self.assertEqual(p["grid"]["generated_frames"], 1)
        self.assertEqual(p["verdict"], "uncertain")
        self.assertEqual(
            [f["output_index"] for f in p["preview_frames"]], [0, 1])
        self.assertEqual(p["preview_frames"][1]["origin"], "generated")

    def test_preview_indices_strictly_increasing_small_grid(self):
        p = propose_interp(base_request(
            source_fps=r(25), factor=r(3, 2), source_frame_count=10))
        indices = [f["output_index"] for f in p["preview_frames"]]
        self.assertEqual(indices, sorted(set(indices)))
        self.assertEqual(indices[0], 0)
        self.assertEqual(indices[-1], 13)


class TestVerdictAndBudget(unittest.TestCase):
    def test_extreme_factor_uncertain(self):
        p = propose_interp(base_request(factor=r(8), source_frame_count=13))
        self.assertEqual(p["verdict"], "uncertain")
        self.assertIn("extreme_factor", p["uncertainty_reasons"])

    def test_scene_cuts_uncertain(self):
        p = propose_interp(base_request(scene_cut_count=2))
        self.assertEqual(p["uncertainty_reasons"], ["scene_cuts_present"])

    def test_low_source_fps_uncertain(self):
        p = propose_interp(base_request(source_fps=r(8)))
        self.assertIn("low_source_fps", p["uncertainty_reasons"])

    def test_claimed_safe_but_uncertain_refused(self):
        with self.assertRaises(FrameInterpError) as cm:
            propose_interp(base_request(
                scene_cut_count=1, claimed_verdict="safe"))
        self.assertEqual(cm.exception.code, "unsafe_claimed_safe")

    def test_claimed_uncertain_when_safe_accepted(self):
        p = propose_interp(base_request(claimed_verdict="uncertain"))
        self.assertEqual(p["verdict"], "safe")

    def test_budget_exceeded_refused_not_downgraded(self):
        with self.assertRaises(FrameInterpError) as cm:
            propose_interp(base_request(max_cost_units=r(1000)))
        self.assertEqual(cm.exception.code, "cost_exceeds_budget")

    def test_budget_exactly_equal_accepted(self):
        p = propose_interp(base_request(max_cost_units=r(1119744, 625)))
        self.assertEqual(p["estimate"]["cost_units"], r(1119744, 625))


class TestFailClosed(unittest.TestCase):
    def assert_code(self, code, req):
        with self.assertRaises(FrameInterpError) as cm:
            propose_interp(req)
        self.assertEqual(cm.exception.code, code)

    def test_factor_one_refused(self):
        self.assert_code("factor_not_above_one", base_request(factor=r(1)))

    def test_factor_below_one_refused(self):
        self.assert_code("factor_not_above_one", base_request(factor=r(1, 2)))

    def test_factor_above_16_refused(self):
        self.assert_code("factor_out_of_bounds", base_request(factor=r(17)))

    def test_factor_16_accepted_but_uncertain(self):
        p = propose_interp(base_request(factor=r(16), source_frame_count=4))
        self.assertEqual(p["grid"]["generated_frames"], 45)
        self.assertIn("extreme_factor", p["uncertainty_reasons"])

    def test_float_factor_refused(self):
        self.assert_code("not_exact_rational", base_request(factor=2.5))

    def test_float_inside_rational_refused(self):
        self.assert_code(
            "not_exact_rational", base_request(factor={"num": 5.0, "den": 2}))

    def test_bool_refused(self):
        self.assert_code("not_an_integer", base_request(width=True))

    def test_zero_denominator_refused(self):
        self.assert_code(
            "not_exact_rational", base_request(factor={"num": 5, "den": 0}))

    def test_unknown_key_refused(self):
        self.assert_code("unknown_key", base_request(shell="rm -rf"))

    def test_missing_key_refused(self):
        req = base_request()
        del req["factor"]
        self.assert_code("missing_key", req)

    def test_bad_schema_refused(self):
        self.assert_code("bad_schema", base_request(schema="yourcut.x/9"))

    def test_bad_mode_and_method_refused(self):
        self.assert_code("bad_mode", base_request(mode="timelapse"))
        self.assert_code("bad_method", base_request(method="magic"))

    def test_ai_model_requires_model_id(self):
        self.assert_code(
            "model_id_required", base_request(method="ai_model"))

    def test_model_id_forbidden_for_optical_flow(self):
        self.assert_code(
            "model_id_forbidden", base_request(model_id="rife_v4"))

    def test_model_id_path_refused(self):
        self.assert_code("model_id_required", base_request(
            method="ai_model", model_id="../../etc/passwd"))

    def test_clip_id_path_refused(self):
        self.assert_code("bad_clip_id", base_request(clip_id="/tmp/clip.mp4"))

    def test_fps_out_of_bounds(self):
        self.assert_code("fps_out_of_bounds", base_request(source_fps=r(481)))
        self.assert_code("fps_out_of_bounds", base_request(source_fps=r(0)))

    def test_dimensions_out_of_bounds(self):
        self.assert_code("out_of_bounds", base_request(width=7681))
        self.assert_code("out_of_bounds", base_request(height=15))

    def test_scene_cuts_above_intervals_refused(self):
        self.assert_code("out_of_bounds", base_request(scene_cut_count=49))

    def test_output_too_large_refused(self):
        # 2 000 000 images source * facteur 16 >> plafond 10 000 000
        self.assert_code("output_too_large", base_request(
            factor=r(16), source_frame_count=2_000_000))

    def test_non_positive_budget_refused(self):
        self.assert_code(
            "budget_not_positive", base_request(max_cost_units=r(0)))


class TestApply(unittest.TestCase):
    def test_apply_safe_simulated(self):
        p = propose_interp(base_request())
        applied = apply_interp(p, plan_for(p))
        self.assertIs(applied["applied"], True)
        self.assertIs(applied["simulated"], True)
        self.assertIs(applied["rendered"], False)
        self.assertIs(applied["model_executed"], False)
        self.assertEqual(applied["factor"], r(5, 2))
        self.assertEqual(applied["approver"], "Nlox")

    def test_apply_uncertain_requires_acknowledgement(self):
        p = propose_interp(base_request(scene_cut_count=1))
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p))
        self.assertEqual(cm.exception.code, "uncertain_not_acknowledged")
        applied = apply_interp(
            p, plan_for(p, acknowledge_uncertain=True))
        self.assertEqual(applied["verdict"], "uncertain")
        self.assertEqual(applied["uncertainty_reasons"], ["scene_cuts_present"])

    def test_truthy_acknowledgement_refused(self):
        p = propose_interp(base_request(scene_cut_count=1))
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p, acknowledge_uncertain="yes"))
        self.assertEqual(cm.exception.code, "uncertain_not_acknowledged")

    def test_factor_mismatch_refused(self):
        p = propose_interp(base_request())
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p, approved_factor=r(2500001, 1000000)))
        self.assertEqual(cm.exception.code, "factor_mismatch")

    def test_method_mismatch_refused(self):
        p = propose_interp(base_request())
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p, approved_method="ai_model"))
        self.assertEqual(cm.exception.code, "method_mismatch")

    def test_not_approved_refused(self):
        p = propose_interp(base_request())
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p, decision="rejected"))
        self.assertEqual(cm.exception.code, "not_approved")

    def test_tampered_proposal_refused(self):
        p = propose_interp(base_request(scene_cut_count=1))
        tampered = copy.deepcopy(p)
        tampered["verdict"] = "safe"
        tampered["uncertainty_reasons"] = []
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(tampered, plan_for(p, acknowledge_uncertain=True))
        self.assertEqual(cm.exception.code, "proposal_tampered")

    def test_tampered_cost_refused(self):
        p = propose_interp(base_request())
        tampered = copy.deepcopy(p)
        tampered["estimate"]["cost_units"] = r(1)
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(tampered, plan_for(p))
        self.assertEqual(cm.exception.code, "proposal_tampered")

    def test_already_applied_refused(self):
        p = propose_interp(base_request())
        applied = apply_interp(p, plan_for(p))
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(applied, plan_for(p))
        self.assertEqual(cm.exception.code, "bad_proposal")

    def test_plan_unknown_key_refused(self):
        p = propose_interp(base_request())
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p, force=True))
        self.assertEqual(cm.exception.code, "unknown_key")

    def test_proposal_extra_key_is_tampering(self):
        p = propose_interp(base_request())
        tampered = copy.deepcopy(p)
        tampered["rendered"] = True
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(tampered, plan_for(p))
        self.assertEqual(cm.exception.code, "proposal_tampered")

    def test_unnamed_approver_refused(self):
        p = propose_interp(base_request())
        with self.assertRaises(FrameInterpError) as cm:
            apply_interp(p, plan_for(p, approver="  "))
        self.assertEqual(cm.exception.code, "bad_approver")


if __name__ == "__main__":
    unittest.main()
