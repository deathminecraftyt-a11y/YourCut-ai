"""Tests du contrat upscale vidéo IA (logique pure, aucun modèle réel)."""

import copy
import json
import unittest

from yourcut.catalogue.upscale_sim.contract import (
    UpscaleError,
    apply_upscale,
    propose_upscale,
)


def r(num, den=1):
    return {"num": num, "den": den}


def model(**over):
    m = {
        "model_id": "sr-demo",
        "model_version": "v1-2",
        "code_licence_id": "Apache-2.0",
        "weights_licence_id": "CC-BY-4.0",
    }
    m.update(over)
    return m


def base_request(**over):
    req = {
        "schema": "yourcut.video-upscale/1",
        "clip_id": "clip_01",
        "method": "ai_model",
        "model": model(),
        "intended_use": "commercial",
        "source_provenance": "camera_original",
        "factor": r(2),
        "source_fps": r(24),
        "frame_count": 240,
        "width": 1280,
        "height": 720,
        "has_alpha": False,
        "is_hdr": False,
    }
    req.update(over)
    return req


def classic_request(**over):
    req = base_request(method="classic_resample", factor=r(3, 2),
                       frame_count=100)
    del req["model"]
    req.update(over)
    return req


def plan_for(proposal, **over):
    plan = {
        "schema": "yourcut.video-upscale-plan/1",
        "proposal_id": proposal["proposal_id"],
        "decision": "approved",
        "approver": "Nlox",
        "approved_factor": copy.deepcopy(proposal["request"]["factor"]),
        "approved_method": proposal["request"]["method"],
    }
    if proposal["request"]["method"] == "ai_model":
        plan["approved_model_id"] = proposal["request"]["model"]["model_id"]
        plan["acknowledge_licence_obligations"] = True
    if proposal["verdict"] == "uncertain":
        plan["acknowledge_uncertain"] = True
    plan.update(over)
    return plan


class TestGeometryExact(unittest.TestCase):
    def test_ai_factor2_exact(self):
        p = propose_upscale(base_request())
        self.assertEqual(p["verdict"], "safe")
        self.assertEqual(p["uncertainty_reasons"], [])
        g = p["geometry"]
        self.assertEqual((g["output_width"], g["output_height"]), (2560, 1440))
        self.assertEqual(g["pixel_multiplication"], r(4))
        self.assertEqual(g["source_pixels_per_frame"], 921600)
        self.assertEqual(g["output_pixels_per_frame"], 3686400)
        self.assertEqual(g["duration_seconds"], r(10))
        self.assertIs(p["applied"], False)
        self.assertIs(p["rendered"], False)
        self.assertIs(p["model_executed"], False)
        self.assertIs(p["requires_approved_plan"], True)

    def test_classic_factor_three_halves(self):
        p = propose_upscale(classic_request())
        self.assertEqual(p["verdict"], "safe")
        self.assertEqual(
            (p["geometry"]["output_width"], p["geometry"]["output_height"]),
            (1920, 1080),
        )
        self.assertEqual(p["geometry"]["pixel_multiplication"], r(9, 4))
        self.assertIsNone(p["licence"])

    def test_non_integer_output_refused_not_rounded(self):
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(base_request(factor=r(4, 3)))
        self.assertEqual(cm.exception.code, "output_dims_not_integer")

    def test_duration_rational_fps_exact(self):
        p = propose_upscale(base_request(source_fps=r(24000, 1001),
                                         frame_count=240))
        self.assertEqual(p["geometry"]["duration_seconds"], r(1001, 100))

    def test_factor_normalized_and_id_deterministic(self):
        a = propose_upscale(base_request(factor=r(4, 2)))
        b = propose_upscale(base_request(factor=r(2)))
        self.assertEqual(a["request"]["factor"], r(2))
        self.assertEqual(a["proposal_id"], b["proposal_id"])
        self.assertEqual(len(a["proposal_id"]), 64)

    def test_no_float_anywhere_in_proposal(self):
        p = propose_upscale(base_request())

        def walk(obj):
            if isinstance(obj, float):
                self.fail(f"float en sortie : {obj!r}")
            if isinstance(obj, dict):
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)

        walk(p)
        json.dumps(p)  # sérialisable tel quel


