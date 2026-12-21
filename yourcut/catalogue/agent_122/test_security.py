import tempfile
import unittest
from pathlib import Path

from .security import (AuditChain, cloud_policy, redact_secrets,
                      scan_malicious, secret_reference_valid,
                      secure_delete_file, transfer_policy, verify_extension)

A = "asset_" + "a" * 32


class TestSecurity(unittest.TestCase):
    def test_extension(self):
        self.assertTrue(verify_extension("film.mp4", "video", "mp4")["ok"])
        self.assertFalse(verify_extension("film.exe", "video")["ok"])
        self.assertFalse(verify_extension("film.mp4.exe", "video")["ok"])
        self.assertFalse(verify_extension("film.png", "video", "png")["ok"])
        self.assertFalse(verify_extension("film.mp4", "video", "png")["ok"])
        self.assertFalse(verify_extension("../film.mp4", "video")["ok"])

    def test_malicious(self):
        self.assertFalse(scan_malicious(b"MZ\x90\x00", "mp4")["ok"])
        self.assertFalse(scan_malicious(b"#!/bin/sh", "srt")["ok"])
        self.assertFalse(scan_malicious(b"PK\x03\x04", "mp4")["ok"])
        self.assertFalse(scan_malicious(b"\x89PNG", "exe")["ok"])
        self.assertTrue(scan_malicious(b"\x89PNG\r\n", "png")["ok"])

    def test_redact_and_refs(self):
        out = redact_secrets({"api_key": "sk-123456789", "note": "Bearer abcdefgh123"})
        self.assertNotIn("sk-", str(out)); self.assertNotIn("abcdefgh", str(out))
        self.assertTrue(secret_reference_valid("vault://yourcut/openrouter"))
        self.assertFalse(secret_reference_valid("sk-123456789"))

    def test_audit_chain_and_history(self):
        c = AuditChain()
        c.append("ia", "asset.read", A, "2026-12-21T14:00:00Z",
                 {"token": "secret-value"})
        c.append("user", "export", A, "2026-12-21T14:01:00Z")
        self.assertTrue(c.verify())
        self.assertEqual(len(c.access_history(A)), 2)
        self.assertNotIn("secret-value", str(c.access_history(A)))
        c._events[0]["action"] = "tampered"
        self.assertFalse(c.verify())

    def test_transfer_and_cloud(self):
        self.assertFalse(transfer_policy("export", "local", 10, False)["allowed"])
        self.assertFalse(transfer_policy("export", "local", 10, True, True)["allowed"])
        self.assertTrue(transfer_policy("export", "local", 10, True)["allowed"])
        self.assertFalse(transfer_policy("cloud_upload", "evil", 10, True)["allowed"])
        self.assertFalse(cloud_policy(False, True, True)["allowed"])
        self.assertFalse(cloud_policy(True, False, True)["allowed"])
        self.assertTrue(cloud_policy(True, True, True)["allowed"])

    def test_secure_delete(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.bin"; p.write_bytes(b"sensible" * 100)
            self.assertTrue(secure_delete_file(p, passes=2)["ok"])
            self.assertFalse(p.exists())
            link = Path(d) / "l"; link.symlink_to(Path(d))
            self.assertFalse(secure_delete_file(link)["ok"])


if __name__ == "__main__":
    unittest.main()
