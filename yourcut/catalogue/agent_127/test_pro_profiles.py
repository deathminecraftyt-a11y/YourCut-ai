import unittest

from yourcut.catalogue.agent_127.pro_profiles import (
    GENRE_PROFILES, assess_arm64, assess_intel_gpu, validate_genre_plan)


class TestIntel(unittest.TestCase):
    def test_qsv_hevc_fallback_not_proven(self):
        r = assess_intel_gpu("hevc", {"libx265", "hevc_qsv"})
        self.assertEqual(r["encoder"], "hevc_qsv")
        self.assertFalse(r["hardware_proven"])

    def test_qsv_absent_software(self):
        r = assess_intel_gpu("av1", {"libsvtav1"})
        self.assertEqual(r["encoder"], "libsvtav1")

    def test_h264_no_qsv_gap_flagged(self):
        r = assess_intel_gpu("h264", {"libx264", "h264_qsv"})
        self.assertEqual(r["encoder"], "libx264")
        self.assertIn("h264_qsv", r["note"])

    def test_unknown_family_fail_closed(self):
        with self.assertRaises(ValueError):
            assess_intel_gpu("vp9", set())


class TestArm64(unittest.TestCase):
    def test_macos_arm64_scripted_not_device_proven(self):
        r = assess_arm64("macos", "arm64")
        self.assertTrue(r["supported"])
        self.assertFalse(r["device_proven"])

    def test_linux_windows_arm64_unsupported(self):
        self.assertFalse(assess_arm64("linux", "aarch64")["supported"])
        self.assertFalse(assess_arm64("windows", "arm64")["supported"])

    def test_x86_64_supported_unknown_fail_closed(self):
        self.assertTrue(assess_arm64("linux", "x86_64")["supported"])
        self.assertFalse(assess_arm64("", "")["supported"])


class TestGenres(unittest.TestCase):
    def test_seven_genres(self):
        self.assertEqual(len(GENRE_PROFILES), 7)

    def test_valid_journal_plan(self):
        self.assertEqual(validate_genre_plan(
            "journal_tv", duration_s=1800, aspect="16:9", fps="25/1",
            loudness_lufs=-23.0,
            segments=["generique", "titres", "sujets", "meteo",
                      "generique_fin"]), [])

    def test_film_rejects_loudness_and_short_duration(self):
        issues = validate_genre_plan(
            "long_metrage", duration_s=300, aspect="9:16", fps="30/1",
            loudness_lufs=-14.0, segments=["acte_1"])
        self.assertGreaterEqual(len(issues), 4)

    def test_pub_broadcast_loudness(self):
        issues = validate_genre_plan(
            "publicite", duration_s=30, aspect="9:16", fps="25/1",
            loudness_lufs=-14.0,
            segments=["hook", "produit", "cta", "logo_final"])
        self.assertEqual(len(issues), 1)

    def test_unknown_genre_fail_closed(self):
        with self.assertRaises(ValueError):
            validate_genre_plan("vlog", duration_s=60, aspect="16:9",
                                fps="25/1", loudness_lufs=-14.0, segments=[])


if __name__ == "__main__":
    unittest.main()
