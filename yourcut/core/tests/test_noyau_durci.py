"""Régressions noyau durci : symlinks/traversée, verrous projets,
WAL/snapshots, idempotence, confinement asset_id.

Chaque test correspond à une faille prouvée avant correction
(double sauvegarde silencieuse, repointage nommé, écriture à travers
un lien, tx réutilisée, réexécution après échec post-opération,
perte d'asset entre deux registres).
Lancer : python3 -m unittest yourcut.core.tests.test_noyau_durci -v
"""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from yourcut.core import bundle
from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
from yourcut.core.confinement import Confinement, ConfinementError, AssetStore
from yourcut.core.idempotence import (
    IdempotencyConflict, IdempotencyStore, OutcomeUnknown)
from yourcut.core.journal import Journal, JournalCorrupt, JournalError
from yourcut.core.snapshots import (
    SnapshotCorrupt, SnapshotNameExists, SnapshotStore)

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100
PNG2 = b"\x89PNG\r\n\x1a\n" + b"y" * 100


class BundleLockSymlinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_two_writers_same_revision_exactly_one_wins(self):
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        original = bundle._atomic_write

        def slow(p, data):
            time.sleep(0.25)  # élargit la fenêtre check→write
            original(p, data)

        bundle._atomic_write = slow
        self.addCleanup(setattr, bundle, "_atomic_write", original)
        results = []

        def save(name):
            candidate = dict(doc, name=name)
            try:
                results.append(("ok", bundle.save_bundle(path, candidate)["name"]))
            except bundle.ConflictError:
                results.append(("conflict", name))

        threads = [threading.Thread(target=save, args=(n,)) for n in "AB"]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(r[0] for r in results), ["conflict", "ok"])
        self.assertEqual(bundle.load_bundle(path)["revision"], 2)

    def test_master_symlink_refused_load_and_save(self):
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        external = self.root / "external.json"
        external.write_text((path / "yourcut.json").read_text())
        (path / "yourcut.json").unlink()
        (path / "yourcut.json").symlink_to(external)
        with self.assertRaises(bundle.BundleError):
            bundle.load_bundle(path)
        with self.assertRaises(bundle.BundleError):
            bundle.save_bundle(path, doc)

    def test_internal_dir_symlink_refused_at_create(self):
        path = self.root / "p.yourcut"
        path.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (path / "media").symlink_to(outside)
        with self.assertRaises(bundle.BundleError):
            bundle.create_bundle(path, "P")
        self.assertEqual(list(outside.iterdir()), [])

    def test_register_and_verify_refuse_symlink_component(self):
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        real = path / "documents" / "real.fcproj"
        real.write_bytes(b"{}")
        link = path / "documents" / "link.fcproj"
        link.symlink_to(real)  # lien même interne : refusé
        with self.assertRaises(bundle.BundleError):
            bundle.register_document(
                path, doc, engine="filmcraft",
                path="documents/link.fcproj", role="montage")
        doc = bundle.register_document(
            path, doc, engine="filmcraft",
            path="documents/real.fcproj", role="montage")
        real.unlink()
        real.symlink_to(link)
        report = bundle.verify_documents(path, doc)
        self.assertEqual(report[0]["status"], "outside_bundle")

    def test_ads_and_reserved_paths_refused(self):
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        for bad in ("documents/a:b.fcproj", "documents/CON.fcproj",
                    "documents/x%2e%2e.fcproj", "documents/trailing. "):
            with self.assertRaises(bundle.BundleError, msg=bad):
                bundle.register_document(
                    path, doc, engine="filmcraft", path=bad, role="montage")


class JournalWalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_journal_and_lock_symlinks_refused(self):
        target = self.root / "target.jsonl"
        link = self.root / "link.jsonl"
        link.symlink_to(target)
        with self.assertRaises(JournalCorrupt):
            Journal(link)
        self.assertFalse(target.exists())
        path = self.root / "j.jsonl"
        (self.root / "j.jsonl.lock").symlink_to(self.root / "victim")
        with self.assertRaises(JournalError):
            Journal(path)

    def test_tx_state_machine_enforced(self):
        journal = Journal(self.root / "j.jsonl")
        with self.assertRaises(JournalError):
            journal.commit("inconnue")
        tx = journal.prepare({"op": "a"}, tx="tx1")
        with self.assertRaises(JournalError):
            journal.prepare({"op": "b"}, tx="tx1")  # réutilisation
        journal.commit(tx)
        with self.assertRaises(JournalError):
            journal.abort(tx)  # déjà terminale
        with self.assertRaises(JournalError):
            journal.commit(tx)
        state = journal.replay()
        self.assertEqual(state["committed"], {"tx1": {"op": "a"}})
        self.assertEqual(state["aborted"], [])

    def test_payload_non_json_exact_refused(self):
        journal = Journal(self.root / "j.jsonl")
        with self.assertRaises(JournalError):
            journal.append_event({1: "clé entière convertie en silence"})
        with self.assertRaises(JournalError):
            journal.append_event({"x": float("nan")})
        self.assertEqual(journal.records(), [])

    def test_refresh_never_trusts_stamp_collision(self):
        path = self.root / "j.jsonl"
        journal = Journal(path)
        journal.append_event({"a": "1111"})
        stamp = path.stat()
        other = self.root / "other.jsonl"
        Journal(other).append_event({"a": "2222"})
        raw = other.read_bytes()
        self.assertEqual(len(raw), stamp.st_size)
        path.write_bytes(raw)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        journal.append_event({"b": 2})
        payloads = [r["payload"] for r in Journal(path).records()]
        self.assertEqual(payloads, [{"a": "2222"}, {"b": 2}])


class SnapshotDurciTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_history_symlink_refused_nothing_written_outside(self):
        project = self.root / "evil"
        project.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (project / "history").symlink_to(outside)
        with self.assertRaises(SnapshotCorrupt):
            SnapshotStore(project)
        self.assertEqual(list(outside.iterdir()), [])

    def test_commit_named_never_repoints_silently(self):
        store = SnapshotStore(self.root / "p")
        store.commit({"v": 1}, name="base")
        with self.assertRaises(SnapshotNameExists):
            store.commit({"v": 2}, name="base")
        self.assertEqual(store.read_json("base"), {"v": 1})
        self.assertEqual(store.head().revision, 1)  # head inchangé
        store.commit({"v": 1}, name="base")  # même contenu : autorisé
        self.assertEqual(store.head().revision, 2)
        self.assertEqual(store.read_json("base"), {"v": 1})

    def test_gc_keeps_ancestor_chain(self):
        store = SnapshotStore(self.root / "p")
        store.commit({"v": 1})
        store.commit({"v": 2})
        store.commit({"v": 3})
        report = store.gc(dry_run=True, min_age_seconds=0, keep_recent=0)
        self.assertEqual(report.candidates, ())

    def test_lock_symlink_refused(self):
        store = SnapshotStore(self.root / "p")
        store.commit({"v": 1})
        lock = self.root / "p" / "history" / "lock"
        lock.unlink()
        lock.symlink_to(self.root / "victim")
        with self.assertRaises(SnapshotCorrupt):
            store.commit({"v": 2})


class IdempotenceDurcieTest(unittest.TestCase):
    def test_post_operation_failure_is_unknown_not_reexecuted(self):
        store, calls = IdempotencyStore(), []

        def op():
            calls.append(1)
            return {"ok": True}

        with self.assertRaises(RuntimeError):
            store.execute(
                "p", "a", "k", {"r": 1}, op,
                result_revision=lambda r: (_ for _ in ()).throw(
                    RuntimeError("boom")))
        with self.assertRaises(OutcomeUnknown):
            store.execute("p", "a", "k", {"r": 1}, op)
        self.assertEqual(len(calls), 1)

    def test_restore_prepared_then_committed_upgrade(self):
        base = {"project_id": "p", "actor_id": "a",
                "idempotency_key_hash": "sha256:" + "a" * 64,
                "request_hash": "sha256:" + "b" * 64,
                "result_revision": None}
        records = [dict(base, status="prepared", result=None),
                   dict(base, status="committed", result={"ok": 1},
                        result_revision=2)]
        store = IdempotencyStore()
        store.restore_records(records)  # progression journal légitime
        with self.assertRaises(ValueError):
            IdempotencyStore().restore_records(list(reversed(records)))

    def test_record_committed_contradictory_result_refused(self):
        store = IdempotencyStore()
        store.execute("p", "a", "k", {"r": 1}, lambda: {"v": 1})
        with self.assertRaises(IdempotencyConflict):
            store.record_committed("p", "a", "k", {"r": 1}, {"v": 2})


class AssetsDurcisTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src1 = self.root / "a.png"
        self.src1.write_bytes(PNG)
        self.src2 = self.root / "b.png"
        self.src2.write_bytes(PNG2)

    def test_two_registries_never_lose_each_others_imports(self):
        r1 = AssetRegistry(self.root / "reg")
        r2 = AssetRegistry(self.root / "reg")
        a1 = r1.import_asset(self.src1, project_id="proj1",
                             approval=ImportApproval.by_user())
        a2 = r2.import_asset(self.src2, project_id="proj1",
                             approval=ImportApproval.by_user())
        self.assertEqual(
            {a.asset_id for a in r1.list_assets(project_id="proj1")},
            {a1.asset_id, a2.asset_id})
        r2.revoke(a1.asset_id, project_id="proj1")
        self.assertTrue(r1.get(a1.asset_id, project_id="proj1").revoked)
        with self.assertRaises(AssetError):
            r1.resolve_for_engine(a1.asset_id, project_id="proj1")

    def test_assets_dir_and_registry_symlinks_refused(self):
        outside = self.root / "outside"
        outside.mkdir()
        root = self.root / "reg"
        root.mkdir()
        (root / "assets").symlink_to(outside)
        with self.assertRaises(AssetError):
            AssetRegistry(root)
        self.assertEqual(list(outside.iterdir()), [])

        root2 = self.root / "reg2"
        registry = AssetRegistry(root2)
        registry.import_asset(self.src1, project_id="proj1",
                              approval=ImportApproval.by_user())
        saved = (root2 / "registry.json").read_bytes()
        (root2 / "registry.json").unlink()
        external = self.root / "external.json"
        external.write_bytes(saved)
        (root2 / "registry.json").symlink_to(external)
        with self.assertRaises(AssetError):
            AssetRegistry(root2)

    def test_tampered_registry_record_refused(self):
        root = self.root / "reg"
        registry = AssetRegistry(root)
        registry.import_asset(self.src1, project_id="proj1",
                              approval=ImportApproval.by_user())
        data = json.loads((root / "registry.json").read_text())
        data["assets"][0]["display_name"] = "../../etc/passwd"
        (root / "registry.json").write_text(json.dumps(data))
        with self.assertRaises(AssetError):
            AssetRegistry(root)
        data["assets"][0]["display_name"] = "a.png"
        data["assets"][0]["chemin_secret"] = "/home/quelquun"
        (root / "registry.json").write_text(json.dumps(data))
        with self.assertRaises(AssetError):
            AssetRegistry(root)

    def test_dedup_reimport_does_not_consume_quota(self):
        registry = AssetRegistry(self.root / "reg",
                                 max_total_bytes_per_project=len(PNG))
        first = registry.import_asset(self.src1, project_id="proj1",
                                      approval=ImportApproval.by_user())
        again = registry.import_asset(self.src1, project_id="proj1",
                                      approval=ImportApproval.by_user())
        self.assertEqual(first.asset_id, again.asset_id)


class ConfinementDurciTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "exports").mkdir()
        (self.root / "assets").mkdir()

    def test_exclusive_write_never_overwrites_appearing_target(self):
        conf = Confinement(write_roots={"exports": self.root / "exports"})
        target = self.root / "exports" / "sortie.mp4"
        with self.assertRaises(ConfinementError) as ctx:
            with conf.open_write("exports", "sortie.mp4") as handle:
                handle.write(b"notre contenu")
                target.write_bytes("contenu apparu pendant l'écriture".encode())
        self.assertEqual(ctx.exception.code, "already_exists")
        self.assertEqual(target.read_bytes(),
                         "contenu apparu pendant l'écriture".encode())

    def test_allocate_output_preflights_deny_write(self):
        conf = Confinement(
            write_roots={"exports": self.root / "exports"},
            deny_write=[self.root / "exports"])
        store = AssetStore(conf)
        with self.assertRaises(ConfinementError):
            store.allocate_output("prj_testprojet1", "film", ".mp4")


if __name__ == "__main__":
    unittest.main()
