"""Tests du prototype pur « contrat titre/texte overlay ».

Lancer : python3 -m pytest yourcut/catalogue/texte_overlay_sim/ -q
(ou unittest discover). Aucun rendu réel : logique pure seulement.
"""
import copy
import unicodedata
import unittest

from yourcut.catalogue.texte_overlay_sim import (
    ContractError, OverlayPreviewSim, measured_contrast, payload_hash,
    safe_zone, validate_overlay,
)
from yourcut.catalogue.texte_overlay_sim.contract import SCHEMA


def valid_title():
    return {
        "schema": SCHEMA,
        "kind": "title",
        "frame": {"width": 1920, "height": 1080},
        "lines": ["Quantum présente", "YourCut AI"],
        "box": {"x_px": 360, "y_px": 120, "width_px": 1200, "height_px": 260},
        "style": {
            "font_family": "Inter", "font_size_px": 72, "bold": True,
            "text_color": "#FFFFFF", "background_color": "#1D4ED8",
            "background_alpha_pct": 92, "outline_color": "#0B1F4B",
            "outline_px": 2, "alignment": "center",
        },
        "font_licence": {
            "family": "Inter", "licence_id": "OFL-1.1",
            "declared_by": "Nlox", "source_ref": "rsms/inter OFL.txt",
        },
        "timing": {"start_ms": 0, "end_ms": 3000},
    }


def errors_of(payload):
    return validate_overlay(payload)["errors"]


class TestValid(unittest.TestCase):
    def test_title_valid_with_measured_stats(self):
        report = validate_overlay(valid_title())
        self.assertTrue(report["ok"], report["errors"])
        self.assertGreaterEqual(report["stats"]["contrast_measured"], 4.5)
        self.assertIn("font_licence_declared_not_verified_externally",
                      report["flags"])

    def test_lower_third_portrait_valid(self):
        p = valid_title()
        p["kind"] = "lower_third"
        p["frame"] = {"width": 1080, "height": 1920}
        p["lines"] = ["Nlox Official", "Créateur Quantum"]
        p["style"]["font_size_px"] = 44
        zone = safe_zone(1080, 1920)
        p["box"] = {"x_px": zone["left"], "y_px": 1150,
                    "width_px": zone["right"] - zone["left"],
                    "height_px": 170}
        report = validate_overlay(p)
        self.assertTrue(report["ok"], report["errors"])

    def test_body_valid(self):
        p = valid_title()
        p["kind"] = "body"
        p["lines"] = ["Un montage pensé pour les IA,", "validé avant rendu."]
        p["style"]["font_size_px"] = 40
        p["style"]["bold"] = False
        p["timing"] = {"start_ms": 1000, "end_ms": 6000}
        self.assertTrue(validate_overlay(p)["ok"], errors_of(p))

    def test_safe_zones_exact(self):
        self.assertEqual(safe_zone(1080, 1920),
                         {"left": 173, "top": 154, "right": 907,
                          "bottom": 1440})
        self.assertEqual(safe_zone(1920, 1080),
                         {"left": 96, "top": 54, "right": 1824,
                          "bottom": 1026})


class TestTextBoundsAntiInjection(unittest.TestCase):
    def test_not_nfc_refused(self):
        p = valid_title()
        p["lines"] = [unicodedata.normalize("NFD", "Présente")]
        self.assertIn("line_not_nfc", errors_of(p))

    def test_markup_and_ass_injection_refused(self):
        for bad in ("<script>alert</script>", "{\\an8}Titre",
                    "Titre \\N injecté", "a --> b", "code `x`"):
            p = valid_title()
            p["lines"] = [bad]
            self.assertIn("line_forbidden_chars", errors_of(p), bad)

    def test_control_and_bidi_refused(self):
        for bad in ("Titre\x07", "Titre\u202e renversé", "Titre\u200b",
                    "Titre\nLigne", "Titre\tTab"):
            p = valid_title()
            p["lines"] = [bad]
            self.assertFalse(validate_overlay(p)["ok"], repr(bad))

    def test_untrimmed_double_space_empty_refused(self):
        for bad in (" Titre", "Titre ", "Titre  double", ""):
            p = valid_title()
            p["lines"] = [bad]
            self.assertIn("line_empty_or_untrimmed", errors_of(p), repr(bad))

    def test_line_too_long_and_too_many_lines(self):
        p = valid_title()
        p["lines"] = ["x" * 43]
        self.assertIn("line_too_long", errors_of(p))
        p = valid_title()
        p["lines"] = ["Un", "Deux", "Trois"]
        self.assertIn("too_many_lines", errors_of(p))

    def test_total_too_long(self):
        p = valid_title()
        p["lines"] = ["a" * 42, "b" * 42]  # 84 > 80, lignes individuellement OK
        self.assertIn("text_total_too_long", errors_of(p))

    def test_lines_not_list_or_non_str(self):
        p = valid_title()
        p["lines"] = "Titre"
        self.assertIn("lines_missing_or_empty", errors_of(p))
        p = valid_title()
        p["lines"] = [42]
        self.assertIn("line_not_str", errors_of(p))


