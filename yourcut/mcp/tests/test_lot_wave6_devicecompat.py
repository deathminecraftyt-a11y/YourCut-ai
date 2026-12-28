"""Lot wave6 DEVICE-COMPAT (2026-12-27) — IDs 1089-1104 sélection.

Appel MCP réel via ``yourcut.system_capability_list`` (0 nouvel
outil, 169 inchangé) : détection hôte réelle, packaging
Windows/macOS/Android relu, PWA/breakpoints/handlers mesurés,
nœuds matériels comptés en lecture seule, profil d'écran déclaré
classé. Limite honnête : aucun appareil réel Windows/macOS/
Android/iPad/tablette/tactile/souris/caméra/micro/interface
testé ici, donc gain +0, promotable=false pour les 11 IDs.
"""
import platform
import tempfile
import unittest

from yourcut.mcp.server import McpServer

IDS = [1089, 1090, 1092, 1093, 1094, 1095, 1096,
       1101, 1102, 1103, 1104]


class LotWave6DeviceCompatTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave6-device-")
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

    def test_mesures_reelles_gain_zero(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        spec = [t for t in lst["result"]["tools"]
                if t["name"] == "yourcut.system_capability_list"][0]
        props = spec["inputSchema"]["properties"]
        self.assertIn("include_device_compat_wave6", props)
        self.assertIn("device_compat_input", props)

        out = self.call({
            "include_device_compat_wave6": True,
            "device_compat_input": {
                "platform_hint": "ipados",
                "viewport": {"width": 768, "height": 1024,
                             "pointer": "coarse", "hover": "none",
                             "touch_points": 5}}})
        self.assertNotIn("error", out, out)
        rapport = out["device_compat_wave6"]
        self.assertEqual(rapport["gain_matrice"], 0)
        rows = {r["id"]: r for r in rapport["ids"]}
        self.assertEqual(sorted(rows), IDS)
        for fid in IDS:
            self.assertEqual(rows[fid]["statut"],
                             "codee_non_prouvee", fid)
            self.assertFalse(rows[fid]["promotable"], fid)
            self.assertFalse(rows[fid]["real_device_tested"], fid)
            self.assertTrue(rows[fid]["limite_fr"], fid)
            self.assertTrue(rows[fid]["next_action_fr"], fid)

        mesures = rapport["mesures"]
        # Hôte réel de cette machine, pas une valeur codée en dur.
        self.assertEqual(mesures["host"]["system"],
                         platform.system())
        self.assertEqual(mesures["host"]["machine"],
                         platform.machine())
        # Packaging relu dans le repo.
        win = mesures["packaging"]["windows"]
        self.assertTrue(win["wix"]["present"])
        self.assertGreater(win["wix"]["bytes"], 0)
        self.assertTrue(win["major_upgrade"])
        self.assertTrue(win["unsigned_declared"])
        self.assertFalse(win["authenticode_signing"])
        mac = mesures["packaging"]["macos"]
        self.assertEqual(mac["archs"], ["arm64", "x86_64"])
        self.assertTrue(mac["unsigned_declared"])
        self.assertFalse(mac["codesign"])
        self.assertFalse(mac["notarization"])
        android = mesures["packaging"]["android"]
        self.assertEqual(android["min_sdk"], 24)
        self.assertEqual(android["target_sdk"], 35)
        self.assertEqual(android["permissions"], ["INTERNET"])
        self.assertFalse(android["camera_permission"])
        self.assertFalse(android["microphone_permission"])
        # Web mesuré : icônes PNG réelles, breakpoints, handlers.
        web = mesures["web"]
        self.assertEqual(web["manifest_display"], "standalone")
        self.assertEqual(web["icon_192_px"], [192, 192])
        self.assertEqual(web["icon_512_px"], [512, 512])
        self.assertEqual(web["apple_touch_icon_px"], [180, 180])
        self.assertEqual(web["breakpoints_px"], [600, 840, 1150])
        self.assertTrue(web["touch_target_at_least_48px"])
        self.assertGreaterEqual(web["pointer_handlers"], 3)
        self.assertEqual(web["wheel_handlers"], 0)
        self.assertEqual(web["contextmenu_handlers"], 0)
        self.assertFalse(web["get_user_media"])
        # Matériel : comptages seuls, jamais classé ni prouvé.
        hw = mesures["hardware"]
        for cle in ("video_nodes", "audio_pcm_nodes",
                    "audio_control_nodes", "input_event_nodes",
                    "media_nodes", "audio_cards"):
            self.assertIsInstance(hw[cle], int, cle)
            self.assertGreaterEqual(hw[cle], 0, cle)
        self.assertFalse(hw["classified"])
        self.assertFalse(hw["compatibility_proven"])
        self.assertFalse(hw["obs_input_enumeration"])
        texte = str(rapport)
        for interdit in ("/dev/video", "/dev/snd", "serial"):
            self.assertNotIn(interdit, texte)
        # Profil déclaré classé, jamais présenté comme mesuré.
        profil = rapport["declared_profile"]
        self.assertTrue(profil["declared_only"])
        self.assertFalse(profil["real_device_tested"])
        self.assertEqual(profil["viewport"]["layout_class"],
                         "medium")
        self.assertEqual(profil["viewport"]["input_class"],
                         "touch")
        self.assertEqual(profil["viewport"]["orientation"],
                         "portrait")

    def test_profils_et_refus_bornes(self):
        out = self.call({
            "include_device_compat_wave6": True,
            "device_compat_input": {
                "platform_hint": "windows",
                "viewport": {"width": 1920, "height": 1080,
                             "pointer": "fine", "hover": "hover",
                             "touch_points": 0}}})
        vue = out["device_compat_wave6"]["declared_profile"][
            "viewport"]
        self.assertEqual(vue["layout_class"], "desktop")
        self.assertEqual(vue["input_class"], "mouse_or_pen")
        # Sans le flag, pas de rapport (comportement inchangé).
        out = self.call({})
        self.assertNotIn("device_compat_wave6", out)
        bad = [
            {"platform_hint": "shell"},
            {"inconnu": {}},
            {"viewport": {"width": 100, "height": 800}},
            {"viewport": {"width": True, "height": 800}},
            {"viewport": {"width": 768, "height": 1024,
                          "pointer": "laser"}},
            {"viewport": {"width": 768, "height": 1024,
                          "touch_points": 99}},
            {"viewport": {"width": 768, "height": 1024,
                          "device_id": "x"}},
        ]
        for payload in bad:
            r = self.call({"include_device_compat_wave6": True,
                           "device_compat_input": payload})
            self.assertEqual(r["error"]["code"],
                             "invalid_argument", f"{payload}: {r}")
        r = self.call({"include_device_compat_wave6": "oui"})
        self.assertEqual(r["error"]["code"], "invalid_argument")


if __name__ == "__main__":
    unittest.main()
