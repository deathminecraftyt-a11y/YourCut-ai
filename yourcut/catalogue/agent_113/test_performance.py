import unittest

from .performance import (choose_proxy, diagnose_bottleneck, process_resources,
                         sequence_complexity, step_playback_quality)


class ProxyTest(unittest.TestCase):
    def test_light_source_no_proxy(self):
        self.assertEqual(choose_proxy(1280, 720, 25).scale, 1.0)

    def test_4k_dropping_gets_quarter(self):
        plan = choose_proxy(3840, 2160, 30, drop_rate=0.2, cpu_headroom=0.1)
        self.assertEqual((plan.scale, plan.preset), (0.25, "prores_proxy_quarter"))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            choose_proxy(0, 1080, 30)
        with self.assertRaises(ValueError):
            choose_proxy(1920, 1080, 30, drop_rate=1.5)


class QualityStepTest(unittest.TestCase):
    def test_steps_down_on_drops(self):
        s = step_playback_quality(1.0, 0.12, shown=300)
        self.assertEqual((s.scale, s.changed), (0.5, True))

    def test_small_window_ignored(self):
        self.assertFalse(step_playback_quality(1.0, 0.5, shown=10).changed)

    def test_steps_up_only_when_clean(self):
        self.assertEqual(step_playback_quality(0.5, 0.0, shown=300).scale, 1.0)
        self.assertFalse(step_playback_quality(0.5, 0.01, shown=300).changed)

    def test_floor(self):
        self.assertFalse(step_playback_quality(0.125, 0.9, shown=300).changed)


class ComplexityTest(unittest.TestCase):
    def test_heavy_4k_recommends_proxies(self):
        c = sequence_complexity(300, 8, 40, 10, 3840, 2160)
        self.assertEqual(c.level, "heavy")
        self.assertTrue(any("proxies" in r for r in c.recommendations))

    def test_light(self):
        self.assertEqual(sequence_complexity(5, 1, 0, 0, 1280, 720).level, "light")

    def test_invalid_gpu_count(self):
        with self.assertRaises(ValueError):
            sequence_complexity(1, 1, 2, 3, 1920, 1080)


class BottleneckTest(unittest.TestCase):
    def test_dominant_stage(self):
        b = diagnose_bottleneck({"decode": 900.0, "render": 50.0, "encode": 50.0},
                                cache_hit_rate=0.3)
        self.assertEqual(b.stage, "decode")
        self.assertAlmostEqual(b.share, 0.9)
        self.assertIn("seek thrashing", b.detail)

    def test_zero_and_empty(self):
        self.assertEqual(diagnose_bottleneck({"decode": 0.0}).stage, "none")
        with self.assertRaises(ValueError):
            diagnose_bottleneck({})


class ResourcesTest(unittest.TestCase):
    def test_real_process_snapshot_gpu_honest(self):
        r = process_resources()
        self.assertGreater(r["peak_rss_mb"], 0)
        self.assertGreaterEqual(r["cpu_user_s"], 0)
        self.assertIsNone(r["gpu_utilisation"])
        self.assertIsNone(r["vram_used_mb"])


if __name__ == "__main__":
    unittest.main()
