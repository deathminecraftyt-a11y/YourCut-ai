"""Lot wave2-x16 (2026-12-27) — compatibilités 1092-1104.

Appel MCP réel via l'outil existant
``yourcut.system_capability_list`` (aucun nouvel outil) :
mesure réelle des assets PWA/CSS/JS du repo et des nœuds
matériels de cette machine, mappings d'entrée bornés
(stylet 1097, surface de contrôle 1098, clavier de montage
1099, moniteurs 1100). Limite honnête : aucun appareil réel
(Android, iPad, tablette graphique, surface, carte, caméra,
micro, interface) n'est testé ici, donc rien n'est promouvable
comme compatibilité prouvée sur appareil.
"""
import tempfile
import unittest

from yourcut.mcp.server import McpServer

IDS = list(range(1092, 1105))


class LotWave2X16CompatTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave2-x16-")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)

    def call(self, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {
                                 "name": "yourcut.system_capability_list",
                                 "arguments": args}})
        return r["result"]["structuredContent"]

    def test_mesure_reelle_et_mappings_bornes(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        out = self.call({
            "include_compat_wave2_x16": True,
            "compat_input": {
                "stylus": {"pointer_type": "pen", "pressure": 0.5,
                           "tilt_x": 30, "tilt_y": -10},
                "control": {"kind": "jog", "delta_frames": 12},
                "keymap": [
                    {"key": "J", "action": "play_reverse"},
                    {"key": "K", "action": "pause"},
                    {"key": "J", "action": "play_forward"}],
                "screens": [
                    {"id": "principal", "w": 1920, "h": 1080,
                     "primary": True},
                    {"id": "externe", "w": 3840, "h": 2160}],
            }})
        self.assertNotIn("error", out, out)
        compat = out["compat_wave2_x16"]
        rows = {r["id"]: r for r in compat["ids"]}
        self.assertEqual(sorted(rows), IDS)
        for fid in IDS:
            self.assertFalse(rows[fid]["promotable"], fid)
            self.assertFalse(rows[fid]["real_device_tested"], fid)
            self.assertTrue(rows[fid]["limite_fr"], fid)
        # Mesures réelles relues dans le repo, pas codées en dur.
        web = compat["mesures"]["web"]
        self.assertEqual(web["manifest_display"], "standalone")
        for bp in (600, 840, 1150):
            self.assertIn(bp, web["breakpoints_px"])
        self.assertGreaterEqual(web["min_touch_target_px"], 48)
        self.assertGreaterEqual(web["pointer_handlers"], 3)
        self.assertTrue(web["stylus_pressure_tilt_handler"])
        self.assertTrue(web["android_packaging_present"])
        self.assertTrue(web["apple_touch_icon_present"])
        hw = compat["mesures"]["hardware"]
        self.assertIsInstance(hw["video_nodes"], int)
        self.assertIsInstance(hw["audio_cards"], int)
        self.assertFalse(hw["compatibility_proven"])
        # Mappings réels calculés depuis l'entrée fournie.
        m = compat["mappings"]
        self.assertEqual(m["stylus"]["brush_size_px"], 26.0)
        self.assertEqual(m["stylus"]["opacity"], 0.5)
        self.assertEqual(m["control"]["action"], "playhead_step")
        self.assertEqual(m["control"]["delta_frames"], 12)
        self.assertEqual(m["keymap"]["conflicts"], ["J"])
        self.assertFalse(m["keymap"]["ok"])
        self.assertEqual(m["display"]["preview_screen"], "externe")
        self.assertTrue(m["display"]["external_preview_possible"])

    def test_ecran_unique_et_refus_bornes(self):
        out = self.call({
            "include_compat_wave2_x16": True,
            "compat_input": {"screens": [
                {"id": "seul", "w": 1280, "h": 720,
                 "primary": True}]}})
        display = out["compat_wave2_x16"]["mappings"]["display"]
        self.assertFalse(display["external_preview_possible"])
        self.assertIsNone(display["preview_screen"])
        bad = [
            {"stylus": {"pointer_type": "pen", "pressure": 2}},
            {"stylus": {"pointer_type": "pen", "pressure": 0.5,
                        "tilt_x": 200}},
            {"control": {"kind": "button", "action": "shell"}},
            {"control": {"kind": "jog", "delta_frames": 100000}},
            {"keymap": [{"key": "J", "action": "rm_rf"}]},
            {"screens": [{"id": "a", "w": 1, "h": 1},
                         {"id": "a", "w": 1, "h": 1}]},
            {"inconnu": {}},
        ]
        for payload in bad:
            r = self.call({"include_compat_wave2_x16": True,
                           "compat_input": payload})
            self.assertEqual(r["error"]["code"], "invalid_argument",
                             f"{payload}: {r}")


if __name__ == "__main__":
    unittest.main()
