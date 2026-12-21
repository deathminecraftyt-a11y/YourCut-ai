"""Tests du contrat suppression de fond IA : références + refus."""

import json
import math
import threading
import unittest

from .contract import (
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    BackgroundRemoveContract,
    BackgroundRemoveContractError,
    validate_model,
    validate_params,
)

SHA = "a" * 64


def model(**over):
    base = {"model_id": "matting-exemple", "model_version": "1.2.3",
            "weights_sha256": SHA, "licence_spdx": "Apache-2.0",
            "licence_verified": True, "commercial_output_allowed": True,
            "attribution_required": False, "attribution_text": None,
            "weights_bundled": False,
            "execution_mode": "separate_process_local"}
    base.update(over)
    return base


def params(**over):
    base = {"threshold": 0.5, "feather": 0.2, "invert": False,
            "output_format": "rgba_alpha"}
    base.update(over)
    return base


def preview_req(mask, width=None, height=1, **over):
    base = {"schema": SCHEMA, "asset_id": "clip-001", "frame_start": 0,
            "frame_end": 99, "subject_kind": "object",
            "consent_confirmed": False, "model": model(),
            "params": params(),
            "width": width if width is not None else len(mask),
            "height": height, "mask_alpha": mask}
    base.update(over)
    return base


def apply_req(preview_id, **over):
    base = {"schema": SCHEMA, "preview_id": preview_id,
            "preview_reviewed": True, "asset_id": "clip-001",
            "frame_start": 0, "frame_end": 99, "subject_kind": "object",
            "consent_confirmed": False, "model": model(),
            "params": params()}
    base.update(over)
    return base


# Moitié fond (0), moitié sujet (1) : fractions exactes.
HALF = [0.0, 0.0, 1.0, 1.0]


class ReferenceCalculations(unittest.TestCase):
    def test_half_subject_exact_stats_and_bbox(self):
        out = BackgroundRemoveContract().create_preview(
            preview_req(HALF, width=2, height=2))
        self.assertEqual(out["status"], "preview_ready")
        self.assertFalse(out["model_executed"])
        self.assertFalse(out["render_executed"])
        stats = out["stats"]
        self.assertEqual(stats["transparent_fraction"], 0.5)
        self.assertEqual(stats["opaque_fraction"], 0.5)
        self.assertEqual(stats["partial_fraction"], 0.0)
        self.assertEqual(stats["subject_fraction"], 0.5)
        self.assertEqual(stats["mean_alpha"], 0.5)
        self.assertEqual(stats["subject_bbox"],
                         {"x_min": 0, "y_min": 1, "x_max": 1, "y_max": 1})
        self.assertIn("temporal_coherence_unverified", out["warnings"])

    def test_feather_smoothstep_reference(self):
        # threshold 0.5, feather 0.2 : bande [0.4, 0.6].
        # alpha 0.5 -> t=0.5 -> smoothstep 0.5 ; 0.45 -> t=0.25 ->
        # 3t^2-2t^3 = 0.15625 ; bornes 0.4->0, 0.6->1.
        out = BackgroundRemoveContract().create_preview(
            preview_req([0.4, 0.45, 0.5, 0.6], frame_end=0))
        stats = out["stats"]
        self.assertEqual(stats["transparent_fraction"], 0.25)
        self.assertEqual(stats["opaque_fraction"], 0.25)
        self.assertEqual(stats["partial_fraction"], 0.5)
        # Moyenne exacte 0,4140625, rapportée arrondie à 6 décimales.
        self.assertEqual(stats["mean_alpha"], 0.414062)
        self.assertNotIn("temporal_coherence_unverified", out["warnings"])

    def test_zero_feather_binary_at_threshold(self):
        out = BackgroundRemoveContract().create_preview(
            preview_req([0.49, 0.5], params=params(feather=0.0)))
        self.assertEqual(out["stats"]["partial_fraction"], 0.0)
        self.assertEqual(out["stats"]["mean_alpha"], 0.5)
        self.assertIn("hard_edge_no_feather", out["warnings"])

    def test_no_mask_echoed_and_payload_bounded(self):
        mask = [0.0] * 8192 + [1.0] * 8192
        out = BackgroundRemoveContract().create_preview(
            preview_req(mask, width=128, height=128))
        self.assertNotIn("mask_alpha", json.dumps(out))
        self.assertLess(len(json.dumps(out)), 4096)
        self.assertEqual(out["stats"]["pixel_count"], 16384)

    def test_deterministic_stats_distinct_preview_ids(self):
        contract = BackgroundRemoveContract()
        first = contract.create_preview(preview_req(HALF))
        second = contract.create_preview(preview_req(HALF))
        self.assertEqual(first["stats"], second["stats"])
        self.assertEqual(first["mask"]["mask_sha256"],
                         second["mask"]["mask_sha256"])
        self.assertNotEqual(first["preview_id"], second["preview_id"])
        self.assertEqual(contract.pending_previews, 2)


