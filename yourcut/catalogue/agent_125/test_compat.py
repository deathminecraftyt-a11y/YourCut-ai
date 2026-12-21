import unittest
from .compat import assess, layout_for_width, display_plan, stylus_sample, map_input_event, check_keymap, FEATURES

class T(unittest.TestCase):
    def test_layout_breakpoints(self):
        self.assertEqual([layout_for_width(w) for w in (390, 700, 900, 1400)],
                         ["compact", "medium", "expanded", "wide"])
    def test_android_pwa_not_native_not_proven(self):
        r = assess({"platform": "android", "width": 800, "height": 1280, "pointer": "coarse", "touch_points": 10})
        self.assertTrue(r["pwa_route"] and r["touch"] and not r["native_package"] and not r["proven_on_device"])
        self.assertEqual(r["min_target_px"], 48); self.assertFalse(r["hover_dependent_ui_allowed"])
    def test_desktop_mouse_external(self):
        r = assess({"platform": "linux", "width": 1920, "height": 1080, "pointer": "fine", "hover": True, "dark": True,
                    "displays": [{"width": 1920, "height": 1080}, {"width": 1280, "height": 720, "scale": 1.25}]})
        self.assertTrue(r["native_package"] and r["hover_dependent_ui_allowed"])
        self.assertEqual(r["accent"], "#3B82F6"); self.assertTrue(r["display_plan"]["external_preview"])
    def test_single_display_no_fake_external(self):
        self.assertIsNone(display_plan([{"width": 1366, "height": 768}])["preview_display"])
    def test_invalid_profiles_refused(self):
        for p in ({"platform": "amiga", "width": 800}, {"platform": "web", "width": 10},
                  {"platform": "web", "width": 800, "pointer": "telepathy"}):
            with self.assertRaises(ValueError): assess(p)
    def test_stylus_bounds(self):
        self.assertTrue(stylus_sample(0.5, 10, -5)["drawing"])
        with self.assertRaises(ValueError): stylus_sample(1.5)
    def test_control_surface_bounded(self):
        self.assertEqual(map_input_event({"kind": "jog", "delta": -12})["frames"], -12)
        self.assertEqual(map_input_event({"kind": "button", "action": "split"})["action"], "split")
        for e in ({"kind": "shuttle", "speed": 99}, {"kind": "button", "action": "shell"},
                  {"kind": "midi_raw", "bytes": [1]}):
            with self.assertRaises(ValueError): map_input_event(e)
    def test_keymap_conflicts(self):
        self.assertTrue(check_keymap({"J": "jog", "K": "play_pause"})["ok"])
        self.assertFalse(check_keymap({"J": "split", "C": "split"})["ok"])
        with self.assertRaises(ValueError): check_keymap({"X": "rm_rf"})
    def test_features_cover_slice(self):
        self.assertEqual(sorted(FEATURES), list(range(1092, 1101)))

if __name__ == "__main__":
    unittest.main()
