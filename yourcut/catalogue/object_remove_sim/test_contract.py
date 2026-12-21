"""Tests du contrat retouche objet IA : références + refus."""

import json
import math
import threading
import unittest

from .contract import (
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    ObjectRemoveContract,
    ObjectRemoveContractError,
    validate_model,
    validate_params,
)

SHA = "a" * 64
REGION = {"x": 480, "y": 270, "width": 960, "height": 540}


def model(**over):
    base = {"model_id": "inpaint-exemple", "model_version": "1.2.3",
            "weights_sha256": SHA, "licence_spdx": "Apache-2.0",
            "licence_verified": True, "commercial_output_allowed": True,
            "attribution_required": False, "attribution_text": None,
            "weights_bundled": False,
            "execution_mode": "separate_process_local"}
    base.update(over)
    return base


def params(**over):
    base = {"mask_threshold": 0.5, "dilation_px": 8, "feather_px": 4,
            "strength": 0.9, "steps": 30, "seed": 42,
            "fill_strategy": "context_inpaint",
            "preserve_outside_region": True, "overwrite_original": False}
    base.update(over)
    return base


def preview_req(mask, mask_width=16, mask_height=9, **over):
    base = {"schema": SCHEMA, "asset_id": "clip-001", "frame_start": 0,
            "frame_end": 99, "frame_width": 1920, "frame_height": 1080,
            "region": dict(REGION), "context_margin_px": 64,
            "target_kind": "object", "rights_confirmed": True,
            "consent_confirmed": False, "model": model(),
            "params": params(), "mask_width": mask_width,
            "mask_height": mask_height, "mask_alpha": mask}
    base.update(over)
    return base


def apply_req(preview_id, **over):
    base = {"schema": SCHEMA, "preview_id": preview_id,
            "preview_reviewed": True, "asset_id": "clip-001",
            "frame_start": 0, "frame_end": 99, "frame_width": 1920,
            "frame_height": 1080, "region": dict(REGION),
            "context_margin_px": 64, "target_kind": "object",
            "rights_confirmed": True, "consent_confirmed": False,
            "model": model(), "params": params()}
    base.update(over)
    return base


# Région 960x540 dans 1920x1080 (25 % du cadre, aspect 16:9),
# masque 16x9 moitié retirée : fractions exactes.
HALF = [0.0] * 72 + [1.0] * 72
SQUARE = {"frame_width": 1000, "frame_height": 1000,
          "region": {"x": 250, "y": 250, "width": 500, "height": 500},
          "context_margin_px": 64}


