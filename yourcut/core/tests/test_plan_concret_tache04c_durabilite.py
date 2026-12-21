"""Tâche 4c — durabilité coupure électrique (fsync fichiers + dossiers).

Kill -9 (04b) prouve l'absence de nettoyage ; une coupure électrique
perd en plus tout ce qui n'est pas fsyncé : contenu du fichier (fsync
avant replace), entrée du dossier (fsync du dossier après
replace/link/rename/unlink), et entrées des dossiers parents
nouvellement créés (chaîne). Ces tests observent les vrais appels
``os.fsync`` (fd résolu via /proc/self/fd) et injectent EIO sur les
fsync de dossier : un échec de durabilité ne doit jamais être rapporté
comme un succès.

Lancer : python3 -m unittest \
    yourcut.core.tests.test_plan_concret_tache04c_durabilite -v
"""
import errno
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.core import bundle, migrations
from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
from yourcut.core.confinement import Confinement, ConfinementError
from yourcut.core.journal import Journal, JournalError
from yourcut.core.snapshots import SnapshotError, SnapshotStore

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
REAL_FSYNC = os.fsync


def _fd_path(fd):
    try:
        return os.readlink(f"/proc/self/fd/{fd}")
    except OSError:
        return None


class FsyncRecorder:
    """Enregistre (chemin, est_dossier) de chaque os.fsync réel."""

    def __init__(self, fail_dirs=(), fail_errno=errno.EIO):
        self.events = []          # [(path_str, is_dir)]
        self.fail_dirs = {str(p) for p in fail_dirs}
        self.fail_errno = fail_errno

    def __call__(self, fd):
        path = _fd_path(fd)
        try:
            is_dir = stat.S_ISDIR(os.fstat(fd).st_mode)
        except OSError:
            is_dir = False
        self.events.append((path, is_dir))
        if is_dir and (not self.fail_dirs or path in self.fail_dirs) \
                and self.fail_errno is not None:
            raise OSError(self.fail_errno, "fsync dossier injecté")
        return REAL_FSYNC(fd)

    def dirs(self):
        return [p for p, is_dir in self.events if is_dir]

    def files(self):
        return [p for p, is_dir in self.events if not is_dir]


class DurabilityBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yourcut-04c-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestBundleDurability(DurabilityBase):
    def test_create_nested_fsyncs_parent_chain_and_history(self):
        root = self.base / "a" / "b" / "proj.yourcut"
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            bundle.create_bundle(root, "P")
        dirs = rec.dirs()
        # Entrées des dossiers créés : a dans base, b dans a, racine
        # dans b, journal.jsonl dans history/.
        for expected in (self.base, self.base / "a", self.base / "a" / "b",
                         root, root / "history"):
            self.assertIn(str(expected), dirs)
        self.assertTrue(any(p and p.endswith("yourcut.json")
                            or (p and ".yourcut.json." in p)
                            for p in rec.files()))

    def test_save_dir_fsync_eio_is_typed_error_not_success(self):
        root = self.base / "proj.yourcut"
        doc = bundle.create_bundle(root, "P")
        rec = FsyncRecorder(fail_dirs={root})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(bundle.BundleError):
                bundle.save_bundle(root, doc)
        # Issue honnêtement inconnue : le nouveau contenu est visible
        # (replace fait), mais l'appelant sait que la durabilité a échoué.
        self.assertEqual(bundle.load_bundle(root)["revision"], 2)


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestAssetsDurability(DurabilityBase):
    def _registry(self):
        root = self.base / "proj.yourcut"
        reg = AssetRegistry(root)
        src = self.base / "photo.png"
        src.write_bytes(PNG)
        return root, reg, src

    def test_publish_fsyncs_assets_dir_after_link(self):
        root, reg, src = self._registry()
        order = []
        real_link = os.link

        def link(a, b, **kw):
            order.append(("link", str(b)))
            return real_link(a, b, **kw)

        rec = FsyncRecorder(fail_errno=None)
        orig = rec.__call__

        def fsync(fd):
            result = orig(fd)
            order.append(("fsync", rec.events[-1][0], rec.events[-1][1]))
            return result

        with mock.patch("os.link", link), mock.patch("os.fsync", fsync):
            reg.import_asset(src, project_id="yc_projet1",
                             approval=ImportApproval.by_user())
        link_at = next(i for i, e in enumerate(order) if e[0] == "link")
        after = [e for e in order[link_at + 1:] if e[0] == "fsync" and e[2]]
        self.assertIn(str(root / "assets"), [e[1] for e in after],
                      "entrée asset publiée sans fsync du dossier assets")
        self.assertIn(str(root), [e[1] for e in after])

    def test_publish_dir_fsync_eio_is_typed_error(self):
        root, reg, src = self._registry()
        rec = FsyncRecorder(fail_dirs={root / "assets"})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(AssetError):
                reg.import_asset(src, project_id="yc_projet1",
                                 approval=ImportApproval.by_user())


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestConfinementDurability(DurabilityBase):
    def _conf(self):
        exports = self.base / "exports"
        exports.mkdir()
        return exports, Confinement(write_roots={"exports": exports})

    def test_write_fsyncs_dir_chain_after_rename(self):
        exports, conf = self._conf()
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            conf.write_bytes("exports", "sous/dossier/film.mp4", b"x")
        dirs = rec.dirs()
        for expected in (exports, exports / "sous",
                         exports / "sous" / "dossier"):
            self.assertIn(str(expected), dirs)
        self.assertTrue(rec.files(), "contenu jamais fsyncé")

    def test_write_dir_fsync_eio_is_typed_error(self):
        exports, conf = self._conf()
        rec = FsyncRecorder(fail_dirs={exports})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(ConfinementError):
                conf.write_bytes("exports", "film.mp4", b"x")


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestSnapshotsDurability(DurabilityBase):
    def test_commit_fsyncs_shard_history_and_root_chain(self):
        root = self.base / "proj.yourcut"
        root.mkdir()
        store = SnapshotStore(root)
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            store.commit({"a": 1}, name="base")
        dirs = rec.dirs()
        history = root / "history"
        self.assertIn(str(history), dirs)
        self.assertIn(str(root), dirs)
        self.assertTrue(any(p and "/blobs/sha256/" in p for p in dirs),
                        f"shard blob non fsyncé : {dirs}")
        self.assertTrue(any(p and "/manifests/sha256/" in p for p in dirs),
                        f"shard manifeste non fsyncé : {dirs}")

    def test_dedup_blob_still_fsyncs_its_shard_before_head(self):
        root = self.base / "proj.yourcut"
        root.mkdir()
        store = SnapshotStore(root)
        store.commit({"a": 1})
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            store.commit({"a": 1})  # blob + manifeste dédupliqués
        self.assertTrue(any(p and "/blobs/sha256/" in p
                            for p in rec.dirs()),
                        "blob dédupliqué référencé par head sans "
                        "fsync de son dossier")

    def test_commit_dir_fsync_eio_is_typed_error(self):
        root = self.base / "proj.yourcut"
        root.mkdir()
        store = SnapshotStore(root)
        rec = FsyncRecorder()  # EIO sur tout fsync de dossier
        with mock.patch("os.fsync", rec):
            with self.assertRaises(SnapshotError):
                store.commit({"a": 1})


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestJournalDurability(DurabilityBase):
    def test_append_fsyncs_history_and_bundle_root(self):
        root = self.base / "proj.yourcut"
        journal = Journal(root / "history" / "journal.jsonl")
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            journal.append_event({"a": 1})
        self.assertIn(str(root / "history"), rec.dirs())
        self.assertIn(str(root), rec.dirs())

    def test_append_dir_fsync_eio_is_typed_error(self):
        root = self.base / "proj.yourcut"
        journal = Journal(root / "history" / "journal.jsonl")
        rec = FsyncRecorder(fail_dirs={root / "history"})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(JournalError):
                journal.append_event({"a": 1})


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestMigrationsDurability(DurabilityBase):
    def test_migrate_file_dir_fsync_eio_is_typed_error(self):
        path = self.base / "doc.json"
        path.write_text('{"format": "yourcut.project", '
                        '"schema_version": 1}')
        rec = FsyncRecorder(fail_dirs={self.base})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(migrations.MigrationError):
                migrations.migrate_file(
                    path, target_version=2,
                    migrations={1: migrations.Migration(
                        1, "noop", lambda d: d)})

    def test_fsync_tree_children_before_parents(self):
        staging = self.base / "staging"
        (staging / "a" / "b").mkdir(parents=True)
        (staging / "a" / "b" / "f.txt").write_bytes(b"x")
        (staging / "top.txt").write_bytes(b"y")
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            migrations._fsync_tree(staging)
        dirs = rec.dirs()
        self.assertLess(dirs.index(str(staging / "a" / "b")),
                        dirs.index(str(staging / "a")))
        self.assertLess(dirs.index(str(staging / "a")),
                        dirs.index(str(staging)))


