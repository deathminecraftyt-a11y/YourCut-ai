"""Tests du contrat roues couleur IA : références à la main + refus."""

import json
import math
import unittest

from .contract import (
    SCHEMA,
    WheelsContractError,
    diff_wheels,
    neutral_wheels,
    preview_wheels,
    validate_wheels,
)


def req(lift=(0.0, 0.0, 0.0), gamma=(0.0, 0.0, 0.0), gain=(0.0, 0.0, 0.0),
        strength=1.0, **over):
    def wheel(t):
        return {"x": t[0], "y": t[1], "luma": t[2]}
    base = {
        "schema": SCHEMA,
        "color_space": "rec709",
        "strength": strength,
        "wheels": {"lift": wheel(lift), "gamma": wheel(gamma),
                   "gain": wheel(gain)},
    }
    base.update(over)
    return base


class ReferenceCalculations(unittest.TestCase):
    def test_neutral_is_identity(self):
        out = preview_wheels(req())
        self.assertTrue(out["identity"])
        self.assertFalse(out["rendered"])
        self.assertEqual(out["warnings"], [])
        for name in ("lift", "gamma", "gain"):
            self.assertIsNone(out["wheels"][name]["hue_deg"])
            self.assertEqual(out["wheels"][name]["magnitude"], 0.0)
        self.assertEqual(out["wheels"]["lift"]["effective"]["offset_rgb"],
                         [0.0, 0.0, 0.0])
        self.assertEqual(out["wheels"]["gamma"]["effective"]["exponent_rgb"],
                         [1.0, 1.0, 1.0])
        self.assertEqual(out["wheels"]["gain"]["effective"]["multiplier_rgb"],
                         [1.0, 1.0, 1.0])
        self.assertEqual(out["wheels"]["lift"]["role"], "shadows")
        self.assertEqual(out["wheels"]["gamma"]["role"], "midtones")
        self.assertEqual(out["wheels"]["gain"]["role"], "highlights")

    def test_neutral_helper(self):
        self.assertTrue(preview_wheels(neutral_wheels("acescg"))["identity"])

    def test_lift_red_push_hand_computed(self):
        # theta=0 : direction (1, -0.5, -0.5), s = (0.5, -0.25, -0.25),
        # offset = s/2.
        out = preview_wheels(req(lift=(1.0, 0.0, 0.0)))
        lift = out["wheels"]["lift"]
        self.assertEqual(lift["hue_deg"], 0.0)
        self.assertEqual(lift["magnitude"], 1.0)
        self.assertEqual(lift["rgb_direction"], [1.0, -0.5, -0.5])
        self.assertEqual(lift["effective"]["offset_rgb"],
                         [0.25, -0.125, -0.125])
        self.assertFalse(out["identity"])
        self.assertEqual(out["warnings"], ["lift_at_disk_edge"])

    def test_gamma_luma_only_hand_computed(self):
        # s = 0.5 par canal, exposant = 2^-0.5 = 0.707107.
        out = preview_wheels(req(gamma=(0.0, 0.0, 1.0)))
        self.assertEqual(out["wheels"]["gamma"]["effective"]["exponent_rgb"],
                         [0.707107, 0.707107, 0.707107])
        self.assertEqual(out["warnings"], ["gamma_luma_at_limit"])

    def test_gain_luma_negative_hand_computed(self):
        out = preview_wheels(req(gain=(0.0, 0.0, -1.0)))
        self.assertEqual(out["wheels"]["gain"]["effective"]["multiplier_rgb"],
                         [0.707107, 0.707107, 0.707107])
        self.assertEqual(out["warnings"], ["gain_luma_at_limit"])

    def test_hue_90_direction(self):
        # theta=90 : (cos90, cos-30, cos210) = (0, 0.866025, -0.866025).
        out = preview_wheels(req(gain=(0.0, 1.0, 0.0)))
        self.assertEqual(out["wheels"]["gain"]["hue_deg"], 90.0)
        self.assertEqual(out["wheels"]["gain"]["rgb_direction"],
                         [0.0, 0.866025, -0.866025])

    def test_strength_scales_and_zero_is_identity(self):
        out = preview_wheels(req(lift=(1.0, 0.0, 0.0), strength=0.5))
        self.assertEqual(out["wheels"]["lift"]["effective"]["offset_rgb"],
                         [0.125, -0.0625, -0.0625])
        zero = preview_wheels(req(lift=(0.5, 0.0, 0.5), strength=0.0))
        self.assertTrue(zero["identity"])
        self.assertEqual(zero["wheels"]["lift"]["effective"]["offset_rgb"],
                         [0.0, 0.0, 0.0])
        self.assertIn("strength_zero_identity", zero["warnings"])

    def test_effective_bounds_sweep(self):
        cases = [req(lift=(1, 0, 1), gamma=(0, 1, -1), gain=(-1, 0, 1)),
                 req(lift=(0.6, 0.8, -1), gamma=(-0.6, -0.8, 1),
                     gain=(0, -1, -1), strength=0.37)]
        for case in cases:
            out = preview_wheels(case)
            for v in out["wheels"]["lift"]["effective"]["offset_rgb"]:
                self.assertTrue(-0.5 <= v <= 0.5)
            for key in ("exponent_rgb", "multiplier_rgb"):
                wheel = "gamma" if key == "exponent_rgb" else "gain"
                for v in out["wheels"][wheel]["effective"][key]:
                    self.assertTrue(0.5 <= v <= 2.0)

    def test_strong_warnings(self):
        out = preview_wheels(req(lift=(1, 0, 1), gamma=(0, 0, -1),
                                 gain=(0, 0, 1), strength=1.0))
        # lift offset rouge = 0.5 ; gamma exposant = 2^0.5 = 1.414 < 1.5 :
        # pas d'avertissement gamma fort avec le seul luma (s max 0.5).
        self.assertIn("lift_strong_offset", out["warnings"])
        self.assertNotIn("gamma_strong_exponent", out["warnings"])
        strong = preview_wheels(req(gamma=(1, 0, 1), gain=(1, 0, 1)))
        # s rouge = 1 : exposant 0.5, multiplicateur 2.
        self.assertEqual(strong["wheels"]["gamma"]["effective"]
                         ["exponent_rgb"][0], 0.5)
        self.assertEqual(strong["wheels"]["gain"]["effective"]
                         ["multiplier_rgb"][0], 2.0)
        self.assertIn("gamma_strong_exponent", strong["warnings"])
        self.assertIn("gain_strong_multiplier", strong["warnings"])

    def test_disk_boundary_accepted(self):
        edge = math.sqrt(0.5)
        out = validate_wheels(req(lift=(edge, edge, 1.0), strength=0.0))
        self.assertEqual(out["strength"], 0.0)

    def test_diff_neutral_to_red_lift(self):
        out = diff_wheels(req(), req(lift=(1.0, 0.0, 0.0)))
        self.assertTrue(out["changed"])
        self.assertTrue(out["identity_before"])
        self.assertFalse(out["identity_after"])
        self.assertEqual(out["delta_strength"], 0.0)
        self.assertEqual(out["wheels"]["lift"]["delta_x"], 1.0)
        self.assertEqual(out["wheels"]["lift"]["move_distance"], 1.0)
        self.assertEqual(out["wheels"]["lift"]["delta_effective_rgb"],
                         [0.25, -0.125, -0.125])
        self.assertEqual(out["wheels"]["gain"]["move_distance"], 0.0)

    def test_diff_identical_unchanged(self):
        out = diff_wheels(req(gain=(0.3, -0.4, 0.2)),
                          req(gain=(0.3, -0.4, 0.2)))
        self.assertFalse(out["changed"])

    def test_deterministic_and_json_bounded(self):
        case = req(lift=(0.6, 0.8, -0.5), gamma=(-0.3, 0.4, 0.9),
                   gain=(0.1, -0.2, 0.3), strength=0.8)
        a, b = preview_wheels(case), preview_wheels(case)
        self.assertEqual(a, b)
        self.assertLess(len(json.dumps(a)), 4096)