class ReferenceCalculations(unittest.TestCase):
    def test_reference_geometry_and_stats(self):
        out = ObjectRemoveContract().create_preview(preview_req(HALF))
        self.assertEqual(out["status"], "preview_ready")
        self.assertFalse(out["model_executed"])
        self.assertFalse(out["render_executed"])
        geo = out["geometry"]
        self.assertEqual(geo["region_area_fraction"], 0.25)
        # Élargie marge 64 : 1088x668=726784 ; région 518400 ;
        # contexte 208384 ; ratio 208384/518400 = 0,401975...
        self.assertEqual(geo["context_ratio"], 0.401975)
        self.assertEqual(geo["expanded_bbox"],
                         {"x_min": 416, "y_min": 206,
                          "x_max": 1503, "y_max": 873})
        self.assertFalse(geo["touches_border"])
        stats = out["stats"]
        self.assertEqual(stats["removed_fraction"], 0.5)
        self.assertEqual(stats["kept_fraction"], 0.5)
        self.assertEqual(stats["partial_fraction"], 0.0)
        self.assertEqual(stats["mean_alpha"], 0.5)
        self.assertEqual(stats["removed_bbox"],
                         {"x_min": 0, "y_min": 4, "x_max": 15, "y_max": 8})
        self.assertIn("temporal_coherence_unverified", out["warnings"])
        self.assertNotIn("large_region_over_quarter_frame",
                         out["warnings"])  # exactement 25 %, pas au-delà

    def test_border_region_context_clipped_not_declared(self):
        # Région collée au coin, marge déclarée 64 mais contexte
        # réel écrêté aux bords haut/gauche.
        out = ObjectRemoveContract().create_preview(preview_req(
            HALF, region={"x": 0, "y": 0, "width": 960, "height": 540}))
        geo = out["geometry"]
        self.assertTrue(geo["touches_border"])
        self.assertEqual(geo["expanded_bbox"],
                         {"x_min": 0, "y_min": 0,
                          "x_max": 1023, "y_max": 603})
        # (1024*604 - 518400) / 518400 = 100096/518400 = 0,193086
        self.assertEqual(geo["context_ratio"], 0.193086)
        self.assertIn("region_touches_border_context_limited",
                      out["warnings"])
        self.assertIn("low_context_ratio_reconstruction_risky",
                      out["warnings"])

    def test_threshold_binarisation_reference(self):
        # Seuil 0,5 : 0,49 gardé, 0,5 retiré (>=), partiels comptés.
        mask = [0.0, 0.49, 0.5, 1.0] * 36
        out = ObjectRemoveContract().create_preview(
            preview_req(mask, frame_end=0))
        self.assertEqual(out["stats"]["removed_fraction"], 0.5)
        self.assertEqual(out["stats"]["partial_fraction"], 0.5)
        self.assertNotIn("temporal_coherence_unverified", out["warnings"])

    def test_no_mask_echoed_and_payload_bounded(self):
        mask = [0.0] * 8192 + [1.0] * 8192
        out = ObjectRemoveContract().create_preview(preview_req(
            mask, mask_width=128, mask_height=128, **SQUARE))
        self.assertNotIn("mask_alpha", json.dumps(out))
        self.assertLess(len(json.dumps(out)), 4096)
        self.assertEqual(out["stats"]["pixel_count"], 16384)

    def test_deterministic_stats_distinct_preview_ids(self):
        contract = ObjectRemoveContract()
        first = contract.create_preview(preview_req(HALF))
        second = contract.create_preview(preview_req(HALF))
        self.assertEqual(first["stats"], second["stats"])
        self.assertEqual(first["mask"]["mask_sha256"],
                         second["mask"]["mask_sha256"])
        self.assertNotEqual(first["preview_id"], second["preview_id"])
        self.assertEqual(contract.pending_previews, 2)


class PreviewMandatory(unittest.TestCase):
    def test_apply_without_preview_refused(self):
        contract = ObjectRemoveContract()
        for bad_id in (None, "", 42, "orp-9999-inexistant"):
            with self.subTest(preview_id=bad_id):
                with self.assertRaises(ObjectRemoveContractError) as ctx:
                    contract.build_apply_plan(apply_req(bad_id))
                self.assertEqual(ctx.exception.code, "preview_required")

    def test_unreviewed_refused_but_preview_survives(self):
        contract = ObjectRemoveContract()
        preview = contract.create_preview(preview_req(HALF))
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.build_apply_plan(
                apply_req(preview["preview_id"], preview_reviewed=False))
        self.assertEqual(ctx.exception.code, "preview_not_reviewed")
        plan = contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(plan["status"], "apply_plan_ready")
        self.assertFalse(plan["model_executed"])
        self.assertFalse(plan["render_executed"])
        self.assertTrue(plan["human_approval_required"])
        self.assertEqual(plan["output"],
                         "new_asset_version_original_preserved")

    def test_preview_single_use(self):
        contract = ObjectRemoveContract()
        preview = contract.create_preview(preview_req(HALF))
        contract.build_apply_plan(apply_req(preview["preview_id"]))
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.build_apply_plan(apply_req(preview["preview_id"]))
        self.assertEqual(ctx.exception.code, "preview_required")

    def test_drift_refused_and_consumes_preview(self):
        drifts = [
            {"asset_id": "clip-002"},
            {"frame_end": 100},
            {"region": {"x": 481, "y": 270, "width": 960,
                        "height": 540}},
            {"context_margin_px": 65},
            {"target_kind": "vehicle"},
            {"params": params(seed=43)},
            {"params": params(dilation_px=9)},
            {"model": model(model_version="1.2.4")},
            {"model": model(weights_sha256="b" * 64)},
            {"model": model(licence_spdx="MIT")},
        ]
        for drift in drifts:
            with self.subTest(drift=drift):
                contract = ObjectRemoveContract()
                preview = contract.create_preview(preview_req(HALF))
                with self.assertRaises(ObjectRemoveContractError) as ctx:
                    contract.build_apply_plan(
                        apply_req(preview["preview_id"], **drift))
                self.assertEqual(ctx.exception.code, "preview_drift")
                self.assertEqual(contract.pending_previews, 0)

    def test_pending_preview_cap(self):
        contract = ObjectRemoveContract()
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(preview_req(HALF))
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.create_preview(preview_req(HALF))
        self.assertEqual(ctx.exception.code, "too_many_previews")

    def test_concurrent_apply_single_winner(self):
        contract = ObjectRemoveContract()
        preview = contract.create_preview(preview_req(HALF))
        results = []

        def attempt():
            try:
                contract.build_apply_plan(apply_req(preview["preview_id"]))
                results.append("ok")
            except ObjectRemoveContractError:
                results.append("refused")

        threads = [threading.Thread(target=attempt) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["ok"] + ["refused"] * 7)


