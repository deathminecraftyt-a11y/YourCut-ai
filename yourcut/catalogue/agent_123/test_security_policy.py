import unittest
from datetime import datetime, timedelta, timezone
from .security_policy import (sniff_import, authorize_asset, create_share_link,
                             check_rights, audit_a11y_html)
NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
TOKEN = "x" * 40
class T(unittest.TestCase):
    def test_sniff(self):
        self.assertTrue(sniff_import(b"\x89PNG\r\n\x1a\nrest", "image")["ok"])
        self.assertEqual(sniff_import(b"MZevil", "image")["reason"], "executable_refused")
        self.assertEqual(sniff_import(b"\x89PNG\r\n\x1a\n", "video")["reason"], "kind_mismatch")
        self.assertTrue(sniff_import(b"\x00\x00\x00\x18ftypmp42", "video")["ok"])
        self.assertTrue(sniff_import(b"WEBVTT\n", "captions")["ok"])
    def test_isolation(self):
        aid = "asset_" + "a" * 32
        reg = {aid: {"project_id": "p1", "revoked": False}}
        self.assertTrue(authorize_asset("p1", aid, reg))
        self.assertFalse(authorize_asset("p2", aid, reg))  # IDOR, refus générique
        self.assertFalse(authorize_asset("p1", "../../etc/passwd", reg))
    def test_share_expiry_revoke(self):
        link = create_share_link("l1", "p1", "view", NOW + timedelta(days=1), TOKEN, NOW)
        self.assertTrue(link.check(TOKEN, NOW)["ok"])
        self.assertEqual(link.check(TOKEN, NOW, "edit")["reason"], "insufficient_scope")
        self.assertEqual(link.check("y" * 40, NOW)["reason"], "denied")
        self.assertEqual(link.check(TOKEN, NOW + timedelta(days=2))["reason"], "expired")
        self.assertTrue(link.revoke(NOW)); self.assertFalse(link.revoke(NOW))
        self.assertEqual(link.check(TOKEN, NOW)["reason"], "revoked")
        with self.assertRaises(ValueError):
            create_share_link("l2", "p1", "view", NOW - timedelta(days=1), TOKEN, NOW)
    def test_rights(self):
        self.assertFalse(check_rights(None, commercial=False)["ok"])
        r = {"licence": "CC-BY-4.0", "source": "utilisateur", "commercial_use": True,
             "attribution_required": True, "attribution": "Nlox"}
        self.assertEqual(check_rights(r, commercial=True)["attribution"], "Nlox")
        self.assertFalse(check_rights({**r, "commercial_use": False}, commercial=True)["ok"])
    def test_a11y(self):
        bad = audit_a11y_html('<html><body><button></button><img src=x tabindex=3></body></html>')
        self.assertFalse(bad["ok"]); self.assertIn("button_without_name", bad["issues"])
        good = audit_a11y_html('<html lang="fr"><a href="#main">skip</a><button aria-label="Lire"></button>'
                               '<img alt="x"><div aria-live="polite"></div>:focus-visible</html>')
        self.assertTrue(good["ok"], good)
if __name__ == "__main__":
    unittest.main()