class PreviewMandatory(unittest.TestCase):
    def test_apply_without_preview_refused(self):
        contract = BackgroundRemoveContract()
        for bad_id in (None, "", 42, "brp-9999-inexistant"):
            with self.subTest(preview_id=bad_id):
                with self.assertRaises(BackgroundRemoveContractError) as ctx:
                    contract.build_apply_plan(apply_req(bad_id))
                self.assertEqual(ctx.exception.code, "preview_required")

    def test_unreviewed_refused_but_preview_survives(self):
        contract = BackgroundRemoveContract()
        preview = contract.create_preview(preview_req(HALF))
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.build_apply_plan(
                apply_req(preview["preview_id"], preview_reviewed=False))
        self.assertEqual(ctx.exception.code, "preview_not_reviewed")
        plan = contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(plan["status"], "apply_plan_ready")
        self.assertFalse(plan["model_executed"])
        self.assertFalse(plan["render_executed"])
        self.assertTrue(plan["human_approval_required"])

    def test_preview_single_use(self):
        contract = BackgroundRemoveContract()
        preview = contract.create_preview(preview_req(HALF))
        contract.build_apply_plan(apply_req(preview["preview_id"]))
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "preview_required")

    def test_drift_refused_and_consumes_preview(self):
        drifts = [
            {"asset_id": "clip-002"},
            {"frame_end": 100},
            {"subject_kind": "animal"},
            {"params": params(threshold=0.6)},
            {"model": model(model_version="1.2.4")},
            {"model": model(weights_sha256="b" * 64)},
            {"model": model(licence_spdx="MIT")},
        ]
        for drift in drifts:
            with self.subTest(drift=drift):
                contract = BackgroundRemoveContract()
                preview = contract.create_preview(preview_req(HALF))
                with self.assertRaises(BackgroundRemoveContractError) as ctx:
                    contract.build_apply_plan(
                        apply_req(preview["preview_id"], **drift))
                self.assertEqual(ctx.exception.code, "preview_drift")
                self.assertEqual(contract.pending_previews, 0)

    def test_pending_preview_cap(self):
        contract = BackgroundRemoveContract()
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(preview_req(HALF))
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.create_preview(preview_req(HALF))
        self.assertEqual(ctx.exception.code, "too_many_previews")

    def test_concurrent_apply_single_winner(self):
        contract = BackgroundRemoveContract()
        preview = contract.create_preview(preview_req(HALF))
        results = []

        def attempt():
            try:
                contract.build_apply_plan(apply_req(preview["preview_id"]))
                results.append("ok")
            except BackgroundRemoveContractError:
                results.append("refused")

        threads = [threading.Thread(target=attempt) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["ok"] + ["refused"] * 7)


