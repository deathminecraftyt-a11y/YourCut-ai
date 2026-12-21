"""Tests du contrat export GIF/WebP animé — logique pure, aucun encodage."""
import math
import unittest

from yourcut.catalogue.animated_export_sim import (
    list_presets, plan_animated_export,
)


def gif(**over):
    req = {
        "format": "gif", "output_label": "apercu-boucle",
        "width": 480, "height": 270, "fps": 15,
        "start_s": 2.0, "duration_s": 4.0, "loop_count": 0,
        "alpha": False, "palette_colors": 128, "dither": "bayer",
        "quality": None, "lossless": None, "max_bytes": None,
        "source": {"width": 1920, "height": 1080, "fps": 30,
                   "duration_s": 60.0},
    }
    req.update(over)
    return req


def webp(**over):
    req = gif(format="webp", output_label="sticker-512",
              width=512, height=512, fps=24, palette_colors=None,
              dither=None, quality=80, lossless=False, alpha=True)
    req.update(over)
    return req


class TestPreview(unittest.TestCase):
    def test_gif_preview(self):
        result = plan_animated_export(gif())
        self.assertTrue(result.ok, result.reasons)
        p = result.preview
        self.assertEqual((p.format, p.extension), ("gif", ".gif"))
        self.assertEqual(p.frame_count, 60)          # 4 s x 15 fps
        self.assertEqual((p.frame_delay, p.frame_delay_unit), (7, "cs"))
        self.assertAlmostEqual(p.effective_fps, 100 / 7, places=3)
        self.assertTrue(p.infinite_loop)
        self.assertIn("infinite_loop", p.warnings)
        low, high = p.estimated_bytes
        self.assertLess(low, high)
        self.assertEqual(p.pixel_frames, 480 * 270 * 60)
        self.assertTrue(any("palette" in s for s in p.plan_steps))

    def test_webp_preview_alpha_ms_delay(self):
        result = plan_animated_export(webp())
        self.assertTrue(result.ok, result.reasons)
        p = result.preview
        self.assertEqual((p.frame_delay, p.frame_delay_unit), (42, "ms"))
        self.assertEqual(p.frame_count, 96)          # 4 s x 24 fps
        self.assertTrue(p.alpha)

    def test_frame_count_ceils_partial_frame(self):
        result = plan_animated_export(gif(duration_s=0.15, fps=10))
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.preview.frame_count, 2)  # ceil(1.5)

    def test_finite_loop_no_infinite_warning(self):
        p = plan_animated_export(gif(loop_count=3)).preview
        self.assertFalse(p.infinite_loop)
        self.assertNotIn("infinite_loop", p.warnings)

    def test_gif_alpha_and_quantization_warnings(self):
        p = plan_animated_export(gif(alpha=True, fps=30)).preview
        self.assertIn("gif_alpha_is_1bit", p.warnings)
        # 30 fps -> délai 3 cs -> 33,333 fps effectif : quantifié.
        self.assertIn("fps_quantized_by_frame_delay", p.warnings)

    def test_estimate_grows_with_palette_and_quality(self):
        small = plan_animated_export(gif(palette_colors=16)).preview
        big = plan_animated_export(gif(palette_colors=256)).preview
        self.assertLess(small.estimated_bytes[1], big.estimated_bytes[1])
        low_q = plan_animated_export(webp(quality=10)).preview
        high_q = plan_animated_export(webp(quality=100)).preview
        self.assertLess(low_q.estimated_bytes[1], high_q.estimated_bytes[1])

    def test_presets_are_defensive_copies_and_usable(self):
        presets = list_presets()
        self.assertIn("gif-apercu-480", presets)
        presets["gif-apercu-480"]["width"] = 99999
        self.assertEqual(list_presets()["gif-apercu-480"]["width"], 480)
        spec = list_presets()["gif-apercu-480"]
        req = gif(width=spec["width"], height=spec["height"],
                  fps=spec["fps"], palette_colors=spec["palette_colors"],
                  dither=spec["dither"], loop_count=spec["loop_count"])
        self.assertTrue(plan_animated_export(req).ok)


