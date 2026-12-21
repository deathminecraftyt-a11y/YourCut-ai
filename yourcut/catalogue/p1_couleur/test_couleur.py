"""Tests purs du contrat P1 couleur — aucun fichier, aucun moteur, aucun réseau."""
import unittest

from yourcut.catalogue.p1_couleur.couleur import (
    ColorSpaceDef, CouleurError, DisplayView, LookDef, OcioConfig, Qualifier,
    ScopeRequest, ViewTransformDef, aces_config, histogram, legal_range_check,
    matte_stats, parade_rgb, plan_pipeline, qualifier_matte, vectorscope, waveform,
)


def code_of(fn):
    try:
        fn()
    except CouleurError as e:
        return e.code
    raise AssertionError("aucune CouleurError levée")


class TestOcioConfig(unittest.TestCase):
    def test_aces_preset_roles(self):
        cfg = aces_config("1.3")
        self.assertEqual(cfg.role_space("scene_linear").name, "ACEScg")
        self.assertEqual(cfg.role_space("interchange_scene").name, "ACES2065-1")
        self.assertEqual(cfg.find_view("Rec.709", "ACES 1.3").view_transform,
                         "ACES 1.3 Output Transform")

    def test_aces_version_changes_hash(self):
        self.assertNotEqual(aces_config("1.3").config_hash, aces_config("2.0").config_hash)
        self.assertEqual(aces_config("1.3").config_hash, aces_config("1.3").config_hash)
        self.assertEqual(code_of(lambda: aces_config("0.7")), "unsupported_aces_version")

    def test_roundtrip_dict(self):
        cfg = aces_config("2.0")
        self.assertEqual(OcioConfig.from_dict(cfg.to_dict()).config_hash, cfg.config_hash)

    def test_unknown_field_rejected(self):
        d = aces_config().to_dict()
        d["surprise"] = 1
        self.assertEqual(code_of(lambda: OcioConfig.from_dict(d)), "unknown_field")

    def test_duplicate_colorspace_case_insensitive(self):
        spaces = (ColorSpaceDef("ACEScg"), ColorSpaceDef("acescg"))
        self.assertEqual(code_of(lambda: OcioConfig(
            "x", "2.3", spaces, roles={"scene_linear": "ACEScg"})),
            "duplicate_colorspace")

    def test_missing_scene_linear_and_bad_refs(self):
        base = dict(name="x", ocio_version="2.3",
                    colorspaces=(ColorSpaceDef("ACEScg"),))
        self.assertEqual(code_of(lambda: OcioConfig(**base)), "missing_role")
        self.assertEqual(code_of(lambda: OcioConfig(
            roles={"scene_linear": "Nope"}, **base)), "unknown_colorspace")
        self.assertEqual(code_of(lambda: OcioConfig(
            roles={"scene_linear": "ACEScg", "role_libre": "ACEScg"}, **base)),
            "unknown_role")

    def test_ocio_v1_rejected(self):
        self.assertEqual(code_of(lambda: OcioConfig(
            "x", "1.1", (ColorSpaceDef("ACEScg"),),
            roles={"scene_linear": "ACEScg"})), "unsupported_ocio_version")

    def test_view_exactly_one_route(self):
        self.assertEqual(code_of(lambda: DisplayView("V")), "invalid_view")
        self.assertEqual(code_of(lambda: DisplayView(
            "V", view_transform="T", display_space="S")), "invalid_view")
        self.assertEqual(code_of(lambda: DisplayView(
            "V", display_space="S", look="L")), "invalid_view")

    def test_data_space_rules(self):
        self.assertEqual(code_of(lambda: ColorSpaceDef("M", "srgb", is_data=True)),
                         "data_not_linear")
        cfg_spaces = (ColorSpaceDef("ACEScg"),
                      ColorSpaceDef("Raw Data", is_data=True))
        self.assertEqual(code_of(lambda: OcioConfig(
            "x", "2.3", cfg_spaces,
            roles={"scene_linear": "Raw Data"})), "role_is_data")


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.cfg = aces_config("1.3")

    def test_display_plan_order(self):
        plan = plan_pipeline(self.cfg, "Linear Rec.709", display="Rec.709",
                             view="ACES 1.3", output_space="Rec.709 Display")
        self.assertEqual([s.kind for s in plan.steps],
                         ["input_transform", "view_transform", "display_encoding"])
        self.assertEqual(plan.working_space, "ACEScg")
        self.assertTrue(plan.plan_hash.startswith("sha256:"))

    def test_display_requires_explicit_view_and_output(self):
        self.assertEqual(code_of(lambda: plan_pipeline(self.cfg, "ACEScg")),
                         "missing_display_view")
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "ACEScg", display="Rec.709", view="ACES 1.3")),
            "missing_output_space")
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "ACEScg", display="Rec.709", view="Nope",
            output_space="Rec.709 Display")), "unknown_view")

    def test_interchange_ap0_no_view_transform(self):
        plan = plan_pipeline(self.cfg, "ACEScg", purpose="interchange")
        self.assertEqual(plan.output_space, "ACES2065-1")
        self.assertEqual([s.kind for s in plan.steps], ["interchange_conversion"])
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "ACEScg", purpose="interchange",
            output_space="Rec.709 Display")), "interchange_not_ap0")
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "ACEScg", purpose="interchange", view="ACES 1.3")),
            "interchange_has_view")

    def test_data_identity_only(self):
        plan = plan_pipeline(self.cfg, "Raw Data", purpose="data")
        self.assertEqual([s.kind for s in plan.steps], ["identity"])
        self.assertEqual(code_of(lambda: plan_pipeline(self.cfg, "Raw Data")),
                         "data_mismatch")
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "Raw Data", purpose="data", output_space="ACEScg")),
            "data_not_identity")

    def test_pq_needs_peak_nits(self):
        kw = dict(display="Rec.2020 PQ", view="ACES 1.3",
                  output_space="Rec.2020 PQ Display")
        self.assertEqual(code_of(lambda: plan_pipeline(self.cfg, "ACEScg", **kw)),
                         "pq_needs_peak_nits")
        plan = plan_pipeline(self.cfg, "ACEScg", peak_nits=1000, **kw)
        self.assertEqual(plan.peak_nits, 1000.0)
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "ACEScg", display="Rec.709", view="ACES 1.3",
            output_space="Rec.709 Display", peak_nits=1000)), "peak_nits_on_sdr")

    def test_log_grading_needs_explicit_opt_in(self):
        kw = dict(working_space="ACEScct", display="Rec.709", view="ACES 1.3",
                  output_space="Rec.709 Display")
        self.assertEqual(code_of(lambda: plan_pipeline(self.cfg, "ACEScg", **kw)),
                         "working_not_linear")
        plan = plan_pipeline(self.cfg, "ACEScg", allow_log_grading=True, **kw)
        self.assertEqual(plan.working_space, "ACEScct")

    def test_look_before_view_transform_and_process_space(self):
        cfg = OcioConfig.from_dict({**self.cfg.to_dict(),
                                    "looks": [{"name": "Film Look",
                                               "process_space": "ACEScg"}]})
        plan = plan_pipeline(cfg, "ACEScg", display="Rec.709", view="ACES 1.3",
                             output_space="Rec.709 Display", look="Film Look")
        self.assertEqual([s.kind for s in plan.steps],
                         ["look", "view_transform", "display_encoding"])
        cfg_bad = OcioConfig.from_dict({**self.cfg.to_dict(),
                                        "looks": [{"name": "L",
                                                   "process_space": "ACEScct"}]})
        self.assertEqual(code_of(lambda: plan_pipeline(
            cfg_bad, "ACEScg", display="Rec.709", view="ACES 1.3",
            output_space="Rec.709 Display", look="L")), "look_process_space")

    def test_raw_view_output_imposed(self):
        plan = plan_pipeline(self.cfg, "ACEScg", display="sRGB", view="Raw")
        self.assertEqual(plan.output_space, "sRGB Display")
        self.assertEqual(code_of(lambda: plan_pipeline(
            self.cfg, "ACEScg", display="sRGB", view="Raw",
            output_space="Rec.709 Display")), "raw_view_output_mismatch")


