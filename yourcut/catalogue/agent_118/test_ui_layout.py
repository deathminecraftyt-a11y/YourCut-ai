import unittest
from .ui_layout import PanelLayout, WindowOrganisation, search, MenuAction, context_menu, DropTarget, validate_drop, Toolbar

class T(unittest.TestCase):
    def test_panel_resize_clamps_and_sums(self):
        p = PanelLayout({"media": .3, "preview": .4, "timeline": .3})
        r = p.resize("preview", .95)
        self.assertAlmostEqual(sum(r.values()), 1.0, places=6)
        self.assertGreaterEqual(min(r.values()), .05)
        with self.assertRaises(KeyError): p.resize("nope", .5)
    def test_windows_tabs_move_float_close(self):
        w = WindowOrganisation(); w.add_tab("left", "media"); w.add_tab("left", "effects")
        self.assertEqual(w.activate("left", "effects"), "effects")
        w.move("effects", "right"); self.assertEqual(w.active["right"], "effects")
        w.float_window("media"); self.assertIn("media", w.floating)
        w.close("media"); self.assertNotIn("media", w.floating)
    def test_global_and_settings_search_accents(self):
        items = [{"title": "Réglages audio", "keywords": "volume"}, {"title": "Export vidéo", "keywords": "mp4"}]
        self.assertEqual(search(items, "reglages")[0]["title"], "Réglages audio")
        self.assertEqual(search(items, "volume")[0]["title"], "Réglages audio")
        self.assertEqual(search(items, "zzz"), [])
    def test_context_menu_filtered(self):
        acts = [MenuAction("cut", "Couper", frozenset({"clip"})), MenuAction("del", "Supprimer", frozenset({"clip", "asset"}), True)]
        m = context_menu(acts, "asset")
        self.assertEqual([x["action_id"] for x in m], ["del"]); self.assertTrue(m[0]["requires_approval"])
    def test_drop_validation_asset_id_only(self):
        t = DropTarget("timeline-video", frozenset({"video", "image"}))
        self.assertTrue(validate_drop({"kind": "video", "asset_id": "a_1"}, t)["ok"])
        self.assertFalse(validate_drop({"kind": "audio", "asset_id": "a_1"}, t)["ok"])
        self.assertFalse(validate_drop({"kind": "video", "asset_id": "../etc/passwd"}, t)["ok"])
    def test_toolbar_customise(self):
        tb = Toolbar({"cut": "Couper", "export": "Exporter", "undo": "Annuler"})
        self.assertEqual(tb.set_buttons(["export", "cut", "export"]), ["export", "cut"])
        self.assertEqual(tb.move_button("cut", 0), ["cut", "export"])
        with self.assertRaises(ValueError): tb.set_buttons(["shell"])

if __name__ == "__main__": unittest.main()