class TestBoundsFailClosed(unittest.TestCase):
    def assert_refused(self, req, code):
        result = plan_animated_export(req)
        self.assertFalse(result.ok)
        self.assertIsNone(result.preview)  # fail-closed : aucun aperçu
        self.assertIn(code, result.reasons)

    def test_gif_caps_matrix_960_30_30(self):
        self.assert_refused(gif(width=961), "width_above_format_cap")
        self.assert_refused(gif(height=961, width=540),
                            "height_above_format_cap")
        self.assert_refused(gif(fps=31), "fps_above_format_cap")
        self.assert_refused(gif(duration_s=30.1), "duration_above_format_cap")
        # Aux bornes exactes mais combinées raisonnables : accepté.
        ok = plan_animated_export(gif(width=960, height=540, fps=30,
                                      duration_s=2.0))
        self.assertTrue(ok.ok, ok.reasons)

    def test_webp_caps(self):
        self.assert_refused(webp(width=1281, height=720,
                                 source={"width": 3840, "height": 2160,
                                         "fps": 60, "duration_s": 120.0}),
                            "width_above_format_cap")
        self.assert_refused(webp(fps=61), "fps_above_format_cap")
        self.assert_refused(webp(duration_s=60.1),
                            "duration_above_format_cap")

    def test_min_bounds_and_aspect(self):
        self.assert_refused(gif(width=15), "width_below_min")
        self.assert_refused(gif(fps=0), "fps_out_of_bounds")
        self.assert_refused(gif(duration_s=0.05), "duration_s_out_of_bounds")
        self.assert_refused(gif(start_s=-1), "start_s_out_of_bounds")
        self.assert_refused(gif(width=960, height=16),
                            "aspect_ratio_out_of_bounds")
        self.assert_refused(gif(loop_count=101), "loop_count_out_of_bounds")
        self.assert_refused(gif(loop_count=-1), "loop_count_out_of_bounds")

    def test_combined_pixel_frames_cap(self):
        # Chaque borne seule passe (960x960, 30 fps, 30 s) ; combinées non.
        self.assert_refused(
            gif(width=960, height=960, fps=30, duration_s=30.0),
            "pixel_frames_above_cap")

    def test_source_coherence(self):
        self.assert_refused(gif(width=1920, height=1080),
                            "width_above_format_cap")
        small_src = {"width": 320, "height": 180, "fps": 30,
                     "duration_s": 60.0}
        self.assert_refused(gif(source=small_src), "upscale_refused")
        slow_src = {"width": 1920, "height": 1080, "fps": 12,
                    "duration_s": 60.0}
        self.assert_refused(gif(source=slow_src), "fps_above_source")
        self.assert_refused(gif(start_s=58.0, duration_s=4.0),
                            "range_beyond_source")
        # Plage finissant exactement à la fin de la source : acceptée.
        ok = plan_animated_export(gif(start_s=56.0, duration_s=4.0))
        self.assertTrue(ok.ok, ok.reasons)

    def test_estimate_vs_max_bytes_no_silent_degrade(self):
        self.assert_refused(gif(max_bytes=10_000),
                            "estimate_exceeds_max_bytes")
        self.assert_refused(gif(max_bytes=9_999), "max_bytes_out_of_bounds")
        ok = plan_animated_export(gif(max_bytes=50_000_000))
        self.assertTrue(ok.ok, ok.reasons)

    def test_format_specific_fields(self):
        self.assert_refused(gif(quality=80), "field_not_applicable:quality")
        self.assert_refused(gif(lossless=False),
                            "field_not_applicable:lossless")
        self.assert_refused(gif(palette_colors=257),
                            "palette_colors_out_of_bounds")
        self.assert_refused(gif(palette_colors=1),
                            "palette_colors_out_of_bounds")
        self.assert_refused(gif(dither="atkinson"), "dither_not_closed")
        self.assert_refused(webp(palette_colors=128),
                            "field_not_applicable:palette_colors")
        self.assert_refused(webp(quality=101), "quality_out_of_bounds")
        self.assert_refused(webp(lossless="oui"), "lossless_not_bool")
        self.assert_refused(gif(format="apng"), "format_not_closed")
        self.assert_refused(gif(format="GIF"), "format_not_closed")


