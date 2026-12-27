"""Lot wave2-x14 (2026-12-27) — IDs 1029-1038,1050,1055,1059,1061-1063.

Appels MCP réels via McpServer.handle + approbation locale, état
persisté relu (y compris après redémarrage), fichier chiffré mesuré
(marqueur clair absent, restauration vérifiée par hash).
Limites honnêtes : état local que l'UI consomme (pas de rendu OS,
pas de serveur cloud de sessions, clé locale 0600 pas coffre OS).
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_lot_wave02 import make_bundle


class LotWave2X14Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-x14-")
        make_bundle(self.root)
        self.srv = self._server()
        self.addCleanup(lambda: self.srv.close())
        self.n = 0

    def _server(self):
        srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        return srv

    def call(self, name, args=None, srv=None):
        r = (srv or self.srv).handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def write(self, args, expect_error=None):
        self.n += 1
        args = {**args, "idempotency_key": f"x14-{self.n}"}
        first = self.call("yourcut.workspace_set", args)
        if expect_error:
            self.assertEqual((first.get("error") or {}).get("code"),
                             expect_error, first)
            return first
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required", first)
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(req)["action_hash"])
        done = self.call("yourcut.workspace_set",
                         {**args, "approval_request_id": req})
        self.assertNotIn("error", done, done)
        return done

    def get(self, section="all", **kw):
        got = self.call("yourcut.workspace_get",
                        {"section": section, **kw})
        self.assertNotIn("error", got, got)
        return got

    def test_x14_complet(self):
        listed = self.srv.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}})["result"]["tools"]
        self.assertEqual(len(listed), 169)  # 0 nouvel outil

        # 1029 couleurs personnalisées + garde contraste WCAG.
        out = self.write({"action": "color_set", "color_role": "accent",
                          "color": "#FFD54F"})
        self.assertEqual(out["custom_colors"]["accent"], "#FFD54F")
        self.assertGreaterEqual(out["contrast_ratio"], 4.5)
        self.write({"action": "color_set", "color_role": "text",
                    "color": "#111111"}, expect_error="invalid_argument")

        # 1030 taille des panneaux (bornée, relue).
        self.write({"action": "panel_resize", "panel_id": "media",
                    "width_px": 444, "height_px": 700})
        panel = self.get("layout")["layout"]["panels"]["media"]
        self.assertEqual((panel["width_px"], panel["height_px"]),
                         (444, 700))
        self.write({"action": "panel_resize", "panel_id": "media",
                    "width_px": 10}, expect_error="invalid_argument")

        # 1031 organisation des fenêtres : tuilage mesuré.
        for view in ("timeline", "preview", "audio"):
            self.write({"action": "window_open", "view": view,
                        "project_id": "yc_demo"})
        out = self.write({"action": "window_organise",
                          "window_layout": "tile",
                          "screen_width_px": 1920,
                          "screen_height_px": 1080})
        wins = out["windows"]
        self.assertEqual([w["x"] for w in wins], [0, 640, 1280])
        self.assertTrue(all(w["width_px"] == 640 for w in wins))
        out = self.write({"action": "window_organise",
                          "window_layout": "tabs"})
        self.assertEqual(out["window_tab_group"]["active"],
                         wins[-1]["window_id"])

        # 1034 recherche dans les paramètres (accents ignorés).
        hits = self.get("settings_search", query="langue")[
            "settings_results"]
        self.assertTrue(any(h["key"] == "locale" for h in hits), hits)
        hits = self.get("settings_search", query="notification")[
            "settings_results"]
        self.assertTrue(any(h["key"] == "notifications" for h in hits))

        # 1035 menus contextuels typés par contexte.
        menu = self.get("context_menu", context="clip")["context_menu"]
        ids = [i["action_id"] for i in menu["items"]]
        self.assertIn("clip_split", ids)
        self.assertTrue(any(i["destructive"] for i in menu["items"]))
        bad = self.call("yourcut.workspace_get",
                        {"section": "context_menu", "context": "nope"})
        self.assertIn("error", bad)

        # 1036 glisser-déposer : validation asset_id seulement.
        ok = self.get("drop_validate", asset_id="asset_abc",
                      drop_target="timeline", drop_kind="video")
        self.assertTrue(ok["drop"]["accepted"])
        ko = self.get("drop_validate", asset_id="asset_abc",
                      drop_target="timeline", drop_kind="audio")
        self.assertTrue(ko["drop"]["accepted"])  # audio sur timeline ok
        ko = self.get("drop_validate", asset_id="../etc/passwd",
                      drop_target="timeline", drop_kind="video")
        self.assertFalse(ko["drop"]["accepted"])
        ko = self.get("drop_validate", asset_id="asset_abc",
                      drop_target="captions", drop_kind="video")
        self.assertFalse(ko["drop"]["accepted"])

        # 1037 barre d'outils personnalisable + 1038 boutons.
        out = self.write({"action": "toolbar_customise",
                          "toolbar_buttons": ["save", "undo", "export"]})
        self.assertEqual(out["toolbar"], ["save", "undo", "export"])
        self.write({"action": "toolbar_customise",
                    "toolbar_buttons": ["rm_rf"]},
                   expect_error="invalid_argument")
        out = self.write({"action": "button_customise",
                          "button_id": "export", "button_index": 0})
        self.assertEqual(out["toolbar"][0], "export")
        out = self.write({"action": "button_customise",
                          "button_id": "redo", "button_visible": True})
        self.assertIn("redo", out["toolbar"])
        out = self.write({"action": "button_customise",
                          "button_id": "redo", "button_visible": False})
        self.assertNotIn("redo", out["toolbar"])

        # 1050 interface multilingue : locale + libellés traduits.
        out = self.write({"action": "locale_set", "locale": "nl"})
        self.assertEqual(out["locale"], "nl")
        labels = self.get("locale")["labels"]
        self.assertEqual(labels["export"], "Exporteren")
        self.write({"action": "locale_set", "locale": "xx"},
                   expect_error="invalid_argument")

        # 1055 notifications personnalisables + file locale mesurée.
        out = self.write({"action": "notifications_set",
                          "notifications": {
                              "enabled": True,
                              "categories": {"render_done": True,
                                             "tips": False},
                              "quiet_hours": {"start": "22:00",
                                              "end": "07:00"}}})
        self.assertFalse(
            out["notifications"]["categories"]["tips"])
        out = self.write({"action": "notification_send",
                          "notification_category": "render_done",
                          "notification_title": "Rendu terminé"})
        self.assertEqual(out["notification"]["status"], "queued")
        out = self.write({"action": "notification_send",
                          "notification_category": "tips",
                          "notification_title": "Astuce"})
        self.assertEqual(out["notification"]["status"],
                         "suppressed_category_off")

        # 1059 déconnexion à distance : révocation de session.
        self.write({"action": "session_register",
                    "session_id": "sess_tablet", "user_id": "mahmoudi",
                    "device_id": "tablet"})
        self.write({"action": "session_register",
                    "session_id": "sess_phone", "user_id": "mahmoudi",
                    "device_id": "phone"})
        out = self.write({"action": "session_revoke",
                          "session_id": "sess_phone"})
        self.assertEqual(out["revoked_sessions"], ["sess_phone"])
        sessions = {s["session_id"]: s["active"]
                    for s in self.get("sessions")["sessions"]}
        self.assertEqual(sessions, {"sess_tablet": True,
                                    "sess_phone": False})

        # 1061 permissions par projet, fail-closed.
        self.write({"action": "project_permissions_set",
                    "project_id": "yc_demo", "user_id": "invite",
                    "project_role": "viewer"})
        chk = self.get("project_permissions", project_id="yc_demo",
                       user_id="invite", permission="write")
        self.assertFalse(chk["permission_check"]["allowed"])
        chk = self.get("project_permissions", project_id="yc_demo",
                       user_id="invite", permission="read")
        self.assertTrue(chk["permission_check"]["allowed"])
        chk = self.get("project_permissions", project_id="yc_demo",
                       user_id="inconnu", permission="read")
        self.assertFalse(chk["permission_check"]["allowed"])

        # 1063 sauvegarde chiffrée + restauration vérifiée.
        out = self.write({"action": "backup_encrypt",
                          "backup_id": "avant-test"})
        backup = out["backup"]
        raw = Path(self.root, backup["file"]).read_bytes()
        self.assertNotIn(b"mahmoudi", raw)
        self.assertEqual(backup["ciphertext_sha256"],
                         hashlib.sha256(raw).hexdigest())
        out = self.write({"action": "backup_restore_check",
                          "backup_id": "avant-test"})
        self.assertTrue(out["backup_check"]["hash_ok"])
        self.assertGreater(out["backup_check"]["plaintext_bytes"], 100)

        # 1062 chiffrement des données au repos (état workspace).
        status = self.get("encryption")["encryption"]
        self.assertFalse(status["data_encrypted"])
        out = self.write({"action": "encryption_enable"})
        self.assertTrue(out["encryption"]["data_encrypted"])
        state_raw = (Path(self.root) / ".yourcut-workspace.json"
                     ).read_bytes()
        self.assertNotIn(b"mahmoudi", state_raw)
        self.assertNotIn(b"sess_tablet", state_raw)
        # Écriture + relecture après redémarrage, toujours chiffré.
        self.write({"action": "locale_set", "locale": "fr"})
        srv2 = self._server()
        try:
            got = self.call("yourcut.workspace_get",
                            {"section": "locale"}, srv=srv2)
            self.assertEqual(got["locale"], "fr")
            got = self.call("yourcut.workspace_get",
                            {"section": "encryption"}, srv=srv2)
            self.assertTrue(got["encryption"]["data_encrypted"])
            self.assertEqual(got["encryption"]["algorithm"],
                             "AES-256-CBC+PBKDF2 (OpenSSL)")
        finally:
            srv2.close()


if __name__ == "__main__":
    unittest.main()
