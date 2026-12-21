"""Tests du contrat keyframes/courbes IA — références à la main."""

import copy
import json
import unittest
from fractions import Fraction

from .contract import (
    INTERPOLATIONS,
    MAX_KEYFRAMES,
    MAX_SAMPLES,
    KeyframeCurveError,
    describe_properties,
    preview_curve,
)


def r(num, den=1):
    return {"num": num, "den": den}


def kf(time, value, mode):
    return {"time": time, "value": value, "interpolation_to_next": mode}


def request(keyframes, samples, prop="opacity", extrapolation="refuse"):
    return {"schema": "yourcut.keyframe-curve/1", "property": prop,
            "extrapolation": extrapolation, "keyframes": keyframes,
            "sample_times": samples}


def fade(mode="linear"):
    return [kf(r(0), r(0), mode), kf(r(2), r(1), "none")]


def values(out):
    return [Fraction(s["value"]["num"], s["value"]["den"])
            for s in out["samples"]]


class PreviewTest(unittest.TestCase):
    def test_linear_exact(self):
        out = preview_curve(request(fade(), [r(0), r(1, 2), r(1), r(2)]))
        self.assertEqual(values(out),
                         [Fraction(0), Fraction(1, 4),
                          Fraction(1, 2), Fraction(1)])
        self.assertEqual(out["unit"], "ratio")
        self.assertEqual(out["samples"][1]["value_decimal"], 0.25)
        self.assertEqual(out["samples"][1]["segment_index"], 0)
        self.assertEqual(out["samples"][-1]["interpolation"], "keyframe")

    def test_hold_stays_until_next_keyframe(self):
        out = preview_curve(request(fade("hold"), [r(0), r(1999, 1000), r(2)]))
        self.assertEqual(values(out), [Fraction(0), Fraction(0), Fraction(1)])

    def test_easings_at_midpoint_hand_computed(self):
        expected = {"ease_in_quad": Fraction(1, 4),
                    "ease_out_quad": Fraction(3, 4),
                    "ease_in_cubic": Fraction(1, 8),
                    "ease_out_cubic": Fraction(7, 8),
                    "ease_in_out_cubic": Fraction(1, 2)}
        for mode, want in expected.items():
            with self.subTest(mode=mode):
                out = preview_curve(request(fade(mode), [r(1)]))
                self.assertEqual(values(out), [want])

    def test_smoothstep_quarter_exact(self):
        # u=1/4 : u²(3-2u) = (1/16)(5/2) = 5/32.
        out = preview_curve(request(fade("ease_in_out_cubic"), [r(1, 2)]))
        self.assertEqual(values(out), [Fraction(5, 32)])

    def test_rational_frame_time_exact(self):
        # Une frame 30000/1001 fps dure 1001/30000 s ; milieu exact.
        frames = [kf(r(0), r(0), "linear"),
                  kf(r(1001, 30000), r(1), "none")]
        out = preview_curve(request(frames, [r(1001, 60000)]))
        self.assertEqual(values(out), [Fraction(1, 2)])
        self.assertEqual(out["samples"][0]["time"],
                         {"num": 1001, "den": 60000})

    def test_multi_segment_and_keyframe_hit(self):
        curve = [kf(r(0), r(0), "linear"), kf(r(1), r(1), "hold"),
                 kf(r(3), r(1, 2), "none")]
        out = preview_curve(request(curve, [r(1, 2), r(1), r(2), r(3)]))
        self.assertEqual(values(out), [Fraction(1, 2), Fraction(1),
                                       Fraction(1), Fraction(1, 2)])
        self.assertEqual([s["segment_index"] for s in out["samples"]],
                         [0, 1, 1, 2])
        self.assertEqual(out["curve_value_min"], {"num": 0, "den": 1})
        self.assertEqual(out["curve_value_max"], {"num": 1, "den": 1})

    def test_single_keyframe(self):
        curve = [kf(r(5), r(3, 4), "none")]
        out = preview_curve(request(curve, [r(5)]))
        self.assertEqual(values(out), [Fraction(3, 4)])

    def test_hold_endpoints_extrapolation(self):
        out = preview_curve(request(
            fade(), [r(0), r(3)], extrapolation="hold_endpoints"))
        # r(0) est le premier keyframe ; seul r(3) extrapole.
        self.assertEqual(values(out), [Fraction(0), Fraction(1)])
        self.assertIsNone(out["samples"][1]["segment_index"])
        self.assertEqual(out["samples"][1]["interpolation"], "hold_endpoint")
        curve = [kf(r(1), r(1, 4), "linear"), kf(r(2), r(1), "none")]
        out = preview_curve(request(curve, [r(0), r(9)],
                                    extrapolation="hold_endpoints"))
        self.assertEqual(values(out), [Fraction(1, 4), Fraction(1)])

    def test_interpolation_always_between_endpoints(self):
        # Propriété bornée : aucun mode ne dépasse ses endpoints,
        # dans les deux sens (montée et descente).
        for mode in INTERPOLATIONS:
            for curve in (fade(mode),
                          [kf(r(0), r(1), mode), kf(r(2), r(0), "none")]):
                samples = [r(i, 16) for i in range(33)]
                out = preview_curve(request(curve, samples))
                for value in values(out):
                    self.assertTrue(Fraction(0) <= value <= Fraction(1),
                                    (mode, value))

    def test_deterministic_no_mutation_json_bounded(self):
        req = request(
            [kf(r(2 * i), r(i % 2),
                "ease_in_out_cubic" if i < 63 else "none")
             for i in range(MAX_KEYFRAMES)],
            [r(126 * i, 127) for i in range(MAX_SAMPLES)])
        snapshot = copy.deepcopy(req)
        out1, out2 = preview_curve(req), preview_curve(req)
        self.assertEqual(req, snapshot)
        self.assertEqual(out1, out2)
        payload = json.dumps(out1)
        self.assertLess(len(payload), 32_768)

    def test_describe_properties(self):
        catalogue = describe_properties()
        self.assertEqual(catalogue["opacity"],
                         {"min": {"num": 0, "den": 1},
                          "max": {"num": 1, "den": 1}, "unit": "ratio"})
        self.assertEqual(catalogue["volume_db"]["unit"], "dB")