class LicenceGate(unittest.TestCase):
    def assert_model_refused(self, code, **over):
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            validate_model(model(**over))
        self.assertEqual(ctx.exception.code, code)

    def test_allowed_licences_accepted(self):
        for licence in ("Apache-2.0", "MIT", "BSD-2-Clause",
                        "BSD-3-Clause", "ISC", "CC0-1.0"):
            with self.subTest(licence=licence):
                out = validate_model(model(licence_spdx=licence))
                self.assertEqual(out["licence_spdx"], licence)

    def test_copyleft_and_unknown_licences_refused(self):
        for licence in ("GPL-3.0-only", "AGPL-3.0-only", "LGPL-3.0-only",
                        "CC-BY-NC-4.0", "proprietary", "unknown", "",
                        "apache-2.0", None):
            with self.subTest(licence=licence):
                self.assert_model_refused("licence_refused",
                                          licence_spdx=licence)

    def test_unverified_or_noncommercial_refused(self):
        self.assert_model_refused("licence_unverified",
                                  licence_verified=False)
        self.assert_model_refused("licence_unverified",
                                  licence_verified="yes")
        self.assert_model_refused("licence_no_commercial_output",
                                  commercial_output_allowed=False)

    def test_weights_must_be_pinned_and_unbundled(self):
        for bad in ("latest", "A" * 64, "a" * 63, "", None, 42):
            with self.subTest(weights=bad):
                self.assert_model_refused("weights_unpinned",
                                          weights_sha256=bad)
        self.assert_model_refused("weights_bundled_refused",
                                  weights_bundled=True)
        self.assert_model_refused("weights_bundled_refused",
                                  weights_bundled=None)

    def test_cloud_and_inprocess_execution_refused(self):
        for mode in ("cloud_api", "in_process", "", None):
            with self.subTest(mode=mode):
                self.assert_model_refused("execution_refused",
                                          execution_mode=mode)

    def test_attribution_consistency(self):
        out = validate_model(model(attribution_required=True,
                                   attribution_text="Modèle X, Apache-2.0"))
        self.assertTrue(out["attribution_required"])
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text=None)
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text="  ")
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text="x" * 201)
        self.assert_model_refused("attribution_unexpected",
                                  attribution_text="inutile")
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text="Modèle\nX injecté")

    def test_model_identity_bounded(self):
        self.assert_model_refused("model_invalid", model_id="../evil")
        self.assert_model_refused("model_invalid", model_id="")
        self.assert_model_refused("model_invalid", model_version="")
        self.assert_model_refused("model_invalid",
                                  model_version="v" * 65)

    def test_licence_gate_applies_at_preview_time(self):
        # Fail-closed avant aperçu : pas d'aperçu pour un modèle refusé.
        contract = BackgroundRemoveContract()
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.create_preview(preview_req(
                HALF, model=model(licence_spdx="AGPL-3.0-only")))
        self.assertEqual(ctx.exception.code, "licence_refused")
        self.assertEqual(contract.pending_previews, 0)


