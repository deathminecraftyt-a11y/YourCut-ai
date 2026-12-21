"""Tests du contrat reframe vertical IA (logique pure, aucun rendu)."""
import copy
import math
import unittest

from yourcut.catalogue.reframe_vertical_sim.contract import (
    CAPTION_BAND_TOP_PX, SAFE_SIDE_PX, SCHEMA, ContractError,
    ReframeJobSim, build_preview, crop_size, plan_reframe,
    validate_plan, validate_request,
)


def det(t, x=860, y=200, w=200, h=360, conf=0.9):
    return {"t_ms": t, "present": True, "confidence": conf,
            "subject": {"x": x, "y": y, "w": w, "h": h}}


def lost(t, conf=0.0):
    return {"t_ms": t, "present": False, "confidence": conf,
            "subject": None}


def req(dets=None, **kw):
    r = {"schema": SCHEMA, "source": {"width": 1920, "height": 1080},
         "detections": dets if dets is not None else [det(0), det(1000)]}
    r.update(kw)
    return r


def codes(report):
    return [e["code"] for e in report["errors"]]


def flag_codes(plan_or_report):
    return [f["code"] for f in plan_or_report["flags"]]


class CropSize(unittest.TestCase):
    def test_landscape_1080p(self):
        self.assertEqual(crop_size(1920, 1080), (608, 1080))

    def test_portrait_source_full_width(self):
        self.assertEqual(crop_size(720, 1280), (720, 1280))

    def test_square(self):
        w, h = crop_size(1000, 1000)
        self.assertEqual((w, h), (562, 1000))
        self.assertLessEqual(abs(w * 16 - h * 9), 16)

    def test_even_dimensions(self):
        for sw, sh in [(1919, 1079), (1281, 721), (854, 480)]:
            w, h = crop_size(sw, sh)
            self.assertEqual((w % 2, h % 2), (0, 0))
            self.assertLessEqual(w, sw)
            self.assertLessEqual(h, sh)


class HappyPath(unittest.TestCase):
    def test_centered_subject_no_flags(self):
        plan = plan_reframe(req())
        self.assertEqual(plan["target"], {"width": 1080, "height": 1920})
        self.assertEqual(plan["crop_size"], {"w": 608, "h": 1080})
        kf = plan["keyframes"][0]
        # sujet centre x=960 -> crop x=960-304=656, dans l'image
        self.assertEqual(kf["crop"], {"x": 656.0, "y": 0.0, "w": 608, "h": 1080})
        so = kf["subject_out"]
        self.assertAlmostEqual(so["x"] + so["w"] / 2, 540, delta=1)
        self.assertEqual(plan["flags"], [])

    def test_subject_out_inside_safe_zone(self):
        plan = plan_reframe(req())
        so = plan["keyframes"][0]["subject_out"]
        cx = so["x"] + so["w"] / 2
        self.assertGreaterEqual(cx, SAFE_SIDE_PX)
        self.assertLessEqual(cx, 1080 - SAFE_SIDE_PX)
        self.assertLessEqual(so["y"] + so["h"], CAPTION_BAND_TOP_PX + 200)


class Refusals(unittest.TestCase):
    def test_nan_subject_refused(self):
        r = req([det(0, x=float("nan"))])
        self.assertIn("subject_not_finite_number", codes(validate_request(r)))
        with self.assertRaises(ContractError):
            plan_reframe(r)

    def test_inf_confidence_refused(self):
        r = req([det(0, conf=float("inf"))])
        self.assertIn("confidence_invalid", codes(validate_request(r)))

    def test_bool_is_not_number(self):
        r = req([det(0, x=True)])
        self.assertIn("subject_not_finite_number", codes(validate_request(r)))

    def test_subject_outside_source_refused(self):
        r = req([det(0, x=1800, w=200)])  # 1800+200 > 1920
        self.assertIn("subject_outside_source", codes(validate_request(r)))

    def test_subject_larger_than_crop_refused_not_letterboxed(self):
        r = req([det(0, x=400, w=900)])  # crop w=608
        self.assertIn("subject_larger_than_crop_refuse_letterbox",
                      codes(validate_request(r)))

    def test_letterbox_silent_refused(self):
        r = req(mode="letterbox")
        self.assertIn("letterbox_silent_refused", codes(validate_request(r)))
        r2 = req(mode="blur_pad", letterbox_explicit_ack=False)
        self.assertIn("letterbox_silent_refused", codes(validate_request(r2)))

    def test_letterbox_explicit_ack_flagged(self):
        plan = plan_reframe(req(mode="letterbox",
                                letterbox_explicit_ack=True))
        self.assertIn("letterbox_explicit_acknowledged", flag_codes(plan))

    def test_unknown_mode_and_fields(self):
        self.assertIn("mode_unknown", codes(validate_request(req(mode="pad"))))
        r = req()
        r["surprise"] = 1
        self.assertIn("unknown_field", codes(validate_request(r)))

    def test_time_not_monotone(self):
        r = req([det(1000), det(1000)])
        self.assertIn("time_not_strictly_increasing",
                      codes(validate_request(r)))
        r = req([det(1000), det(500)])
        self.assertIn("time_not_strictly_increasing",
                      codes(validate_request(r)))

    def test_empty_detections_and_bad_source(self):
        self.assertIn("detections_empty", codes(validate_request(req([]))))
        r = req()
        r["source"] = {"width": 1920.5, "height": 1080}
        self.assertIn("source_dimension_invalid", codes(validate_request(r)))

    def test_schema_mismatch(self):
        r = req()
        r["schema"] = "autre/9"
        self.assertIn("schema_mismatch", codes(validate_request(r)))


