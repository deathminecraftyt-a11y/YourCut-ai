"""Lot wave50-28 (2026-12-27) — sécurité/accessibilité/plateformes,
appel MCP réel, aucun nouvel outil (plafond 130) : extension de
``yourcut.mode_set`` par opérations ``ui``, état persisté dans le
projet unifié, relu par ``yourcut.project_unified_get``.
Continue w13 sans écraser lots 13 (transcription) et 22 (UI).

Ids : 1052 restauration disposition, 1054 écrans haute densité,
1056 connexion sécurisée, 1058 sessions, 1060 permissions par
utilisateur, 1066 contrôle des transferts, 1067 suppression
sécurisée (fixtures seulement), 1068 historique d'accès chaîné,
1070 protection clés API (jamais de valeur), 1078 révocation,
1079 médias privés, 1081 clavier, 1082 lecteur d'écran,
1085 réduction animations, 1086 zones tactiles, 1087 contrôles
accessibles, 1089 Windows, 1090 macOS, 1092 Android,
1093 iPadOS, 1094 tablettes, 1095 tactile, 1096 souris.
Limites honnêtes : aucune plateforme/appareil réel, navigateur,
lecteur d'écran ni compte live testé ici ; statuts plateforme =
packaging/PWA présents mais non prouvés sur appareil réel.
"""
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


