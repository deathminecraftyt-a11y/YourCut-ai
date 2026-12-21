"""Tests du contrat chroma key IA : références synthétiques + refus."""

import json
import math
import unittest

from .contract import (
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    ChromaKeyContract,
    ChromaKeyContractError,
    validate_params,
)

GREEN = [0.0, 1.0, 0.0]


def params(**over):
    base = {"key_color": list(GREEN), "tolerance": 0.1, "feather": 0.2,
            "spill": 0.5, "despill": "key_channel"}
    base.update(over)
    return base


def preview_req(pixels, width=None, height=1, **over):
    base = {"schema": SCHEMA, "asset_id": "clip-001", "frame_start": 0,
            "frame_end": 99, "color_space": "srgb", "params": params(),
            "width": width if width is not None else len(pixels),
            "height": height, "pixels": pixels}
    base.update(over)
    return base


def apply_req(preview_id, **over):
    base = {"schema": SCHEMA, "preview_id": preview_id,
            "preview_reviewed": True, "asset_id": "clip-001",
            "frame_start": 0, "frame_end": 99, "color_space": "srgb",
            "params": params()}
    base.update(over)
    return base


# Fond vert pur + sujet rouge pur : alpha 0 et 1 exactement.
MIXED = [(0.0, 1.0, 0.0), (1.0, 0.0, 0.0)]


class ReferenceCalculations(unittest.TestCase):
    def test_green_and_red_half_transparent(self):
        out = ChromaKeyContract().create_preview(preview_req(MIXED))
        self.assertEqual(out["status"], "preview_ready")
        self.assertFalse(out["render_executed"])
        stats = out["stats"]
        self.assertEqual(stats["transparent_fraction"], 0.5)
        self.assertEqual(stats["opaque_fraction"], 0.5)
        self.assertEqual(stats["partial_fraction"], 0.0)
        self.assertEqual(stats["mean_alpha"], 0.5)
        self.assertEqual(stats["dominant_channel"], "g")
        # Rouge : excès vert = max(0, 0 - 1) = 0, aucun spill.
        self.assertEqual(stats["spill_affected_fraction"], 0.0)
        self.assertEqual(stats["mean_despill_correction"], 0.0)

    def test_partial_pixel_smoothstep(self):
        # (0, 0.7, 0) : d = sqrt(0.09/3) = 0.173205 ; t = 0.366025 ;
        # smoothstep = 3t^2 - 2t^3 = 0.303848 (vérifié par calcul).
        out = ChromaKeyContract().create_preview(
            preview_req([(0.0, 0.7, 0.0), (1.0, 0.0, 0.0)]))
        self.assertEqual(out["stats"]["partial_fraction"], 0.5)
        self.assertAlmostEqual(out["stats"]["mean_alpha"],
                               (0.303848 + 1.0) / 2, places=5)

    def test_spill_excess_and_correction(self):
        # (0.2, 0.8, 0.2) opaque (d = sqrt(0.12/3) = 0.2 < 0.3 ?
        # non : d=0.2, t=(0.2-0.1)/0.2=0.5, alpha=0.5 partiel).
        # Excès vert = 0.8 - 0.2 = 0.6 ; correction = 0.5 * 0.6 = 0.3,
        # moyennée sur 2 pixels = 0.15.
        out = ChromaKeyContract().create_preview(
            preview_req([(0.2, 0.8, 0.2), (1.0, 0.0, 0.0)]))
        stats = out["stats"]
        self.assertEqual(stats["spill_affected_fraction"], 0.5)
        self.assertEqual(stats["max_spill_excess"], 0.6)
        self.assertEqual(stats["mean_despill_correction"], 0.15)

    def test_transparent_background_spill_ignored(self):
        out = ChromaKeyContract().create_preview(
            preview_req([(0.0, 1.0, 0.0), (0.0, 1.0, 0.0),
                         (1.0, 0.0, 0.0), (1.0, 0.0, 0.0)]))
        self.assertEqual(out["stats"]["spill_affected_fraction"], 0.0)
        self.assertEqual(out["stats"]["max_spill_excess"], 0.0)

    def test_hard_edge_warning_and_binary_alpha(self):
        req = preview_req([(0.0, 0.7, 0.0), (1.0, 0.0, 0.0)],
                          params=params(feather=0.0))
        out = ChromaKeyContract().create_preview(req)
        self.assertIn("hard_edge_no_feather", out["warnings"])
        self.assertEqual(out["stats"]["partial_fraction"], 0.0)
        self.assertEqual(out["stats"]["mean_alpha"], 1.0)

    def test_no_pixels_echoed_and_payload_bounded(self):
        pixels = [(0.0, 1.0, 0.0)] * 8192 + [(1.0, 0.0, 0.0)] * 8192
        out = ChromaKeyContract().create_preview(
            preview_req(pixels, width=128, height=128))
        payload = json.dumps(out)
        self.assertNotIn("pixels", out)
        self.assertLess(len(payload), 4096)
        self.assertEqual(out["stats"]["pixel_count"], 16384)

    def test_deterministic_stats_distinct_preview_ids(self):
        contract = ChromaKeyContract()
        first = contract.create_preview(preview_req(MIXED))
        second = contract.create_preview(preview_req(MIXED))
        self.assertEqual(first["stats"], second["stats"])
        self.assertNotEqual(first["preview_id"], second["preview_id"])
        self.assertEqual(contract.pending_previews, 2)


