import unittest
from .animation_plan import (apply_preset, ease, plan_animation,
                            plan_separate_engine_job, sample_track)


class TestAnim(unittest.TestCase):
    def test_easings_endpoints(self):
        for n in ("linear", "ease_in", "ease_out", "ease_in_out", "hold", "spring"):
            self.assertEqual(ease(n, 1), 1.0)
        self.assertEqual(ease("linear", 0.5), 0.5)
        self.assertLess(ease("ease_in", 0.5), 0.5)
        self.assertGreater(ease("ease_out", 0.5), 0.5)
        with self.assertRaises(ValueError):
            ease("nope", 0.5)

    def test_sample_track(self):
        kf = [{"t": 0, "value": 0, "easing": "linear"}, {"t": 2, "value": 10}]
        self.assertEqual(sample_track(kf, -1), 0)
        self.assertEqual(sample_track(kf, 1), 5)
        self.assertEqual(sample_track(kf, 99), 10)

    def test_presets(self):
        for name in ("text_pop", "ken_burns", "logo_reveal", "shape_morph"):
            p = apply_preset(name, "asset-1", 2.0, fps=30)
            self.assertEqual(p["frames"], 61)
            self.assertFalse(p["render_proven"])
        pop = apply_preset("text_pop", "t1", 0.34)
        self.assertGreater(max(pop["samples"]["scale"]), 1.0)

    def test_validation(self):
        with self.assertRaises(ValueError):
            plan_animation("text", "../etc/passwd", 1, {"x": [{"t": 0, "value": 0}]})
        with self.assertRaises(ValueError):
            plan_animation("text", "a1", 1, {"opacity": [{"t": 0, "value": 2},
                                                          {"t": 1, "value": 2}]})
        with self.assertRaises(ValueError):
            plan_animation("video", "a1", 1, {"shell": [{"t": 0, "value": 0}]})

    def test_separate_engine(self):
        j = plan_separate_engine_job("depth", "clip1", {"model_id": "depth-v1"})
        self.assertTrue(j["approval_required"])
        with self.assertRaises(ValueError):
            plan_separate_engine_job("scene3d", "a1", {"command": "rm"})


if __name__ == "__main__":
    unittest.main()