class TestCostHonest(unittest.TestCase):
    def test_ai_cost_exact_rational(self):
        p = propose_upscale(base_request())
        # 240 images * 2560*1440 / 10^6 * 80 = 1769472/25
        self.assertEqual(p["estimate"]["cost_units"], r(1769472, 25))
        self.assertEqual(p["estimate"]["cost_coefficient"], r(80))
        self.assertEqual(p["estimate"]["preview_cost_units"], r(442368, 125))
        self.assertIs(p["estimate"]["measured"], False)
        self.assertIs(p["estimate"]["quality_estimated"], False)
        self.assertEqual(p["estimate"]["working_set_bytes"], 18432000)
        self.assertEqual(p["estimate"]["raw_output_bytes"], 3538944000)

    def test_classic_cost_exact(self):
        p = propose_upscale(classic_request())
        # 100 * 1920*1080 / 10^6 * 1 = 5184/25
        self.assertEqual(p["estimate"]["cost_units"], r(5184, 25))
        self.assertEqual(p["estimate"]["cost_coefficient"], r(1))

    def test_budget_equal_accepted_below_refused(self):
        p = propose_upscale(base_request(max_cost_units=r(1769472, 25)))
        self.assertEqual(p["verdict"], "safe")
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(base_request(max_cost_units=r(70778)))
        self.assertEqual(cm.exception.code, "cost_exceeds_budget")

    def test_budget_not_positive_refused(self):
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(base_request(max_cost_units=r(0)))
        self.assertEqual(cm.exception.code, "budget_not_positive")


class TestPreviewManifest(unittest.TestCase):
    def test_preview_frames_and_crop_exact(self):
        p = propose_upscale(base_request())
        frames = p["preview"]["frames"]
        self.assertEqual(
            [f["frame_index"] for f in frames],
            [0, 21, 43, 65, 86, 108, 130, 152, 173, 195, 217, 239],
        )
        self.assertEqual(frames[1]["time_seconds"], r(7, 8))
        self.assertEqual(frames[-1]["time_seconds"], r(239, 24))
        self.assertEqual(
            p["preview"]["crop_source_rect"],
            {"x": 384, "y": 104, "width": 512, "height": 512},
        )
        self.assertEqual(
            p["preview"]["crop_output_rect"],
            {"x": r(768), "y": r(208), "width": r(1024), "height": r(1024)},
        )
        self.assertIs(p["preview"]["rendered"], False)

    def test_preview_single_frame(self):
        p = propose_upscale(base_request(frame_count=1))
        self.assertEqual(len(p["preview"]["frames"]), 1)
        self.assertEqual(p["preview"]["frames"][0]["frame_index"], 0)

    def test_preview_crop_rational_output_rect(self):
        # Source 854x480, facteur 3/2 -> 1281x720 (largeur impaire).
        p = propose_upscale(classic_request(width=854, height=480))
        self.assertEqual(p["preview"]["crop_source_rect"]["x"], 171)
        self.assertEqual(p["preview"]["crop_output_rect"]["x"], r(513, 2))
        self.assertIn("odd_output_dimensions", p["uncertainty_reasons"])


