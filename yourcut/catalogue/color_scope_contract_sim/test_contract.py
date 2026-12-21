"""Tests du contrat scopes couleur IA : références synthétiques + refus."""

import json
import math
import unittest

from .contract import (
    HIST_BINS,
    MAX_PIXELS,
    SCHEMA,
    ScopeContractError,
    analyze_scopes,
    compare_before_after,
    validate_lut,
)

HASH = "a" * 64


def req(pixels, width=None, height=1, **over):
    base = {
        "schema": SCHEMA,
        "width": width if width is not None else len(pixels),
        "height": height,
        "color_space": "srgb",
        "measurement_point": "post_lut",
        "pixels": pixels,
        "lut": None,
    }
    base.update(over)
    return base


def lut(**over):
    base = {"sha256": HASH, "licence": "MIT", "licence_verified": True,
            "attribution": "Exemple", "strength": 0.8}
    base.update(over)
    return base


class ReferenceCalculations(unittest.TestCase):
    def test_white_pixel(self):
        out = analyze_scopes(req([(1.0, 1.0, 1.0)]))
        self.assertEqual(out["summary"]["mean_luma"], 1.0)
        self.assertEqual(out["histogram"]["luma"][HIST_BINS - 1], 1.0)
        self.assertEqual(out["waveform"]["luma_mean_pct"], [100.0])
        self.assertEqual(out["vectorscope"]["centre_fraction"], 1.0)
        self.assertEqual(out["vectorscope"]["centroid_u"], 0.0)
        self.assertEqual(out["summary"]["clipped_high_pct"], 100.0)

    def test_black_and_white(self):
        out = analyze_scopes(req([(0, 0, 0), (1, 1, 1)]))
        self.assertEqual(out["summary"]["mean_luma"], 0.5)
        self.assertEqual(out["histogram"]["luma"][0], 0.5)
        self.assertEqual(out["histogram"]["luma"][HIST_BINS - 1], 0.5)
        self.assertEqual(out["waveform"]["luma_mean_pct"], [0.0, 100.0])
        self.assertEqual(out["summary"]["clipped_low_pct"], 50.0)

    def test_pure_red_hand_computed(self):
        # Y = 0.2126 ; U = -0.2126 ; V = 0.7874 ; sat = 0.815596...
        # teinte atan2(V, U) = 105.11 deg -> secteur int(105.11/22.5) = 4
        out = analyze_scopes(req([(1.0, 0.0, 0.0)]))
        self.assertEqual(out["summary"]["mean_luma"], 0.2126)
        self.assertEqual(out["histogram"]["luma"][6], 1.0)  # int(.2126*32)
        vec = out["vectorscope"]
        self.assertEqual(vec["centroid_u"], -0.2126)
        self.assertEqual(vec["centroid_v"], 0.7874)
        self.assertAlmostEqual(vec["max_saturation"], 0.815596, places=6)
        self.assertEqual(vec["grid_fractions"][4][3], 1.0)  # sat >= 0.7
        self.assertEqual(vec["centre_fraction"], 0.0)

    def test_grey_is_neutral_centre(self):
        out = analyze_scopes(req([(0.5, 0.5, 0.5)] * 4, width=2, height=2))
        self.assertEqual(out["summary"]["mean_luma"], 0.5)
        self.assertEqual(out["histogram"]["luma"][16], 1.0)
        self.assertEqual(out["vectorscope"]["centre_fraction"], 1.0)
        self.assertEqual(out["summary"]["clipped_low_pct"], 0.0)

    def test_out_of_range_counted_not_refused(self):
        out = analyze_scopes(req([(1.5, 0.5, -0.25)]))
        self.assertEqual(out["histogram"]["over"]["r"], 1.0)
        self.assertEqual(out["histogram"]["under"]["b"], 1.0)
        self.assertEqual(out["summary"]["out_of_range_pct"], 100.0)
        # Y = .2126*1.5 + .7152*.5 + .0722*(-.25) = 0.65845
        self.assertEqual(out["summary"]["mean_luma"], 0.65845)

    def test_output_bounded_and_no_pixels_echoed(self):
        pixels = [(i % 7 / 6, i % 5 / 4, i % 3 / 2)
                  for i in range(MAX_PIXELS)]
        out = analyze_scopes(req(pixels, width=128, height=128))
        payload = json.dumps(out)
        self.assertLess(len(payload), 16384)
        self.assertNotIn("pixels", out)
        self.assertEqual(out["waveform"]["columns"], 64)
        self.assertEqual(len(out["histogram"]["luma"]), HIST_BINS)
        self.assertEqual(len(out["vectorscope"]["grid_fractions"]), 16)
        total = (sum(sum(row) for row in out["vectorscope"]["grid_fractions"])
                 + out["vectorscope"]["centre_fraction"])
        # 65 fractions arrondies à 1e-6 : somme à ~3e-5 près, pas exacte.
        self.assertAlmostEqual(total, 1.0, places=4)

    def test_deterministic(self):
        request = req([(0.1, 0.2, 0.3), (0.9, 0.4, 0.2)], lut=lut())
        self.assertEqual(analyze_scopes(request), analyze_scopes(request))


