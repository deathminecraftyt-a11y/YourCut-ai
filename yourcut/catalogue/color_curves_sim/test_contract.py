"""Tests du contrat courbes couleur IA (prototype pur, aucun rendu)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.color_curves_sim import (
    CurveContractError,
    evaluate_curve,
    preview_curves,
    validate_curves,
)

IDENTITY = [{"x": 0, "y": 0}, {"x": 1, "y": 1}]
S_CURVE = [{"x": 0, "y": 0}, {"x": 0.25, "y": 0.15},
           {"x": 0.5, "y": 0.5}, {"x": 0.75, "y": 0.85},
           {"x": 1, "y": 1}]


def request(**overrides):
    base = {"schema": "yourcut.color-curves/1", "color_space": "rec709",
            "channels": {"master": copy.deepcopy(S_CURVE)}}
    base.update(overrides)
    return base


class PreviewTest(unittest.TestCase):
    def test_identity_samples_are_identity(self):
        preview = preview_curves(request(channels={"red": IDENTITY}))
        channel = preview["channels"]["red"]
        self.assertEqual(len(channel["samples"]), 17)
        for x, y in channel["samples"]:
            self.assertAlmostEqual(x, y, places=6)
        self.assertTrue(channel["stats"]["is_identity"])
        self.assertEqual(channel["stats"]["identity_max_deviation"], 0.0)

    def test_s_curve_shape_and_stats(self):
        preview = preview_curves(request())
        channel = preview["channels"]["master"]
        samples = dict(channel["samples"])
        self.assertLess(samples[0.25], 0.25)   # ombres assombries
        self.assertAlmostEqual(samples[0.5], 0.5, places=6)
        self.assertGreater(samples[0.75], 0.75)  # hautes lumières relevées
        self.assertFalse(channel["stats"]["lifts_black"])
        self.assertFalse(channel["stats"]["crushes_white"])
        self.assertGreater(channel["stats"]["max_segment_slope"], 1.0)

    def test_curve_passes_through_points(self):
        for point in S_CURVE:
            self.assertAlmostEqual(
                evaluate_curve(S_CURVE, point["x"]), point["y"], places=9)

    def test_dense_evaluation_is_monotone_and_bounded(self):
        # Cas durs : plateau, saut raide, levée des noirs + écrasement
        # des blancs, points resserrés à l'écart minimal.
        curves = [
            S_CURVE,
            [{"x": 0, "y": 0.1}, {"x": 0.4, "y": 0.1},
             {"x": 0.6, "y": 0.9}, {"x": 1, "y": 0.9}],
            [{"x": 0, "y": 0}, {"x": 0.5, "y": 0.02},
             {"x": 0.5 + 1 / 255, "y": 0.98}, {"x": 1, "y": 1}],
            [{"x": 0, "y": 0.2}, {"x": 1, "y": 0.8}],
        ]
        for curve in curves:
            values = [evaluate_curve(curve, step / 1000)
                      for step in range(1001)]
            for before, after in zip(values, values[1:]):
                self.assertGreaterEqual(after, before - 1e-12)
            self.assertGreaterEqual(min(values), curve[0]["y"] - 1e-12)
            self.assertLessEqual(max(values), curve[-1]["y"] + 1e-12)

    def test_no_overshoot_inside_segment(self):
        curve = [{"x": 0, "y": 0}, {"x": 0.3, "y": 0.29},
                  {"x": 0.6, "y": 0.3}, {"x": 1, "y": 1}]
        for step in range(301, 600):
            value = evaluate_curve(curve, step / 1000)
            self.assertGreaterEqual(value, 0.29 - 1e-12)
            self.assertLessEqual(value, 0.3 + 1e-12)

    def test_lift_black_and_crush_white_flags(self):
        preview = preview_curves(request(channels={
            "blue": [{"x": 0, "y": 0.08}, {"x": 1, "y": 0.92}]}))
        stats = preview["channels"]["blue"]["stats"]
        self.assertTrue(stats["lifts_black"])
        self.assertTrue(stats["crushes_white"])

    def test_probe_composition_master_then_channel(self):
        # master lève tout à >= 0,5 ; red écrase ensuite vers 0 :
        # l'ordre inverse donnerait un rouge différent, donc ce test
        # prouve l'ordre déclaré master → canal.
        preview = preview_curves(request(
            channels={
                "master": [{"x": 0, "y": 0.5}, {"x": 1, "y": 1}],
                "red": [{"x": 0, "y": 0}, {"x": 0.5, "y": 0},
                        {"x": 1, "y": 1}],
            },
            probes=[[0.0, 0.0, 1.0]]))
        probe = preview["probes"][0]
        self.assertEqual(probe["in"], [0.0, 0.0, 1.0])
        self.assertEqual(probe["out"][0], 0.0)   # master(0)=0,5 puis red(0,5)=0
        self.assertEqual(probe["out"][1], 0.5)   # green absent = identité
        self.assertEqual(probe["out"][2], 1.0)
        self.assertEqual(preview["composition_order"],
                         ["master", "channel"])

    def test_sample_count_bounds_accepted(self):
        for count in (2, 65):
            preview = preview_curves(request(sample_count=count))
            self.assertEqual(
                len(preview["channels"]["master"]["samples"]), count)

    def test_output_size_bounded_at_maximum_input(self):
        points = [{"x": step / 15, "y": step / 15} for step in range(16)]
        preview = preview_curves(request(
            channels={name: points
                      for name in ("master", "red", "green", "blue")},
            sample_count=65,
            probes=[[0.1, 0.5, 0.9]] * 32))
        self.assertLess(len(json.dumps(preview)), 32768)

    def test_input_not_mutated_and_deterministic(self):
        req = request(probes=[[0.2, 0.4, 0.6]])
        snapshot = copy.deepcopy(req)
        first = preview_curves(req)
        self.assertEqual(req, snapshot)
        self.assertEqual(first, preview_curves(req))

    def test_validate_normalizes_channel_order(self):
        valid = validate_curves(request(channels={
            "blue": IDENTITY, "master": IDENTITY}))
        self.assertEqual(list(valid["channels"]), ["master", "blue"])


class RefusalTest(unittest.TestCase):
    def assertRefused(self, code, req):
        with self.assertRaises(CurveContractError) as caught:
            preview_curves(req)
        self.assertEqual(caught.exception.code, code)

    def test_schema_and_unknown_keys(self):
        self.assertRefused("schema_mismatch", request(schema="autre/1"))
        self.assertRefused("unknown_keys", request(render=True))
        self.assertRefused("request_invalid", ["pas", "un", "objet"])

    def test_color_space_required_and_closed(self):
        req = request()
        del req["color_space"]
        self.assertRefused("missing_color_space", req)
        self.assertRefused("unknown_color_space",
                           request(color_space="Rec709"))
        # null explicite = absent : même refus, aucun défaut implicite.
        self.assertRefused("missing_color_space",
                           request(color_space=None))

    def test_interpolation_closed(self):
        self.assertRefused("unsupported_interpolation",
                           request(interpolation="linear"))
        preview_curves(request(interpolation="monotone_cubic"))  # accepté

    def test_channels_required_and_closed(self):
        self.assertRefused("missing_channels", request(channels={}))
        self.assertRefused("missing_channels", request(channels=None))
        self.assertRefused("unknown_channel",
                           request(channels={"luma": IDENTITY}))
        self.assertRefused("unknown_channel",
                           request(channels={"Master": IDENTITY}))

    def test_point_count_bounds(self):
        self.assertRefused("too_few_points",
                           request(channels={"red": [{"x": 0, "y": 0}]}))
        points = [{"x": step / 16, "y": step / 16} for step in range(17)]
        self.assertRefused("too_many_points",
                           request(channels={"red": points}))

    def test_point_shape(self):
        self.assertRefused("points_invalid",
                           request(channels={"red": {"x": 0, "y": 0}}))
        self.assertRefused("point_invalid",
                           request(channels={"red": [[0, 0], [1, 1]]}))
        self.assertRefused("point_invalid",
                           request(channels={"red": [{"x": 0},
                                                      {"x": 1, "y": 1}]}))
        self.assertRefused("unknown_keys", request(channels={
            "red": [{"x": 0, "y": 0, "z": 0}, {"x": 1, "y": 1}]}))

    def test_values_fail_closed(self):
        for bad, code in [(math.nan, "nan_or_inf"),
                          (math.inf, "nan_or_inf"),
                          (True, "x_out_of_range"),
                          ("0.5", "x_out_of_range"),
                          (10 ** 400, "x_out_of_range"),
                          (-0.1, "x_out_of_range"),
                          (1.1, "x_out_of_range")]:
            self.assertRefused(code, request(channels={
                "red": [{"x": 0, "y": 0}, {"x": bad, "y": 1},
                        {"x": 1, "y": 1}]}))
        self.assertRefused("y_out_of_range", request(channels={
            "red": [{"x": 0, "y": 0}, {"x": 1, "y": 1.5}]}))

    def test_endpoints_anchored(self):
        self.assertRefused("endpoints_not_anchored", request(channels={
            "red": [{"x": 0.1, "y": 0}, {"x": 1, "y": 1}]}))
        self.assertRefused("endpoints_not_anchored", request(channels={
            "red": [{"x": 0, "y": 0}, {"x": 0.9, "y": 1}]}))

    def test_x_strictly_increasing_with_min_gap(self):
        self.assertRefused("x_not_increasing", request(channels={
            "red": [{"x": 0, "y": 0}, {"x": 0.5, "y": 0.5},
                    {"x": 0.5, "y": 0.6}, {"x": 1, "y": 1}]}))
        self.assertRefused("x_not_increasing", request(channels={
            "red": [{"x": 0, "y": 0}, {"x": 0.6, "y": 0.5},
                    {"x": 0.5, "y": 0.6}, {"x": 1, "y": 1}]}))
        self.assertRefused("x_gap_too_small", request(channels={
            "red": [{"x": 0, "y": 0}, {"x": 0.5, "y": 0.5},
                    {"x": 0.501, "y": 0.6}, {"x": 1, "y": 1}]}))

    def test_y_never_descends(self):
        self.assertRefused("y_not_monotone", request(channels={
            "red": [{"x": 0, "y": 0}, {"x": 0.5, "y": 0.8},
                    {"x": 1, "y": 0.2}]}))
        # Plateau accepté : y constant n'est pas une descente.
        preview_curves(request(channels={
            "red": [{"x": 0, "y": 0.3}, {"x": 1, "y": 0.3}]}))

    def test_sample_count_fail_closed(self):
        for bad in (1, 66, 17.0, True, "17"):
            self.assertRefused("sample_count_invalid",
                               request(sample_count=bad))

    def test_probes_fail_closed(self):
        self.assertRefused("too_many_probes",
                           request(probes=[[0, 0, 0]] * 33))
        self.assertRefused("probes_invalid", request(probes=[[0, 0]]))
        self.assertRefused("probes_invalid", request(probes=[(0, 0, 0)]))
        self.assertRefused("probe_out_of_range",
                           request(probes=[[0, 0, 1.2]]))
        self.assertRefused("nan_or_inf",
                           request(probes=[[0, math.nan, 0]]))

    def test_evaluate_curve_also_fail_closed(self):
        with self.assertRaises(CurveContractError) as caught:
            evaluate_curve([{"x": 0, "y": 1}, {"x": 1, "y": 0}], 0.5)
        self.assertEqual(caught.exception.code, "y_not_monotone")
        with self.assertRaises(CurveContractError) as caught:
            evaluate_curve(IDENTITY, 1.5)
        self.assertEqual(caught.exception.code, "x_out_of_range")


if __name__ == "__main__":
    unittest.main()
