"""Tests du contrat masques formes IA (logique pure, aucun rendu)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.mask_shape_sim import (
    MaskShapeError,
    evaluate_at,
    preview_mask,
    validate_mask,
)


def base_request():
    return {
        "schema": "yourcut.mask-shape/1",
        "frame": {"width": 1920, "height": 1080},
        "duration_s": 10.0,
        "mask": {
            "shape": {"kind": "rectangle", "x": 0.25, "y": 0.25,
                      "width": 0.5, "height": 0.5},
            "feather_px": 0.0,
            "expansion_px": 0.0,
            "opacity": 1.0,
            "inverted": False,
            "mode": "add",
        },
        "preview": {"grid_width": 64, "grid_height": 64, "time_s": 0.0},
    }


class ValidateTests(unittest.TestCase):
    def assert_refused(self, request, code):
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code, code)

    def test_valid_rectangle_normalized(self):
        validated = validate_mask(base_request())
        shape = validated["mask"]["shape"]
        self.assertEqual(shape["bbox"], [0.25, 0.25, 0.75, 0.75])
        self.assertEqual(shape["corner_radius_px"], 0.0)
        self.assertEqual(validated["keyframes"], [])

    def test_unknown_schema_and_keys_refused(self):
        request = base_request()
        request["schema"] = "yourcut.mask-shape/2"
        self.assert_refused(request, "unknown_schema")
        request = base_request()
        request["mask"]["path"] = "/tmp/mask.png"
        self.assert_refused(request, "unknown_keys")

    def test_missing_required_field_no_implicit_default(self):
        request = base_request()
        del request["mask"]["feather_px"]
        self.assert_refused(request, "missing_field")

    def test_nan_bool_string_refused(self):
        for bad in (math.nan, math.inf, True, "20"):
            request = base_request()
            request["mask"]["feather_px"] = bad
            with self.subTest(bad=bad):
                with self.assertRaises(MaskShapeError):
                    validate_mask(request)

    def test_bounds_fail_closed_no_clamp(self):
        cases = [
            ("feather_px", 513.0, "feather_out_of_bounds"),
            ("feather_px", -1.0, "feather_out_of_bounds"),
            ("expansion_px", -513.0, "expansion_out_of_bounds"),
            ("opacity", 1.01, "opacity_out_of_bounds"),
        ]
        for key, value, code in cases:
            request = base_request()
            request["mask"][key] = value
            with self.subTest(key=key, value=value):
                self.assert_refused(request, code)

    def test_frame_and_mode_and_inverted_strict(self):
        request = base_request()
        request["frame"]["width"] = 1920.0
        self.assert_refused(request, "frame_out_of_bounds")
        request = base_request()
        request["mask"]["mode"] = "xor"
        self.assert_refused(request, "unknown_mode")
        request = base_request()
        request["mask"]["inverted"] = 1
        self.assert_refused(request, "invalid_type")

    def test_shape_outside_frame_refused_partial_ok(self):
        request = base_request()
        request["mask"]["shape"] = {"kind": "ellipse", "cx": 1.2, "cy": 0.5,
                                    "rx": 0.1, "ry": 0.1}
        self.assert_refused(request, "shape_outside_frame")
        request["mask"]["shape"]["cx"] = 1.0  # moitié visible : accepté
        validate_mask(request)

    def test_circle_detection_in_pixels(self):
        request = base_request()
        # 1920x1080 : rx=0.25 -> 480 px, ry=480/1080 -> cercle réel.
        request["mask"]["shape"] = {"kind": "ellipse", "cx": 0.5, "cy": 0.5,
                                    "rx": 0.25, "ry": 480 / 1080}
        self.assertTrue(validate_mask(request)["mask"]["shape"]["is_circle"])
        request["mask"]["shape"]["ry"] = 0.25
        self.assertFalse(validate_mask(request)["mask"]["shape"]["is_circle"])

    def test_corner_radius_bounded_by_smallest_side(self):
        request = base_request()  # hauteur 0.5*1080=540 -> rayon max 270
        request["mask"]["shape"]["corner_radius_px"] = 271.0
        self.assert_refused(request, "corner_radius_out_of_bounds")
        request["mask"]["shape"]["corner_radius_px"] = 270.0
        validate_mask(request)

    def test_polygon_rules(self):
        request = base_request()
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.1, 0.1], [0.9, 0.9], [0.9, 0.1], [0.1, 0.9]]}  # papillon
        self.assert_refused(request, "polygon_self_intersecting")
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.1, 0.1], [0.5, 0.1], [0.9, 0.1]]}  # colinéaire
        self.assert_refused(request, "polygon_area_too_small")
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.1, 0.1], [0.1, 0.1], [0.9, 0.9]]}
        self.assert_refused(request, "polygon_points_invalid")
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]}
        validate_mask(request)


class KeyframeTests(unittest.TestCase):
    def with_keyframes(self):
        request = base_request()
        request["keyframes"] = [
            {"time_s": 2.0, "interpolation": "linear", "opacity": 0.0,
             "shape": {"kind": "rectangle", "x": 0.0, "y": 0.25,
                       "width": 0.5, "height": 0.5}},
            {"time_s": 4.0, "interpolation": "hold", "opacity": 1.0,
             "shape": {"kind": "rectangle", "x": 0.5, "y": 0.25,
                       "width": 0.5, "height": 0.5}},
        ]
        return request

    def test_linear_interpolation_midpoint(self):
        state = evaluate_at(validate_mask(self.with_keyframes()), 3.0)
        self.assertTrue(state["interpolated"])
        self.assertAlmostEqual(state["shape"]["x"], 0.25)
        self.assertAlmostEqual(state["opacity"], 0.5)

    def test_hold_and_outside_range_held_not_extrapolated(self):
        validated = validate_mask(self.with_keyframes())
        before = evaluate_at(validated, 0.0)
        self.assertTrue(before["held"])
        self.assertEqual(before["shape"]["x"], 0.0)
        after = evaluate_at(validated, 9.0)
        self.assertTrue(after["held"])
        self.assertEqual(after["shape"]["x"], 0.5)

    def test_keyframe_refusals(self):
        request = self.with_keyframes()
        request["keyframes"][1]["time_s"] = 2.0  # non strictement croissant
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code,
                         "keyframe_times_not_increasing")
        request = self.with_keyframes()
        request["keyframes"][0]["shape"] = {
            "kind": "ellipse", "cx": 0.5, "cy": 0.5, "rx": 0.2, "ry": 0.2}
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code,
                         "keyframe_shape_kind_mismatch")
        request = self.with_keyframes()
        request["keyframes"][0] = {"time_s": 2.0, "interpolation": "linear"}
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code, "keyframe_empty")
        request = self.with_keyframes()
        request["keyframes"][0]["time_s"] = 11.0  # > durée
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code,
                         "keyframe_time_out_of_bounds")

    def test_polygon_keyframe_vertex_count_must_match(self):
        request = base_request()
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]}
        request["keyframes"] = [{"time_s": 1.0, "interpolation": "linear",
                                 "shape": {"kind": "polygon", "points": [
                                     [0.1, 0.1], [0.9, 0.1], [0.9, 0.9],
                                     [0.1, 0.9]]}}]
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code,
                         "keyframe_shape_kind_mismatch")

    def test_time_outside_duration_refused(self):
        with self.assertRaises(MaskShapeError) as caught:
            evaluate_at(validate_mask(base_request()), 10.5)
        self.assertEqual(caught.exception.code, "time_out_of_bounds")


class PreviewTests(unittest.TestCase):
    def test_rectangle_coverage_quarter(self):
        preview = preview_mask(base_request())
        self.assertTrue(preview["estimate"])
        self.assertAlmostEqual(preview["coverage_mean"], 0.25, delta=0.01)
        self.assertAlmostEqual(preview["centroid"]["x"], 0.5, delta=0.02)
        self.assertAlmostEqual(preview["centroid"]["y"], 0.5, delta=0.02)
        self.assertEqual(len(preview["grid_levels"]), 64)
        self.assertTrue(all(len(row) == 64
                            for row in preview["grid_levels"]))
        self.assertAlmostEqual(sum(preview["alpha_histogram"]), 1.0,
                               delta=1e-4)

    def test_feather_creates_partial_coverage(self):
        hard = preview_mask(base_request())
        request = base_request()
        request["mask"]["feather_px"] = 200.0
        soft = preview_mask(request)
        self.assertEqual(hard["coverage_partial_fraction"], 0.0)
        self.assertGreater(soft["coverage_partial_fraction"], 0.0)
        self.assertAlmostEqual(soft["coverage_mean"],
                               hard["coverage_mean"], delta=0.02)

    def test_expansion_grows_and_erodes(self):
        request = base_request()
        request["mask"]["expansion_px"] = 96.0
        grown = preview_mask(request)["coverage_mean"]
        request["mask"]["expansion_px"] = -96.0
        shrunk = preview_mask(request)["coverage_mean"]
        self.assertGreater(grown, 0.25)
        self.assertLess(shrunk, 0.25)

    def test_inverted_and_opacity(self):
        request = base_request()
        request["mask"]["inverted"] = True
        self.assertAlmostEqual(preview_mask(request)["coverage_mean"],
                               0.75, delta=0.01)
        request = base_request()
        request["mask"]["opacity"] = 0.5
        self.assertAlmostEqual(preview_mask(request)["coverage_mean"],
                               0.125, delta=0.01)

    def test_ellipse_and_polygon_coverage(self):
        request = base_request()
        request["mask"]["shape"] = {"kind": "ellipse", "cx": 0.5, "cy": 0.5,
                                    "rx": 0.25, "ry": 0.25}
        # aire ellipse normalisée = pi*0.25*0.25 ≈ 0.196
        self.assertAlmostEqual(preview_mask(request)["coverage_mean"],
                               math.pi * 0.0625, delta=0.01)
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]}
        self.assertAlmostEqual(preview_mask(request)["coverage_mean"],
                               0.5, delta=0.02)

    def test_preview_at_keyframe_time_reports_interpolation(self):
        request = base_request()
        request["keyframes"] = [
            {"time_s": 0.0, "interpolation": "linear", "opacity": 0.0},
            {"time_s": 10.0, "interpolation": "hold", "opacity": 1.0},
        ]
        request["preview"]["time_s"] = 5.0
        preview = preview_mask(request)
        self.assertTrue(preview["interpolated"])
        self.assertEqual(preview["effective"]["opacity"], 0.5)
        self.assertAlmostEqual(preview["coverage_mean"], 0.125, delta=0.01)

    def test_grid_bounds_and_missing_preview_refused(self):
        request = base_request()
        request["preview"]["grid_width"] = 65
        with self.assertRaises(MaskShapeError) as caught:
            preview_mask(request)
        self.assertEqual(caught.exception.code, "grid_out_of_bounds")
        request = base_request()
        del request["preview"]
        with self.assertRaises(MaskShapeError) as caught:
            preview_mask(request)
        self.assertEqual(caught.exception.code, "missing_field")

    def test_polygon_vertex_touching_edge_refused(self):
        request = base_request()
        # Sommet (0.5, 0.1) posé sur l'arête non adjacente du haut.
        request["mask"]["shape"] = {"kind": "polygon", "points": [
            [0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.5, 0.1], [0.1, 0.9]]}
        with self.assertRaises(MaskShapeError) as caught:
            validate_mask(request)
        self.assertEqual(caught.exception.code,
                         "polygon_self_intersecting")

    def test_full_erosion_coverage_zero_no_centroid(self):
        request = base_request()
        request["mask"]["expansion_px"] = -512.0
        preview = preview_mask(request)
        self.assertEqual(preview["coverage_mean"], 0.0)
        self.assertIsNone(preview["centroid"])
        self.assertIsNone(preview["bbox"])

    def test_preview_size_bounded_and_deterministic(self):
        first = preview_mask(base_request())
        second = preview_mask(copy.deepcopy(base_request()))
        self.assertEqual(first, second)
        self.assertLess(len(json.dumps(first)), 8192)


if __name__ == "__main__":
    unittest.main()