class PreviewMandatory(unittest.TestCase):
    def test_apply_without_preview_refused(self):
        contract = ChromaKeyContract()
        for bad_id in (None, "", 42, "ckp-9999-inexistant"):
            with self.subTest(preview_id=bad_id):
                with self.assertRaises(ChromaKeyContractError) as ctx:
                    contract.build_apply_plan(apply_req(bad_id))
                self.assertEqual(ctx.exception.code, "preview_required")

    def test_preview_from_other_instance_refused(self):
        preview = ChromaKeyContract().create_preview(preview_req(MIXED))
        with self.assertRaises(ChromaKeyContractError) as ctx:
            ChromaKeyContract().build_apply_plan(
                apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "preview_required")

    def test_not_reviewed_refused_without_consuming(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(preview_req(MIXED))
        for reviewed in (False, None, "true", 1):
            with self.subTest(reviewed=reviewed):
                with self.assertRaises(ChromaKeyContractError) as ctx:
                    contract.build_apply_plan(apply_req(
                        preview["preview_id"], preview_reviewed=reviewed))
                self.assertEqual(ctx.exception.code, "preview_not_reviewed")
        plan = contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(plan["status"], "plan_only_no_render")

    def test_happy_path_plan_only_no_render(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(preview_req(MIXED))
        plan = contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertFalse(plan["render_executed"])
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertEqual(plan["preview_stats"]["mean_alpha"], 0.5)
        self.assertEqual(contract.pending_previews, 0)

    def test_replay_refused(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(preview_req(MIXED))
        contract.build_apply_plan(apply_req(preview["preview_id"]))
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "preview_required")

    def test_param_drift_refused_and_consumes_preview(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(preview_req(MIXED))
        drifted = apply_req(preview["preview_id"],
                            params=params(tolerance=0.2))
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(drifted)
        self.assertEqual(ctx.exception.code, "preview_mismatch")
        # Consommé : même la demande correcte échoue ensuite.
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "preview_required")

    def test_source_drift_refused(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(preview_req(MIXED))
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(apply_req(
                preview["preview_id"], asset_id="clip-002"))
        self.assertEqual(ctx.exception.code, "preview_mismatch")

    def test_malformed_apply_after_review_consumes_preview(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(preview_req(MIXED))
        bad = apply_req(preview["preview_id"], path="/tmp/clip.mp4")
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(bad)
        self.assertEqual(ctx.exception.code, "unknown_keys")
        self.assertEqual(contract.pending_previews, 0)

    def test_preview_store_full_fail_closed(self):
        contract = ChromaKeyContract()
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(preview_req(MIXED))
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.create_preview(preview_req(MIXED))
        self.assertEqual(ctx.exception.code, "preview_store_full")
        self.assertEqual(contract.pending_previews, MAX_PENDING_PREVIEWS)


class ApplyGates(unittest.TestCase):
    def test_no_effect_refused(self):
        contract = ChromaKeyContract()
        preview = contract.create_preview(
            preview_req([(1.0, 0.0, 0.0), (0.0, 0.0, 1.0)]))
        self.assertEqual(preview["stats"]["transparent_fraction"], 0.0)
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "apply_no_effect")

    def test_key_eats_frame_refused(self):
        contract = ChromaKeyContract()
        pixels = [(0.0, 1.0, 0.0)] * 99 + [(1.0, 0.0, 0.0)]
        preview = contract.create_preview(preview_req(pixels))
        self.assertIn("high_transparent_fraction", preview["warnings"])
        with self.assertRaises(ChromaKeyContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "apply_key_eats_frame")


class BoundedParamsFailClosed(unittest.TestCase):
    def assert_code(self, code, fn):
        with self.assertRaises(ChromaKeyContractError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)

    def test_all_params_required_no_defaults(self):
        for missing in ("key_color", "tolerance", "feather", "spill",
                        "despill"):
            incomplete = params()
            del incomplete[missing]
            with self.subTest(missing=missing):
                self.assert_code("missing_keys",
                                 lambda: validate_params(incomplete))

    def test_unknown_param_key_refused(self):
        self.assert_code("unknown_keys",
                         lambda: validate_params(params(blur=3)))

    def test_bounds(self):
        cases = [
            ({"tolerance": 0.0}, "tolerance_invalid"),
            ({"tolerance": 0.61}, "tolerance_invalid"),
            ({"tolerance": -0.1}, "tolerance_invalid"),
            ({"feather": -0.01}, "feather_invalid"),
            ({"feather": 0.41}, "feather_invalid"),
            ({"tolerance": 0.5, "feather": 0.4},
             "tolerance_feather_too_wide"),
            ({"spill": -0.1}, "spill_invalid"),
            ({"spill": 1.1}, "spill_invalid"),
            ({"despill": "aggressive"}, "despill_invalid"),
            ({"despill": None}, "despill_invalid"),
            ({"key_color": [0.0, 1.0]}, "key_color_invalid"),
            ({"key_color": [0.0, 1.2, 0.0]}, "key_color_invalid"),
            ({"key_color": "#00ff00"}, "key_color_invalid"),
        ]
        for over, code in cases:
            with self.subTest(over=over):
                self.assert_code(code, lambda: validate_params(params(**over)))

    def test_nan_inf_bool_string_refused(self):
        for bad in (math.nan, math.inf, -math.inf):
            with self.subTest(bad=bad):
                self.assert_code(
                    "nan_or_inf",
                    lambda: validate_params(params(tolerance=bad)))
        self.assert_code("tolerance_invalid",
                         lambda: validate_params(params(tolerance=True)))
        self.assert_code("spill_invalid",
                         lambda: validate_params(params(spill="0.5")))

    def test_neutral_or_dark_key_refused(self):
        for key in ([0.5, 0.5, 0.5], [0.0, 0.0, 0.0], [1.0, 1.0, 1.0],
                    [0.1, 0.2, 0.1]):
            with self.subTest(key=key):
                self.assert_code(
                    "key_color_not_chromatic",
                    lambda: validate_params(params(key_color=key)))

    def test_spill_despill_consistency(self):
        self.assert_code("spill_despill_inconsistent",
                         lambda: validate_params(
                             params(spill=0.5, despill="off")))
        self.assert_code("spill_despill_inconsistent",
                         lambda: validate_params(
                             params(spill=0.0, despill="balanced")))
        ok = validate_params(params(spill=0.0, despill="off"))
        self.assertEqual(ok["despill"], "off")

    def test_despill_ambiguous_tie(self):
        # Jaune (1,1,0) : deux dominants. key_channel ambigu, balanced OK.
        self.assert_code("despill_channel_ambiguous",
                         lambda: validate_params(
                             params(key_color=[1.0, 1.0, 0.0])))
        ok = validate_params(params(key_color=[1.0, 1.0, 0.0],
                                    despill="balanced"))
        self.assertEqual(ok["despill"], "balanced")

    def test_tiny_values_judged_after_normalisation(self):
        # 1e-9 s'arrondit à 0 : ne doit pas passer comme tolerance > 0
        # ni comme spill actif.
        self.assert_code("tolerance_invalid",
                         lambda: validate_params(params(tolerance=1e-9)))
        self.assert_code("spill_despill_inconsistent",
                         lambda: validate_params(params(spill=1e-9)))

    def test_blue_screen_key_accepted(self):
        ok = validate_params(params(key_color=[0.0, 0.0, 1.0]))
        self.assertEqual(ok["key_color"], [0.0, 0.0, 1.0])


class RequestFailClosed(unittest.TestCase):
    def assert_code(self, code, req):
        with self.assertRaises(ChromaKeyContractError) as ctx:
            ChromaKeyContract().create_preview(req)
        self.assertEqual(ctx.exception.code, code)

    def test_schema_and_closed_keys(self):
        self.assert_code("schema_invalid",
                         preview_req(MIXED, schema="autre/1"))
        self.assert_code("unknown_keys",
                         preview_req(MIXED, path="/tmp/clip.mp4"))
        incomplete = preview_req(MIXED)
        del incomplete["pixels"]
        self.assert_code("missing_keys", incomplete)

    def test_source_validation(self):
        self.assert_code("asset_id_invalid",
                         preview_req(MIXED, asset_id="../clip.mp4"))
        self.assert_code("asset_id_invalid",
                         preview_req(MIXED, asset_id="https://x/y"))
        self.assert_code("frame_range_invalid",
                         preview_req(MIXED, frame_start=50, frame_end=10))
        self.assert_code("frame_range_invalid",
                         preview_req(MIXED, frame_start=True))
        self.assert_code("unknown_color_space",
                         preview_req(MIXED, color_space=None))
        self.assert_code("unknown_color_space",
                         preview_req(MIXED, color_space="acescg"))

    def test_pixels_validation(self):
        self.assert_code("pixels_invalid",
                         preview_req([(0.0, 1.0, 0.0)], width=2))
        self.assert_code("pixels_invalid",
                         preview_req([(0.0, 1.5, 0.0), (1.0, 0.0, 0.0)]))
        self.assert_code("nan_or_inf",
                         preview_req([(math.nan, 1.0, 0.0),
                                      (1.0, 0.0, 0.0)]))
        self.assert_code("too_many_pixels",
                         preview_req([(0.0, 1.0, 0.0)] * 16384,
                                     width=256, height=256))
        self.assert_code("dimensions_invalid",
                         preview_req(MIXED, width=0))

    def test_failed_preview_registers_nothing(self):
        contract = ChromaKeyContract()
        with self.assertRaises(ChromaKeyContractError):
            contract.create_preview(preview_req(MIXED, color_space=None))
        self.assertEqual(contract.pending_previews, 0)


if __name__ == "__main__":
    unittest.main()