class LotWave28Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave28-")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def ui(self, operation, **args):
        self.n += 1
        payload = {"ui": {"operation": operation, **args},
                   "idempotency_key": f"w28-{self.n}"}
        first = self.call("yourcut.mode_set", payload)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{operation}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.mode_set",
                         {**payload, "approval_request_id": req})
        self.assertNotIn("error", done, f"{operation}: {done}")
        return done

    def test_plafond_130_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        spec = next(t for t in tools
                    if t["name"] == "yourcut.mode_set")
        self.assertIn("1052", spec["description"])
        self.assertIn("secure_delete_fixture",
                      spec["inputSchema"]["properties"]
                      ["ui"]["description"])

    def test_ids_securite_a11y_plateformes_persistance(self):
        # 1051 (lot22, prérequis) puis 1052 restauration + repli écran.
        self.ui("layout_save", layout_id="w28-layout", panels=[
            {"panel": "timeline", "x": 0, "y": 600, "w": 1200,
             "h": 300, "screen": 0},
            {"panel": "preview", "x": 0, "y": 0, "w": 800,
             "h": 600, "screen": 1}])
        restored = self.ui("layout_restore",
                           layout_id="w28-layout", screens=1)
        self.assertEqual(restored["feature_id"], 1052)
        self.assertEqual(restored["screen_fallback"], ["preview"])
        self.assertEqual(restored["panels"][1]["screen"], 0)
        # 1054 haute densité.
        display = self.ui("display_scale", css_w=390, css_h=844,
                          dpr=2)["display"]
        self.assertEqual(display["device_px"], [780, 1688])
        self.assertTrue(display["hidpi"])
        self.assertFalse(display["real_device_tested"])
        # 1056 connexion sécurisée / http bloqué.
        conn = self.ui("connection_status", transport="https",
                       tls_verified=True, pkce=True)["connection"]
        self.assertEqual(conn["status"], "secure")
        self.assertFalse(conn["live_account_tested"])
        conn = self.ui("connection_status",
                       transport="http")["connection"]
        self.assertEqual(conn["status"], "insecure_blocked")
        # 1058 sessions : création, expiration, révocation.
        self.ui("session_create", session_id="sess-1",
                user_id="user-a", ttl_minutes=60, now_epoch=1000)
        self.ui("session_create", session_id="sess-2",
                user_id="user-b", ttl_minutes=1, now_epoch=1000)
        listing = self.ui("sessions_list", now_epoch=2000)
        self.assertEqual(listing["active"], 1)
        self.ui("session_revoke", session_id="sess-1")
        listing = self.ui("sessions_list", now_epoch=2000)
        self.assertEqual(listing["active"], 0)
        # 1060 permissions par utilisateur.
        self.ui("user_permissions_set", user_id="user-a",
                role="viewer")
        self.ui("user_permissions_set", user_id="user-b",
                role="admin")
        self.assertFalse(self.ui("permission_check",
                                 user_id="user-a",
                                 action="write")["allowed"])
        self.assertTrue(self.ui("permission_check", user_id="user-b",
                                action="secure_delete")["allowed"])
        self.assertFalse(self.ui("permission_check",
                                 user_id="inconnu",
                                 action="read")["allowed"])
        # 1066 contrôle des transferts.
        ok = self.ui("transfer_check", direction="export",
                     destination="local", size_bytes=10,
                     approved=True)["transfer"]
        self.assertTrue(ok["allowed"])
        ko = self.ui("transfer_check", direction="cloud_upload",
                     destination="external_unknown", size_bytes=10,
                     contains_private=True)["transfer"]
        self.assertFalse(ko["allowed"])
        self.assertGreaterEqual(len(ko["reasons"]), 2)
        # 1067 suppression sécurisée : fixture seulement, après
        # approbation (la validation ne doit rien effacer).
        fixtures = Path(self.root) / ".yourcut-fixtures"
        fixtures.mkdir()
        target = fixtures / "fixture-1.bin"
        target.write_bytes(b"donnees-fixture" * 100)
        payload = {"ui": {"operation": "secure_delete_fixture",
                          "fixture_id": "fixture-1",
                          "confirm": True},
                   "idempotency_key": "w28-delete"}
        first = self.call("yourcut.mode_set", payload)
        self.assertEqual(first["error"]["code"],
                         "approval_required")
        self.assertTrue(target.is_file())  # pas encore effacé
        req = first["error"]["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.mode_set",
                         {**payload, "approval_request_id": req})
        self.assertTrue(done["deleted"])
        self.assertFalse(target.exists())
        # 1068 historique d'accès chaîné (incl. suppression ci-dessus).
        self.ui("access_record", asset_id="asset-1",
                actor_id="user-a", action="read")
        history = self.ui("access_history", asset_id="asset-1")
        self.assertEqual(history["total"], 1)
        self.assertTrue(history["chain_valid"])
        full = self.ui("access_history")
        self.assertGreaterEqual(full["total"], 2)
        self.assertTrue(full["chain_valid"])
        # 1070 clés API : statut sans valeur, plain refusé.
        status = self.ui("api_key_status", key_id="cle-1",
                         storage="vault", present=True)
        self.assertEqual(status["status"], "protected")
        self.assertFalse(status["value_exposed"])
        status = self.ui("api_key_status", key_id="cle-2",
                         storage="plain", present=True)
        self.assertEqual(status["status"], "exposed_plain_refused")
        # 1078 octroi puis révocation -> accès refusé.
        self.ui("access_grant", grant_id="grant-1",
                user_id="user-a", asset_id="asset-1",
                permission="read")
        self.assertTrue(self.ui("access_check",
                                grant_id="grant-1")
                        ["access_allowed"])
        self.assertFalse(self.ui("access_revoke",
                                 grant_id="grant-1")
                         ["access_allowed"])
        self.assertFalse(self.ui("access_check",
                                 grant_id="grant-1")
                         ["access_allowed"])
        # 1079 média privé : aucun chemin/URL exposé.
        self.ui("asset_privacy_set", asset_id="asset-1",
                visibility="private")
        privacy = self.ui("asset_privacy_status", asset_id="asset-1")
        self.assertTrue(privacy["owner_only"])
        self.assertFalse(privacy["path_exposed"])
        self.assertIsNone(privacy["public_url"])
        # 1081 clavier, 1082 lecteur d'écran, 1087 contrôles.
        kb = self.ui("keyboard_audit", elements=[
            {"id": "ok", "tabindex": 0, "focus_visible": True},
            {"id": "bad", "tabindex": 3, "focus_visible": False}])
        self.assertFalse(kb["ok"])
        self.assertEqual(len(kb["issues"]), 2)
        sr = self.ui("screen_reader_audit", controls=[
            {"id": "export", "label": "Exporter"},
            {"id": "icone"}])
        self.assertEqual(sr["issues"][0]["id"], "icone")
        self.assertFalse(sr["real_screen_reader_tested"])
        ac = self.ui("accessible_controls_audit", controls=[
            {"id": "export", "label": "Exporter",
             "focusable": True, "keyboard_operable": True}])
        self.assertTrue(ac["ok"])
        # 1085 réduction des animations persistée.
        motion = self.ui("reduced_motion_set", enabled=True,
                         source="system")
        self.assertEqual(motion["animations"], "disabled")
        # 1086 zones tactiles >= 48px.
        touch = self.ui("touch_targets_audit", targets=[
            {"id": "ok", "w": 48, "h": 48},
            {"id": "petit", "w": 32, "h": 48}])
        self.assertEqual(touch["too_small"], ["petit"])
        self.assertFalse(touch["real_tablet_tested"])
        # 1089/1090/1092-1096 plateformes : honnête, non testé réel.
        expected = {"windows": 1089, "macos": 1090,
                    "android": 1092, "ipados": 1093,
                    "tablet": 1094, "touch": 1095, "mouse": 1096}
        for platform, fid in expected.items():
            check = self.ui("platform_check", platform=platform)
            self.assertEqual(check["feature_id"], fid, platform)
            self.assertFalse(check["real_device_tested"], platform)
            self.assertIn("unverified", check["status"], platform)
        # Relecture d'état persisté via l'outil existant.
        project = self.call("yourcut.project_unified_get", {})
        ui = project["project"]["ui"]
        self.assertEqual(ui["active_layout"], "w28-layout")
        self.assertEqual(ui["display"]["device_px"], [780, 1688])
        self.assertEqual(ui["security"]["connection"]["status"],
                         "insecure_blocked")
        self.assertTrue(ui["security"]["sessions"]["sess-1"]
                        ["revoked"])
        self.assertEqual(ui["security"]["permissions"]["user-b"],
                         "admin")
        self.assertTrue(ui["security"]["grants"]["grant-1"]
                        ["revoked"])
        self.assertEqual(ui["security"]["privacy"]["asset-1"],
                         "private")
        self.assertGreaterEqual(len(ui["security"]["audit"]), 3)
        self.assertTrue(ui["a11y"]["reduced_motion"])
        self.assertEqual(sorted(ui["platform_checks"]),
                         sorted(expected))

    def test_refus_avant_approbation(self):
        fixtures = Path(self.root) / ".yourcut-fixtures"
        fixtures.mkdir()
        real = Path(self.root) / "reel.bin"
        real.write_bytes(b"ne-pas-toucher")
        (fixtures / "lien.bin").symlink_to(real)
        bad_ops = [
            {"operation": "layout_restore", "layout_id": "absent"},
            {"operation": "display_scale", "css_w": 390,
             "css_h": 844, "dpr": 0},
            {"operation": "connection_status",
             "transport": "ftp"},
            {"operation": "user_permissions_set",
             "user_id": "u", "role": "superuser"},
            {"operation": "transfer_check", "direction": "export",
             "destination": "partout", "size_bytes": 1},
            # Suppression : sans confirm, fixture absente,
            # symlink, traversée de chemin — tout refusé.
            {"operation": "secure_delete_fixture",
             "fixture_id": "fixture-1"},
            {"operation": "secure_delete_fixture",
             "fixture_id": "absente", "confirm": True},
            {"operation": "secure_delete_fixture",
             "fixture_id": "lien", "confirm": True},
            {"operation": "secure_delete_fixture",
             "fixture_id": "../reel", "confirm": True},
            # Aucun secret réel : toute valeur de clé refusée.
            {"operation": "api_key_status", "key_id": "k",
             "storage": "vault", "value": "secret-fixture"},
            {"operation": "asset_privacy_set", "asset_id": "a",
             "visibility": "public"},
            {"operation": "access_revoke", "grant_id": "absent"},
            {"operation": "platform_check", "platform": "linux"},
            {"operation": "reduced_motion_set", "enabled": "oui"},
        ]
        for i, bad in enumerate(bad_ops):
            r = self.call("yourcut.mode_set",
                          {"ui": bad,
                           "idempotency_key": f"w28-bad-{i}"})
            self.assertEqual(r["error"]["code"], "invalid_argument",
                             f"{bad}: {r}")
        self.assertEqual(real.read_bytes(), b"ne-pas-toucher")


if __name__ == "__main__":
    unittest.main()
