"""Tests du prototype pur « contrat stabilisation horizon IA »."""
import copy
import math
import unittest

from yourcut.catalogue.horizon_stabilize_sim.contract import (
    SCHEMA, ContractError, HorizonJobSim, build_preview, plan_stabilize,
    safe_crop_scale, safe_crop_size, validate_plan, validate_request,
)


def det(t_ms, angle, confidence=0.9):
    return {"t_ms": t_ms, "present": True, "confidence": confidence,
            "angle_deg": angle}


def lost(t_ms, confidence=0.1):
    return {"t_ms": t_ms, "present": False, "confidence": confidence,
            "angle_deg": None}


def req(detections, **over):
    base = {"schema": SCHEMA, "source": {"width": 1920, "height": 1080},
            "detections": detections}
    base.update(over)
    return base


def codes(report):
    return [e["code"] for e in report["errors"]]


def flag_codes(report_or_plan):
    return [f["code"] for f in report_or_plan["flags"]]


class Geometry(unittest.TestCase):
    def test_zero_angle_full_frame(self):
        self.assertEqual(safe_crop_scale(1920, 1080, 0), 1.0)
        self.assertEqual(safe_crop_size(1920, 1080, 0), (1920, 1080))

    def test_odd_source_floored_to_even(self):
        self.assertEqual(safe_crop_size(1919, 1079, 0), (1918, 1078))

    def test_pinned_scales(self):
        self.assertAlmostEqual(safe_crop_scale(1920, 1080, 5),
                               0.868705, places=6)
        self.assertAlmostEqual(safe_crop_scale(1920, 1080, 12),
                               0.741967, places=6)
        self.assertAlmostEqual(safe_crop_scale(1000, 1000, 10),
                               0.863218, places=6)

    def test_sign_and_orientation_symmetry(self):
        self.assertEqual(safe_crop_scale(1920, 1080, -5),
                         safe_crop_scale(1920, 1080, 5))
        self.assertAlmostEqual(safe_crop_scale(1080, 1920, 5),
                               safe_crop_scale(1920, 1080, 5), places=12)

    def test_scale_decreases_with_angle(self):
        scales = [safe_crop_scale(1920, 1080, a) for a in (0, 2, 5, 9, 12)]
        self.assertEqual(scales, sorted(scales, reverse=True))

    def test_crop_corners_inside_rotated_frame(self):
        for angle in (1, 3.5, 5, 12, 30):
            cw, ch = safe_crop_size(1920, 1080, angle)
            self.assertEqual((cw % 2, ch % 2), (0, 0))
            a = math.radians(angle)
            # Coin du crop exprimé dans le repère de l'image tournée.
            x = (cw / 2) * math.cos(a) + (ch / 2) * math.sin(a)
            y = (cw / 2) * math.sin(a) + (ch / 2) * math.cos(a)
            self.assertLessEqual(x, 1920 / 2 + 1e-9)
            self.assertLessEqual(y, 1080 / 2 + 1e-9)

    def test_pinned_crop_size_5deg(self):
        self.assertEqual(safe_crop_size(1920, 1080, 5), (1666, 938))


class NominalPlan(unittest.TestCase):
    def test_correction_is_opposite_and_levels(self):
        plan = plan_stabilize(req([det(0, 5.0), det(2000, 5.0)]))
        for kf in plan["keyframes"]:
            self.assertEqual(kf["correction_deg"], -5.0)
            self.assertEqual(kf["residual_deg"], 0.0)
        self.assertEqual(plan["crop_size"], {"w": 1666, "h": 938})
        self.assertEqual(plan["keyframes"][0]["crop"],
                         {"x": 127, "y": 71, "w": 1666, "h": 938})
        self.assertAlmostEqual(plan["upscale_factor"], 1920 / 1666, places=6)
        self.assertIn("upscale_significant", flag_codes(plan))
        self.assertTrue(validate_plan(plan)["ok"])

    def test_deadband_no_correction(self):
        plan = plan_stabilize(req([det(0, 0.1)]))
        self.assertEqual(plan["keyframes"][0]["correction_deg"], 0.0)
        self.assertEqual(plan["crop_size"], {"w": 1920, "h": 1080})
        self.assertIn("within_deadband", flag_codes(plan))

    def test_crop_constant_unified_to_worst_angle(self):
        plan = plan_stabilize(req([det(0, 2.0), det(2000, 5.0)]))
        crops = [kf["crop"] for kf in plan["keyframes"]]
        self.assertEqual(crops[0], crops[1])
        self.assertEqual(plan["crop_size"], {"w": 1666, "h": 938})
        self.assertIn("crop_unified_to_worst_angle", flag_codes(plan))

    def test_low_confidence_and_near_bound_flagged(self):
        report = validate_request(req([det(0, 11.5, confidence=0.5)]))
        self.assertTrue(report["ok"], report)
        self.assertIn("low_confidence", flag_codes(report))
        self.assertIn("angle_near_bound", flag_codes(report))

    def test_velocity_limited_and_flagged(self):
        plan = plan_stabilize(req([det(0, 0.0), det(100, 4.0)]))
        kf = plan["keyframes"][1]
        self.assertAlmostEqual(kf["correction_deg"], -0.6)   # 6°/s × 0,1 s
        self.assertAlmostEqual(kf["residual_deg"], 3.4)
        self.assertIn("angular_velocity_limited", flag_codes(plan))
        self.assertIn("residual_excessive", flag_codes(plan))
        self.assertTrue(validate_plan(plan)["ok"])

    def test_require_level_refuses_residual(self):
        with self.assertRaises(ContractError) as ctx:
            plan_stabilize(req([det(0, 0.0), det(100, 4.0)],
                               require_level=True))
        self.assertEqual(ctx.exception.code, "residual_excessive")