class ParamsAndMaskBounds(unittest.TestCase):
    def assert_params_refused(self, code, **over):
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            validate_params(params(**over))
        self.assertEqual(ctx.exception.code, code)

    def test_threshold_and_feather_bounds(self):
        self.assertEqual(validate_params(params(threshold=0.05))
                         ["threshold"], 0.05)
        self.assertEqual(validate_params(params(threshold=0.95))
                         ["threshold"], 0.95)
        for bad in (0.0, 0.049, 0.951, 1.0, -0.5):
            with self.subTest(threshold=bad):
                self.assert_params_refused("params_out_of_bounds",
                                           threshold=bad)
        self.assert_params_refused("params_out_of_bounds", feather=-0.01)
        self.assert_params_refused("params_out_of_bounds", feather=0.41)

    def test_nan_inf_bool_and_strings_refused(self):
        for bad in (math.nan, math.inf, -math.inf):
            with self.subTest(value=bad):
                self.assert_params_refused("nan_or_inf", threshold=bad)
        self.assert_params_refused("params_invalid", threshold=True)
        self.assert_params_refused("params_invalid", threshold="0.5")

    def test_invert_and_output_format(self):
        self.assert_params_refused("invert_refused", invert=True)
        self.assert_params_refused("invert_refused", invert=None)
        self.assert_params_refused("params_invalid",
                                   output_format="green_screen")
        self.assertEqual(
            validate_params(params(output_format="alpha_matte"))
            ["output_format"], "alpha_matte")

    def test_mask_bounds(self):
        contract = BackgroundRemoveContract()
        cases = [
            (preview_req([0.0, 1.0], width=3), "mask_invalid"),
            (preview_req([0.0, 1.5]), "mask_out_of_bounds"),
            (preview_req([0.0, -0.1]), "mask_out_of_bounds"),
            (preview_req([0.0, math.nan]), "nan_or_inf"),
            (preview_req([0.0, True]), "mask_invalid"),
            (preview_req([0.0] * 300, width=300), "mask_invalid"),
            (preview_req([0.0] * 16385, width=16385), "mask_invalid"),
            (preview_req([], width=0), "mask_invalid"),
            (preview_req("pas-une-liste", width=2), "mask_invalid"),
        ]
        for req, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(BackgroundRemoveContractError) as ctx:
                    contract.create_preview(req)
                self.assertEqual(ctx.exception.code, code)
        self.assertEqual(contract.pending_previews, 0)

    def test_mask_pixel_cap_exact_boundary(self):
        # 256x64 = 16384 accepté ; 256x65 = 16640 refusé par le cap
        # pixels même si chaque dimension est dans sa borne.
        contract = BackgroundRemoveContract()
        out = contract.create_preview(
            preview_req([0.0, 1.0] * 8192, width=256, height=64))
        self.assertEqual(out["stats"]["pixel_count"], 16384)
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.create_preview(
                preview_req([0.0] * (256 * 65), width=256, height=65))
        self.assertEqual(ctx.exception.code, "mask_too_large")

    def test_closed_keys_no_defaults(self):
        contract = BackgroundRemoveContract()
        req = preview_req(HALF)
        del req["params"]
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.create_preview(req)
        self.assertEqual(ctx.exception.code, "missing_keys")
        req = preview_req(HALF, surprise=True)
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.create_preview(req)
        self.assertEqual(ctx.exception.code, "unknown_keys")
        req = preview_req(HALF, schema="yourcut.autre/1")
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.create_preview(req)
        self.assertEqual(ctx.exception.code, "schema_invalid")

    def test_asset_frames_and_subject(self):
        contract = BackgroundRemoveContract()
        cases = [
            ({"asset_id": "../clip"}, "asset_invalid"),
            ({"frame_start": -1}, "frame_invalid"),
            ({"frame_start": 10, "frame_end": 9}, "frame_invalid"),
            ({"frame_start": True}, "frame_invalid"),
            ({"subject_kind": "visage"}, "subject_invalid"),
            ({"subject_kind": "person"}, "consent_required"),
            ({"subject_kind": "person", "consent_confirmed": "oui"},
             "consent_invalid"),
        ]
        for over, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(BackgroundRemoveContractError) as ctx:
                    contract.create_preview(preview_req(HALF, **over))
                self.assertEqual(ctx.exception.code, code)
        out = contract.create_preview(preview_req(
            HALF, subject_kind="person", consent_confirmed=True))
        self.assertEqual(out["subject_kind"], "person")


class ApplyGates(unittest.TestCase):
    def assert_gate_refused(self, mask, code, **over):
        contract = BackgroundRemoveContract()
        preview = contract.create_preview(preview_req(mask, **over))
        with self.assertRaises(BackgroundRemoveContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(contract.pending_previews, 0)

    def test_subject_lost_refused(self):
        self.assert_gate_refused([0.0] * 200, "subject_lost")
        # 1 sujet sur 200 = 0,5 % < 1 % : refusé sur valeur brute.
        self.assert_gate_refused([1.0] + [0.0] * 199, "subject_lost")

    def test_background_not_removed_refused(self):
        self.assert_gate_refused([1.0] * 200, "background_not_removed")
        # 199/200 sujet = 99,5 % > 95 % : refusé.
        self.assert_gate_refused([0.0] + [1.0] * 199,
                                 "background_not_removed")

    def test_mask_too_soft_refused(self):
        # Tout dans la bande feather : 100 % partiel.
        self.assert_gate_refused([0.5] * 100, "mask_too_soft")

    def test_gate_boundaries_accepted(self):
        # Sujet exactement 5 % et 95 % : dans les gates.
        for mask in ([1.0] * 10 + [0.0] * 190,
                     [1.0] * 190 + [0.0] * 10):
            contract = BackgroundRemoveContract()
            preview = contract.create_preview(preview_req(mask))
            plan = contract.build_apply_plan(
                apply_req(preview["preview_id"]))
            self.assertEqual(plan["status"], "apply_plan_ready")


if __name__ == "__main__":
    unittest.main()
