"""Tâche 4/13 plan concret : régressions noyau (root-cause-debugger).

Chaque test reproduit un bug prouvé avant correction :
symlink racine/ancêtre interne, verrou multi-instance (réentrance,
inode remplacé), écriture perdue pendant/après migration, manifeste
snapshot (GC, pointeur avant head, metadata non exacte, noms Windows),
recover pendant migration + fenêtre de crash rename/journal, quota
assets (préflight, révoqués, registre sans licence).
Lancer : python3 -m unittest yourcut.core.tests.test_plan_concret_tache04 -v
"""
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from yourcut.core import bundle, migrations
from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
from yourcut.core.journal import Journal, JournalCorrupt, JournalError, file_lock
from yourcut.core.migrations import (
    InvalidProjectError, Migration, MigrationLockError,
    migrate_bundle, migrate_file, recover_bundle)
from yourcut.core.snapshots import (
    InvalidSnapshotName, SnapshotCorrupt, SnapshotError, SnapshotStore)

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100
PNG2 = b"\x89PNG\r\n\x1a\n" + b"y" * 100


def _v1_to_v2(doc):
    doc["migre_v2"] = True
    return doc


CHAIN = {1: Migration(1, "fixture v2", _v1_to_v2)}


class SymlinkRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_bundle_root_symlink_refused_create_save_load(self):
        real = self.root / "real.yourcut"
        doc = bundle.create_bundle(real, "P")
        link = self.root / "link.yourcut"
        link.symlink_to(real)
        with self.assertRaises(bundle.BundleError):
            bundle.load_bundle(link)
        with self.assertRaises(bundle.BundleError):
            bundle.save_bundle(link, dict(doc, name="pirate"))
        self.assertEqual(bundle.load_bundle(real)["name"], "P")
        empty = self.root / "empty"
        empty.mkdir()
        link2 = self.root / "link2.yourcut"
        link2.symlink_to(empty)
        with self.assertRaises(bundle.BundleError):
            bundle.create_bundle(link2, "P")
        self.assertEqual(list(empty.iterdir()), [])

    def test_snapshot_assets_journal_root_symlink_refused(self):
        outside = self.root / "outside"
        outside.mkdir()
        link = self.root / "linkproj"
        link.symlink_to(outside)
        with self.assertRaises(SnapshotCorrupt):
            SnapshotStore(link)
        with self.assertRaises(AssetError):
            AssetRegistry(link)
        self.assertEqual(list(outside.iterdir()), [])
        with self.assertRaises(JournalError):
            Journal(link / "journal.jsonl")
        self.assertEqual(list(outside.iterdir()), [])

    def test_migration_document_ancestor_symlink_refused(self):
        proj = self.root / "p.yourcut"
        (proj / "documents").mkdir(parents=True)
        bundle.create_bundle(proj, "P") if False else None
        doc = bundle.new_project("P")
        (proj / "yourcut.json").write_text(json.dumps(doc))
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "main.fcproj").write_text(json.dumps({"a": 1}))
        (proj / "documents" / "sub").symlink_to(outside)
        with self.assertRaises(InvalidProjectError):
            migrate_bundle(
                proj, target_version=2, migrations=CHAIN,
                document_migrators={
                    "documents/sub/main.fcproj":
                        lambda d: dict(d, b=2)})
        self.assertEqual(json.loads(
            (outside / "main.fcproj").read_text()), {"a": 1})


class FileLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_file_lock_reentrant_same_thread(self):
        lock = self.root / "x.lock"
        done = []

        def nested():
            with file_lock(lock):
                with file_lock(lock):
                    done.append(True)

        thread = threading.Thread(target=nested, daemon=True)
        thread.start()
        thread.join(3)
        self.assertEqual(done, [True], "file_lock imbriqué = deadlock")

    def test_file_lock_inode_replaced_while_waiting(self):
        lock = self.root / "x.lock"
        holders = []
        peak = [0]
        guard = threading.Lock()

        def hold(name, entered, release):
            with file_lock(lock):
                with guard:
                    holders.append(name)
                    peak[0] = max(peak[0], len(holders))
                entered.set()
                release.wait(5)
                with guard:
                    holders.remove(name)

        a_in, a_out = threading.Event(), threading.Event()
        b_in, b_out = threading.Event(), threading.Event()
        c_in, c_out = threading.Event(), threading.Event()
        ta = threading.Thread(target=hold, args=("A", a_in, a_out),
                              daemon=True)
        ta.start()
        self.assertTrue(a_in.wait(3))
        tb = threading.Thread(target=hold, args=("B", b_in, b_out),
                              daemon=True)
        tb.start()
        time.sleep(0.3)  # B a ouvert l'ancien inode et attend flock
        lock.unlink()
        lock.touch()  # nouvel inode sous le même chemin
        a_out.set()
        self.assertTrue(b_in.wait(3))
        tc = threading.Thread(target=hold, args=("C", c_in, c_out),
                              daemon=True)
        tc.start()
        time.sleep(0.5)
        # B et C ne doivent jamais tenir le verrou en même temps.
        self.assertEqual(peak[0], 1)
        b_out.set()
        c_out.set()
        for t in (ta, tb, tc):
            t.join(3)


class SaveBundleLostWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_save_refused_while_migration_journal_present(self):
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        journal = self.root / ".p.yourcut.migration.json"
        journal.write_text("{}")
        with self.assertRaises(bundle.BundleError):
            bundle.save_bundle(path, dict(doc, name="perdu"))
        journal.unlink()
        self.assertEqual(bundle.load_bundle(path)["name"], "P")

    def test_save_stale_after_bundle_swap_same_revision(self):
        # Migration : même revision, contenu/schéma différents, inode neuf.
        # Un écrivain basé sur l'ancien document ne doit pas écraser.
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        master = path / "yourcut.json"
        swapped = dict(doc, name="migre")
        tmp = path / ".swap.tmp"
        tmp.write_text(json.dumps(swapped))
        os.replace(tmp, master)
        # L'écrivain périmé présente l'ancien doc : son stat de départ voit
        # déjà le nouvel inode, donc on simule le stat pris avant l'échange
        # via le hook interne si présent, sinon via expected_hash absent et
        # revision identique -> aujourd'hui il écrase (bug).
        with self.assertRaises(bundle.ConflictError):
            bundle.save_bundle(path, dict(doc, name="perime"),
                               expected_hash=bundle.document_hash(doc))

    def test_save_during_migration_never_lost_nor_overwrites(self):
        path = self.root / "p.yourcut"
        doc = bundle.create_bundle(path, "P")
        outcome = {}

        def saver():
            try:
                outcome["saved"] = bundle.save_bundle(
                    path, dict(doc, name="concurrent"))
            except Exception as exc:  # noqa: BLE001 - rapporté au test
                outcome["error"] = exc

        def hook(phase):
            if phase == "staged":
                thread = threading.Thread(target=saver, daemon=True)
                thread.start()
                thread.join(1.0)
                outcome["finished_during"] = not thread.is_alive()
                outcome["thread"] = thread

        migrate_bundle(path, target_version=2, migrations=CHAIN,
                       fault_hook=hook)
        outcome["thread"].join(5)
        migrated = json.loads((path / "yourcut.json").read_text())
        self.assertTrue(migrated.get("migre_v2"),
                        "la migration a été écrasée par l'écrivain")
        self.assertNotEqual(migrated.get("name"), "concurrent")
        # Pas de perte silencieuse : refus explicite (migration en cours
        # ou conflit de révision), à relire/replanifier.
        self.assertIsInstance(outcome.get("error"), bundle.BundleError)

    def test_save_non_dict_typed_error(self):
        path = self.root / "p.yourcut"
        bundle.create_bundle(path, "P")
        with self.assertRaises(bundle.BundleError):
            bundle.save_bundle(path, ["pas", "un", "dict"])


class SnapshotManifestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_gc_keeps_blob_of_young_kept_manifest(self):
        store = SnapshotStore(self.root / "p")
        store.commit({"v": 1})
        info = store.create_snapshot("jeune", {"v": 2})
        history = self.root / "p" / "history"
        blob = history / "blobs" / "sha256" / info.payload_hash[7:9] \
            / info.payload_hash[9:]
        manifest = history / "snapshots" / "manifests" / "sha256" \
            / info.snapshot_id[7:9] / (info.snapshot_id[9:] + ".json")
        old = time.time() - 30 * 24 * 3600
        os.utime(blob, (old, old))  # blob vieux (dédup), manifeste jeune
        # Retirer le pointeur nommé : le manifeste devient non référencé
        # mais jeune -> conservé par le GC ; son blob doit l'être aussi.
        (history / "snapshots" / "named" / "jeune.json").unlink()
        report = store.gc(dry_run=False, min_age_seconds=7 * 24 * 3600,
                          keep_recent=0)
        self.assertTrue(manifest.exists())
        self.assertTrue(blob.exists(),
                        f"blob supprimé sous manifeste conservé : {report}")
        self.assertEqual(store.read_json(info.snapshot_id), {"v": 2})

    def test_named_pointer_not_moved_before_head_commit(self):
        store = SnapshotStore(self.root / "p")
        store.commit({"v": 1}, name="base")
        original = SnapshotStore._write_head

        def crash(self, info):
            raise OSError("crash avant head")

        with mock.patch.object(SnapshotStore, "_write_head", crash):
            with self.assertRaises(OSError):
                store.commit({"v": 1, "extra": True}, name="base2")
        # Le commit a échoué : aucun pointeur base2 ne doit exister.
        with self.assertRaises(SnapshotError):
            store.get_snapshot("base2")
        self.assertEqual(store.head().revision, 1)

    def test_metadata_non_exact_refused_typed(self):
        store = SnapshotStore(self.root / "p")
        for bad in ({1: "clé entière"}, {"x": (1, 2)}, {"x": float("nan")}):
            with self.assertRaises(SnapshotError, msg=repr(bad)):
                store.commit({"v": 1}, metadata=bad)
        self.assertIsNone(store.head())

    def test_windows_reserved_and_case_collision_names(self):
        store = SnapshotStore(self.root / "p")
        with self.assertRaises(InvalidSnapshotName):
            store.commit({"v": 1}, name="con")
        store.commit({"v": 1}, name="Base")
        with self.assertRaises(SnapshotError):
            store.create_snapshot("base", {"v": 2})
        self.assertEqual(store.read_json("Base"), {"v": 1})


class RecoverMigrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = self.root / "p.yourcut"
        bundle.create_bundle(self.bundle, "P")

    def test_recover_refused_while_migration_running_same_process(self):
        outcome = {}

        def hook(phase):
            if phase == "staged":
                try:
                    outcome["report"] = recover_bundle(self.bundle)
                except Exception as exc:  # noqa: BLE001
                    outcome["error"] = exc

        migrate_bundle(self.bundle, target_version=2, migrations=CHAIN,
                       fault_hook=hook)
        self.assertIsInstance(outcome.get("error"), MigrationLockError)
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertTrue(doc.get("migre_v2"))

    def test_recover_crash_between_rename_out_and_journal_update(self):
        # Crash après os.rename(bundle, backup) mais avant l'écriture du
        # journal "swapped-out" : phase encore "staged", bundle absent.
        def crash(phase):
            if phase == "staged":
                # Simule la fenêtre : l'échange a commencé hors journal.
                journal = json.loads(
                    (self.root / ".p.yourcut.migration.json").read_text())
                os.rename(self.bundle, self.root / journal["backup"])
                raise RuntimeError("crash simulé")

        with self.assertRaises(RuntimeError):
            migrate_bundle(self.bundle, target_version=2,
                           migrations=CHAIN, fault_hook=crash)
        report = recover_bundle(self.bundle)
        self.assertIn(report.action, ("completed", "rolled-back"))
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        if report.action == "completed":
            self.assertTrue(doc.get("migre_v2"))
        else:
            self.assertFalse(doc.get("migre_v2"))

    def test_migrate_file_concurrent_save_not_lost(self):
        # migrate_file tient le même verrou que save_bundle : un save
        # concurrent attend puis est refusé comme périmé, jamais perdu
        # en silence ni écrasant la migration.
        master = self.bundle / "yourcut.json"
        doc = bundle.load_bundle(self.bundle)
        outcome = {}

        def saver():
            try:
                outcome["saved"] = bundle.save_bundle(
                    self.bundle, dict(doc, name="concurrent"))
            except Exception as exc:  # noqa: BLE001
                outcome["error"] = exc

        real_dump = migrations.dump_document

        def slow_dump(d):
            thread = threading.Thread(target=saver, daemon=True)
            thread.start()
            thread.join(1.0)
            outcome["finished_during"] = not thread.is_alive()
            outcome["thread"] = thread
            return real_dump(d)

        with mock.patch.object(migrations, "dump_document", slow_dump):
            migrate_file(master, target_version=2, migrations=CHAIN)
        outcome["thread"].join(5)
        final = json.loads(master.read_text())
        self.assertTrue(final.get("migre_v2"))
        self.assertNotEqual(final.get("name"), "concurrent")
        self.assertIsInstance(outcome.get("error"), bundle.ConflictError)

    def test_parse_deep_nesting_typed_error(self):
        deep = ("{\"format\": \"yourcut.project\", \"schema_version\": 1,"
                " \"x\": " + "[" * 5000 + "]" * 5000 + "}").encode()
        with self.assertRaises(InvalidProjectError):
            migrations.parse_document(deep)


class AssetsQuotaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src1 = self.root / "a.png"
        self.src1.write_bytes(PNG)
        self.src2 = self.root / "b.png"
        self.src2.write_bytes(PNG2)

    def test_quota_preflight_before_copy(self):
        registry = AssetRegistry(self.root / "reg",
                                 max_total_bytes_per_project=len(PNG))
        registry.import_asset(self.src1, project_id="proj1",
                              approval=ImportApproval.by_user())
        assets_dir = self.root / "reg" / "assets"
        before = sorted(p.name for p in assets_dir.iterdir())
        # Un import qui dépasse le quota ne doit même pas copier en temp :
        # on le prouve en rendant le dossier assets non inscriptible en
        # cours de route n'est pas fiable ; à la place, le refus quota
        # doit précéder toute écriture temporaire observable via un
        # espion sur _copy_to_temp.
        with mock.patch.object(
                AssetRegistry, "_copy_to_temp",
                side_effect=AssertionError("copie avant préflight quota")):
            with self.assertRaises(AssetError) as ctx:
                registry.import_asset(
                    self.src2, project_id="proj1",
                    approval=ImportApproval.by_plan(
                        "a" * 64,
                        hashlib.sha256(PNG2).hexdigest()))
        self.assertEqual(ctx.exception.code, "quota_exceeded")
        self.assertEqual(sorted(p.name for p in assets_dir.iterdir()),
                         before)

    def test_revoked_assets_still_count_toward_disk_quota(self):
        registry = AssetRegistry(self.root / "reg",
                                 max_total_bytes_per_project=len(PNG))
        first = registry.import_asset(self.src1, project_id="proj1",
                                      approval=ImportApproval.by_user())
        registry.revoke(first.asset_id, project_id="proj1")
        # Le fichier révoqué reste sur disque : importer un autre contenu
        # dépasserait le quota disque du projet.
        with self.assertRaises(AssetError) as ctx:
            registry.import_asset(self.src2, project_id="proj1",
                                  approval=ImportApproval.by_user())
        self.assertEqual(ctx.exception.code, "quota_exceeded")

    def test_registry_record_without_licence_refused_typed(self):
        root = self.root / "reg"
        registry = AssetRegistry(root)
        registry.import_asset(self.src1, project_id="proj1",
                              approval=ImportApproval.by_user())
        data = json.loads((root / "registry.json").read_text())
        del data["assets"][0]["licence"]
        (root / "registry.json").write_text(json.dumps(data))
        with self.assertRaises(AssetError):
            AssetRegistry(root)


class MigrationGuardTest(unittest.TestCase):
    def test_snapshot_assets_journal_refused_during_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "p.yourcut"
            bundle.create_bundle(proj, "P")
            (root / ".p.yourcut.migration.json").write_text("{}")
            with self.assertRaises(SnapshotCorrupt):
                SnapshotStore(proj)
            with self.assertRaises(AssetError):
                AssetRegistry(proj)
            with self.assertRaises(JournalCorrupt):
                Journal(proj / "history" / "journal.jsonl")


class JournalExactnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_commit_falsy_payload_preserved(self):
        journal = Journal(self.root / "j.jsonl")
        tx = journal.prepare({"op": "a"}, tx="tx1")
        journal.commit(tx, payload=[])
        self.assertEqual(journal.records()[-1]["payload"], [])

    def test_duplicate_keys_line_is_corrupt(self):
        path = self.root / "j.jsonl"
        journal = Journal(path)
        journal.append_event({"a": 1})
        raw = path.read_bytes().decode()
        # Duplique une clé sans changer le dict parsé ni le hash.
        tampered = raw.replace('"seq":1', '"seq":1,"seq":1', 1)
        self.assertNotEqual(tampered, raw)
        path.write_text(tampered)
        with self.assertRaises(JournalCorrupt):
            Journal(path)


if __name__ == "__main__":
    unittest.main()
