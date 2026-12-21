import unittest
from yourcut.catalogue.agent_138.archive_lifecycle import (
    safe_archive_member, verify_hash, classify_corruption, storage_status,
    compression_plan, manifest_check, lifecycle_transition)

H = "a" * 64

class TestArchive(unittest.TestCase):
    def test_safe_members(self):
        self.assertTrue(safe_archive_member("media/clip.mp4"))
        for bad in ("../evil", "/etc/passwd", "a/../../b", "C:\\x", "a\\b", "", "x\x00y"):
            self.assertFalse(safe_archive_member(bad), bad)
        self.assertFalse(safe_archive_member("lien", is_symlink=True))
    def test_hash(self):
        self.assertEqual(verify_hash(H, "sha256:" + H), "ok")
        self.assertEqual(verify_hash(H, "b" * 64), "hash_mismatch")
        self.assertEqual(verify_hash(H, None), "missing")
        self.assertEqual(verify_hash("xyz", H), "invalid_hash")
    def test_corruption_fail_closed(self):
        self.assertEqual(classify_corruption(hash_status="ok", probe_ok=True, size=10), "healthy")
        self.assertEqual(classify_corruption(hash_status="ok", probe_ok=False, size=10), "corrupt")
        self.assertEqual(classify_corruption(hash_status="hash_mismatch", probe_ok=True, size=10), "corrupt")
        self.assertEqual(classify_corruption(hash_status="missing", probe_ok=None, size=None), "missing")
        self.assertEqual(classify_corruption(hash_status="ok", probe_ok=None, size=10), "unknown")
    def test_storage_quota(self):
        self.assertEqual(storage_status(used=10, quota=100, free=1000), "ok")
        self.assertEqual(storage_status(used=85, quota=100, free=1000), "warn")
        self.assertEqual(storage_status(used=90, quota=100, free=1000, incoming=20), "quota_exceeded")
        self.assertEqual(storage_status(used=0, quota=None, free=5, incoming=9), "insufficient_space")
        self.assertEqual(storage_status(used=-1, quota=100, free=10), "invalid")
    def test_compression_plan(self):
        plan = compression_plan([("a.mp4", 100), ("doc.json", 10)])
        self.assertEqual([p["method"] for p in plan], ["store", "deflate"])
        with self.assertRaises(ValueError):
            compression_plan([("../evil", 1)])
    def test_manifest(self):
        good = [{"name": "a.mp4", "size": 5, "sha256": H}]
        self.assertEqual(manifest_check(good, quota=10), [])
        bad = good + [{"name": "a.mp4", "size": 5, "sha256": "x"},
                      {"name": "../e", "size": 1, "sha256": H, "is_symlink": True}]
        probs = manifest_check(bad, quota=6)
        self.assertTrue(any(p.startswith("duplicate") for p in probs))
        self.assertTrue(any(p.startswith("unsafe_member") for p in probs))
        self.assertIn("quota_exceeded", probs)
    def test_lifecycle_guards(self):
        self.assertFalse(lifecycle_transition("active", "archive")["ok"])
        self.assertEqual(lifecycle_transition("active", "archive", finished=True, hash_ok=True)["state"], "archived")
        self.assertFalse(lifecycle_transition("archived", "reopen")["ok"])
        self.assertTrue(lifecycle_transition("archived", "restore_media", hash_ok=True)["ok"])
        self.assertFalse(lifecycle_transition("active", "purge", approved=True, retention_elapsed=True, hash_ok=True)["ok"])
        self.assertFalse(lifecycle_transition("archived", "purge", hash_ok=True)["ok"])
        self.assertTrue(lifecycle_transition("archived", "purge", approved=True, retention_elapsed=True, hash_ok=True)["ok"])

if __name__ == "__main__":
    unittest.main()