class TestHostileInputs(unittest.TestCase):
    def assert_refused(self, req, code):
        result = plan_animated_export(req)
        self.assertFalse(result.ok)
        self.assertIsNone(result.preview)
        self.assertIn(code, result.reasons)

    def test_not_object_and_keys(self):
        for bad in (None, [], "gif", 42, True):
            result = plan_animated_export(bad)
            self.assertFalse(result.ok)
            self.assertEqual(result.reasons, ("request_not_object",))
        req = gif()
        del req["fps"]
        self.assert_refused(req, "missing_key:fps")
        self.assert_refused(gif(command="ffmpeg -i x"), "forbidden_key:command")
        self.assert_refused(gif(output_path="/tmp/x.gif"),
                            "forbidden_key:output_path")
        self.assert_refused(gif(audio_codec="aac"),
                            "forbidden_key:audio_codec")
        self.assert_refused(gif(surprise=1), "unknown_key:surprise")
        req = gif()
        req[42] = "x"
        self.assert_refused(req, "key_not_string")

    def test_types_bool_nan_string_list(self):
        self.assert_refused(gif(width=True), "width_not_int")
        self.assert_refused(gif(width=480.0), "width_not_int")
        self.assert_refused(gif(width="480"), "width_not_int")
        self.assert_refused(gif(fps=math.nan), "fps_out_of_bounds")
        self.assert_refused(gif(duration_s=math.inf),
                            "duration_s_out_of_bounds")
        self.assert_refused(gif(alpha=1), "alpha_not_bool")
        self.assert_refused(gif(loop_count=True), "loop_count_out_of_bounds")
        self.assert_refused(gif(output_label="../x"), "output_label_not_slug")
        self.assert_refused(gif(output_label="a/b"), "output_label_not_slug")
        self.assert_refused(gif(output_label=""), "output_label_not_slug")

    def test_source_hostile(self):
        self.assert_refused(gif(source=None), "source_not_object")
        self.assert_refused(gif(source=[]), "source_not_object")
        src = {"width": 1920, "height": 1080, "fps": 30,
               "duration_s": 60.0, "path": "/tmp/x.mp4"}
        self.assert_refused(gif(source=src), "source_unknown_key:path")
        src = {"width": 1920, "height": 1080, "fps": 30}
        self.assert_refused(gif(source=src), "source_missing_key:duration_s")
        src = {"width": True, "height": 1080, "fps": math.nan,
               "duration_s": -5}
        result = plan_animated_export(gif(source=src))
        self.assertFalse(result.ok)
        self.assertIn("source_width_out_of_bounds", result.reasons)
        self.assertIn("source_fps_out_of_bounds", result.reasons)
        self.assertIn("source_duration_s_out_of_bounds", result.reasons)


class TestCriticLoop(unittest.TestCase):
    """Passe adversariale : failles cherchées après la v1."""

    def test_lossless_webp_huge_refused_by_estimate(self):
        # 1280x720, 30 fps, 9 s sans perte : pixels-images sous la borne
        # combinée, mais estimation haute > plafond dur de 50 Mo.
        req = webp(width=1280, height=720, fps=30, duration_s=9.0,
                   lossless=True, quality=100)
        result = plan_animated_export(req)
        self.assertFalse(result.ok)
        self.assertIn("estimate_above_hard_cap", result.reasons)

    def test_no_partial_preview_on_mixed_valid_and_invalid(self):
        # Format valide mais une seule borne violée : rien n'est produit.
        result = plan_animated_export(webp(width=512, fps=61))
        self.assertFalse(result.ok)
        self.assertIsNone(result.preview)

    def test_deterministic_same_request_same_preview(self):
        a = plan_animated_export(gif())
        b = plan_animated_export(gif())
        self.assertEqual(a, b)

    def test_exact_source_size_and_fps_accepted(self):
        req = gif(width=960, height=540, fps=30, duration_s=1.0,
                  source={"width": 960, "height": 540, "fps": 30,
                          "duration_s": 1.0}, start_s=0.0)
        self.assertTrue(plan_animated_export(req).ok)


if __name__ == "__main__":
    unittest.main()
