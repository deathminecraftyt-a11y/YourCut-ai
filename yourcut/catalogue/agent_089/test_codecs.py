import unittest
from .video_codecs import CODECS, badge_ui, plan_codec


class TestCodecs(unittest.TestCase):
    def test_all_nine_ids(self):
        self.assertEqual(sorted(CODECS), list(range(775, 784)))

    def test_prores_raw_import_only(self):
        p = plan_codec(775, "import", "mov", "raw_hq", asset_id="a1")
        self.assertEqual(p["status"], "a_creer")
        with self.assertRaises(ValueError):
            plan_codec(775, "export", "mov", "raw")

    def test_dnxhd_hd_raster_only(self):
        plan_codec(776, "import", "mxf", "hq", width=1920, height=1080)
        with self.assertRaises(ValueError):
            plan_codec(776, "export", "mov", "hq", width=3840, height=2160)

    def test_dnxhr_export_and_alpha_444(self):
        p = plan_codec(777, "export", "mov", "444", alpha=True, chroma="444",
                       bit_depth=12, width=3840, height=2160)
        self.assertEqual(p["engine"], "filmcraft_format_dnxhr")
        with self.assertRaises(ValueError):
            plan_codec(777, "export", "mov", "hq", alpha=True)

    def test_cineform_a_creer_alpha(self):
        p = plan_codec(778, "export", "mov", "filmscan", alpha=True)
        self.assertEqual(p["status"], "a_creer")

    def test_mpeg2_containers_and_no_alpha(self):
        plan_codec(779, "import", "ts", "mp_ml")
        with self.assertRaises(ValueError):
            plan_codec(779, "export", "mp4", "mp_ml")
        with self.assertRaises(ValueError):
            plan_codec(779, "import", "mpg", "mp_ml", alpha=True)

    def test_mpeg4_part2_warning_not_avc(self):
        p = plan_codec(780, "import", "mp4", "advanced_simple")
        self.assertTrue(any("Part 2" in w for w in p["warnings"]))

    def test_webm_vp8_limits(self):
        plan_codec(781, "export", "webm", "vp9", alpha=True)
        with self.assertRaises(ValueError):
            plan_codec(781, "export", "webm", "vp8", bit_depth=10)
        with self.assertRaises(ValueError):
            plan_codec(781, "export", "mp4", "vp9")

    def test_vp8_8bit_420_only(self):
        plan_codec(782, "import", "webm", "0", alpha=True)
        with self.assertRaises(ValueError):
            plan_codec(782, "export", "webm", "0", chroma="444")

    def test_vp9_profiles(self):
        plan_codec(783, "export", "webm", "2", bit_depth=10)
        plan_codec(783, "export", "webm", "0", alpha=True)
        with self.assertRaises(ValueError):  # profile 0 is 8-bit
            plan_codec(783, "export", "webm", "0", bit_depth=10)
        with self.assertRaises(ValueError):  # alpha only profile 0
            plan_codec(783, "export", "webm", "2", alpha=True, bit_depth=10)

    def test_rejects_free_form_and_bad_ids(self):
        for bad in (lambda: plan_codec(999, "import", "mov"),
                    lambda: plan_codec(777, "export", "mov", "hq; rm -rf"),
                    lambda: plan_codec(777, "export", "mov", "hq",
                                       asset_id="../etc/passwd"),
                    lambda: plan_codec(777, "export", "mov", "hq", fps=0),
                    lambda: plan_codec(777, "export", "mov", "hq", width=1919)):
            with self.assertRaises(ValueError):
                bad()

    def test_royal_glass_motion_ui(self):
        light, dark = badge_ui(2, "light"), badge_ui(2, "dark", reduced_motion=True)
        self.assertEqual(light["accent"], "#1D4ED8")
        self.assertEqual(dark["accent"], "#3B82F6")
        self.assertEqual(light["enter_delay_ms"], 24)  # 12 ms stagger step
        self.assertEqual(dark["enter_delay_ms"], 0)    # reduced motion
        self.assertFalse(light["mascot"])


if __name__ == "__main__":
    unittest.main()
