import unittest
from yourcut.catalogue.agent_150.ecosystem_integrations import *

H = "a" * 64; H2 = "b" * 64; H3 = "c" * 64

class T(unittest.TestCase):
    def test_collab(self):
        p = plan_collab_share(project_id="p1", role="editor", expires_days=30, member_ids=["m2", "m1", "m1"])
        self.assertEqual(p["member_ids"], ["m1", "m2"]); self.assertTrue(p["approval_required"])
        with self.assertRaises(ValueError):
            plan_collab_share(project_id="../x", role="viewer", expires_days=1, member_ids=["m1"])
        with self.assertRaises(ValueError):
            plan_collab_share(project_id="p1", role="admin", expires_days=1, member_ids=["m1"])
    def test_asset_sync(self):
        r = plan_asset_sync(base={"a": H, "b": H, "c": H}, local={"a": H2, "b": H, "c": H2},
                            remote={"a": H, "b": H2, "c": H3})
        self.assertEqual(r, {"upload": ["a"], "download": ["b"], "conflicts": ["c"], "approval_required": True})
        with self.assertRaises(ValueError): plan_asset_sync(base={}, local={"a": "zz"}, remote={})
    def test_production(self):
        r = plan_production_sync([{"task_id": "t1", "status": "review", "project_id": "p1"}])
        self.assertEqual(r["tasks"][0]["status"], "en_revue")
        with self.assertRaises(ValueError):
            plan_production_sync([{"task_id": "t1", "status": "???", "project_id": "p1"}])
    def test_api_exchange(self):
        r = validate_api_exchange(direction="export", fmt="edl", idempotency_key="key_12345")
        self.assertIn("captions", r["expected_losses"])
        with self.assertRaises(ValueError):
            validate_api_exchange(direction="export", fmt="edl", idempotency_key="short")
    def test_project_exchange(self):
        r = plan_project_exchange(project_id="p1", fmt="otio", direction="import")
        self.assertTrue(r["quarantine_on_import"])
    def test_dependencies(self):
        r = audit_dependencies([
            {"name": "serde", "version": "1.0.0", "sha256": H, "license": "MIT"},
            {"name": "symphonia", "version": "0.5", "sha256": "", "license": "MPL-2.0"}])
        self.assertFalse(r["clean"]); self.assertEqual(len(r["ok"]), 1)
        self.assertEqual(set(r["blocked"][0]["reasons"]),
                         {"version_not_pinned", "hash_missing", "license_not_allowlisted"})
    def test_library_sync(self):
        r = plan_library_sync(local={"sfx": "1.2.0", "lut": "2.0.0"},
                              remote={"sfx": "1.3.0", "lut": "1.0.0", "fonts": "1.0.0"})
        self.assertEqual(r["update"], ["fonts", "sfx"]); self.assertEqual(r["downgrade_refused"], ["lut"])
    def test_plugin_gate(self):
        good = {"plugin_id": "fx1", "sha256": H, "signed": True, "license": "Apache-2.0",
                "sandbox": "separate_process"}
        self.assertTrue(validate_plugin_listing(good)["installable"])
        bad = validate_plugin_listing({**good, "signed": False, "sandbox": "in_process"})
        self.assertFalse(bad["installable"]); self.assertEqual(len(bad["reasons"]), 2)
    def test_template_gate(self):
        good = {"template_id": "t1", "sha256": H, "category": "title", "license": "MIT",
                "schema_version": 1, "has_scripts": False, "external_refs": 0}
        self.assertTrue(validate_template_listing(good)["installable"])
        bad = validate_template_listing({**good, "has_scripts": True})
        self.assertIn("non_declarative_content", bad["reasons"])
        with self.assertRaises(ValueError):
            validate_template_listing({**good, "category": "executable"})

if __name__ == "__main__":
    unittest.main()