class LostHorizon(unittest.TestCase):
    def test_lost_without_policy_refused(self):
        report = validate_request(req([det(0, 3.0), lost(1000)]))
        self.assertIn("horizon_lost_without_policy", codes(report))

    def test_lost_fail_policy_refused(self):
        report = validate_request(req([det(0, 3.0), lost(1000)],
                                      on_lost="fail"))
        self.assertIn("horizon_lost_fail_policy", codes(report))

    def test_hold_last(self):
        plan = plan_stabilize(req([det(0, 3.0), lost(1000)],
                                  on_lost="hold_last"))
        kf = plan["keyframes"][1]
        self.assertEqual(kf["correction_deg"], -3.0)
        self.assertIsNone(kf["detected_angle_deg"])
        self.assertIsNone(kf["residual_deg"])
        self.assertIn("horizon_lost", flag_codes(plan))
        self.assertIn("lost_horizon_hold_last", flag_codes(plan))
        self.assertTrue(validate_plan(plan)["ok"])

    def test_zero_policy(self):
        plan = plan_stabilize(req([lost(0), det(2000, 3.0)], on_lost="zero"))
        self.assertEqual(plan["keyframes"][0]["correction_deg"], 0.0)
        self.assertIn("lost_horizon_zero", flag_codes(plan))

    def test_hold_last_at_start_refused(self):
        report = validate_request(req([lost(0)], on_lost="hold_last"))
        self.assertIn("horizon_lost_at_start_no_hold", codes(report))

    def test_lost_must_have_null_angle(self):
        bad = {"t_ms": 0, "present": False, "confidence": 0.1,
               "angle_deg": 3.0}
        report = validate_request(req([bad], on_lost="zero"))
        self.assertIn("lost_angle_must_be_null", codes(report))

    def test_low_confidence_counts_as_lost(self):
        weak = {"t_ms": 0, "present": True, "confidence": 0.2,
                "angle_deg": None}
        report = validate_request(req([weak]))
        self.assertIn("horizon_lost", flag_codes(report))
        self.assertIn("horizon_lost_without_policy", codes(report))

    def test_hold_then_opposite_angle_worsens_flagged(self):
        # Correction tenue +5°, puis horizon détecté à +1° : la limite de
        # vitesse empêche de revenir assez vite, le résidu empire.
        plan = plan_stabilize(req(
            [det(0, -5.0), lost(1000), det(1100, 1.0)],
            on_lost="hold_last"))
        self.assertIn("correction_worsens_horizon", flag_codes(plan))


