import unittest
from .media_archive import (classify_migration, location_history_entry,
                           plan_backup, plan_library_sync,
                           plan_selective_restore, plan_unused_cleanup,
                           validate_libraries, validate_transfer_manifest)

H = lambda c: c * 64
DOC = {"timelines": [{"clips": [{"asset": "a1"}]}],
       "ai_generations": [{"output_asset": "a2"}]}
ASSETS = [{"asset_id": "a1", "sha256": H("a")},
          {"asset_id": "a2", "sha256": H("b")},
          {"asset_id": "a3", "sha256": H("c")},
          {"asset_id": "a4", "sha256": H("d")}]


class T(unittest.TestCase):
    def test_unused_dry_run_and_shared_protected(self):
        p = plan_unused_cleanup(ASSETS, DOC, other_project_hashes={H("d")})
        self.assertEqual((p.action, p.items), ("dry_run", ("a3",)))
        self.assertEqual(p.protected, ("a1", "a2", "a4"))
        p = plan_unused_cleanup(ASSETS, DOC, approved=True)
        self.assertEqual((p.action, p.items), ("approved", ("a3", "a4")))
        self.assertEqual(plan_unused_cleanup([{}], DOC).status, "refuse")

    def test_location_history_no_path(self):
        self.assertEqual(location_history_entry(
            "a1", "copied", "2026-12-21T00:00:00Z").status, "ok")
        for bad in (("/home/u/a.mp4", "copied", "t"),
                    ("a1", "smb://u:p@nas/x", "t"), ("a1", "copied", "")):
            self.assertEqual(location_history_entry(*bad).status, "refuse", bad)

    def test_library_sync_conflict_never_overwrites(self):
        p = plan_library_sync({"x.mp4": H("a")}, {"y.mp4": H("b")})
        self.assertEqual(p.items, ("pull:y.mp4", "push:x.mp4"))
        p = plan_library_sync({"x.mp4": H("a")}, {"x.mp4": H("b")})
        self.assertEqual((p.action, p.items), ("conflict", ("x.mp4",)))
        self.assertEqual(plan_library_sync({"x": H("a")},
                                           {"x": H("a")}).action, "noop")
        self.assertEqual(plan_library_sync({"../x": H("a")}, {}).status,
                         "refuse")

    def test_multiple_libraries(self):
        libs = [{"library_id": "l1", "asset_ids": ["a1"]},
                {"library_id": "l2", "asset_ids": ["a2"]}]
        self.assertEqual(validate_libraries(libs).items, ("l1", "l2"))
        libs[1]["asset_ids"] = ["a1"]
        self.assertEqual(validate_libraries(libs).status, "refuse")
        self.assertEqual(validate_libraries([]).status, "refuse")

    def test_backup_incremental_vs_differential(self):
        full = {"a": H("a"), "b": H("b")}
        prev = {"a": H("a"), "b": H("c"), "c": H("d")}
        cur = {"a": H("a"), "b": H("c"), "c": H("e")}
        self.assertEqual(plan_backup(cur, prev, mode="incremental").items,
                         ("c",))
        self.assertEqual(plan_backup(cur, full, mode="differential").items,
                         ("b", "c"))
        self.assertEqual(plan_backup(cur, cur, mode="incremental").action,
                         "noop")
        self.assertEqual(plan_backup(cur, prev, mode="full").status, "refuse")

    def test_selective_restore(self):
        m = {"a.mp4": H("a"), "b.mp4": H("b")}
        self.assertEqual(plan_selective_restore(m, ["b.mp4"]).items,
                         ("b.mp4",))
        self.assertEqual(plan_selective_restore(m, ["z.mp4"]).status, "refuse")
        self.assertEqual(plan_selective_restore(m, []).status, "refuse")

    def test_migration_chain(self):
        self.assertEqual(classify_migration(1, 1, set()).action, "noop")
        self.assertEqual(classify_migration(2, 1, {1}).status, "refuse")
        self.assertEqual(classify_migration(1, 3, {1}).status, "refuse")
        p = classify_migration(1, 3, {1, 2})
        self.assertEqual(p.items, ("v1->v2", "v2->v3"))

    def test_transfer_manifest(self):
        ok = [{"path": "media/a.mp4", "sha256": H("a"), "size": 10}]
        self.assertEqual(validate_transfer_manifest(ok).status, "ok")
        for bad in ([{"path": "../a", "sha256": H("a"), "size": 1}],
                    [{"path": "/abs", "sha256": H("a"), "size": 1}],
                    ok + ok,
                    [{"path": "a", "sha256": "zz", "size": 1}],
                    [{"path": "a", "sha256": H("a"),
                      "size": 600 * 1024 * 1024}]):
            self.assertEqual(validate_transfer_manifest(bad).status,
                             "refuse", bad)


if __name__ == "__main__":
    unittest.main()