class TestScopes(unittest.TestCase):
    def test_measurement_point_required(self):
        self.assertEqual(code_of(lambda: ScopeRequest("histogram", "partout")),
                         "invalid_measurement_point")
        self.assertEqual(code_of(lambda: ScopeRequest("waveform", "grading")),
                         "missing_width")

    def test_histogram_overflow_not_clamped(self):
        req = ScopeRequest("histogram", "scene_linear", bins=16)
        out = histogram([(0.0, 0.5, 1.0), (2.0, -0.5, 0.5)], req)
        self.assertEqual(out["r"]["over"], 1)
        self.assertEqual(out["g"]["under"], 1)
        self.assertEqual(sum(out["b"]["bins"]), 2)
        self.assertEqual(out["request"]["measurement_point"], "scene_linear")

    def test_waveform_and_parade_columns(self):
        px = [(0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.5, 0.5, 0.5), (0.5, 0.5, 0.5)]
        w = waveform(px, ScopeRequest("waveform", "grading", width=2))
        self.assertEqual(w["columns"][0], {"min": 0.0, "max": 0.5, "mean": 0.25})
        p = parade_rgb(px, ScopeRequest("parade_rgb", "grading", width=2))
        self.assertEqual(p["channels"]["r"][1]["max"], 1.0)
        self.assertEqual(code_of(lambda: waveform(
            px[:3], ScopeRequest("waveform", "grading", width=2))), "width_mismatch")

    def test_vectorscope_gray_center_and_skin_line(self):
        req = ScopeRequest("vectorscope", "post_view_transform", bins=16)
        gray = vectorscope([(0.5, 0.5, 0.5)], req)
        self.assertEqual(gray["max_chroma"], 0.0)
        self.assertIsNone(gray["skin_tone_mean_deviation_deg"])
        # Teinte chair typique : rouge > vert > bleu, angle proche de la ligne.
        skin = vectorscope([(0.76, 0.57, 0.45)], req)
        self.assertGreater(skin["max_chroma"], 0.02)
        self.assertLess(skin["skin_tone_mean_deviation_deg"], 25.0)

    def test_legal_range(self):
        req = ScopeRequest("legal_range", "display_encoded")
        ok = legal_range_check([(0.5, 0.5, 0.5), (0.1, 0.2, 0.3)], req)
        self.assertEqual(ok["illegal"], 0)
        bad = legal_range_check([(1.2, 0.0, 0.0)], req)
        self.assertEqual(bad["illegal"], 1)
        self.assertGreater(bad["worst_excursion_codes"], 0)
        self.assertEqual(code_of(lambda: legal_range_check(
            [(0.5, 0.5, 0.5)], ScopeRequest("legal_range", "grading"))),
            "legal_needs_display")

    def test_kind_mismatch_and_empty(self):
        self.assertEqual(code_of(lambda: histogram(
            [(0, 0, 0)], ScopeRequest("waveform", "grading", width=1))),
            "scope_kind_mismatch")
        self.assertEqual(code_of(lambda: histogram(
            [], ScopeRequest("histogram", "grading"))), "empty_pixels")