class Refusals(unittest.TestCase):
    def assertRefused(self, code, request):  # noqa: N802 - style unittest
        with self.assertRaises(WheelsContractError) as ctx:
            preview_wheels(request)
        self.assertEqual(ctx.exception.code, code)

    def test_color_space_fail_closed(self):
        self.assertRefused("missing_color_space", req(color_space=None))
        self.assertRefused("missing_color_space", req(color_space="  "))
        self.assertRefused("unknown_color_space", req(color_space="REC709"))
        self.assertRefused("unknown_color_space", req(color_space=["rec709"]))
        self.assertRefused("unknown_color_space", req(color_space="lab"))

    def test_schema_and_unknown_keys(self):
        self.assertRefused("schema_invalid", req(schema="yourcut.x/1"))
        self.assertRefused("unknown_keys", req(path="/tmp/x.cube"))
        bad = req()
        bad["wheels"]["offset"] = {"x": 0, "y": 0, "luma": 0}
        self.assertRefused("unknown_keys", bad)
        bad = req()
        bad["wheels"]["lift"]["saturation"] = 0.5
        self.assertRefused("unknown_keys", bad)

    def test_missing_pieces_no_implicit_defaults(self):
        bad = req()
        del bad["wheels"]["gamma"]
        self.assertRefused("wheel_missing", bad)
        bad = req()
        del bad["wheels"]["lift"]["luma"]
        self.assertRefused("wheel_incomplete", bad)
        bad = req()
        del bad["strength"]
        self.assertRefused("strength_missing", bad)
        self.assertRefused("wheels_invalid", req(wheels=None))
        self.assertRefused("request_invalid", [("lift", 1)])

    def test_bad_numbers(self):
        self.assertRefused("not_a_number", req(lift=(True, 0, 0)))
        self.assertRefused("not_a_number", req(gain=(0, 0, "0.5")))
        self.assertRefused("nan_or_inf", req(gamma=(math.nan, 0, 0)))
        self.assertRefused("nan_or_inf", req(strength=math.inf))

    def test_out_of_bounds_not_clamped(self):
        self.assertRefused("out_of_bounds", req(lift=(1.01, 0, 0)))
        self.assertRefused("out_of_bounds", req(gamma=(0, 0, -1.5)))
        self.assertRefused("out_of_bounds", req(strength=1.1))
        self.assertRefused("out_of_bounds", req(strength=-0.1))
        # x et y chacun dans [-1, 1] mais hors du disque : refus.
        self.assertRefused("outside_wheel_disk", req(lift=(0.8, 0.8, 0)))

    def test_mixed_type_unknown_keys_refused_not_crash(self):
        bad = req()
        bad[1] = "x"
        bad["zzz"] = "y"
        self.assertRefused("unknown_keys", bad)

    def test_hue_never_rounds_to_360(self):
        out = preview_wheels(req(lift=(1.0, -0.000001, 0.0)))
        self.assertEqual(out["wheels"]["lift"]["hue_deg"], 0.0)

    def test_diff_color_space_mismatch(self):
        with self.assertRaises(WheelsContractError) as ctx:
            diff_wheels(req(), req(color_space="srgb"))
        self.assertEqual(ctx.exception.code, "color_space_mismatch")


if __name__ == "__main__":
    unittest.main()