class LicenceGate(unittest.TestCase):
    def assert_model_refused(self, code, **over):
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            validate_model(model(**over))
        self.assertEqual(ctx.exception.code, code)

    def test_allowed_licences_accepted(self):
        for licence in ("Apache-2.0", "MIT", "BSD-2-Clause",
                        "BSD-3-Clause", "ISC", "CC0-1.0"):
            with self.subTest(licence=licence):
                self.assertEqual(
                    validate_model(model(licence_spdx=licence))
                    ["licence_spdx"], licence)

    def test_copyleft_and_unknown_licences_refused(self):
        for licence in ("GPL-3.0-only", "AGPL-3.0-only", "LGPL-3.0-only",
                        "CC-BY-NC-4.0", "proprietary", "unknown", "",
                        "apache-2.0", None):
            with self.subTest(licence=licence):
                self.assert_model_refused("licence_refused",
                                          licence_spdx=licence)

    def test_unverified_noncommercial_unpinned_cloud_refused(self):
        self.assert_model_refused("licence_unverified",
                                  licence_verified=False)
        self.assert_model_refused("licence_unverified",
                                  licence_verified="yes")
        self.assert_model_refused("licence_no_commercial_output",
                                  commercial_output_allowed=False)
        for bad in ("latest", "A" * 64, "a" * 63, "", None, 42):
            with self.subTest(weights=bad):
                self.assert_model_refused("weights_unpinned",
                                          weights_sha256=bad)
        self.assert_model_refused("weights_bundled_refused",
                                  weights_bundled=True)
        for mode in ("cloud_api", "in_process", "", None):
            with self.subTest(mode=mode):
                self.assert_model_refused("execution_refused",
                                          execution_mode=mode)

    def test_attribution_and_identity(self):
        out = validate_model(model(attribution_required=True,
                                   attribution_text="Modèle X, Apache-2.0"))
        self.assertTrue(out["attribution_required"])
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text=None)
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text="x" * 201)
        self.assert_model_refused("attribution_missing",
                                  attribution_required=True,
                                  attribution_text="Modèle\nX injecté")
        self.assert_model_refused("attribution_unexpected",
                                  attribution_text="inutile")
        self.assert_model_refused("model_invalid", model_id="../evil")
        self.assert_model_refused("model_invalid", model_version="")

    def test_licence_gate_applies_at_preview_time(self):
        contract = ObjectRemoveContract()
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.create_preview(preview_req(
                HALF, model=model(licence_spdx="AGPL-3.0-only")))
        self.assertEqual(ctx.exception.code, "licence_refused")
        self.assertEqual(contract.pending_previews, 0)