class TestLicenceModel(unittest.TestCase):
    def test_obligations_union_and_unverified(self):
        p = propose_upscale(base_request())
        lic = p["licence"]
        self.assertEqual(
            lic["obligations"],
            ["attribution", "licence_notice", "state_changes"],
        )
        self.assertIs(lic["licence_declaration_verified"], False)
        self.assertEqual(lic["code_licence_id"], "Apache-2.0")
        self.assertEqual(lic["weights_licence_id"], "CC-BY-4.0")

    def test_cc0_no_obligations(self):
        p = propose_upscale(base_request(model=model(
            code_licence_id="CC0-1.0", weights_licence_id="CC0-1.0")))
        self.assertEqual(p["licence"]["obligations"], [])
        self.assertEqual(p["verdict"], "safe")

    def test_mpl_weights_source_disclosure(self):
        p = propose_upscale(base_request(model=model(
            code_licence_id="MIT", weights_licence_id="MPL-2.0")))
        self.assertIn("source_disclosure", p["licence"]["obligations"])

    def test_nc_weights_commercial_refused(self):
        # Code Apache-2.0 ne blanchit pas des poids NC.
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(base_request(model=model(
                weights_licence_id="CC-BY-NC-4.0")))
        self.assertEqual(cm.exception.code,
                         "licence_forbids_commercial_use")

    def test_nc_code_commercial_refused(self):
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(base_request(model=model(
                code_licence_id="CC-BY-NC-4.0",
                weights_licence_id="MIT")))
        self.assertEqual(cm.exception.code,
                         "licence_forbids_commercial_use")

    def test_nc_personal_uncertain_with_obligation(self):
        p = propose_upscale(base_request(
            intended_use="personal",
            model=model(weights_licence_id="CC-BY-NC-4.0")))
        self.assertEqual(p["verdict"], "uncertain")
        self.assertEqual(p["uncertainty_reasons"], ["noncommercial_licence"])
        self.assertIn("noncommercial_only", p["licence"]["obligations"])

    def test_nc_sa_personal_share_alike_reason(self):
        p = propose_upscale(base_request(
            intended_use="personal",
            model=model(weights_licence_id="CC-BY-NC-SA-4.0")))
        self.assertEqual(
            p["uncertainty_reasons"],
            ["noncommercial_licence", "share_alike_licence"],
        )
        self.assertIn("share_alike", p["licence"]["obligations"])

    def test_nd_refused_even_personal(self):
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(base_request(
                intended_use="personal",
                model=model(weights_licence_id="CC-BY-ND-4.0")))
        self.assertEqual(cm.exception.code, "licence_forbids_derivatives")

    def test_gpl_agpl_refused_separate_engine(self):
        for licence in ("GPL-3.0-only", "AGPL-3.0-only"):
            with self.subTest(licence=licence):
                with self.assertRaises(UpscaleError) as cm:
                    propose_upscale(base_request(model=model(
                        code_licence_id=licence)))
                self.assertEqual(cm.exception.code,
                                 "licence_requires_separate_engine")

    def test_unknown_and_custom_licence_refused(self):
        for licence in ("LicenseRef-Proprietary", "libre", "MIT ", ""):
            with self.subTest(licence=licence):
                with self.assertRaises(UpscaleError) as cm:
                    propose_upscale(base_request(model=model(
                        weights_licence_id=licence)))
                self.assertEqual(cm.exception.code, "unknown_licence")

    def test_licence_verified_claim_is_unknown_key(self):
        req = base_request()
        req["licence_verified"] = True
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(req)
        self.assertEqual(cm.exception.code, "unknown_key")