class CompareBeforeAfter(unittest.TestCase):
    def test_black_to_white(self):
        out = compare_before_after(req([(0, 0, 0)]), req([(1, 1, 1)]))
        self.assertEqual(out["delta_mean_luma"], 1.0)
        self.assertEqual(out["delta_mean_rgb"], [1.0, 1.0, 1.0])
        self.assertEqual(out["mean_abs_delta"], 1.0)
        self.assertEqual(out["max_abs_delta"], 1.0)
        self.assertEqual(out["changed_pixel_pct"], 100.0)
        self.assertEqual(out["histogram_luma_l1"], 1.0)
        self.assertEqual(out["delta_clipped_high_pct"], 100.0)
        self.assertEqual(out["vectorscope_centroid_shift"], 0.0)

    def test_identical_is_zero(self):
        pixels = [(0.2, 0.4, 0.6), (0.8, 0.1, 0.3)]
        out = compare_before_after(req(pixels), req(pixels))
        self.assertEqual(out["delta_mean_luma"], 0.0)
        self.assertEqual(out["changed_pixel_pct"], 0.0)
        self.assertEqual(out["histogram_luma_l1"], 0.0)

    def test_lut_difference_reported_by_hash(self):
        out = compare_before_after(
            req([(0.5, 0.5, 0.5)]),
            req([(0.6, 0.5, 0.5)], lut=lut(sha256="B" * 64)))
        self.assertIsNone(out["lut_before"])
        self.assertEqual(out["lut_after"], "b" * 64)  # normalisé minuscules
        self.assertEqual(out["changed_pixel_pct"], 100.0)