class RegionAndParamsBounds(unittest.TestCase):
    def assert_preview_refused(self, code, mask=HALF, **over):
        contract = ObjectRemoveContract()
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.create_preview(preview_req(mask, **over))
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(contract.pending_previews, 0)

    def test_region_bounds(self):
        self.assert_preview_refused(
            "region_out_of_frame",
            region={"x": 1000, "y": 270, "width": 960, "height": 540})
        self.assert_preview_refused(
            "region_out_of_frame",
            region={"x": 480, "y": 600, "width": 960, "height": 540})
        self.assert_preview_refused(
            "region_invalid",
            region={"x": 480, "y": 270, "width": 3, "height": 540})
        self.assert_preview_refused(
            "region_invalid",
            region={"x": True, "y": 270, "width": 960, "height": 540})
        # 1500x800 / 1920x1080 = 57,9 % > 50 % : plus une retouche.
        self.assert_preview_refused(
            "region_too_large",
            region={"x": 0, "y": 0, "width": 1500, "height": 800})
        # Côté quasi plein cadre même si l'aire reste < 50 %.
        self.assert_preview_refused(
            "region_too_large",
            region={"x": 0, "y": 400, "width": 1900, "height": 100})
        self.assert_preview_refused("context_invalid",
                                    context_margin_px=7)
        self.assert_preview_refused("context_invalid",
                                    context_margin_px=257)
        self.assert_preview_refused("frame_size_invalid", frame_width=15)
        self.assert_preview_refused("frame_size_invalid",
                                    frame_height=4321)

    def test_region_exactly_half_frame_accepted(self):
        # 1000x800 dans 1600x1000 = exactement 50 % : admis (borne
        # inclusive, côtés 62,5 %/80 %), masque aspect 5:4.
        out = ObjectRemoveContract().create_preview(preview_req(
            [0.0, 1.0] * 160, mask_width=20, mask_height=16,
            frame_width=1600, frame_height=1000,
            region={"x": 300, "y": 100, "width": 1000, "height": 800}))
        self.assertEqual(out["geometry"]["region_area_fraction"], 0.5)
        self.assertIn("large_region_over_quarter_frame", out["warnings"])

    def test_target_rights_consent(self):
        self.assert_preview_refused("watermark_removal_refused",
                                    target_kind="watermark")
        self.assert_preview_refused("target_invalid",
                                    target_kind="visage")
        self.assert_preview_refused("rights_required",
                                    rights_confirmed=False)
        self.assert_preview_refused("rights_required",
                                    rights_confirmed="oui")
        self.assert_preview_refused("consent_required",
                                    target_kind="person")
        self.assert_preview_refused("consent_invalid",
                                    target_kind="person",
                                    consent_confirmed="oui")
        out = ObjectRemoveContract().create_preview(preview_req(
            HALF, target_kind="person", consent_confirmed=True))
        self.assertEqual(out["target_kind"], "person")

    def test_params_bounds_and_principles(self):
        def refused(code, **over):
            with self.assertRaises(ObjectRemoveContractError) as ctx:
                validate_params(params(**over))
            self.assertEqual(ctx.exception.code, code)

        for bad in (0.0, 0.049, 0.951, 1.0):
            refused("params_out_of_bounds", mask_threshold=bad)
        for bad in (math.nan, math.inf):
            refused("nan_or_inf", strength=bad)
        refused("params_invalid", strength=True)
        refused("params_out_of_bounds", strength=0.09)
        refused("params_out_of_bounds", strength=1.01)
        refused("params_out_of_bounds", dilation_px=65)
        refused("params_out_of_bounds", feather_px=-1)
        refused("params_out_of_bounds", steps=0)
        refused("params_out_of_bounds", steps=101)
        refused("params_out_of_bounds", seed=-1)
        refused("fill_strategy_refused", fill_strategy="prompt_generatif")
        refused("outside_region_refused", preserve_outside_region=False)
        refused("overwrite_refused", overwrite_original=True)
        refused("overwrite_refused", overwrite_original=None)
        # Bornes inclusives acceptées.
        ok = validate_params(params(mask_threshold=0.05, strength=1.0,
                                    dilation_px=64, feather_px=32,
                                    steps=100, seed=0))
        self.assertEqual(ok["steps"], 100)

    def test_mask_bounds_and_aspect(self):
        self.assert_preview_refused("mask_invalid",
                                    mask=[0.0] * 143)
        self.assert_preview_refused("mask_out_of_bounds",
                                    mask=[0.0] * 143 + [1.5])
        self.assert_preview_refused("nan_or_inf",
                                    mask=[0.0] * 143 + [math.nan])
        self.assert_preview_refused("mask_invalid",
                                    mask=[0.0] * 143 + [True])
        # Aspect 1:1 pour une région 16:9 : aperçu déformé refusé.
        self.assert_preview_refused("mask_aspect_mismatch",
                                    mask=[0.0, 1.0] * 50,
                                    mask_width=10, mask_height=10)
        # 256x65 dépasse le cap pixels (aspect carré, région carrée).
        self.assert_preview_refused("mask_too_large",
                                    mask=[0.0] * (256 * 65),
                                    mask_width=256, mask_height=65,
                                    **SQUARE)

    def test_dilation_feather_must_stay_inside_context(self):
        # Marge 64 : 60+4 = 64 admis, 61+4 = 65 refusé (la retouche
        # sortirait de la zone prévisualisée).
        out = ObjectRemoveContract().create_preview(preview_req(
            HALF, params=params(dilation_px=60, feather_px=4)))
        self.assertEqual(out["status"], "preview_ready")
        self.assert_preview_refused(
            "dilation_exceeds_context",
            params=params(dilation_px=61, feather_px=4))

    def test_closed_keys_no_defaults(self):
        contract = ObjectRemoveContract()
        req = preview_req(HALF)
        del req["region"]
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.create_preview(req)
        self.assertEqual(ctx.exception.code, "missing_keys")
        req = preview_req(HALF, prompt="enlève tout")
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.create_preview(req)
        self.assertEqual(ctx.exception.code, "unknown_keys")
        req = preview_req(HALF, schema="yourcut.autre/1")
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.create_preview(req)
        self.assertEqual(ctx.exception.code, "schema_invalid")