class TestFailClosed(unittest.TestCase):
    def assert_code(self, code, req):
        with self.assertRaises(UpscaleError) as cm:
            propose_upscale(req)
        self.assertEqual(cm.exception.code, code)

    def test_factor_bounds(self):
        self.assert_code("factor_not_above_one", base_request(factor=r(1)))
        self.assert_code("factor_not_above_one", base_request(factor=r(1, 2)))
        self.assert_code("factor_out_of_bounds", base_request(factor=r(5)))
        self.assert_code("factor_out_of_bounds",
                         base_request(factor=r(4000001, 1000000)))

    def test_factor_at_max_accepted_uncertain(self):
        p = propose_upscale(base_request(
            factor=r(4), width=960, height=540, frame_count=24))
        self.assertEqual(
            (p["geometry"]["output_width"], p["geometry"]["output_height"]),
            (3840, 2160),
        )
        self.assertEqual(p["uncertainty_reasons"], ["extreme_factor"])

    def test_float_bool_string_factor_refused(self):
        self.assert_code("not_exact_rational", base_request(factor=2.0))
        self.assert_code("not_exact_rational",
                         base_request(factor={"num": True, "den": 1}))
        self.assert_code("not_exact_rational", base_request(factor="2"))
        self.assert_code("not_exact_rational",
                         base_request(factor={"num": 2, "den": 0}))
        self.assert_code("not_exact_rational",
                         base_request(factor={"num": 2, "den": -1}))

    def test_schema_and_keys(self):
        self.assert_code("bad_schema",
                         base_request(schema="yourcut.video-upscale/2"))
        req = base_request()
        del req["width"]
        self.assert_code("missing_key", req)
        self.assert_code("unknown_key", base_request(sharpen=True))
        self.assert_code("not_an_object", ["pas", "un", "objet"])

    def test_method_model_coherence_both_ways(self):
        req = base_request()
        del req["model"]
        self.assert_code("model_required", req)
        self.assert_code("model_forbidden",
                         classic_request(model=model()))
        self.assert_code("bad_method", base_request(method="magic"))

    def test_model_id_and_version_shape(self):
        self.assert_code("bad_model_id", base_request(model=model(
            model_id="../sr-demo")))
        self.assert_code("bad_model_id", base_request(model=model(
            model_id="https://example.invalid/sr")))
        self.assert_code("bad_model_version", base_request(model=model(
            model_version="../v1")))
        req = base_request(model=model())
        del req["model"]["weights_licence_id"]
        self.assert_code("missing_key", req)

    def test_dimensions_and_counts_bounds(self):
        self.assert_code("out_of_bounds", base_request(width=8))
        self.assert_code("out_of_bounds", base_request(height=5000))
        self.assert_code("not_an_integer", base_request(width=True))
        self.assert_code("not_an_integer", base_request(frame_count=2.5))
        self.assert_code("out_of_bounds", base_request(frame_count=0))
        self.assert_code("fps_out_of_bounds", base_request(source_fps=r(481)))
        self.assert_code("not_a_boolean", base_request(is_hdr=1))

    def test_output_too_large(self):
        self.assert_code("output_too_large", base_request(
            width=3840, height=2160, factor=r(3)))
        # 100 000 images 8K : total pixel-images > plafond.
        self.assert_code("output_too_large", base_request(
            width=1920, height=1080, factor=r(4), frame_count=100000))

    def test_enums_and_clip_id(self):
        self.assert_code("bad_intended_use",
                         base_request(intended_use="resale"))
        self.assert_code("bad_provenance",
                         base_request(source_provenance="ai_generated"))
        self.assert_code("bad_clip_id",
                         base_request(clip_id="/tmp/clip.mp4"))
        self.assert_code("bad_claimed_verdict",
                         base_request(claimed_verdict="perfect"))

    def test_uncertainty_reasons(self):
        cases = [
            ({"is_hdr": True}, ["hdr_source"]),
            ({"has_alpha": True}, ["alpha_source"]),
            ({"source_provenance": "previously_upscaled"},
             ["previously_upscaled_source"]),
            ({"source_provenance": "unknown"}, ["unknown_provenance"]),
            ({"width": 1920, "height": 1080, "factor": r(3)},
             ["extreme_factor", "large_output"]),
        ]
        for over, reasons in cases:
            with self.subTest(over=over):
                p = propose_upscale(base_request(**over))
                self.assertEqual(p["verdict"], "uncertain")
                self.assertEqual(p["uncertainty_reasons"], reasons)

    def test_claimed_safe_lying_refused(self):
        self.assert_code("unsafe_claimed_safe", base_request(
            is_hdr=True, claimed_verdict="safe"))
        # Revendiquer uncertain à tort est accepté.
        p = propose_upscale(base_request(claimed_verdict="uncertain"))
        self.assertEqual(p["verdict"], "safe")


