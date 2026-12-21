import unittest
from .camera_sim_plan import (anamorphic_plan, dof_blur_radius_px, handheld_plan,
                             region_blur_plan, travelling_plan, zoom_plan)


class TestCameraSim(unittest.TestCase):
    def test_dof_zero_at_focus_and_grows(self):
        self.assertEqual(dof_blur_radius_px(2, 2, 1.8), 0.0)
        self.assertGreater(dof_blur_radius_px(10, 2, 1.8), dof_blur_radius_px(4, 2, 1.8))
        self.assertGreater(dof_blur_radius_px(10, 2, 1.4), dof_blur_radius_px(10, 2, 8))

    def test_region_blur_validates_depth_side(self):
        self.assertGreater(region_blur_plan("a1", "background", 1)["blur_radius_px"], 0)
        self.assertGreater(region_blur_plan("a1", "foreground", 1, region_depth_m=0.5)["blur_radius_px"], 0)
        with self.assertRaises(ValueError):
            region_blur_plan("a1", "background", 1, region_depth_m=1.0)
        with self.assertRaises(ValueError):
            region_blur_plan("../etc/passwd", "background", 1)

    def test_anamorphic(self):
        p = anamorphic_plan("clip_1", 2.0)
        self.assertEqual(p["desqueeze_scale_x"], 0.5)
        with self.assertRaises(ValueError):
            anamorphic_plan("clip_1", 3.0)

    def test_handheld_deterministic_and_shoulder_gentler(self):
        a = handheld_plan("c1", 2.0, style="handheld")
        self.assertEqual(a, handheld_plan("c1", 2.0, style="handheld"))
        s = handheld_plan("c1", 2.0, style="shoulder")
        self.assertLess(s["overscan_scale"], a["overscan_scale"])
        self.assertEqual(len(a["keyframes"]), 51)
        self.assertTrue(all(abs(k["dx_px"]) <= 14 for k in a["keyframes"]))

    def test_travelling_eased_endpoints(self):
        p = travelling_plan("c1", 4.0, "in", 0.25)
        self.assertEqual(p["keyframes"][0]["scale"], 1.0)
        self.assertEqual(p["keyframes"][-1]["scale"], 1.25)
        scales = [k["scale"] for k in p["keyframes"]]
        self.assertEqual(scales, sorted(scales))

    def test_zoom_digital_loss_vs_optical_headroom(self):
        d = zoom_plan("c1", "digital", 2.0, 1920, 1080, 1920, 1080)
        self.assertFalse(d["lossless"]); self.assertEqual(d["upscale_factor"], 2.0)
        o = zoom_plan("c1", "optical", 2.0, 3840, 2160, 1920, 1080)
        self.assertTrue(o["lossless"]); self.assertEqual(o["effective_resolution_loss"], 0.0)


if __name__ == "__main__":
    unittest.main()
