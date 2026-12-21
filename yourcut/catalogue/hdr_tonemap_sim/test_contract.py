"""Tests du contrat tone mapping HDR->SDR : références + refus."""

import copy
import json
import math
import unittest

from .contract import (
    HIST_BINS,
    MAX_PIXELS,
    SCHEMA,
    TonemapContractError,
    hlg_decode_scene,
    pq_decode_nits,
    pq_encode_nits,
    preview_tonemap,
)


def req(pixels, width=None, height=1, **over):
    base = {
        "schema": SCHEMA,
        "width": width if width is not None else len(pixels),
        "height": height,
        "pixels": pixels,
        "source": {
            "color_space": "rec2020_pq",
            "transfer": "pq",
            "peak_nits": 1000.0,
            "mastering_peak_nits": 1000.0,
            "maxcll_nits": 1000.0,
            "maxfall_nits": 400.0,
            "reference_white_nits": 203.0,
        },
        "target": {
            "color_space": "rec709",
            "transfer": "bt1886",
            "peak_nits": 100.0,
        },
        "tonemap": {
            "operator": "bt2390",
            "exposure_ev": 0.0,
            "target_white_level": 0.75,
            "knee": 0.85,
            "black_lift": 0.0,
            "saturation": 1.0,
            "gamut_clip_policy": "clip",
        },
    }
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key].update(value)
        else:
            base[key] = value
    return base


def hlg_req(pixels, **over):
    base = req(pixels,
               source={"color_space": "rec2020_hlg", "transfer": "hlg",
                       "mastering_peak_nits": None,
                       "maxcll_nits": None, "maxfall_nits": None},
               tonemap={"operator": "hlg_ootf", "knee": None})
    for key, value in over.items():
        if isinstance(value, dict):
            base[key].update(value)
        else:
            base[key] = value
    return base