class TestDurabilityHelpers(DurabilityBase):
    def test_fsync_dir_einval_tolerated_eio_propagated(self):
        from yourcut.core import durability
        with mock.patch("os.fsync",
                        side_effect=OSError(errno.EINVAL, "non supporté")):
            self.assertFalse(durability.fsync_dir(self.base))
        with mock.patch("os.fsync",
                        side_effect=OSError(errno.EIO, "disque")):
            with self.assertRaises(OSError):
                durability.fsync_dir(self.base)

    def test_ensure_dir_fsyncs_created_parents(self):
        from yourcut.core import durability
        target = self.base / "x" / "y" / "z"
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            created = durability.ensure_dir(target)
        self.assertTrue(target.is_dir())
        self.assertEqual(len(created), 3)
        for expected in (self.base, self.base / "x", self.base / "x" / "y"):
            self.assertIn(str(expected), rec.dirs())
        # Déjà existant : aucun fsync, aucun créé.
        rec2 = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec2):
            self.assertEqual(durability.ensure_dir(target), ())
        self.assertEqual(rec2.events, [])


class TestDurabilityAdversarial(DurabilityBase):
    def test_ensure_dir_fsync_failure_rolls_back_created_dirs(self):
        from yourcut.core import durability
        target = self.base / "x" / "y"
        rec = FsyncRecorder(fail_dirs={self.base})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(OSError):
                durability.ensure_dir(target)
        # Rien de créé ne subsiste : un retry recrée et re-fsynce au
        # lieu de croire la chaîne durable.
        self.assertFalse((self.base / "x").exists())

    def test_confinement_non_posix_fallback_fsyncs(self):
        from yourcut.core import confinement
        exports = self.base / "exports"
        exports.mkdir()
        conf = Confinement(write_roots={"exports": exports})
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch.object(confinement, "_POSIX_FD", False), \
                mock.patch("os.fsync", rec):
            conf.write_bytes("exports", "sous/film.mp4", b"x")
        self.assertEqual((exports / "sous" / "film.mp4").read_bytes(), b"x")
        self.assertIn(str(exports / "sous"), rec.dirs())
        self.assertIn(str(exports), rec.dirs())
        self.assertTrue(rec.files())

    def test_migration_lock_fsync_failure_leaves_no_residue(self):
        root = self.base / "proj.yourcut"
        bundle.create_bundle(root, "P")
        chain = {1: migrations.Migration(1, "noop", lambda d: d)}
        rec = FsyncRecorder(fail_dirs={self.base})
        with mock.patch("os.fsync", rec):
            with self.assertRaises(migrations.MigrationError):
                migrations.migrate_bundle(root, target_version=2,
                                          migrations=chain)
        # Ni verrou ni journal orphelins, bundle intact et réutilisable.
        self.assertEqual([p.name for p in self.base.iterdir()],
                         ["proj.yourcut"])
        report = migrations.migrate_bundle(root, target_version=2,
                                           migrations=chain)
        self.assertTrue(report.changed)

    def test_recover_rolled_back_journal_phase_in_retard(self):
        # Rollback confirmé mais journal conservé (phase swapped-out,
        # backup absent, ancien bundle en place) : recover tranche
        # par les hashes au lieu d'exiger une intervention manuelle.
        root = self.base / "proj.yourcut"
        doc = bundle.create_bundle(root, "P")
        import hashlib
        import json as _json
        overlay = (root / "yourcut.json").read_bytes()
        journal = {
            "bundle": root.name,
            "staging": f".{root.name}.migrating-0123abcd",
            "backup": f"{root.name}.backup-schema-v1-20261221T000000Z",
            "phase": "swapped-out",
            "from_version": 1,
            "to_version": 2,
            "hashes": {"yourcut.json": {
                "before": hashlib.sha256(overlay).hexdigest(),
                "after": "0" * 64}},
        }
        (self.base / f".{root.name}.migration.json").write_text(
            _json.dumps(journal))
        report = migrations.recover_bundle(root)
        self.assertEqual(report.action, "rolled-back")
        self.assertEqual(bundle.load_bundle(root)["revision"],
                         doc["revision"])


@unittest.skipUnless(Path("/proc/self/fd").is_dir(), "Linux /proc requis")
class TestCatalogDurability(DurabilityBase):
    def test_out_file_atomic_fsync_file_and_dir(self):
        from yourcut.core import catalog
        src = self.base / "filmcraft.json"
        src.write_text('{"engine": "filmcraft", "commands": []}')
        out = self.base / "catalogue.json"
        rec = FsyncRecorder(fail_errno=None)
        with mock.patch("os.fsync", rec):
            code = catalog.main([f"filmcraft={src}", "--out", str(out)])
        self.assertEqual(code, 0)
        self.assertTrue(out.is_file())
        self.assertIn(str(self.base), rec.dirs())
        self.assertTrue(rec.files())


if __name__ == "__main__":
    unittest.main()
