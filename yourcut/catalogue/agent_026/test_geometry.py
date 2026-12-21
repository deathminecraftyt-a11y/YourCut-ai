import unittest

from yourcut.catalogue.agent_026.geometry import (
    before_after_wipe, fisheye_to_rectilinear_scale, radial_distortion_factor,
    smart_crop_window, smooth_stabilization_path, split_screen_layout,
)


class TestAgent026(unittest.TestCase):
    def test_split_equal_covers_canvas(self):
        lay = split_screen_layout(["a1", "b2"], 1920, 1080, gap_px=8)
        p = lay["panels"]
        self.assertEqual(p[0]["width"] + 8 + p[1]["width"], 1920)
        self.assertEqual(p[1]["x"], p[0]["width"] + 8)

    def test_split_rejects_path_like_id(self):
        with self.assertRaises(ValueError):
            split_screen_layout(["../secret", "b2"])

    def test_wipe_fractions(self):
        w = before_after_wipe(0.25)
        self.assertEqual(w["before_fraction"] + w["after_fraction"], 1.0)

    def test_stabilization_removes_jitter(self):
        pts = [(float(i), 10.0 + (5 if i % 2 else -5)) for i in range(21)]
        corr = smooth_stabilization_path(pts, window=5)
        self.assertEqual(len(corr), 21)
        self.assertTrue(all(abs(c["dy"]) <= 200 for c in corr))
        self.assertNotEqual(corr[10]["dy"], 0.0)

    def test_radial_identity_and_barrel(self):
        self.assertEqual(radial_distortion_factor(0.5), 1.0)
        self.assertLess(radial_distortion_factor(1.0, k1=-0.2), 1.0)

    def test_fisheye_scale_grows_with_fov(self):
        self.assertGreater(fisheye_to_rectilinear_scale(170),
                           fisheye_to_rectilinear_scale(90))
        self.assertEqual(fisheye_to_rectilinear_scale(170, strength=0), 1.0)

    def test_smart_crop_9_16_inside_source(self):
        win = smart_crop_window(1920, 1080, 9 / 16, focus=(0.95, 0.5))
        self.assertAlmostEqual(win["aspect"], 9 / 16, places=5)
        self.assertLessEqual(win["x"] + win["width"], 1920)
        self.assertGreaterEqual(win["x"], 0)


if __name__ == "__main__":
    unittest.main()