class RequestRefusals(unittest.TestCase):
    def test_schema_and_unknown_field(self):
        report = validate_request(req([det(0, 1.0)], schema="x", extra=1))
        self.assertIn("schema_mismatch", codes(report))
        self.assertIn("unknown_field", codes(report))

    def test_request_not_object(self):
        self.assertEqual(codes(validate_request([1, 2])),
                         ["request_not_object"])

    def test_source_bool_and_too_small(self):
        bad = req([det(0, 1.0)])
        bad["source"] = {"width": True, "height": 100}
        report = validate_request(bad)
        self.assertEqual(codes(report).count("source_dimension_invalid"), 2)

    def test_angle_nan_inf_bool_refused(self):
        for angle in (float("nan"), float("inf"), True, "5"):
            report = validate_request(req([det(0, angle)]))
            self.assertIn("angle_not_finite_number", codes(report), angle)

    def test_angle_exceeds_bound_not_clamped(self):
        report = validate_request(req([det(0, 13.0)]))
        self.assertIn("angle_exceeds_bound", codes(report))
        with self.assertRaises(ContractError):
            plan_stabilize(req([det(0, 13.0)]))

    def test_angle_detector_out_of_range(self):
        report = validate_request(req([det(0, 50.0)]))
        self.assertIn("angle_detector_out_of_range", codes(report))

    def test_raised_bound_within_hard_cap(self):
        report = validate_request(req([det(0, 13.0)], max_angle_deg=15.0,
                                      min_crop_scale=0.6, max_upscale=1.6))
        self.assertTrue(report["ok"], report)

    def test_limits_out_of_bounds(self):
        for over in ({"max_angle_deg": 31.0}, {"max_angle_deg": 0},
                     {"min_crop_scale": 0.3}, {"min_crop_scale": 1.1},
                     {"max_upscale": 2.5},
                     {"max_angular_velocity_deg_s": float("nan")}):
            report = validate_request(req([det(0, 1.0)], **over))
            self.assertIn("limit_out_of_bounds", codes(report), over)

    def test_crop_scale_below_min_refused(self):
        report = validate_request(req([det(0, 12.0)], min_crop_scale=0.8))
        self.assertIn("crop_scale_below_min", codes(report))

    def test_upscale_exceeds_max_refused(self):
        report = validate_request(req([det(0, 5.0)], max_upscale=1.1))
        self.assertIn("upscale_exceeds_max", codes(report))

    def test_time_not_strictly_increasing(self):
        report = validate_request(req([det(1000, 1.0), det(1000, 2.0)]))
        self.assertIn("t_ms_not_strictly_increasing", codes(report))

    def test_confidence_invalid(self):
        report = validate_request(req([det(0, 1.0, confidence=1.5)]))
        self.assertIn("confidence_invalid", codes(report))

    def test_detections_empty_and_too_many(self):
        self.assertIn("detections_empty", codes(validate_request(req([]))))
        many = [det(i * 1000, 1.0) for i in range(3601)]
        self.assertIn("too_many_keyframes",
                      codes(validate_request(req(many))))


class HostilePlans(unittest.TestCase):
    def setUp(self):
        self.plan = plan_stabilize(req([det(0, 5.0), det(2000, 5.0)]))

    def test_full_frame_crop_not_safe(self):
        plan = copy.deepcopy(self.plan)
        plan["crop_size"] = {"w": 1920, "h": 1080}
        plan["upscale_factor"] = 1.0
        for kf in plan["keyframes"]:
            kf["crop"] = {"x": 0, "y": 0, "w": 1920, "h": 1080}
        self.assertIn("crop_not_safe_for_angle",
                      codes(validate_plan(plan)))

    def test_crop_size_changes_refused(self):
        plan = copy.deepcopy(self.plan)
        plan["keyframes"][1]["crop"] = {"x": 128, "y": 72,
                                        "w": 1664, "h": 936}
        self.assertIn("crop_size_changes", codes(validate_plan(plan)))

    def test_crop_not_centered_refused(self):
        plan = copy.deepcopy(self.plan)
        plan["keyframes"][0]["crop"]["x"] += 2
        self.assertIn("crop_not_centered", codes(validate_plan(plan)))

    def test_aspect_mismatch_refused(self):
        plan = copy.deepcopy(self.plan)
        plan["crop_size"] = {"w": 1666, "h": 800}
        for kf in plan["keyframes"]:
            kf["crop"] = {"x": 127, "y": 140, "w": 1666, "h": 800}
        self.assertIn("crop_aspect_mismatch", codes(validate_plan(plan)))

    def test_velocity_excessive_refused(self):
        plan = plan_stabilize(req([det(0, 2.0), det(2000, -2.0)]))
        plan["keyframes"][1]["t_ms"] = 100
        self.assertIn("angular_velocity_excessive",
                      codes(validate_plan(plan)))

    def test_correction_exceeds_bound_refused(self):
        plan = copy.deepcopy(self.plan)
        kf = plan["keyframes"][0]
        kf["correction_deg"] = -20.0
        kf["residual_deg"] = kf["detected_angle_deg"] - 20.0
        self.assertIn("correction_exceeds_bound",
                      codes(validate_plan(plan)))

    def test_nan_correction_and_flags_none_no_crash(self):
        plan = copy.deepcopy(self.plan)
        plan["keyframes"][0]["correction_deg"] = float("nan")
        plan["flags"] = None
        report = validate_plan(plan)
        self.assertIn("correction_not_finite_number", codes(report))
        self.assertIn("flags_invalid", codes(report))

    def test_residual_inconsistent_refused(self):
        plan = copy.deepcopy(self.plan)
        plan["keyframes"][0]["residual_deg"] = 0.0
        plan["keyframes"][0]["correction_deg"] = -4.0
        self.assertIn("residual_inconsistent", codes(validate_plan(plan)))

    def test_target_mismatch_refused(self):
        plan = copy.deepcopy(self.plan)
        plan["target"] = {"width": 1280, "height": 720}
        self.assertIn("target_must_equal_source",
                      codes(validate_plan(plan)))

    def test_plan_not_object(self):
        self.assertEqual(codes(validate_plan("x")), ["plan_not_object"])


