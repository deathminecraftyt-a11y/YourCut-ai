"""Tests snapshots YourCut : contenu adressé, head atomique, restauration =
nouvelle révision, GC prudent. Lançables par pytest ou unittest, sans
dépendance hors bibliothèque standard.
"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from snapshots import (  # noqa: E402
    InvalidSnapshotName,
    NoHead,
    RevisionConflict,
    SnapshotCorrupt,
    SnapshotNameExists,
    SnapshotNotFound,
    SnapshotStore,
    canonical_json,
)

FIXED_TIME = "2026-12-21T00:00:00Z"


class SnapshotStoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "projet.yourcut"
        self.store = SnapshotStore(self.root, clock=lambda: FIXED_TIME)
        self.history = self.root / "history"

    def tearDown(self):
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------- #
    def blob_files(self):
        return [p for p in (self.history / "blobs").rglob("*") if p.is_file()]

    def age_all(self, seconds=10 * 24 * 3600):
        old = time.time() - seconds
        for path in self.history.rglob("*"):
            if path.is_file():
                os.utime(path, (old, old))

    def make_orphan(self):
        """Snapshot C rendu orphelin par repointage du nom, head sur B."""
        self.store.commit({"v": "A"}, name="base")
        head_b = self.store.commit({"v": "B"})
        orphan = self.store.create_snapshot("tmp-name", {"v": "C"})
        self.store.create_snapshot("tmp-name", {"v": "D"}, overwrite=True)
        return head_b, orphan

    # -- commit / head ------------------------------------------------------ #
    def test_commit_advances_revision_and_reads_back(self):
        self.assertIsNone(self.store.head())
        head1 = self.store.commit({"clips": [1, 2], "titre": "Shorts"})
        self.assertEqual(head1.revision, 1)
        self.assertEqual(self.store.read_json(), {"clips": [1, 2], "titre": "Shorts"})
        head2 = self.store.commit(b"\x00\x01binaire")
        self.assertEqual(head2.revision, 2)
        self.assertEqual(head2.previous_snapshot_id, head1.snapshot_id)
        self.assertEqual(self.store.read_payload(), b"\x00\x01binaire")
        # L'ancien état reste adressable par son id.
        self.assertEqual(
            json.loads(self.store.read_payload(head1.snapshot_id)),
            {"clips": [1, 2], "titre": "Shorts"},
        )

    def test_content_addressed_dedup_and_canonical_hash(self):
        self.assertEqual(
            canonical_json({"b": 1, "a": [2, 3]}),
            canonical_json({"a": [2, 3], "b": 1}),
        )
        head1 = self.store.commit({"b": 1, "a": 2})
        head2 = self.store.commit({"a": 2, "b": 1})
        self.assertEqual(head1.payload_hash, head2.payload_hash)
        self.assertNotEqual(head1.snapshot_id, head2.snapshot_id)  # révision diffère
        self.assertEqual(len(self.blob_files()), 1)  # un seul blob physique

    def test_snapshot_id_deterministic_across_stores(self):
        other_root = Path(self._tmp.name) / "autre.yourcut"
        other = SnapshotStore(other_root, clock=lambda: "2030-01-01T00:00:00Z")
        mine = self.store.commit({"v": 1}, name="base", metadata={"acteur": "humain"})
        theirs = other.commit({"v": 1}, name="base", metadata={"acteur": "humain"})
        self.assertEqual(mine.snapshot_id, theirs.snapshot_id)
        self.assertEqual(mine.payload_hash, theirs.payload_hash)

    def test_head_json_atomic_no_tmp_leftovers(self):
        self.store.commit({"v": 1}, name="base")
        self.store.commit({"v": 2})
        self.store.restore("base")
        leftovers = [p for p in self.history.rglob("*") if ".tmp-" in p.name]
        self.assertEqual(leftovers, [])
        raw = json.loads((self.history / "head.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["revision"], 3)
        self.assertNotIn(str(self.root), json.dumps(raw))  # aucun chemin absolu

    def test_stale_tmp_from_crash_does_not_break_head(self):
        self.store.commit({"v": 1})
        # Crash simulé pendant une écriture : temporaire abandonné à côté.
        (self.history / ".head.json.tmp-deadbeef").write_bytes(b'{"revision": 99')
        self.assertEqual(self.store.head().revision, 1)
        self.assertEqual(self.store.read_json(), {"v": 1})

    # -- snapshots nommés ---------------------------------------------------- #
    def test_named_snapshot_of_head_and_listing(self):
        self.store.commit({"v": "avant-lot"})
        info = self.store.create_snapshot("pre-lot-ia", metadata={"intent": "coupes"})
        self.assertEqual(info.revision, 1)
        self.assertEqual(info.metadata, {"intent": "coupes"})
        self.store.commit({"v": "apres-lot"})
        self.assertEqual([s.name for s in self.store.list_snapshots()], ["pre-lot-ia"])
        self.assertEqual(self.store.read_json("pre-lot-ia"), {"v": "avant-lot"})
        self.assertEqual(self.store.head().revision, 2)  # head non déplacé

    def test_named_snapshot_idempotent_then_name_exists_then_overwrite(self):
        first = self.store.create_snapshot("base", {"v": 1})
        again = self.store.create_snapshot("base", {"v": 1})
        self.assertEqual(first.snapshot_id, again.snapshot_id)
        with self.assertRaises(SnapshotNameExists):
            self.store.create_snapshot("base", {"v": 2})
        self.assertEqual(self.store.read_json("base"), {"v": 1})  # inchangé
        self.store.create_snapshot("base", {"v": 2}, overwrite=True)
        self.assertEqual(self.store.read_json("base"), {"v": 2})
        # L'ancien contenu reste adressable par id après repointage.
        self.assertEqual(json.loads(self.store.read_payload(first.snapshot_id)), {"v": 1})

    def test_invalid_names_rejected(self):
        for bad in ("", "../evil", "a/b", "a\\b", "..", ".hidden", "head",
                    "nom avec espaces", "x" * 65, "fin."):
            with self.subTest(name=bad):
                with self.assertRaises(InvalidSnapshotName):
                    self.store.create_snapshot(bad, {"v": 1})

    def test_missing_and_no_head_errors(self):
        with self.assertRaises(NoHead):
            self.store.read_payload()
        with self.assertRaises(NoHead):
            self.store.create_snapshot("vide")
        with self.assertRaises(SnapshotNotFound):
            self.store.get_snapshot("inexistant")
        with self.assertRaises(SnapshotNotFound):
            self.store.restore("inexistant")

    # -- restauration = nouvelle révision ------------------------------------ #
    def test_restore_creates_new_revision_and_keeps_old_state(self):
        self.store.commit({"v": "A"}, name="point-sur")
        head_b = self.store.commit({"v": "B"})
        restored = self.store.restore("point-sur")
        self.assertEqual(restored.revision, head_b.revision + 1)
        self.assertEqual(restored.previous_snapshot_id, head_b.snapshot_id)
        self.assertIsNotNone(restored.restored_from)
        self.assertEqual(self.store.read_json(), {"v": "A"})
        # Retour en avant possible : B n'a pas été écrasé.
        forward = self.store.restore(head_b.snapshot_id)
        self.assertEqual(forward.revision, restored.revision + 1)
        self.assertEqual(self.store.read_json(), {"v": "B"})

    def test_restore_same_content_still_new_revision(self):
        self.store.commit({"v": 1}, name="base")
        restored = self.store.restore("base")
        self.assertEqual(restored.revision, 2)
        self.assertEqual(self.store.read_json(), {"v": 1})

    # -- concurrence ---------------------------------------------------------- #
    def test_expected_revision_conflict(self):
        self.store.commit({"v": 1})
        with self.assertRaises(RevisionConflict) as ctx:
            self.store.commit({"v": 2}, expected_revision=0)
        self.assertEqual(ctx.exception.current_revision, 1)
        self.assertEqual(self.store.head().revision, 1)  # zéro écriture visible
        self.store.commit({"v": 2}, expected_revision=1)
        with self.assertRaises(RevisionConflict):
            self.store.restore(self.store.head().snapshot_id, expected_revision=1)

    def test_two_writers_same_revision_exactly_one_wins(self):
        self.store.commit({"v": 0})
        barrier = threading.Barrier(8)
        results = []

        def writer(index):
            barrier.wait()
            try:
                self.store.commit({"v": index}, expected_revision=1)
                results.append("ok")
            except RevisionConflict:
                results.append("conflit")

        threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("conflit"), 7)
        self.assertEqual(self.store.head().revision, 2)

    # -- corruption ------------------------------------------------------------ #
    def corrupt_blob_of(self, payload_hash):
        hex_part = payload_hash.split(":", 1)[1]
        path = self.history / "blobs" / "sha256" / hex_part[:2] / hex_part[2:]
        path.write_bytes(b"contenu-altere")
        return path

    def test_corrupt_blob_detected_and_restore_refused_head_unchanged(self):
        info = self.store.create_snapshot("base", {"v": 1})
        head = self.store.commit({"v": 2})
        self.corrupt_blob_of(info.payload_hash)
        with self.assertRaises(SnapshotCorrupt):
            self.store.read_payload("base")
        with self.assertRaises(SnapshotCorrupt):
            self.store.restore("base")
        self.assertEqual(self.store.head().revision, head.revision)
        self.assertEqual(self.store.read_json(), {"v": 2})

    def test_corrupt_head_refuses_reads_and_writes(self):
        self.store.commit({"v": 1})
        (self.history / "head.json").write_text("{pas du json", encoding="utf-8")
        with self.assertRaises(SnapshotCorrupt):
            self.store.head()
        with self.assertRaises(SnapshotCorrupt):
            self.store.commit({"v": 2})

    def test_verify_head_and_named(self):
        self.store.commit({"v": 1}, name="base")
        self.assertEqual(self.store.verify().name, "base")
        self.assertEqual(self.store.verify("base").payload_kind, "json")

    # -- GC prudent -------------------------------------------------------------- #
    def test_gc_dry_run_by_default_deletes_nothing(self):
        _head_b, orphan = self.make_orphan()
        self.age_all()
        report = self.store.gc(keep_recent=0, min_age_seconds=3600)
        self.assertTrue(report.dry_run)
        self.assertEqual(report.deleted, ())
        self.assertTrue(report.candidates)
        # L'orphelin est candidat, les racines ne le sont pas.
        self.assertEqual(
            json.loads(self.store.read_payload(orphan.snapshot_id)), {"v": "C"}
        )
        for rel in report.candidates:
            self.assertNotIn("named", rel)
            self.assertNotEqual(rel, "head.json")

    def test_gc_deletes_only_unreferenced_old_files(self):
        head_b, orphan = self.make_orphan()
        self.age_all()
        report = self.store.gc(dry_run=False, keep_recent=0, min_age_seconds=3600)
        self.assertEqual(set(report.deleted), set(report.candidates))
        self.assertEqual(len(report.deleted), 2)  # manifeste + blob de l'orphelin
        with self.assertRaises(SnapshotNotFound):
            self.store.read_payload(orphan.snapshot_id)
        # Racines intactes : head B, previous A (nommé base), nommé tmp-name D.
        self.assertEqual(self.store.read_json(), {"v": "B"})
        self.assertEqual(self.store.read_json("base"), {"v": "A"})
        self.assertEqual(self.store.read_json("tmp-name"), {"v": "D"})
        self.assertEqual(self.store.head().snapshot_id, head_b.snapshot_id)

    def test_gc_keeps_young_files_and_recent_manifests(self):
        _head_b, orphan = self.make_orphan()
        young = self.store.gc(dry_run=False, keep_recent=0,
                              min_age_seconds=3600)
        self.assertEqual(young.deleted, ())
        self.assertGreaterEqual(young.skipped_young, 2)
        self.age_all()
        recent = self.store.gc(dry_run=False, keep_recent=20,
                               min_age_seconds=3600)
        self.assertEqual(recent.deleted, ())
        self.assertEqual(
            json.loads(self.store.read_payload(orphan.snapshot_id)), {"v": "C"}
        )

    def test_gc_keeps_unknown_files(self):
        self.make_orphan()
        stray = self.history / "blobs" / "sha256" / "zz" / "pas-un-hash"
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_bytes(b"???")
        bad_manifest = (self.history / "snapshots" / "manifests" / "sha256"
                        / "aa" / ("b" * 62 + ".json"))
        bad_manifest.parent.mkdir(parents=True, exist_ok=True)
        bad_manifest.write_bytes(b"{corrompu")
        self.age_all()
        report = self.store.gc(dry_run=False, keep_recent=0, min_age_seconds=3600)
        self.assertTrue(stray.exists())
        self.assertTrue(bad_manifest.exists())
        self.assertEqual(len(report.skipped_unknown), 2)

    def test_gc_refuses_when_a_root_is_corrupt(self):
        _head_b, orphan = self.make_orphan()
        named = self.store.get_snapshot("tmp-name")
        self.corrupt_blob_of(named.payload_hash)
        self.age_all()
        with self.assertRaises(SnapshotCorrupt):
            self.store.gc(dry_run=False, keep_recent=0, min_age_seconds=3600)
        # Rien n'a été supprimé à l'aveugle.
        self.assertEqual(
            json.loads(self.store.read_payload(orphan.snapshot_id)), {"v": "C"}
        )


if __name__ == "__main__":
    unittest.main()