class TestGeometryOverflow(unittest.TestCase):
    def test_box_outside_safe_zone_each_side(self):
        for box in ({"x_px": 95, "y_px": 120, "width_px": 1200, "height_px": 260},
                    {"x_px": 360, "y_px": 53, "width_px": 1200, "height_px": 260},
                    {"x_px": 700, "y_px": 120, "width_px": 1200, "height_px": 260},
                    {"x_px": 360, "y_px": 900, "width_px": 1200, "height_px": 260}):
            p = valid_title()
            p["box"] = box
            self.assertIn("box_outside_safe_zone", errors_of(p), box)

    def test_overflow_width_refused_no_silent_shrink(self):
        p = valid_title()
        p["box"]["width_px"] = 400
        self.assertIn("text_overflow_box_no_silent_shrink", errors_of(p))

    def test_overflow_height_refused(self):
        p = valid_title()
        p["box"]["height_px"] = 100
        self.assertIn("text_overflow_box_no_silent_shrink", errors_of(p))

    def test_portrait_bottom_ui_zone_refused(self):
        p = valid_title()
        p["kind"] = "lower_third"
        p["frame"] = {"width": 1080, "height": 1920}
        p["style"]["font_size_px"] = 44
        p["box"] = {"x_px": 173, "y_px": 1300, "width_px": 734,
                    "height_px": 200}  # bas 1500 > 1440 (UI Shorts)
        self.assertIn("box_outside_safe_zone", errors_of(p))

    def test_bool_and_float_px_refused(self):
        p = valid_title()
        p["box"]["x_px"] = True
        self.assertIn("box_not_int_px", errors_of(p))
        p = valid_title()
        p["style"]["font_size_px"] = 72.0
        self.assertIn("font_size_not_int_px", errors_of(p))

    def test_frame_not_allowed_and_font_out_of_bounds(self):
        p = valid_title()
        p["frame"] = {"width": 1280, "height": 720}
        self.assertIn("frame_not_allowed", errors_of(p))
        p = valid_title()
        p["style"]["font_size_px"] = 39
        self.assertIn("font_size_out_of_bounds", errors_of(p))


class TestContrast(unittest.TestCase):
    def test_measured_black_white_is_21(self):
        self.assertAlmostEqual(measured_contrast("#FFFFFF", "#000000", 100),
                               21.0, places=2)

    def test_insufficient_contrast_refused(self):
        p = valid_title()
        p["style"]["text_color"] = "#93C5FD"  # bleu clair sur bleu royal
        self.assertIn("contrast_insufficient_measured", errors_of(p))

    def test_transparent_background_worst_case_refused(self):
        # Blanc sur fond royal à 20 % : sur vidéo blanche le fond devient
        # quasi blanc -> contraste effondré, refusé malgré le cas noir.
        p = valid_title()
        p["style"]["background_alpha_pct"] = 20
        report = validate_overlay(p)
        self.assertIn("contrast_insufficient_measured", report["errors"])
        self.assertLess(report["stats"]["contrast_measured"], 4.5)

    def test_transparent_mid_grey_text_worst_case_is_one(self):
        # Critic-loop : gris moyen sur fond transparent passe contre noir
        # ET blanc (~4,5), mais un fond vidéo de même luminance donne 1,0.
        self.assertEqual(measured_contrast("#767676", "#1D4ED8", 0), 1.0)
        p = valid_title()
        p["style"]["text_color"] = "#767676"
        p["style"]["background_alpha_pct"] = 0
        self.assertIn("contrast_insufficient_measured", errors_of(p))

    def test_rtl_and_emoji_flagged_not_silent(self):
        p = valid_title()
        p["lines"] = ["مرحبا Quantum"]
        self.assertIn("rtl_text_direction_unverified",
                      validate_overlay(p)["flags"])
        p = valid_title()
        p["lines"] = ["Quantum 🚀"]
        self.assertIn("emoji_ink_estimate_unverified",
                      validate_overlay(p)["flags"])

    def test_same_color_refused(self):
        p = valid_title()
        p["style"]["text_color"] = "#1D4ED8"
        p["style"]["background_alpha_pct"] = 100
        self.assertIn("contrast_insufficient_measured", errors_of(p))