class TestApplyPlan(unittest.TestCase):
    def test_apply_ai_simulated(self):
        p = propose_upscale(base_request())
        applied = apply_upscale(p, plan_for(p))
        self.assertIs(applied["applied"], True)
        self.assertIs(applied["simulated"], True)
        self.assertIs(applied["rendered"], False)
        self.assertIs(applied["model_executed"], False)
        self.assertEqual(applied["model_id"], "sr-demo")
        self.assertEqual(applied["licence"]["obligations"],
                         p["licence"]["obligations"])

    def test_apply_classic_simulated(self):
        p = propose_upscale(classic_request())
        applied = apply_upscale(p, plan_for(p))
        self.assertIsNone(applied["model_id"])
        self.assertIsNone(applied["licence"])

    def assert_apply_code(self, code, proposal, plan):
        with self.assertRaises(UpscaleError) as cm:
            apply_upscale(proposal, plan)
        self.assertEqual(cm.exception.code, code)

    def test_plan_mismatches_refused(self):
        p = propose_upscale(base_request())
        self.assert_apply_code("proposal_mismatch", p,
                               plan_for(p, proposal_id="0" * 64))
        self.assert_apply_code("not_approved", p,
                               plan_for(p, decision="rejected"))
        self.assert_apply_code("bad_approver", p,
                               plan_for(p, approver="  "))
        self.assert_apply_code(
            "factor_mismatch", p,
            plan_for(p, approved_factor=r(2000001, 1000000)))
        self.assert_apply_code("method_mismatch", p,
                               plan_for(p, approved_method="classic_resample"))
        self.assert_apply_code("model_mismatch", p,
                               plan_for(p, approved_model_id="autre-modele"))
        plan = plan_for(p)
        del plan["approved_model_id"]
        self.assert_apply_code("model_mismatch", p, plan)

    def test_licence_obligations_ack_required_exact_bool(self):
        p = propose_upscale(base_request())
        plan = plan_for(p)
        del plan["acknowledge_licence_obligations"]
        self.assert_apply_code(
            "licence_obligations_not_acknowledged", p, plan)
        self.assert_apply_code(
            "licence_obligations_not_acknowledged", p,
            plan_for(p, acknowledge_licence_obligations=1))

    def test_classic_plan_with_model_refused(self):
        p = propose_upscale(classic_request())
        self.assert_apply_code("model_mismatch", p,
                               plan_for(p, approved_model_id="sr-demo"))
        self.assert_apply_code(
            "licence_obligations_not_acknowledged", p,
            plan_for(p, acknowledge_licence_obligations=True))

    def test_uncertain_ack_required_and_verdict_carried(self):
        p = propose_upscale(base_request(is_hdr=True))
        plan = plan_for(p)
        del plan["acknowledge_uncertain"]
        self.assert_apply_code("uncertain_not_acknowledged", p, plan)
        self.assert_apply_code(
            "uncertain_not_acknowledged", p,
            plan_for(p, acknowledge_uncertain="oui"))
        applied = apply_upscale(p, plan_for(p))
        self.assertEqual(applied["verdict"], "uncertain")
        self.assertEqual(applied["uncertainty_reasons"], ["hdr_source"])

    def test_tampered_proposal_refused(self):
        p = propose_upscale(base_request(is_hdr=True))
        for mutate in (
            lambda q: q.update(verdict="safe"),
            lambda q: q["estimate"].update(cost_units=r(1)),
            lambda q: q.update(rendered=True),
            lambda q: q["licence"].update(obligations=[]),
            lambda q: q["licence"].update(
                licence_declaration_verified=True),
            lambda q: q.update(extra="x"),
        ):
            q = copy.deepcopy(p)
            mutate(q)
            with self.assertRaises(UpscaleError) as cm:
                apply_upscale(q, plan_for(p))
            self.assertEqual(cm.exception.code, "proposal_tampered")

    def test_double_apply_and_bad_proposal_refused(self):
        p = propose_upscale(base_request())
        applied = apply_upscale(p, plan_for(p))
        self.assert_apply_code("bad_proposal", applied, plan_for(p))
        q = copy.deepcopy(p)
        q["applied"] = True
        self.assert_apply_code("already_applied", q, plan_for(p))


if __name__ == "__main__":
    unittest.main()
