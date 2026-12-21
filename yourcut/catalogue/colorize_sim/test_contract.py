"""Tests du contrat colorisation IA (logique pure, aucun modèle)."""

import copy
import math
import unittest

from yourcut.catalogue.colorize_sim.contract import (
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    ColorizeContract,
    ColorizeContractError,
)


def valid_model(**overrides):
    model = {
        "model_id": "example/colorize-net",
        "model_version": "1.2.0",
        "weights_sha256": "a" * 64,
        "licence_spdx": "Apache-2.0",
        "licence_verified": True,
        "commercial_output_allowed": True,
        "attribution_required": False,
        "attribution_text": None,
        "weights_bundled": False,
        "execution_mode": "separate_process_local",
    }
    model.update(overrides)
    return model


def valid_params(**overrides):
    params = {
        "strength": 0.8,
        "saturation": 1.0,
        "temperature": 0.0,
        "preserve_luma": True,
        "disclosure_label": True,
        "era_hint": "1920s_1940s",
        "output_colorspace": "rec709",
    }
    params.update(overrides)
    return params


def valid_preview(**overrides):
    # 2x2 : luma variée, chroma modérée -> sortie colorée, en gamut.
    request = {
        "schema": SCHEMA,
        "asset_id": "archive-001",
        "frame_start": 0,
        "frame_end": 0,
        "source_grayscale_confirmed": True,
        "source_mean_saturation": 0.0,
        "source_rights_confirmed": True,
        "interpretation_acknowledged": True,
        "model": valid_model(),
        "params": valid_params(),
        "width": 2,
        "height": 2,
        "pixels": [[0.5, 0.1, -0.1], [0.4, -0.1, 0.1],
                   [0.6, 0.05, 0.05], [0.3, -0.05, -0.05]],
    }
    request.update(overrides)
    return request


def apply_from(preview_request, preview, **overrides):
    request = {key: copy.deepcopy(preview_request[key]) for key in (
        "schema", "asset_id", "frame_start", "frame_end",
        "source_grayscale_confirmed", "source_mean_saturation",
        "source_rights_confirmed", "interpretation_acknowledged",
        "model", "params")}
    request["preview_id"] = preview["preview_id"]
    request["preview_reviewed"] = True
    request.update(overrides)
    return request