class ReferenceMath(unittest.TestCase):
    def test_pq_known_points(self):
        # Points ST 2084 connus : 100 nits ~ 0.508, 1000 ~ 0.7518.
        self.assertEqual(pq_decode_nits(0.0), 0.0)
        self.assertEqual(pq_decode_nits(1.0), 10000.0)
        self.assertAlmostEqual(pq_encode_nits(100.0), 0.508078, places=5)
        self.assertAlmostEqual(pq_encode_nits(1000.0), 0.751827, places=5)
        self.assertAlmostEqual(pq_decode_nits(0.5), 92.246, places=2)
        for nits in (1.0, 50.0, 203.0, 4000.0):
            self.assertAlmostEqual(pq_decode_nits(pq_encode_nits(nits)),
                                   nits, places=6)

    def test_hlg_known_points(self):
        self.assertEqual(hlg_decode_scene(0.0), 0.0)
        self.assertAlmostEqual(hlg_decode_scene(0.5), 1.0 / 12.0)
        self.assertAlmostEqual(hlg_decode_scene(1.0), 1.0, places=6)

    def test_anchor_exact_for_anchored_operators(self):
        for operator, knee in (("bt2390", 0.85), ("bt2446_a", None),
                               ("reinhard", None),
                               ("aces_fitted", None)):
            out = preview_tonemap(req(
                [(0.5, 0.5, 0.5)],
                tonemap={"operator": operator, "knee": knee}))
            self.assertAlmostEqual(
                out["anchor"]["target_white_level_actual"], 0.75,
                places=5, msg=operator)
            self.assertAlmostEqual(out["anchor"]["error"], 0.0,
                                   places=5, msg=operator)

    def test_curve_monotonic_bounded_and_reference_sample(self):
        out = preview_tonemap(req([(0.5, 0.5, 0.5)]))
        levels = [s["output_level"] for s in out["curve_samples"]]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(levels[0], 0.0)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in levels))
        # Échantillon 203 nits = blanc de référence déclaré -> 0.75.
        sample = [s for s in out["curve_samples"]
                  if s["input_nits"] == 203.0][0]
        self.assertAlmostEqual(sample["output_level"], 0.75, places=6)
        self.assertAlmostEqual(sample["output_nits_equiv"], 75.0,
                               places=3)
        # Domaine PQ : les hautes lumières ne sont pas écrasées dès
        # 400 nits, et le pic déclaré 1000 nits reste sous 1.0
        # (rolloff), au-dessus de 0.9.
        by_nits = {s["input_nits"]: s["output_level"]
                   for s in out["curve_samples"]}
        self.assertLess(by_nits[400.0], 0.9)
        self.assertTrue(0.9 < by_nits[1000.0] < 1.0)

    def test_black_and_reference_white_pixels(self):
        grey_ref = pq_encode_nits(203.0)
        out = preview_tonemap(req([(0.0, 0.0, 0.0),
                                   (grey_ref,) * 3]))
        self.assertAlmostEqual(out["scopes_before"]["mean_luma_nits"],
                               101.5, places=3)
        self.assertEqual(out["scopes_before"]
                         ["over_reference_white_pct"], 0.0)
        # Luma encodée BT.1886 du blanc de référence : 0.75^(1/2.4),
        # moyennée avec le noir.
        expected = 0.5 * 0.75 ** (1.0 / 2.4)
        self.assertAlmostEqual(out["scopes_after"]["mean_encoded_luma"],
                               expected, places=5)
        self.assertEqual(out["warnings"], [])

    def test_black_lift_shifts_anchor_and_is_reported(self):
        out = preview_tonemap(req([(0.0, 0.0, 0.0)],
                                  tonemap={"black_lift": 0.1}))
        # Noir -> lift ; encodé BT.1886 : 0.1^(1/2.4).
        self.assertAlmostEqual(out["scopes_after"]["mean_encoded_luma"],
                               0.1 ** (1.0 / 2.4), places=5)
        self.assertAlmostEqual(
            out["anchor"]["target_white_level_actual"],
            0.1 + 0.9 * 0.75, places=6)
        self.assertIn("anchor_error_over_0_02", out["warnings"])

    def test_exposure_shifts_curve_up(self):
        base = preview_tonemap(req([(0.5, 0.5, 0.5)]))
        exposed = preview_tonemap(req([(0.5, 0.5, 0.5)],
                                      tonemap={"exposure_ev": 1.0}))
        self.assertGreater(
            exposed["curve_samples"][5]["output_level"],
            base["curve_samples"][5]["output_level"])
        # L'ancre est fixe : +1 EV déplace le blanc de référence
        # au-dessus du niveau déclaré, écart rapporté (pas masqué).
        self.assertGreater(
            exposed["anchor"]["target_white_level_actual"], 0.75)
        self.assertGreater(exposed["anchor"]["error"], 0.02)
        self.assertIn("anchor_error_over_0_02", exposed["warnings"])

    def test_hlg_preview_and_ootf_anchor_approx(self):
        out = preview_tonemap(hlg_req([(0.5, 0.5, 0.5), (1.0, 1.0, 1.0)]))
        # 0.5 -> 1000/12 nits ; 1.0 -> ~1000 nits ; moyenne ~541.667.
        self.assertAlmostEqual(out["scopes_before"]["mean_luma_nits"],
                               (1000.0 / 12.0 + 1000.0) / 2.0, places=2)
        self.assertEqual(out["source"]["mastering_peak_nits"], None)
        levels = [s["output_level"] for s in out["curve_samples"]]
        self.assertEqual(levels, sorted(levels))

    def test_out_of_gamut_clip_vs_soft_desaturate(self):
        # Rouge Rec.2020 saturé au pic : hors gamut Rec.709.
        pixels = [(pq_encode_nits(1000.0), 0.0, 0.0)]
        clipped = preview_tonemap(req(pixels))
        self.assertEqual(clipped["scopes_after"]["out_of_gamut_pct"],
                         100.0)
        self.assertGreater(
            clipped["scopes_after"]["clipped_channel_count"], 0)
        self.assertIn("out_of_gamut_after_matrix", clipped["warnings"])
        soft = preview_tonemap(req(
            pixels, tonemap={"gamut_clip_policy": "soft_desaturate"}))
        self.assertEqual(soft["scopes_after"]["out_of_gamut_pct"], 100.0)
        self.assertEqual(soft["scopes_after"]["clipped_channel_count"], 0)
        self.assertEqual(soft["scopes_after"]["gamut_touched_pct"], 100.0)

    def test_saturation_zero_gives_neutral_grey(self):
        out = preview_tonemap(req(
            [(pq_encode_nits(1000.0), 0.0, 0.0)],
            tonemap={"saturation": 0.0}))
        self.assertEqual(out["scopes_after"]["out_of_gamut_pct"], 0.0)

    def test_over_declared_peak_counted_not_refused(self):
        out = preview_tonemap(req([(1.0, 1.0, 1.0)]))  # 10000 > 1000
        self.assertEqual(out["scopes_before"]["max_luma_nits"], 10000.0)
        self.assertEqual(
            out["scopes_before"]["over_declared_peak_pct"], 100.0)
        self.assertIn("pixels_over_declared_peak", out["warnings"])
        self.assertLessEqual(out["scopes_after"]["max_encoded_luma"], 1.0)

    def test_srgb_target_encoding(self):
        grey_ref = pq_encode_nits(203.0)
        out = preview_tonemap(req(
            [(grey_ref,) * 3],
            target={"color_space": "srgb", "transfer": "srgb"}))
        # Niveau linéaire 0.75 -> OETF sRGB piecewise.
        expected = 1.055 * 0.75 ** (1.0 / 2.4) - 0.055
        self.assertAlmostEqual(out["scopes_after"]["mean_encoded_luma"],
                               expected, places=5)

    def test_scopes_bounded_no_pixels_deterministic(self):
        pixels = [(0.25, 0.5, 0.75)] * MAX_PIXELS
        request = req(pixels, width=128, height=128)
        out = preview_tonemap(request)
        self.assertNotIn("pixels", out)
        self.assertEqual(len(out["scopes_before"]
                             ["histogram_pq_code"]["luma_fractions"]),
                         HIST_BINS)
        self.assertLessEqual(len(out["scopes_after"]
                                 ["waveform_luma_mean_pct"]), 64)
        payload = json.dumps(out)
        self.assertLess(len(payload), 16384)
        self.assertEqual(out, preview_tonemap(copy.deepcopy(request)))