class ApplyGates(unittest.TestCase):
    def assert_gate_refused(self, mask, code, mask_width=16,
                            mask_height=9, **over):
        contract = ObjectRemoveContract()
        preview = contract.create_preview(
            preview_req(mask, mask_width, mask_height, **over))
        with self.assertRaises(ObjectRemoveContractError) as ctx:
            contract.build_apply_plan(
                apply_req(preview["preview_id"], **over))
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(contract.pending_previews, 0)

    def test_nothing_and_fully_removed_refused(self):
        self.assert_gate_refused([0.0] * 144, "nothing_to_remove")
        self.assert_gate_refused([1.0] * 144, "region_fully_removed")

    def test_mask_too_soft_refused(self):
        self.assert_gate_refused([0.5] * 144, "mask_too_soft")

    def test_insufficient_context_refused(self):
        # Coin 700x700 dans 1000x1000, marge 8 : contexte réel
        # (708^2-700^2)/700^2 = 2,3 % < 10 % malgré l'aperçu valide.
        self.assert_gate_refused(
            [0.0, 1.0] * 50, "insufficient_context",
            mask_width=10, mask_height=10,
            frame_width=1000, frame_height=1000,
            region={"x": 0, "y": 0, "width": 700, "height": 700},
            context_margin_px=8,
            params=params(dilation_px=4, feather_px=4))

    def test_gate_boundaries_accepted(self):
        # Retiré exactement 1 % (4/400) et 95 % (380/400), région
        # carrée avec contexte ample : dans les gates.
        for ones in (4, 380):
            mask = [1.0] * ones + [0.0] * (400 - ones)
            contract = ObjectRemoveContract()
            preview = contract.create_preview(
                preview_req(mask, 20, 20, **SQUARE))
            plan = contract.build_apply_plan(
                apply_req(preview["preview_id"], **SQUARE))
            self.assertEqual(plan["status"], "apply_plan_ready")


if __name__ == "__main__":
    unittest.main()