class Refusals(unittest.TestCase):
    def assertRefused(self, code, fn, *args):
        with self.assertRaises(ScopeContractError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)

    def test_missing_color_space(self):
        self.assertRefused("missing_color_space", analyze_scopes,
                           req([(0, 0, 0)], color_space=None))
        self.assertRefused("missing_color_space", analyze_scopes,
                           req([(0, 0, 0)], color_space="  "))

    def test_unknown_color_space_no_default(self):
        for space in ("rec601", "SRGB", "aces", "unknown", 709, ["srgb"]):
            self.assertRefused("unknown_color_space", analyze_scopes,
                               req([(0, 0, 0)], color_space=space))

    def test_nan_and_inf_pixels(self):
        for bad in (math.nan, math.inf, -math.inf):
            self.assertRefused("nan_or_inf", analyze_scopes,
                               req([(bad, 0.0, 0.0)]))
            self.assertRefused("nan_or_inf", analyze_scopes,
                               req([(0.0, 0.0, 0.0), (0.0, bad, 0.0)]))

    def test_bool_string_and_huge_pixels(self):
        self.assertRefused("pixels_invalid", analyze_scopes,
                           req([(True, 0.0, 0.0)]))
        self.assertRefused("pixels_invalid", analyze_scopes,
                           req([("0.5", 0.0, 0.0)]))
        self.assertRefused("value_out_of_hard_range", analyze_scopes,
                           req([(100.0, 0.0, 0.0)]))
        self.assertRefused("value_out_of_hard_range", analyze_scopes,
                           req([(-5.0, 0.0, 0.0)]))

    def test_shape_and_size_bounds(self):
        self.assertRefused("pixels_invalid", analyze_scopes,
                           req([(0, 0, 0)], width=2))
        self.assertRefused("pixels_invalid", analyze_scopes,
                           req([(0, 0)], width=1))
        self.assertRefused("dimensions_invalid", analyze_scopes,
                           req([(0, 0, 0)], width=0))
        self.assertRefused("dimensions_invalid", analyze_scopes,
                           req([(0, 0, 0)], width=True))
        big = [(0, 0, 0)] * (MAX_PIXELS + 1)
        self.assertRefused("too_many_pixels", analyze_scopes,
                           req(big, width=129, height=128))

    def test_closed_schema_and_measurement_point(self):
        self.assertRefused("unknown_keys", analyze_scopes,
                           req([(0, 0, 0)], image_path="/tmp/x.png"))
        self.assertRefused("schema_invalid", analyze_scopes,
                           req([(0, 0, 0)], schema="yourcut.color-scopes/0"))
        self.assertRefused("invalid_measurement_point", analyze_scopes,
                           req([(0, 0, 0)], measurement_point=None))
        self.assertRefused("invalid_measurement_point", analyze_scopes,
                           req([(0, 0, 0)], measurement_point="final"))

    def test_lut_unlicensed_variants(self):
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(licence="GPL-3.0-only"))
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(licence=None))
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(licence_verified=False))
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(licence_verified="yes"))
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(attribution=""))
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(attribution="x" * 201))
        self.assertRefused("lut_unlicensed", analyze_scopes,
                           req([(0, 0, 0)], lut=lut(licence_verified=False)))

    def test_lut_hash_and_strength(self):
        for bad_hash in ("xyz", "a" * 63, "g" * 64, "/tmp/lut.cube", None):
            self.assertRefused("lut_hash_invalid", validate_lut,
                               lut(sha256=bad_hash))
        self.assertRefused("nan_or_inf", validate_lut,
                           lut(strength=math.nan))
        self.assertRefused("lut_invalid", validate_lut, lut(strength=1.5))
        self.assertRefused("lut_invalid", validate_lut, lut(strength=True))
        self.assertRefused("unknown_keys", validate_lut,
                           lut(path="/tmp/lut.cube"))

    def test_lut_cc0_without_attribution_ok(self):
        out = validate_lut(lut(licence="CC0-1.0", attribution=None))
        self.assertEqual(out["licence"], "CC0-1.0")
        self.assertIsNone(validate_lut(None))
        # Même en CC0, une attribution fournie reste bornée/propre.
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(licence="CC0-1.0", attribution="x" * 201))
        self.assertRefused("lut_unlicensed", validate_lut,
                           lut(licence="CC0-1.0", attribution="a\x00b"))

    def test_compare_mismatches_refused(self):
        self.assertRefused("dimension_mismatch", compare_before_after,
                           req([(0, 0, 0)]), req([(0, 0, 0), (1, 1, 1)]))
        self.assertRefused("color_space_mismatch", compare_before_after,
                           req([(0, 0, 0)]),
                           req([(0, 0, 0)], color_space="acescg"))
        self.assertRefused("measurement_point_mismatch", compare_before_after,
                           req([(0, 0, 0)], measurement_point="pre_lut"),
                           req([(0, 0, 0)], measurement_point="post_lut"))
        self.assertRefused("nan_or_inf", compare_before_after,
                           req([(0, 0, 0)]), req([(math.nan, 0, 0)]))


if __name__ == "__main__":
    unittest.main()
