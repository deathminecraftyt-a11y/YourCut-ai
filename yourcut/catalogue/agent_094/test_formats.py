import unittest
from fractions import Fraction

from yourcut.catalogue.agent_094.formats import (
    PRESETS, classify_dimensions, classify_frame_rate,
    cfr_normalization_plan, dimensions_for_ratio, format_timecode,
    motion_min_text_px, parse_ratio, parse_timecode, ratio_label)


class Ratios(unittest.TestCase):
    def test_presets_exact_and_even(self):
        for label, (w, h) in PRESETS.items():
            self.assertEqual(classify_dimensions(w, h)["ratio"], label)  # 21:9 -> 7:3 réduit
            self.assertEqual(dimensions_for_ratio(label), (w, h))
            c = classify_dimensions(w, h)
            self.assertEqual(c["preset"], label)
            self.assertTrue(c["even"])

    def test_safe_zone_only_known_three(self):
        self.assertTrue(classify_dimensions(1920, 1080)["safe_zone_known"])
        self.assertFalse(classify_dimensions(1080, 1350)["safe_zone_known"])  # 4:5
        self.assertFalse(classify_dimensions(2520, 1080)["safe_zone_known"])  # 21:9

    def test_custom_ratio(self):
        self.assertEqual(parse_ratio("2:3"), Fraction(2, 3))
        w, h = dimensions_for_ratio("2:3")
        self.assertEqual(ratio_label(w, h), "2:3")
        self.assertTrue(classify_dimensions(w, h)["custom"])
        self.assertEqual(dimensions_for_ratio("4:5", width=1080), (1080, 1350))
        self.assertEqual(dimensions_for_ratio("21:9", height=1080), (2520, 1080))

    def test_custom_refuses_inexact_or_odd_or_out_of_bounds(self):
        with self.assertRaises(ValueError):
            dimensions_for_ratio("16:9", width=1000)  # hauteur non entière
        with self.assertRaises(ValueError):
            parse_ratio("16:0")
        with self.assertRaises(ValueError):
            classify_dimensions(8, 1080)  # sous le minimum MCP 16
        with self.assertRaises(ValueError):
            dimensions_for_ratio("1:1", width=999)  # impair

    def test_motion_min_text(self):
        self.assertEqual(motion_min_text_px(1080), 40)
        self.assertEqual(motion_min_text_px(1920), 71)


class FrameRate(unittest.TestCase):
    def test_average_alone_is_indeterminate(self):
        # État actuel du probe : avg_frame_rate seul -> on ne conclut pas.
        self.assertEqual(classify_frame_rate(Fraction(30)), "indetermine")

    def test_r_frame_rate_mismatch_is_vfr(self):
        self.assertEqual(classify_frame_rate(Fraction(30000, 1001),
                                             Fraction(60)), "vfr")
        self.assertEqual(classify_frame_rate(Fraction(30), Fraction(30)), "cfr")

    def test_pts_deltas_decide(self):
        self.assertEqual(classify_frame_rate(30, pts_deltas_s=[1/30]*10), "cfr")
        self.assertEqual(classify_frame_rate(
            30, pts_deltas_s=[1/60, 1/20, 1/30, 1/15]), "vfr")

    def test_cfr_plan_not_executed(self):
        plan = cfr_normalization_plan(Fraction(2997, 100))
        self.assertEqual(plan["target_fps"], {"num": 2997, "den": 100})
        self.assertIn("cfr", plan["ffmpeg_args"])
        self.assertFalse(plan["executed"])


class Timecode(unittest.TestCase):
    def test_non_drop_roundtrip(self):
        for frames in (0, 1, 30, 30*61+7, 30*3600+123):
            tc = format_timecode(frames, Fraction(30))
            self.assertEqual(parse_timecode(tc, Fraction(30)), frames)
        self.assertEqual(format_timecode(30*3600, 30), "01:00:00:00")

    def test_drop_frame_known_values(self):
        fps = Fraction(30000, 1001)
        self.assertEqual(format_timecode(0, fps, drop_frame=True), "00:00:00;00")
        # frame 1800 = 00:01:00;02 en DF (les numéros ;00/;01 sont sautés)
        self.assertEqual(format_timecode(1800, fps, drop_frame=True), "00:01:00;02")
        # 1 heure réelle = 107892 frames -> 01:00:00;00 (zéro dérive)
        self.assertEqual(format_timecode(107892, fps, drop_frame=True), "01:00:00;00")
        for frames in (0, 1799, 1800, 17982, 107892, 200000):
            tc = format_timecode(frames, fps, drop_frame=True)
            self.assertEqual(parse_timecode(tc, fps), frames, tc)

    def test_non_drop_drifts_at_2997_root_cause(self):
        # Le _timecode actuel (non-drop, fps arrondi) étiquette 1 h réelle
        # 00:59:56:12 : ~3,6 s de dérive/heure. Preuve du bug, pas un but.
        self.assertEqual(format_timecode(107892, Fraction(30000, 1001)),
                         "00:59:56:12")

    def test_invalid_timecodes_refused(self):
        fps = Fraction(30000, 1001)
        with self.assertRaises(ValueError):
            parse_timecode("00:01:00;00", fps)  # numéro sauté en DF
        with self.assertRaises(ValueError):
            format_timecode(0, Fraction(25), drop_frame=True)
        with self.assertRaises(ValueError):
            parse_timecode("00:00:00:30", Fraction(30))


if __name__ == "__main__":
    unittest.main()