class LostSubject(unittest.TestCase):
    def test_lost_without_policy_refused(self):
        r = req([det(0), lost(1000)])
        self.assertIn("subject_lost_without_policy",
                      codes(validate_request(r)))

    def test_lost_policy_fail_refused(self):
        r = req([det(0), lost(1000)], on_lost="fail")
        self.assertIn("subject_lost_policy_fail", codes(validate_request(r)))

    def test_lost_hold_last_flagged_crop_held(self):
        plan = plan_reframe(req([det(0), lost(1000), det(2000)],
                                on_lost="hold_last"))
        self.assertIn("lost_subject_hold_last", flag_codes(plan))
        self.assertIn("subject_lost", flag_codes(plan))
        self.assertEqual(plan["keyframes"][1]["crop"],
                         plan["keyframes"][0]["crop"])
        self.assertIsNone(plan["keyframes"][1]["subject_out"])

    def test_lost_at_start_hold_refused(self):
        with self.assertRaises(ContractError) as cm:
            plan_reframe(req([lost(0), det(1000)], on_lost="hold_last"))
        self.assertEqual(cm.exception.code, "subject_lost_at_start_no_hold")

    def test_lost_centered_flagged(self):
        plan = plan_reframe(req([det(0, x=100), lost(2000)],
                                on_lost="center"))
        self.assertIn("lost_subject_centered", flag_codes(plan))
        self.assertEqual(plan["keyframes"][1]["crop"]["x"], (1920 - 608) / 2)

    def test_low_confidence_treated_lost(self):
        d = det(1000, conf=0.2)
        d["subject"] = None
        d["present"] = True
        r = req([det(0), d])
        self.assertIn("subject_lost_without_policy",
                      codes(validate_request(r)))

    def test_lost_with_subject_box_refused(self):
        d = lost(1000)
        d["subject"] = {"x": 0, "y": 0, "w": 10, "h": 10}
        r = req([det(0), d], on_lost="center")
        self.assertIn("lost_subject_must_be_null", codes(validate_request(r)))

    def test_low_confidence_flagged_but_tracked(self):
        plan = plan_reframe(req([det(0, conf=0.5)]))
        self.assertIn("low_confidence", flag_codes(plan))
        self.assertIsNotNone(plan["keyframes"][0]["subject_out"])


class SafeZoneAndMotion(unittest.TestCase):
    def test_edge_subject_clamped_and_flagged(self):
        # sujet collé au bord gauche : crop clampé, centre hors zone sûre
        plan = plan_reframe(req([det(0, x=0, w=120)]))
        self.assertEqual(plan["keyframes"][0]["crop"]["x"], 0.0)
        self.assertIn("crop_clamped_to_image", flag_codes(plan))
        self.assertIn("subject_center_outside_safe_sides", flag_codes(plan))

    def test_edge_subject_strict_refused(self):
        with self.assertRaises(ContractError) as cm:
            plan_reframe(req([det(0, x=0, w=120)], require_safe_zone=True))
        self.assertEqual(cm.exception.code,
                         "subject_center_outside_safe_sides")

    def test_subject_low_under_captions_flagged(self):
        # sujet bas dans l'image (y 700..1080) -> sous la bande captions
        plan = plan_reframe(req([det(0, y=700, h=380)]))
        self.assertTrue(any(c in flag_codes(plan) for c in
                            ("subject_under_captions",
                             "subject_center_in_caption_band",
                             "subject_below_caption_band")))

    def test_pan_velocity_limited_and_flagged(self):
        # saut de sujet 860 -> 1500 en 100 ms : crop limité à 60,8 px
        plan = plan_reframe(req([det(0), det(100, x=1500, w=200)]))
        self.assertIn("pan_velocity_limited", flag_codes(plan))
        dx = plan["keyframes"][1]["crop"]["x"] - \
            plan["keyframes"][0]["crop"]["x"]
        self.assertAlmostEqual(dx, 608 * 0.1, delta=0.01)

    def test_plan_velocity_excessive_refused(self):
        plan = plan_reframe(req())
        bad = copy.deepcopy(plan)
        bad["keyframes"][1]["t_ms"] = 100
        bad["keyframes"][1]["crop"]["x"] = 1200.0
        self.assertIn("crop_velocity_excessive", codes(validate_plan(bad)))


