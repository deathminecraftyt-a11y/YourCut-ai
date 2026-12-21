import unittest

from .camera_move_plan import (dolly_zoom_plan, drone_plan, hyperlapse_plan,
                              pan_plan, pov_plan, slow_motion_plan,
                              stabilization_plan, tilt_plan, timelapse_plan)


class TestAgent078(unittest.TestCase):
    def test_drone(self):
        p = drone_plan("clip1", move="rise_orbit")
        self.assertEqual(len(p["keyframes"]), 9)
        self.assertLess(p["keyframes"][-1]["scale"], p["keyframes"][0]["scale"])
        with self.assertRaises(ValueError):
            drone_plan("clip1", move="push_in", start_scale=2, end_scale=1)
        with self.assertRaises(ValueError):
            drone_plan("../etc")

    def test_pov(self):
        p = pov_plan("clip1", duration_s=4)
        self.assertTrue(all(k["dy_frac"] <= 0 for k in p["keyframes"]))

    def test_pan_tilt_margin(self):
        p = pan_plan("clip1", travel_frac=0.3, start_scale=1.5)
        self.assertAlmostEqual(p["keyframes"][0]["dx_frac"], -0.15)
        with self.assertRaises(ValueError):  # marge insuffisante
            pan_plan("clip1", travel_frac=0.8, start_scale=1.1)
        t = tilt_plan("clip1", direction="up", travel_frac=0.3, start_scale=1.5)
        self.assertTrue(all(k["dx_frac"] == 0 for k in t["keyframes"]))
        self.assertLess(t["keyframes"][-1]["dy_frac"], 0)

    def test_dolly_zoom_subject_constant(self):
        p = dolly_zoom_plan("clip1", focal_start_mm=24, focal_end_mm=96)
        self.assertTrue(all(k["subject_scale"] == 1.0 for k in p["keyframes"]))
        self.assertAlmostEqual(p["keyframes"][-1]["background_scale"], 4.0)
        self.assertAlmostEqual(p["keyframes"][-1]["camera_distance_m"], 12.0)
        with self.assertRaises(ValueError):
            dolly_zoom_plan("clip1", focal_start_mm=50, focal_end_mm=50)

    def test_slow_motion(self):
        p = slow_motion_plan("clip1", 4.0, source_fps=25, factor=0.25)
        self.assertEqual(p["output_duration_s"], 16.0)
        self.assertEqual(p["synthetic_frames_needed"], 300)
        with self.assertRaises(ValueError):
            slow_motion_plan("clip1", 4.0, factor=1.5)

    def test_timelapse_hyperlapse(self):
        p = timelapse_plan("clip1", 3600, interval_s=2, output_fps=25)
        self.assertEqual(p["frames"], 1800)
        self.assertEqual(p["output_duration_s"], 72.0)
        h = hyperlapse_plan("clip1", 100, step_m=0.5)
        self.assertEqual(h["frames"], 200)
        with self.assertRaises(ValueError):
            timelapse_plan("clip1", 3, interval_s=2)

    def test_stabilization(self):
        p = stabilization_plan("clip1", shakiness=8)
        self.assertEqual(p["passes"], ["vidstabdetect", "vidstabtransform"])
        self.assertLessEqual(p["crop_frac"], 0.15)
        with self.assertRaises(ValueError):
            stabilization_plan("clip1", shakiness=0)


if __name__ == "__main__":
    unittest.main()