class TestFontLicence(unittest.TestCase):
    def test_missing_licence_refused(self):
        p = valid_title()
        del p["font_licence"]
        self.assertFalse(validate_overlay(p)["ok"])

    def test_proprietary_or_unknown_licence_refused(self):
        for bad in ("Proprietary", "GPL-3.0", "unknown", ""):
            p = valid_title()
            p["font_licence"]["licence_id"] = bad
            self.assertIn("font_licence_not_allowed", errors_of(p), bad)

    def test_family_mismatch_refused(self):
        p = valid_title()
        p["font_licence"]["family"] = "Roboto"
        self.assertIn("font_licence_family_mismatch", errors_of(p))

    def test_known_family_contradiction_refused(self):
        p = valid_title()
        p["font_licence"]["licence_id"] = "MIT"  # Inter est OFL-1.1
        self.assertIn("font_licence_contradicts_known_family", errors_of(p))

    def test_unknown_family_declared_but_flagged(self):
        p = valid_title()
        p["style"]["font_family"] = "Quantum Sans"
        p["font_licence"]["family"] = "Quantum Sans"
        report = validate_overlay(p)
        self.assertTrue(report["ok"], report["errors"])
        self.assertIn("font_family_unknown_licence_unchecked", report["flags"])

    def test_declared_by_injection_refused(self):
        p = valid_title()
        p["font_licence"]["declared_by"] = "<b>Nlox</b>"
        self.assertIn("declared_by_forbidden_chars", errors_of(p))


class TestTimingAndShape(unittest.TestCase):
    def test_too_short_to_read_refused(self):
        p = valid_title()
        p["timing"] = {"start_ms": 0, "end_ms": 500}
        self.assertIn("duration_too_short_to_read", errors_of(p))

    def test_too_long_and_invalid_range(self):
        p = valid_title()
        p["timing"] = {"start_ms": 0, "end_ms": 31_000}
        self.assertIn("duration_too_long", errors_of(p))
        p = valid_title()
        p["timing"] = {"start_ms": 3000, "end_ms": 3000}
        self.assertIn("timing_invalid_range", errors_of(p))

    def test_unknown_and_missing_fields_fail_closed(self):
        p = valid_title()
        p["evil"] = {"x": 1}
        self.assertIn("unknown_fields", errors_of(p))
        p = valid_title()
        del p["style"]
        self.assertFalse(validate_overlay(p)["ok"])

    def test_schema_and_kind_refused(self):
        p = valid_title()
        p["schema"] = "autre/9"
        self.assertIn("schema_mismatch", errors_of(p))
        p = valid_title()
        p["kind"] = "watermark"
        self.assertIn("kind_unknown", errors_of(p))

    def test_payload_not_object(self):
        self.assertEqual(errors_of("titre"), ["payload_not_object"])
        self.assertEqual(errors_of(None), ["payload_not_object"])


class TestPreviewMandatory(unittest.TestCase):
    def test_render_without_preview_refused(self):
        job = OverlayPreviewSim(valid_title())
        with self.assertRaises(ContractError) as ctx:
            job.render_sim()
        self.assertIn("preview_mandatory_not_confirmed", ctx.exception.errors)

    def test_confirm_then_render_sim(self):
        job = OverlayPreviewSim(valid_title())
        desc = job.preview_descriptor()
        self.assertFalse(desc["render_real"])
        self.assertEqual(desc["lines"], ["Quantum présente", "YourCut AI"])
        job.confirm_preview(desc["payload_hash"])
        out = job.render_sim()
        self.assertFalse(out["render_real"])
        self.assertIn("simulated_manifest_no_pixels_rendered", out["flags"])

    def test_wrong_hash_refused(self):
        job = OverlayPreviewSim(valid_title())
        with self.assertRaises(ContractError):
            job.confirm_preview("0" * 64)
        with self.assertRaises(ContractError):
            job.render_sim()

    def test_mutation_invalidates_confirmation(self):
        job = OverlayPreviewSim(valid_title())
        job.confirm_preview(job.preview_descriptor()["payload_hash"])
        mutated = valid_title()
        mutated["lines"] = ["Quantum présente", "YourCut AI !"]
        job.mutate(mutated)
        self.assertEqual(job.state, "preview_required")
        with self.assertRaises(ContractError):
            job.render_sim()

    def test_invalid_payload_never_reaches_preview(self):
        p = valid_title()
        p["style"]["background_alpha_pct"] = 5
        with self.assertRaises(ContractError):
            OverlayPreviewSim(p)

    def test_hash_deterministic_and_sensitive(self):
        self.assertEqual(payload_hash(valid_title()),
                         payload_hash(copy.deepcopy(valid_title())))
        other = valid_title()
        other["timing"]["end_ms"] = 3001
        self.assertNotEqual(payload_hash(valid_title()), payload_hash(other))

    def test_double_confirm_refused(self):
        job = OverlayPreviewSim(valid_title())
        h = job.preview_descriptor()["payload_hash"]
        job.confirm_preview(h)
        with self.assertRaises(ContractError):
            job.confirm_preview(h)


if __name__ == "__main__":
    unittest.main()