class PlanValidation(unittest.TestCase):
    def setUp(self):
        self.plan = plan_reframe(req())

    def test_crop_outside_image_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["keyframes"][0]["crop"]["x"] = 1920 - 608 + 10
        self.assertIn("crop_outside_image", codes(validate_plan(bad)))
        bad["keyframes"][0]["crop"]["x"] = -5
        self.assertIn("crop_outside_image", codes(validate_plan(bad)))

    def test_crop_nan_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["keyframes"][0]["crop"]["x"] = float("nan")
        self.assertIn("crop_not_finite_number", codes(validate_plan(bad)))

    def test_crop_aspect_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["keyframes"][0]["crop"]["w"] = 800
        self.assertIn("crop_aspect_not_9_16", codes(validate_plan(bad)))

    def test_crop_size_change_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["keyframes"][1]["crop"] = {"x": 656.0, "y": 0.0, "w": 606, "h": 1078}
        self.assertIn("crop_size_changes", codes(validate_plan(bad)))

    def test_target_not_shorts_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["target"] = {"width": 720, "height": 1280}
        self.assertIn("target_not_1080x1920", codes(validate_plan(bad)))

    def test_plan_letterbox_without_flag_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["mode"] = "letterbox"
        self.assertIn("letterbox_silent_refused", codes(validate_plan(bad)))

    def test_subject_out_nan_refused(self):
        bad = copy.deepcopy(self.plan)
        bad["keyframes"][0]["subject_out"]["x"] = math.inf
        self.assertIn("subject_out_not_finite_number",
                      codes(validate_plan(bad)))


class PreviewAndJob(unittest.TestCase):
    def test_preview_before_after(self):
        plan = plan_reframe(req())
        pv = build_preview(plan)
        self.assertEqual((pv["before"]["width"], pv["before"]["height"]),
                         (1920, 1080))
        self.assertEqual((pv["after"]["width"], pv["after"]["height"]),
                         (1080, 1920))
        self.assertEqual(pv["after"]["safe_zone"]["x"], SAFE_SIDE_PX)
        self.assertEqual(pv["after"]["caption_band"]["y"],
                         CAPTION_BAND_TOP_PX)
        self.assertEqual(len(pv["hash"]), 64)

    def test_preview_hash_deterministic_and_sensitive(self):
        h1 = build_preview(plan_reframe(req()))["hash"]
        h2 = build_preview(plan_reframe(req()))["hash"]
        h3 = build_preview(plan_reframe(req([det(0, x=900)])))["hash"]
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)

    def test_apply_requires_exact_preview(self):
        job = ReframeJobSim(req())
        with self.assertRaises(ContractError) as cm:
            job.apply("0" * 64, [])
        self.assertEqual(cm.exception.code, "preview_hash_mismatch")

    def test_apply_requires_flag_ack(self):
        job = ReframeJobSim(req([det(0, x=0, w=120)]))  # flags clamp+safe
        with self.assertRaises(ContractError) as cm:
            job.apply(job.preview["hash"], [])
        self.assertEqual(cm.exception.code, "flags_not_acknowledged")
        receipt = job.apply(job.preview["hash"], job.preview["flag_codes"])
        self.assertTrue(receipt["applied"])
        self.assertFalse(receipt["rendered"])  # simulation, aucun pixel

    def test_apply_idempotent(self):
        job = ReframeJobSim(req())
        r1 = job.apply(job.preview["hash"], [])
        r2 = job.apply(job.preview["hash"], [])
        self.assertEqual(r1, r2)


class HostilePlans(unittest.TestCase):
    """Passe critique : plans externes malformés = refus nets, pas de crash."""

    def test_narrower_than_9_16_source(self):
        r = {"schema": SCHEMA, "source": {"width": 720, "height": 1920},
             "detections": [det(0, x=260, y=400, w=200, h=360)]}
        plan = plan_reframe(r)
        self.assertEqual(plan["crop_size"], {"w": 720, "h": 1280})
        self.assertTrue(validate_plan(plan)["ok"])

    def test_plan_flags_none_letterbox_no_crash(self):
        bad = plan_reframe(req())
        bad["mode"] = "letterbox"
        bad["flags"] = None
        self.assertIn("letterbox_silent_refused", codes(validate_plan(bad)))

    def test_preview_missing_subject_out_key_no_crash(self):
        plan = plan_reframe(req())
        del plan["keyframes"][0]["subject_out"]
        pv = build_preview(plan)
        self.assertIsNone(pv["after"]["subject_rects"][0]["subject_out"])

    def test_huge_finite_subject_refused_not_crash(self):
        r = req([det(0, x=1e308, w=1e308)])
        self.assertFalse(validate_request(r)["ok"])


if __name__ == "__main__":
    unittest.main()