class TestQualifier(unittest.TestCase):
    def test_empty_qualifier_rejected(self):
        self.assertEqual(code_of(lambda: Qualifier()), "qualifier_empty")
        self.assertEqual(code_of(lambda: Qualifier(sat_lo=0.2)), "invalid_band")
        self.assertEqual(code_of(lambda: Qualifier(
            hue_center_deg=10, hue_width_deg=30, hue_softness_deg=40)),
            "invalid_softness")

    def test_hue_wrap_red(self):
        q = Qualifier(hue_center_deg=355, hue_width_deg=40, hue_softness_deg=0)
        matte = qualifier_matte([(1, 0, 0), (0, 1, 0), (1, 0.1, 0.05)], q)
        self.assertEqual(matte[0], 1.0)   # rouge pur (0°) dans [335°, 15°]
        self.assertEqual(matte[1], 0.0)
        self.assertEqual(matte[2], 1.0)

    def test_gray_has_no_hue(self):
        q = Qualifier(hue_center_deg=0, hue_width_deg=360, hue_softness_deg=0)
        self.assertEqual(qualifier_matte([(0.5, 0.5, 0.5)], q), [0.0])

    def test_softness_half_on_boundary(self):
        # Saturation du pixel (1, 0.5, 0.5) : hls s = 1.0 ; bande sat [0.5, 1]
        # avec soft 0 -> dedans. Frontière exacte : luma de (0.5,0.5,0.5)=0.5
        # sur lo=0.5, soft=0.2 -> alpha 0.5 * fall(~1) = 0.5.
        q = Qualifier(luma_lo=0.5, luma_hi=1.0, luma_softness=0.2)
        self.assertAlmostEqual(qualifier_matte([(0.5, 0.5, 0.5)], q)[0], 0.5, places=5)
        self.assertEqual(qualifier_matte([(1, 1, 1)], q)[0], 0.5)  # sur hi aussi

    def test_sat_and_luma_bands_multiply(self):
        q = Qualifier(sat_lo=0.5, sat_hi=1.0, sat_softness=0,
                      luma_lo=0.0, luma_hi=0.4, luma_softness=0)
        matte = qualifier_matte([(0.8, 0.0, 0.0), (0.2, 0.2, 0.2)], q)
        self.assertEqual(matte, [1.0, 0.0])

    def test_sample_qualifier_and_invert(self):
        q = Qualifier(samples_rgb=((1.0, 0.0, 0.0),), sample_radius=0.3,
                      sample_softness=0)
        self.assertEqual(qualifier_matte([(0.9, 0.05, 0.05), (0, 0, 1)], q),
                         [1.0, 0.0])
        qi = Qualifier(samples_rgb=((1.0, 0.0, 0.0),), sample_radius=0.3,
                       sample_softness=0, invert=True)
        self.assertEqual(qualifier_matte([(1, 0, 0), (0, 0, 1)], qi), [0.0, 1.0])

    def test_out_of_range_pixel_refused(self):
        q = Qualifier(hue_center_deg=0)
        self.assertEqual(code_of(lambda: qualifier_matte([(2.0, 0.0, 0.0)], q)),
                         "qualifier_pixel_out_of_range")

    def test_clean_black_white_and_stats(self):
        q = Qualifier(luma_lo=0.4, luma_hi=0.6, luma_softness=0.1,
                      clean_black=0.1, clean_white=0.9)
        matte = qualifier_matte([(0.5, 0.5, 0.5), (0.0, 0.0, 0.0)], q)
        self.assertEqual(matte[0], 1.0)   # alpha brut 1 -> clean_white
        self.assertEqual(matte[1], 0.0)
        stats = matte_stats(matte)
        self.assertEqual((stats.coverage, stats.fully_in, stats.fully_out),
                         (0.5, 1, 1))
        self.assertEqual(code_of(lambda: matte_stats([1.5])), "invalid_matte")

    def test_hash_stable_and_sensitive(self):
        a = Qualifier(hue_center_deg=120)
        self.assertEqual(a.qualifier_hash, Qualifier(hue_center_deg=120).qualifier_hash)
        self.assertNotEqual(a.qualifier_hash,
                            Qualifier(hue_center_deg=121).qualifier_hash)


if __name__ == "__main__":
    unittest.main()
