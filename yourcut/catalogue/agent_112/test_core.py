import unittest

from .core import (CacheEntry, background_render_plan, cache_status,
                  clean_plan, plan_eviction, preview_plan, vram_plan)

E = lambda i, k, s, t, pinned=False: CacheEntry(i, k, s, t, pinned)
ENTRIES = [E("a", "waveform", 100, 10), E("b", "render", 500, 1),
           E("c", "proxy", 300, 5), E("d", "frame", 200, 2, pinned=True)]


class CacheTests(unittest.TestCase):
    def test_status(self):
        s = cache_status(ENTRIES, 1000)
        self.assertEqual((s["used_bytes"], s["over_budget_bytes"],
                          s["pinned_bytes"]), (1100, 100, 200))
        self.assertEqual(s["by_kind"]["render"], 500)

    def test_smart_evicts_cheap_first_not_oldest_render(self):
        p = plan_eviction(ENTRIES, 1000, "smart")  # overflow 100
        self.assertEqual(p["evict"], ["a"])  # waveform before old render
        self.assertEqual(p["remaining_over_bytes"], 0)

    def test_auto_is_lru_and_never_pinned(self):
        p = plan_eviction(ENTRIES, 100, "auto")  # overflow 1000
        self.assertEqual(p["evict"], ["b", "c", "a"])  # d pinned, skipped
        self.assertEqual(p["remaining_over_bytes"], 100)  # pinned remains

    def test_manual_evicts_nothing(self):
        p = plan_eviction(ENTRIES, 100, "manual")
        self.assertEqual(p["evict"], [])
        self.assertTrue(p["needs_approval"])
        self.assertEqual(p["remaining_over_bytes"], 1000)

    def test_incoming_and_no_overflow(self):
        self.assertEqual(plan_eviction(ENTRIES, 5000)["evict"], [])
        self.assertEqual(plan_eviction([], 100, "smart", 150)["remaining_over_bytes"], 50)

    def test_clean_plan_protects_pinned_and_never_executes(self):
        p = clean_plan(ENTRIES)
        self.assertEqual(sorted(p["delete"]), ["a", "b", "c"])
        self.assertEqual(p["protected_pinned"], ["d"])
        self.assertTrue(p["needs_approval"] and not p["executed"])
        p2 = clean_plan(ENTRIES, "selected", ["d", "a"])
        self.assertEqual((p2["delete"], p2["protected_pinned"]), (["a"], ["d"]))

    def test_validation(self):
        for bad in (lambda: E("../x", "proxy", 1, 0),
                    lambda: E("a", "evil", 1, 0),
                    lambda: E("a", "proxy", -1, 0),
                    lambda: plan_eviction(ENTRIES, 1, "yolo"),
                    lambda: clean_plan(ENTRIES, "selected", ["ghost"]),
                    lambda: cache_status([ENTRIES[0], ENTRIES[0]], 1)):
            self.assertRaises(ValueError, bad)


class VramPreviewRenderTests(unittest.TestCase):
    def test_vram_no_gpu_honest_fallback(self):
        p = vram_plan(None, 1920, 1080)
        self.assertFalse(p["gpu"])
        self.assertEqual(p["fallback"], "software")
        self.assertIsNone(p["fits"])
        self.assertEqual(p["recommended_preview"]["quality"], "low")

    def test_vram_fits_and_too_small(self):
        self.assertTrue(vram_plan(8192, 1920, 1080, layers=4)["fits"])
        small = vram_plan(128, 3840, 2160, layers=8)
        self.assertFalse(small["fits"])
        self.assertEqual(small["fallback"], "lower_preview")

    def test_preview_low_caps_proxy_box_high_native(self):
        low = preview_plan(3840, 2160, "low")
        self.assertEqual((low["width"], low["height"], low["preset_id"]),
                         (960, 540, "proxy-540p"))
        high = preview_plan(1920, 1080, "high")
        self.assertTrue(high["is_native"])
        vert = preview_plan(1080, 1920, "low")  # aspect kept, even dims
        self.assertEqual(vert["width"] % 2 + vert["height"] % 2, 0)
        self.assertLessEqual(vert["height"], 540)

    def test_background_render_reserves_foreground(self):
        self.assertEqual(background_render_plan("normal", 4)["usable_workers"], 3)
        self.assertEqual(background_render_plan("high", 4)["usable_workers"], 4)
        self.assertEqual(background_render_plan("low", 1)["usable_workers"], 1)
        self.assertRaises(ValueError, background_render_plan, "normal", 99)


if __name__ == "__main__":
    unittest.main()
