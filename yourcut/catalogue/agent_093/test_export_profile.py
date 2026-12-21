import unittest
from .export_profile import (STANDARD_FPS, validate_export_profile,
                            validate_fps, validate_resolution)


class TestResolution(unittest.TestCase):
    def test_810_export_8k(self):
        r = validate_resolution(7680, 4320)
        self.assertEqual((r["preset"], r["custom"], r["aspect"]),
                         ("8k", False, "16:9"))
        self.assertAlmostEqual(r["megapixels"], 33.178, places=3)

    def test_811_custom_resolution(self):
        r = validate_resolution(2000, 1000)
        self.assertTrue(r["custom"])
        self.assertEqual(r["aspect"], "2:1")
        p = validate_export_profile({"width": 2000, "height": 1000})
        self.assertEqual(p["render_params"]["width"], 2000)

    def test_critic_odd_dims_and_bounds(self):
        with self.assertRaises(ValueError):      # h264 4:2:0 impair
            validate_resolution(1919, 1080)
        self.assertEqual(validate_resolution(1919, 1080, "vp9")["width"], 1919)
        for bad in [(True, 1080), (8, 1080), (20000, 1080), (1920.0, 1080)]:
            with self.assertRaises(ValueError):
                validate_resolution(*bad)
        self.assertTrue(validate_resolution(15360, 8640)["warnings"])  # >8K


class TestFps(unittest.TestCase):
    def test_812_to_817_standard_fps_audio_sync_exact(self):
        expected_samples = {24: 2000, 25: 1920, 30: 1600,
                            50: 960, 60: 800, 120: 400}
        self.assertEqual(STANDARD_FPS, tuple(expected_samples))
        for fps, samples in expected_samples.items():
            r = validate_fps(fps)
            self.assertEqual(r["kind"], "standard")
            self.assertTrue(r["audio_sync_exact"])
            self.assertEqual(r["audio_samples_per_frame_48k"], samples)
        self.assertAlmostEqual(validate_fps(120)["frame_duration_ms"], 8.333)

    def test_818_custom_and_broadcast_fps(self):
        b = validate_fps(24000, 1001)
        self.assertEqual(b["kind"], "broadcast")
        self.assertTrue(any("inexprimable" in w for w in b["warnings"]))
        custom = validate_fps(48)
        self.assertEqual(custom["kind"], "custom")
        self.assertTrue(custom["audio_sync_exact"])       # 48000/48 = 1000
        drift = validate_fps(47)
        self.assertFalse(drift["audio_sync_exact"])
        self.assertTrue(drift["warnings"])                # dérive signalée
        for bad in [(0, 1), (30, 0), (True, 1), (1001, 1), (300, 1)]:
            with self.assertRaises(ValueError):
                validate_fps(*bad)


class TestProfile(unittest.TestCase):
    def test_8k120_plan_and_load_warning(self):
        p = validate_export_profile({"preset": "8k", "fps_num": 120})
        self.assertEqual(p["tool"], "yourcut.render_create")
        self.assertEqual(p["render_params"],
                         {"width": 7680, "height": 4320,
                          "fps_num": 120, "fps_den": 1})
        self.assertEqual(p["relative_load_vs_1080p30"], 64.0)  # 16x pixels, 4x fps
        self.assertTrue(any("charge" in w for w in p["warnings"]))

    def test_critic_rejections(self):
        for bad in [{"preset": "8k", "width": 7680},      # exclusifs
                    {"preset": "16k"},                    # preset inconnu
                    {"width": 1920},                      # height manquant
                    {"preset": "1080p", "shell": "rm"},   # clé inconnue
                    {"preset": "1080p", "codec": "evil"},
                    "pas-un-objet"]:
            with self.assertRaises(ValueError):
                validate_export_profile(bad)


if __name__ == "__main__":
    unittest.main()