class PreviewAndJob(unittest.TestCase):
    def setUp(self):
        self.request = req([det(0, 5.0), det(2000, 5.0)])
        self.plan = plan_stabilize(self.request)
        self.preview = build_preview(self.request, self.plan)

    def test_preview_before_after(self):
        line = self.preview["before"]["horizon_lines"][0]["line"]
        self.assertGreater(line["y2"], line["y1"])   # +5° descend à droite
        for v in line.values():
            self.assertGreaterEqual(v, 0)
        self.assertLessEqual(line["x2"], 1920)
        self.assertLessEqual(line["y2"], 1080)
        after = self.preview["after"]
        self.assertEqual(after["crop_size"], {"w": 1666, "h": 938})
        self.assertEqual(after["corrections_deg"], [-5.0, -5.0])
        self.assertEqual(after["residuals_deg"], [0.0, 0.0])
        self.assertEqual(self.preview["flag_codes"],
                         ["upscale_significant"])

    def test_hash_stable_and_sensitive(self):
        again = build_preview(self.request, plan_stabilize(self.request))
        self.assertEqual(again["preview_hash"], self.preview["preview_hash"])
        other_req = req([det(0, 4.0), det(2000, 4.0)])
        other = build_preview(other_req, plan_stabilize(other_req))
        self.assertNotEqual(other["preview_hash"],
                            self.preview["preview_hash"])

    def test_preview_plan_mismatch_refused(self):
        other_req = req([det(0, 5.0)])
        with self.assertRaises(ContractError) as ctx:
            build_preview(other_req, self.plan)
        self.assertEqual(ctx.exception.code, "plan_request_mismatch")

    def test_job_requires_hash_and_ack(self):
        job = HorizonJobSim(self.request)
        with self.assertRaises(ContractError) as ctx:
            job.apply("0" * 64, ["upscale_significant"])
        self.assertEqual(ctx.exception.code, "preview_hash_mismatch")
        with self.assertRaises(ContractError) as ctx:
            job.apply(job.preview["preview_hash"], [])
        self.assertEqual(ctx.exception.code, "flags_not_acknowledged")

    def test_job_apply_idempotent_not_rendered(self):
        job = HorizonJobSim(self.request)
        receipt = job.apply(job.preview["preview_hash"],
                            ["upscale_significant"])
        self.assertTrue(receipt["applied"])
        self.assertFalse(receipt["rendered"])
        self.assertEqual(receipt["crop_size"], {"w": 1666, "h": 938})
        self.assertEqual(job.apply(job.preview["preview_hash"],
                                   ["upscale_significant"]), receipt)


class CriticLoopRegressions(unittest.TestCase):
    """Failles trouvées en passe adversariale, corrigées fail-closed."""

    def setUp(self):
        self.request = req([det(0, 5.0)])
        self.plan = plan_stabilize(self.request)

    def test_ack_not_iterable_refused_not_crash(self):
        job = HorizonJobSim(self.request)
        with self.assertRaises(ContractError) as ctx:
            job.apply(job.preview["preview_hash"], 42)
        self.assertEqual(ctx.exception.code, "flags_not_acknowledged")

    def test_plan_limits_must_be_complete(self):
        plan = copy.deepcopy(self.plan)
        plan["limits"] = {}
        self.assertIn("limits_invalid", codes(validate_plan(plan)))

    def test_plan_detected_angle_absurd_refused(self):
        plan = copy.deepcopy(self.plan)
        kf = plan["keyframes"][0]
        kf["detected_angle_deg"] = 100.0
        kf["residual_deg"] = 95.0
        self.assertIn("angle_detector_out_of_range",
                      codes(validate_plan(plan)))

    def test_geometry_public_api_rejects_nan(self):
        with self.assertRaises(ContractError):
            safe_crop_size(1920, 1080, float("nan"))
        with self.assertRaises(ContractError):
            safe_crop_scale(0, 1080, 5.0)

    def test_plan_too_many_keyframes_refused(self):
        plan = copy.deepcopy(self.plan)
        plan["keyframes"] = plan["keyframes"] * 3601
        self.assertIn("too_many_keyframes", codes(validate_plan(plan)))


if __name__ == "__main__":
    unittest.main()