class Refusals(unittest.TestCase):
    def assert_refused(self, request, code):
        with self.assertRaises(TonemapContractError) as ctx:
            preview_tonemap(request)
        self.assertEqual(ctx.exception.code, code)

    def test_space_and_transfer_declaration(self):
        self.assert_refused(req([(0, 0, 0)],
                                source={"color_space": None}),
                            "missing_source_space")
        self.assert_refused(req([(0, 0, 0)],
                                source={"color_space": "rec709"}),
                            "unknown_source_space")
        self.assert_refused(req([(0, 0, 0)],
                                source={"color_space": ["rec2020_pq"]}),
                            "unknown_source_space")
        # PQ déclaré avec transfert HLG : jamais deviné/corrigé.
        self.assert_refused(req([(0, 0, 0)],
                                source={"transfer": "hlg"}),
                            "transfer_mismatch")
        self.assert_refused(req([(0, 0, 0)],
                                target={"color_space": "rec2020_pq",
                                        "transfer": "pq"}),
                            "target_not_sdr")
        self.assert_refused(req([(0, 0, 0)],
                                target={"transfer": "srgb"}),
                            "transfer_mismatch")

    def test_operator_compatibility(self):
        self.assert_refused(req([(0, 0, 0)],
                                tonemap={"operator": "filmic"}),
                            "unknown_operator")
        self.assert_refused(req([(0, 0, 0)],
                                tonemap={"operator": "hlg_ootf",
                                         "knee": None}),
                            "incompatible_operator")
        self.assert_refused(hlg_req([(0, 0, 0)],
                                    tonemap={"operator": "bt2390",
                                             "knee": 0.85}),
                            "incompatible_operator")
        self.assert_refused(hlg_req([(0, 0, 0)],
                                    tonemap={"operator": "bt2446_a",
                                             "knee": None}),
                            "incompatible_operator")

    def test_parameters_bounded_explicit_applicable(self):
        for over, code in (
                ({"exposure_ev": 4.1}, "parameter_out_of_bounds"),
                ({"exposure_ev": True}, "parameter_invalid"),
                ({"target_white_level": 0.49},
                 "parameter_out_of_bounds"),
                ({"saturation": 1.51}, "parameter_out_of_bounds"),
                ({"black_lift": -0.01}, "parameter_out_of_bounds"),
                ({"knee": None}, "missing_parameter"),
                ({"knee": 0.7}, "anchor_invalid"),  # knee < ancre 0.75
                ({"gamut_clip_policy": "ignore"},
                 "unknown_gamut_policy")):
            self.assert_refused(req([(0, 0, 0)], tonemap=over), code)
        # knee fourni à un opérateur qui ne l'utilise pas : refus.
        self.assert_refused(req([(0, 0, 0)],
                                tonemap={"operator": "reinhard",
                                         "knee": 0.85}),
                            "inapplicable_parameter")
        request = req([(0, 0, 0)])
        del request["tonemap"]["saturation"]
        self.assert_refused(request, "missing_parameter")
        request = req([(0, 0, 0)])
        request["tonemap"]["lut_path"] = "/tmp/x.cube"
        self.assert_refused(request, "unknown_keys")

    def test_metadata_fail_closed(self):
        self.assert_refused(req([(0, 0, 0)],
                                source={"mastering_peak_nits": None}),
                            "metadata_missing")
        self.assert_refused(req([(0, 0, 0)],
                                source={"maxcll_nits": 2000.0}),
                            "metadata_inconsistent")
        self.assert_refused(req([(0, 0, 0)],
                                source={"maxfall_nits": 1001.0}),
                            "metadata_inconsistent")
        self.assert_refused(req([(0, 0, 0)],
                                source={"maxcll_nits": None}),
                            "metadata_inconsistent")  # maxfall orphelin
        self.assert_refused(hlg_req([(0, 0, 0)],
                                    source={"maxcll_nits": 1000.0}),
                            "metadata_not_applicable")
        self.assert_refused(req([(0, 0, 0)],
                                source={"peak_nits": 99.0}),
                            "parameter_out_of_bounds")
        self.assert_refused(req([(0, 0, 0)],
                                source={"reference_white_nits": 1000.0}),
                            "parameter_out_of_bounds")
        self.assert_refused(req([(0, 0, 0)],
                                target={"peak_nits": 400.0},
                                source={"peak_nits": 400.0,
                                        "maxcll_nits": 400.0}),
                            "target_peak_not_lower")

    def test_pixels_and_schema_fail_closed(self):
        self.assert_refused(req([(math.nan, 0, 0)]), "nan_or_inf")
        self.assert_refused(req([(0, 0, 0), (math.inf, 0, 0)]),
                            "nan_or_inf")
        self.assert_refused(req([(True, 0, 0)]), "pixels_invalid")
        self.assert_refused(req([(1.01, 0, 0)]),
                            "value_out_of_hard_range")
        self.assert_refused(req([(-0.1, 0, 0)]),
                            "value_out_of_hard_range")
        self.assert_refused(req([(0, 0, 0)], width=2), "pixels_invalid")
        request = req([(0, 0, 0)])
        request["schema"] = "yourcut.hdr-tonemap/2"
        self.assert_refused(request, "schema_invalid")
        request = req([(0, 0, 0)])
        request["render"] = True
        self.assert_refused(request, "unknown_keys")
        self.assert_refused("pas un objet", "request_invalid")
        self.assert_refused(req([(0, 0, 0)] * 4, width=257, height=1),
                            "dimensions_invalid")


if __name__ == "__main__":
    unittest.main()