class ColorizeContractTests(unittest.TestCase):
    def setUp(self):
        self.contract = ColorizeContract()

    def assertRefused(self, code, fn, request):
        with self.assertRaises(ColorizeContractError) as ctx:
            fn(request)
        self.assertEqual(ctx.exception.code, code)

    # --- chemin heureux -------------------------------------------------
    def test_preview_then_apply_plan(self):
        req = valid_preview()
        preview = self.contract.create_preview(req)
        self.assertEqual(preview["status"], "preview_ready")
        self.assertFalse(preview["model_executed"])
        self.assertFalse(preview["render_executed"])
        self.assertTrue(preview["preview_review_required"])
        self.assertIn("colors_are_interpretation_not_history",
                      preview["warnings"])
        self.assertEqual(preview["stats"]["max_luma_error"], 0.0)
        self.assertGreater(preview["stats"]["mean_chroma"], 0.01)
        plan = self.contract.build_apply_plan(apply_from(req, preview))
        self.assertEqual(plan["status"], "apply_plan_ready")
        self.assertFalse(plan["model_executed"])
        self.assertFalse(plan["render_executed"])
        self.assertTrue(plan["human_approval_required"])
        self.assertTrue(plan["disclosure_label_required"])
        self.assertEqual(self.contract.pending_previews, 0)

    def test_temperature_shifts_chroma(self):
        cold = self.contract.create_preview(valid_preview())
        warm_req = valid_preview(params=valid_params(temperature=0.2))
        warm = self.contract.create_preview(warm_req)
        self.assertNotEqual(cold["stats"]["mean_chroma"],
                            warm["stats"]["mean_chroma"])

    def test_multiframe_warns_temporal_unverified(self):
        preview = self.contract.create_preview(
            valid_preview(frame_end=100))
        self.assertIn("temporal_coherence_unverified",
                      preview["warnings"])

    # --- licence modèle ---------------------------------------------------
    def test_licence_allowlist(self):
        for licence in ("GPL-3.0", "AGPL-3.0", "CC-BY-NC-4.0",
                        "proprietary", "unknown", None):
            with self.subTest(licence=licence):
                self.assertRefused(
                    "licence_refused", self.contract.create_preview,
                    valid_preview(model=valid_model(licence_spdx=licence)))

    def test_licence_gates(self):
        cases = [
            ({"licence_verified": False}, "licence_unverified"),
            ({"licence_verified": 1}, "licence_unverified"),
            ({"commercial_output_allowed": False},
             "licence_no_commercial_output"),
            ({"weights_sha256": "latest"}, "weights_unpinned"),
            ({"weights_sha256": "A" * 64}, "weights_unpinned"),
            ({"weights_bundled": True}, "weights_bundled_refused"),
            ({"execution_mode": "cloud"}, "execution_refused"),
            ({"model_id": "../evil"}, "model_invalid"),
            ({"attribution_required": True}, "attribution_missing"),
            ({"attribution_text": "x"}, "attribution_unexpected"),
        ]
        for overrides, code in cases:
            with self.subTest(overrides=overrides):
                self.assertRefused(
                    code, self.contract.create_preview,
                    valid_preview(model=valid_model(**overrides)))

    def test_attribution_ok(self):
        preview = self.contract.create_preview(valid_preview(
            model=valid_model(attribution_required=True,
                              attribution_text="Modèle X, Apache-2.0")))
        self.assertIn("model_attribution_must_be_shown",
                      preview["warnings"])

    # --- source -----------------------------------------------------------
    def test_source_gates(self):
        cases = [
            ({"source_grayscale_confirmed": False},
             "source_not_grayscale"),
            ({"source_rights_confirmed": False},
             "source_rights_unconfirmed"),
            ({"interpretation_acknowledged": False},
             "interpretation_not_acknowledged"),
            ({"source_mean_saturation": 1.5}, "source_out_of_bounds"),
            ({"source_mean_saturation": True}, "source_invalid"),
            ({"source_mean_saturation": float("nan")}, "nan_or_inf"),
        ]
        for overrides, code in cases:
            with self.subTest(overrides=overrides):
                self.assertRefused(code, self.contract.create_preview,
                                   valid_preview(**overrides))

    def test_already_color_refused_at_apply(self):
        req = valid_preview(source_mean_saturation=0.4)
        preview = self.contract.create_preview(req)
        self.assertIn("source_already_color_will_be_refused",
                      preview["warnings"])
        self.assertRefused("source_already_color",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    # --- paramètres bornés --------------------------------------------------
    def test_params_bounds(self):
        cases = [
            ({"strength": 0.0}, "params_out_of_bounds"),
            ({"strength": 1.1}, "params_out_of_bounds"),
            ({"saturation": -0.1}, "params_out_of_bounds"),
            ({"saturation": 1.6}, "params_out_of_bounds"),
            ({"temperature": 0.21}, "params_out_of_bounds"),
            ({"temperature": -0.21}, "params_out_of_bounds"),
            ({"strength": True}, "params_invalid"),
            ({"strength": float("inf")}, "nan_or_inf"),
            ({"preserve_luma": False}, "luma_not_preserved"),
            ({"disclosure_label": False}, "disclosure_required"),
            ({"era_hint": "1800s"}, "params_invalid"),
            ({"output_colorspace": "bt2020"}, "params_invalid"),
        ]
        for overrides, code in cases:
            with self.subTest(overrides=overrides):
                self.assertRefused(
                    code, self.contract.create_preview,
                    valid_preview(params=valid_params(**overrides)))

    def test_params_at_bounds_accepted(self):
        preview = self.contract.create_preview(valid_preview(
            params=valid_params(strength=1.0, saturation=1.5,
                                temperature=-0.2)))
        self.assertEqual(preview["params"]["saturation"], 1.5)

    def test_closed_keys_no_defaults(self):
        req = valid_preview()
        del req["params"]["strength"]
        self.assertRefused("missing_keys", self.contract.create_preview,
                           req)
        req = valid_preview(extra=1)
        self.assertRefused("unknown_keys", self.contract.create_preview,
                           req)
        req = valid_preview(schema="yourcut.colorize/2")
        self.assertRefused("schema_invalid", self.contract.create_preview,
                           req)

    # --- échantillon --------------------------------------------------------
    def test_pixels_validation(self):
        cases = [
            ({"width": 0}, "pixels_invalid"),
            ({"width": True}, "pixels_invalid"),
            ({"width": 200, "height": 200,
              "pixels": [[0.5, 0.0, 0.0]] * 40000}, "pixels_too_large"),
            ({"pixels": [[0.5, 0.0, 0.0]]}, "pixels_invalid"),
            ({"pixels": [[0.5, 0.0]] * 4}, "pixels_invalid"),
            ({"pixels": [[1.5, 0.0, 0.0]] * 4}, "pixels_out_of_bounds"),
            ({"pixels": [[0.5, 0.6, 0.0]] * 4}, "pixels_out_of_bounds"),
            ({"pixels": [[0.5, float("nan"), 0.0]] * 4}, "nan_or_inf"),
        ]
        for overrides, code in cases:
            with self.subTest(overrides=str(overrides)[:60]):
                self.assertRefused(code, self.contract.create_preview,
                                   valid_preview(**overrides))

    # --- gates d'application --------------------------------------------------
    def test_still_gray_refused(self):
        req = valid_preview(pixels=[[0.5, 0.0, 0.0]] * 4)
        preview = self.contract.create_preview(req)
        self.assertIn("output_still_gray_will_be_refused",
                      preview["warnings"])
        self.assertRefused("output_still_gray",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    def test_garish_refused(self):
        # chroma 0.5/0.5, gain 1 -> magnitude ~0.707 > 0.45
        req = valid_preview(
            params=valid_params(strength=1.0),
            pixels=[[0.5, 0.35, 0.35]] * 4)
        preview = self.contract.create_preview(req)
        self.assertRefused("output_garish",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    def test_clipped_refused(self):
        # gain 1.5 sur chroma 0.4 -> écrêtage 100 %, magnitude 0.5
        # mais mean_chroma écrêtée 0.5 > 0.45 : garish jugé avant.
        # Chroma asymétrique pour isoler l'écrêtage : u écrêté,
        # magnitude finale sqrt(0.5^2+0^2)=0.5... utiliser 1 pixel
        # écrêté sur 4 (25 % > 20 %) et 3 pixels modérés.
        pixels = [[0.5, 0.4, 0.0], [0.5, 0.05, 0.0],
                  [0.5, 0.05, 0.0], [0.5, 0.05, 0.0]]
        req = valid_preview(
            params=valid_params(strength=1.0, saturation=1.5),
            pixels=pixels)
        preview = self.contract.create_preview(req)
        self.assertEqual(preview["stats"]["clipped_fraction"], 0.25)
        self.assertRefused("chroma_clipped",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    def test_out_of_gamut_refused(self):
        # luma haute + forte chroma bleue -> B > 1 sur tous les pixels,
        # magnitude 0.3 (pas criarde), pas d'écrêtage chroma.
        req = valid_preview(
            params=valid_params(strength=1.0),
            pixels=[[0.9, 0.3, 0.0]] * 4)
        preview = self.contract.create_preview(req)
        self.assertEqual(preview["stats"]["out_of_gamut_fraction"], 1.0)
        self.assertRefused("out_of_gamut",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    def test_crushed_source_refused(self):
        req = valid_preview(pixels=[[0.0, 0.1, 0.0], [1.0, 0.1, 0.0],
                                    [0.0, 0.1, 0.0], [1.0, 0.1, 0.0]])
        preview = self.contract.create_preview(req)
        self.assertRefused("source_crushed",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    # --- fail-closed aperçu ---------------------------------------------------
    def test_apply_without_preview_refused(self):
        req = valid_preview()
        fake = {"preview_id": "czp-9999-000000000000"}
        self.assertRefused("preview_required",
                           self.contract.build_apply_plan,
                           apply_from(req, fake))

    def test_not_reviewed_keeps_preview(self):
        req = valid_preview()
        preview = self.contract.create_preview(req)
        self.assertRefused("preview_not_reviewed",
                           self.contract.build_apply_plan,
                           apply_from(req, preview,
                                      preview_reviewed=False))
        plan = self.contract.build_apply_plan(apply_from(req, preview))
        self.assertEqual(plan["status"], "apply_plan_ready")

    def test_preview_single_use(self):
        req = valid_preview()
        preview = self.contract.create_preview(req)
        self.contract.build_apply_plan(apply_from(req, preview))
        self.assertRefused("preview_required",
                           self.contract.build_apply_plan,
                           apply_from(req, preview))

    def test_drift_refused_and_consumes(self):
        req = valid_preview()
        preview = self.contract.create_preview(req)
        drifted = apply_from(req, preview)
        drifted["params"] = valid_params(strength=0.9)
        self.assertRefused("preview_drift",
                           self.contract.build_apply_plan, drifted)
        self.assertEqual(self.contract.pending_previews, 0)

    def test_licence_drift_refused(self):
        req = valid_preview()
        preview = self.contract.create_preview(req)
        drifted = apply_from(req, preview)
        drifted["model"] = valid_model(licence_spdx="MIT")
        self.assertRefused("preview_drift",
                           self.contract.build_apply_plan, drifted)

    def test_too_many_previews(self):
        for _ in range(MAX_PENDING_PREVIEWS):
            self.contract.create_preview(valid_preview())
        self.assertRefused("too_many_previews",
                           self.contract.create_preview, valid_preview())

    def test_frames_validation(self):
        for overrides in ({"frame_start": -1}, {"frame_start": True},
                          {"frame_start": 10, "frame_end": 5},
                          {"frame_end": 2_000_000}):
            with self.subTest(overrides=overrides):
                self.assertRefused("frame_invalid",
                                   self.contract.create_preview,
                                   valid_preview(**overrides))

    def test_huge_number_refused_not_crash(self):
        req = valid_preview(params=valid_params(strength=10 ** 400))
        self.assertRefused("params_invalid", self.contract.create_preview,
                           req)
        self.assertFalse(math.isnan(0.0))  # sanity


if __name__ == "__main__":
    unittest.main()