class RefusalTest(unittest.TestCase):
    def assert_refused(self, req, code):
        with self.assertRaises(KeyframeCurveError) as ctx:
            preview_curve(req)
        self.assertEqual(ctx.exception.code, code)

    def test_schema_and_closed_keys(self):
        req = request(fade(), [r(0)])
        req["schema"] = "autre/9"
        self.assert_refused(req, "schema_invalid")
        req = request(fade(), [r(0)])
        req["render"] = True  # aucun rendu demandé via le contrat
        self.assert_refused(req, "unknown_keys")
        req = request(fade(), [r(0)])
        del req["extrapolation"]  # aucun défaut implicite
        self.assert_refused(req, "missing_keys")
        req = request(fade(), [r(0)])
        req[42] = "clé non-texte : le refus ne doit pas planter"
        self.assert_refused(req, "unknown_keys")

    def test_property_closed_set(self):
        self.assert_refused(request(fade(), [r(0)], prop=None),
                            "missing_property")
        self.assert_refused(request(fade(), [r(0)], prop="  "),
                            "missing_property")
        self.assert_refused(request(fade(), [r(0)], prop="Opacity"),
                            "unknown_property")
        self.assert_refused(request(fade(), [r(0)], prop=["opacity"]),
                            "unknown_property")

    def test_extrapolation_must_be_declared_valid(self):
        self.assert_refused(
            request(fade(), [r(0)], extrapolation="linear_extend"),
            "extrapolation_invalid")
        self.assert_refused(
            request(fade(), [r(3)], extrapolation="refuse"),
            "sample_out_of_range")
        curve = [kf(r(1), r(0), "linear"), kf(r(2), r(1), "none")]
        self.assert_refused(request(curve, [r(0)]), "sample_out_of_range")

    def test_rational_strictness(self):
        for bad_time in (0.0, "0", True, None):
            curve = [kf(bad_time, r(0), "linear"), kf(r(2), r(1), "none")]
            self.assert_refused(request(curve, [r(0)]), "request_invalid")
        for bad in (r(1, 0), r(1, -2), r(1, 1_000_001),
                    {"num": 0.5, "den": 1}, {"num": True, "den": 1},
                    {"num": 10**13, "den": 1},
                    {"num": 1, "den": 1, "extra": 1}):
            curve = [kf(bad, r(0), "linear"), kf(r(2), r(1), "none")]
            with self.subTest(bad=bad):
                with self.assertRaises(KeyframeCurveError):
                    preview_curve(request(curve, [r(0)]))

    def test_time_range(self):
        curve = [kf(r(-1), r(0), "linear"), kf(r(2), r(1), "none")]
        self.assert_refused(request(curve, [r(0)]), "time_out_of_range")
        self.assert_refused(request(fade(), [r(86_401)]),
                            "time_out_of_range")

    def test_value_out_of_property_bounds_not_clamped(self):
        curve = [kf(r(0), r(0), "linear"), kf(r(2), r(3, 2), "none")]
        self.assert_refused(request(curve, [r(0)]), "value_out_of_range")
        curve = [kf(r(0), r(0), "linear"), kf(r(2), r(1), "none")]
        self.assert_refused(request(curve, [r(0)], prop="scale"),
                            "value_out_of_range")  # scale min = 1/100

    def test_order_duplicates_and_sizes(self):
        curve = [kf(r(2), r(0), "linear"), kf(r(1), r(1), "none")]
        self.assert_refused(request(curve, [r(1)]),
                            "keyframes_not_increasing")
        curve = [kf(r(1), r(0), "linear"), kf(r(1), r(1), "none")]
        self.assert_refused(request(curve, [r(1)]),
                            "keyframes_not_increasing")
        self.assert_refused(request([], [r(0)]), "keyframes_invalid")
        self.assert_refused(request(fade(), []), "samples_invalid")
        self.assert_refused(request(fade(), [r(1), r(1)]),
                            "samples_not_increasing")
        many = [kf(r(i), r(0), "linear" if i < MAX_KEYFRAMES else "none")
                for i in range(MAX_KEYFRAMES + 1)]
        self.assert_refused(request(many, [r(0)]), "too_many_keyframes")
        self.assert_refused(
            request(fade(), [r(i, 64) for i in range(MAX_SAMPLES + 1)]),
            "too_many_samples")

    def test_interpolation_coherence(self):
        curve = [kf(r(0), r(0), "linear"), kf(r(2), r(1), "linear")]
        self.assert_refused(request(curve, [r(0)]),
                            "interpolation_invalid")
        curve = [kf(r(0), r(0), "none"), kf(r(2), r(1), "none")]
        self.assert_refused(request(curve, [r(0)]),
                            "interpolation_unknown")
        curve = [kf(r(0), r(0), "bezier_libre"), kf(r(2), r(1), "none")]
        self.assert_refused(request(curve, [r(0)]),
                            "interpolation_unknown")


if __name__ == "__main__":
    unittest.main()
