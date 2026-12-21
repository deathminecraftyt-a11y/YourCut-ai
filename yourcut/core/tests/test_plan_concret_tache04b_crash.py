"""Tâche 4b plan concret : crash réel (kill -9 d'un processus enfant).

Suite de ``test_plan_concret_tache04.py`` : là où la tâche 4 simulait les
fenêtres de crash par ``fault_hook``/exceptions, ici un vrai processus
enfant est tué par SIGKILL (aucun nettoyage, aucun ``finally``) pendant :

- ``save_bundle`` (avant/après le ``os.replace`` du maître) ;
- ``migrate_bundle`` à chaque phase + fenêtres rename/journal non
  hookées + copie du staging, puis ``recover_bundle`` (y compris tué
  lui-même en plein recover) ;
- ``SnapshotStore.commit`` (blob, avant/après head, avant pointeur nommé) ;
- ``AssetRegistry.import_asset`` (pendant la copie temporaire bornée par
  le quota/limite, après publication avant enregistrement).

Invariant vérifié partout : état ancien complet OU nouveau complet,
jamais mixte, aucune perte de l'état commité, reprise possible
(recover/retry) et aucun temporaire/orphan qui s'accumule d'un crash à
l'autre (sinon N crashs = N fois la limite disque, quota contourné).

Lancer : python3 -m unittest yourcut.core.tests.test_plan_concret_tache04b_crash -v
"""
import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from yourcut.core import bundle
from yourcut.core.assets import AssetError, AssetRegistry, ImportApproval
from yourcut.core.migrations import Migration, migrate_bundle, recover_bundle
from yourcut.core.snapshots import SnapshotNotFound, SnapshotStore

REPO = Path(__file__).resolve().parents[3]
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100
PNG2 = b"\x89PNG\r\n\x1a\n" + b"y" * 100

_PRELUDE = """
import os, sys, time
from pathlib import Path
READY = Path({ready!r})
def pause():
    READY.write_text("ready", encoding="utf-8")
    time.sleep(120)
"""


@unittest.skipUnless(hasattr(signal, "SIGKILL"), "kill -9 : POSIX requis")
class Kill9TestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self._ready_seq = 0

    def kill_child(self, code):
        """Lance l'enfant, attend son point de pause, SIGKILL, prouve -9."""
        self._ready_seq += 1
        ready = self.root / f".ready-{self._ready_seq}"
        program = _PRELUDE.format(ready=str(ready)) + code
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO) + os.pathsep + env.get("PYTHONPATH", "")
        proc = subprocess.Popen(
            [sys.executable, "-c", program], cwd=str(REPO), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 20
            while not ready.exists():
                if proc.poll() is not None:
                    out, err = proc.communicate()
                    self.fail(f"enfant terminé avant la pause "
                              f"(rc={proc.returncode})\n{out}\n{err}")
                if time.monotonic() > deadline:
                    proc.kill()
                    out, err = proc.communicate()
                    self.fail(f"enfant jamais arrivé à la pause\n{out}\n{err}")
                time.sleep(0.01)
            proc.send_signal(signal.SIGKILL)
            out, err = proc.communicate(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        self.assertEqual(proc.returncode, -signal.SIGKILL,
                         f"l'enfant devait mourir par SIGKILL\n{out}\n{err}")


class SaveKill9Test(Kill9TestCase):
    def _child_save(self, root, mode):
        self.kill_child(f"""
from yourcut.core import bundle
real_replace = os.replace
def slow_replace(src, dst):
    if Path(dst).name == "yourcut.json" and {mode!r} == "before":
        pause()  # temp maître écrit+fsync, replace pas encore fait
    real_replace(src, dst)
    if Path(dst).name == "yourcut.json" and {mode!r} == "after":
        pause()  # nouveau maître en place, save pas encore retourné
os.replace = slow_replace
doc = bundle.load_bundle({str(root)!r})
doc["name"] = "Nouveau"
bundle.save_bundle({str(root)!r}, doc)
""")

    def test_kill_before_replace_keeps_old_then_retry_no_tmp(self):
        root = self.root / "projet.yourcut"
        bundle.create_bundle(root, "Ancien")
        self._child_save(root, "before")
        # Ancien état complet, lisible, révision intacte.
        doc = bundle.load_bundle(root)
        self.assertEqual((doc["name"], doc["revision"]), ("Ancien", 1))
        # Le verrou projet est libéré par la mort du processus : retry OK.
        doc["name"] = "Nouveau"
        written = bundle.save_bundle(root, doc)
        self.assertEqual((written["name"], written["revision"]),
                         ("Nouveau", 2))
        # Aucun temporaire orphelin du crash ne survit à la reprise.
        leftovers = [p.name for p in root.iterdir()
                     if p.name.startswith(".yourcut.json.")
                     and p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_kill_after_replace_keeps_new(self):
        root = self.root / "projet.yourcut"
        bundle.create_bundle(root, "Ancien")
        self._child_save(root, "after")
        doc = bundle.load_bundle(root)
        self.assertEqual((doc["name"], doc["revision"]), ("Nouveau", 2))
        doc["name"] = "Troisieme"
        self.assertEqual(bundle.save_bundle(root, doc)["revision"], 3)


def _migration_child_code(root, mode):
    return f"""
from yourcut.core import migrations
from yourcut.core.migrations import Migration, migrate_bundle

def v1_to_v2(doc):
    doc["migre_v2"] = True
    return doc

CHAIN = {{1: Migration(1, "fixture v2", v1_to_v2)}}
mode = {mode!r}
hook = None
if mode.startswith("phase:"):
    target = mode.split(":", 1)[1]
    def hook(phase):
        if phase == target:
            pause()
elif mode in ("rename-window", "swapped-in-window"):
    # Fenêtre non hookée : rename fait, journal de la phase pas encore
    # persisté (le journal sur disque retarde d'un rename).
    wanted = "swapped-out" if mode == "rename-window" else "swapped-in"
    real_write = migrations._write_journal
    def slow_write(bundle_path, journal):
        if journal.get("phase") == wanted:
            pause()
        return real_write(bundle_path, journal)
    migrations._write_journal = slow_write
elif mode == "copytree":
    import shutil
    real_copytree = shutil.copytree
    def slow_copy2(src, dst, *a, **kw):
        if Path(src).name == "rush.bin":
            pause()  # staging partiel, copie en cours
        return shutil.copy2(src, dst, *a, **kw)
    def slow_copytree(src, dst, *a, **kw):
        if "copy_function" not in kw and len(a) < 3:
            kw["copy_function"] = slow_copy2
        return real_copytree(src, dst, *a, **kw)
    migrations.shutil.copytree = slow_copytree
migrate_bundle(Path({str(root)!r}), target_version=2, migrations=CHAIN,
               fault_hook=hook)
"""


class MigrationKill9Test(Kill9TestCase):
    def _build(self, parent):
        root = parent / "projet.yourcut"
        bundle.create_bundle(root, "Projet")
        (root / "media" / "rush.bin").write_bytes(b"FAKE-MEDIA" * 100)
        (root / "documents" / "keep.txt").write_text("sentinelle")
        return root

    def _state(self, root):
        if not root.is_dir():
            return None
        overlay = json.loads((root / "yourcut.json").read_text())
        return (overlay["schema_version"], overlay.get("migre_v2", False),
                (root / "media" / "rush.bin").read_bytes(),
                (root / "documents" / "keep.txt").read_text())

    def test_kill_at_every_window_recovers_old_or_new_complete(self):
        old = (1, False, b"FAKE-MEDIA" * 100, "sentinelle")
        new = (2, True, b"FAKE-MEDIA" * 100, "sentinelle")
        cases = {
            "phase:journal": ("discarded-staging", old),
            "copytree": ("discarded-staging", old),
            "phase:staged": ("discarded-staging", old),
            "rename-window": ("completed", new),
            "phase:swapped-out": ("completed", new),
            "swapped-in-window": ("completed", new),
            "phase:swapped-in": ("completed", new),
        }
        for mode, (action, expected) in cases.items():
            with self.subTest(mode=mode):
                parent = Path(tempfile.mkdtemp(dir=self.root))
                root = self._build(parent)
                self.kill_child(_migration_child_code(root, mode))
                # Avant recover : absent (échange en cours) ou complet,
                # jamais un mélange ancien/nouveau.
                self.assertIn(self._state(root), (None, old, new))
                report = recover_bundle(root)
                self.assertEqual(report.action, action)
                self.assertEqual(self._state(root), expected)
                if expected is new:
                    # Backup = ancien bundle entier, intact.
                    self.assertIsNotNone(report.backup_path)
                    self.assertEqual(self._state(report.backup_path), old)
                # Recover idempotent, aucun résidu frère.
                self.assertEqual(recover_bundle(root).action, "none")
                leftovers = [p.name for p in parent.iterdir()
                             if "migrating" in p.name or p.name.endswith(
                                 (".migration.json", ".migration.lock"))]
                self.assertEqual(leftovers, [])
                if expected is old:
                    # Le projet récupéré reste éditable (save réel).
                    doc = bundle.load_bundle(root)
                    doc["name"] = "ApresCrash"
                    bundle.save_bundle(root, doc)
                    self.assertEqual(bundle.load_bundle(root)["name"],
                                     "ApresCrash")

    def test_kill_during_recover_then_recover_again(self):
        root = self._build(self.root)
        self.kill_child(_migration_child_code(root, "phase:swapped-out"))
        self.assertFalse(root.exists())  # ancien sous backup, staging prêt
        # Premier recover tué juste après le rename staging -> bundle,
        # journal pas encore retiré.
        self.kill_child(f"""
from yourcut.core import migrations
real_fsync_dir = migrations._fsync_dir
calls = [0]
def slow_fsync_dir(path):
    calls[0] += 1
    if calls[0] == 1:
        pause()
    return real_fsync_dir(path)
migrations._fsync_dir = slow_fsync_dir
migrations.recover_bundle(Path({str(root)!r}))
""")
        report = recover_bundle(root)
        self.assertEqual(report.action, "completed")
        self.assertEqual(self._state(root)[0:2], (2, True))
        self.assertEqual(self._state(report.backup_path)[0:2], (1, False))
        self.assertEqual(recover_bundle(root).action, "none")


    def test_stale_save_temp_not_carried_into_migrated_bundle(self):
        # Temporaire d'un save tué avant replace : la migration ne doit
        # pas le recopier dans le nouveau bundle (accumulation).
        root = self._build(self.root)
        stale = root / ".yourcut.json.crash.tmp"
        stale.write_bytes(b"partiel")
        def v1_to_v2(doc):
            doc["migre_v2"] = True
            return doc
        migrate_bundle(root, target_version=2,
                       migrations={1: Migration(1, "fixture v2", v1_to_v2)})
        self.assertFalse((root / ".yourcut.json.crash.tmp").exists())
        self.assertEqual(self._state(root)[0:2], (2, True))


class SnapshotKill9Test(Kill9TestCase):
    def _child_commit(self, root, mode):
        self.kill_child(f"""
from yourcut.core.snapshots import SnapshotStore
mode = {mode!r}
if mode == "before-head":
    real = SnapshotStore._write_head
    def slow(self, info):
        pause()  # blob+manifeste écrits, head pas encore bougé
        return real(self, info)
    SnapshotStore._write_head = slow
elif mode == "after-head":
    real = SnapshotStore._write_head
    def slow(self, info):
        result = real(self, info)
        pause()  # head commité, pointeur nommé pas encore écrit
        return result
    SnapshotStore._write_head = slow
elif mode == "blob-replace":
    real_replace = os.replace
    def slow_replace(src, dst):
        if "blobs" in Path(dst).parts:
            pause()  # temporaire blob écrit, replace pas encore fait
        return real_replace(src, dst)
    os.replace = slow_replace
store = SnapshotStore({str(root)!r})
store.commit({{"v": 2}}, name="point2")
""")

    def test_kill_before_head_keeps_old_head_and_names(self):
        root = self.root / "projet.yourcut"
        store = SnapshotStore(root)
        store.commit({"v": 1}, name="base")
        self._child_commit(root, "before-head")
        reopened = SnapshotStore(root)
        self.assertEqual(reopened.head().revision, 1)
        self.assertEqual(reopened.read_json(), {"v": 1})
        self.assertEqual(reopened.read_json("base"), {"v": 1})
        with self.assertRaises(SnapshotNotFound):
            reopened.get_snapshot("point2")
        # Retry du même commit nommé : révision 2, contenu lisible.
        head = reopened.commit({"v": 2}, name="point2")
        self.assertEqual(head.revision, 2)
        self.assertEqual(reopened.read_json("point2"), {"v": 2})
        self.assertEqual(reopened.read_json("base"), {"v": 1})

    def test_kill_after_head_named_pointer_recovered_on_reopen(self):
        root = self.root / "projet.yourcut"
        store = SnapshotStore(root)
        store.commit({"v": 1}, name="base")
        self._child_commit(root, "after-head")
        # Head = point de commit : v2 est commité, le nom doit suivre
        # (réconciliation à la réouverture, pas de perte du pointeur).
        reopened = SnapshotStore(root)
        self.assertEqual(reopened.head().revision, 2)
        self.assertEqual(reopened.read_json(), {"v": 2})
        self.assertEqual(reopened.read_json("point2"), {"v": 2})
        self.assertEqual(reopened.read_json("base"), {"v": 1})
        self.assertIn("point2",
                      [i.name for i in reopened.list_snapshots()])
        # Le prochain write persiste la réparation du pointeur.
        reopened.commit({"v": 3})
        pointer = (root / "history" / "snapshots" / "named"
                   / "point2.json")
        self.assertTrue(pointer.is_file())
        self.assertEqual(reopened.read_json("point2"), {"v": 2})

    def test_kill_during_blob_write_tmp_swept_on_next_commit(self):
        root = self.root / "projet.yourcut"
        store = SnapshotStore(root)
        store.commit({"v": 1}, name="base")
        self._child_commit(root, "blob-replace")
        reopened = SnapshotStore(root)
        self.assertEqual(reopened.head().revision, 1)
        self.assertEqual(reopened.read_json(), {"v": 1})
        reopened.commit({"v": 2}, name="point2")
        leftovers = [str(p) for p in (root / "history").rglob("*")
                     if ".tmp-" in p.name]
        self.assertEqual(leftovers, [])
        self.assertEqual(reopened.read_json("point2"), {"v": 2})


class AssetQuotaTempTest(Kill9TestCase):
    def setUp(self):
        super().setUp()
        self.src_dir = self.root / "sources"
        self.src_dir.mkdir()

    def _write_src(self, name, data):
        path = self.src_dir / name
        path.write_bytes(data)
        return path

    def _tmp_leftovers(self, root):
        assets = root / "assets"
        return [p.name for p in assets.iterdir()
                if p.name.startswith(".tmp-")] if assets.is_dir() else []

    def test_quota_preflight_known_hash_never_copies(self):
        root = self.root / "quota.yourcut"
        reg = AssetRegistry(root, max_total_bytes_per_project=len(PNG) + 10)
        reg.import_asset(self._write_src("a.png", PNG), project_id="yc_p",
                         approval=ImportApproval.by_user())
        digest2 = hashlib.sha256(PNG2).hexdigest()
        with mock.patch.object(
                AssetRegistry, "_copy_to_temp",
                side_effect=AssertionError("copie malgré préflight quota")):
            with self.assertRaises(AssetError) as ctx:
                reg.import_asset(
                    self._write_src("b.png", PNG2), project_id="yc_p",
                    approval=ImportApproval.by_plan("a" * 64, digest2))
        self.assertEqual(ctx.exception.code, "quota_exceeded")
        self.assertEqual(self._tmp_leftovers(root), [])

    def test_quota_refusal_unknown_hash_temp_deleted_nothing_stored(self):
        root = self.root / "quota.yourcut"
        reg = AssetRegistry(root, max_total_bytes_per_project=len(PNG) + 10)
        reg.import_asset(self._write_src("a.png", PNG), project_id="yc_p",
                         approval=ImportApproval.by_user())
        with self.assertRaises(AssetError) as ctx:
            reg.import_asset(self._write_src("b.png", PNG2),
                             project_id="yc_p",
                             approval=ImportApproval.by_user())
        self.assertEqual(ctx.exception.code, "quota_exceeded")
        self.assertEqual(self._tmp_leftovers(root), [])
        stored = sorted(p.name for p in (root / "assets").iterdir())
        self.assertEqual(stored,
                         [f"{hashlib.sha256(PNG).hexdigest()}.png"])
        self.assertEqual(len(reg.list_assets(project_id="yc_p")), 1)

    def test_copy_to_temp_bounded_by_limit_and_cleaned(self):
        root = self.root / "borne.yourcut"
        reg = AssetRegistry(root, limits={"image": 1024})
        # Fichier qui grossit pendant la copie : borne = limite du kind,
        # temporaire supprimé au refus, jamais au-delà sur disque.
        with self.assertRaises(AssetError) as ctx:
            reg._copy_to_temp(io.BytesIO(b"y" * 8192), PNG, 1024)
        self.assertEqual(ctx.exception.code, "too_large")
        self.assertEqual(self._tmp_leftovers(root), [])

    def test_kill_during_copy_temp_bounded_then_swept_and_retry(self):
        root = self.root / "copie.yourcut"
        limit = 4 * 1024 * 1024
        data = b"\x89PNG\r\n\x1a\n" + b"z" * (3 * 1024 * 1024)
        src = self._write_src("gros.png", data)
        AssetRegistry(root, limits={"image": limit},
                      max_total_bytes_per_project=limit)
        self.kill_child(f"""
import hashlib
from yourcut.core.assets import AssetRegistry, ImportApproval
real_sha256 = hashlib.sha256
class SlowHash:
    def __init__(self):
        self._h = real_sha256()
        self._total = 0
    def update(self, chunk):
        self._total += len(chunk)
        if self._total > 1024 * 1024:
            pause()  # copie temporaire en cours, ~1 Mio déjà écrit
        self._h.update(chunk)
    def hexdigest(self):
        return self._h.hexdigest()
hashlib.sha256 = SlowHash
reg = AssetRegistry({str(root)!r}, limits={{"image": {limit}}},
                    max_total_bytes_per_project={limit})
reg.import_asset({str(src)!r}, project_id="yc_p",
                 approval=ImportApproval.by_user())
""")
        # Temporaire orphelin borné par la limite, rien d'enregistré.
        tmps = [p for p in (root / "assets").iterdir()
                if p.name.startswith(".tmp-")]
        self.assertEqual(len(tmps), 1)
        self.assertLessEqual(tmps[0].stat().st_size, limit)
        # Réouverture = recover : temporaire balayé, retry dans le quota.
        reopened = AssetRegistry(root, limits={"image": limit},
                                 max_total_bytes_per_project=limit)
        self.assertEqual(self._tmp_leftovers(root), [])
        self.assertEqual(reopened.list_assets(project_id="yc_p"), ())
        asset = reopened.import_asset(src, project_id="yc_p",
                                      approval=ImportApproval.by_user())
        self.assertEqual(asset.size, len(data))
        self.assertEqual(self._tmp_leftovers(root), [])

    def test_kill_after_publish_before_register_orphan_recovered(self):
        root = self.root / "publie.yourcut"
        quota = len(PNG) + len(PNG2)
        reg = AssetRegistry(root, max_total_bytes_per_project=quota)
        reg.import_asset(self._write_src("a.png", PNG), project_id="yc_p",
                         approval=ImportApproval.by_user())
        src2 = self._write_src("b.png", PNG2)
        self.kill_child(f"""
from yourcut.core.assets import AssetRegistry, ImportApproval
real_register = AssetRegistry._register_locked
def slow_register(self, *a, **kw):
    pause()  # fichier publié sous son hash, registre pas encore écrit
    return real_register(self, *a, **kw)
AssetRegistry._register_locked = slow_register
reg = AssetRegistry({str(root)!r}, max_total_bytes_per_project={quota})
reg.import_asset({str(src2)!r}, project_id="yc_p",
                 approval=ImportApproval.by_user())
""")
        orphan = root / "assets" / f"{hashlib.sha256(PNG2).hexdigest()}.png"
        self.assertTrue(orphan.exists())  # publié mais non enregistré
        # Réouverture : orphelin non enregistré récupéré (sinon des crashs
        # répétés remplissent le disque hors quota), A intact, retry OK
        # et compté exactement une fois dans le quota.
        reopened = AssetRegistry(root, max_total_bytes_per_project=quota)
        self.assertFalse(orphan.exists())
        self.assertEqual(len(reopened.list_assets(project_id="yc_p")), 1)
        asset = reopened.import_asset(src2, project_id="yc_p",
                                      approval=ImportApproval.by_user())
        self.assertEqual(asset.sha256, hashlib.sha256(PNG2).hexdigest())
        self.assertEqual(len(reopened.list_assets(project_id="yc_p")), 2)
        with self.assertRaises(AssetError) as ctx:
            reopened.import_asset(
                self._write_src("c.png", PNG + b"12345678901"),
                project_id="yc_p", approval=ImportApproval.by_user())
        self.assertEqual(ctx.exception.code, "quota_exceeded")

    def test_unregistered_stored_file_counts_toward_quota(self):
        # Premier import tué après publication : pas encore de registre.
        # L'orphelin sur disque doit compter dans le quota (borne disque),
        # pas être invisible pour les imports suivants.
        root = self.root / "orphelin.yourcut"
        orphan_data = PNG2
        orphan_name = f"{hashlib.sha256(orphan_data).hexdigest()}.png"
        (root / "assets").mkdir(parents=True)
        (root / "assets" / orphan_name).write_bytes(orphan_data)
        quota = len(orphan_data) + len(PNG) - 1
        reg = AssetRegistry(root, max_total_bytes_per_project=quota)
        with self.assertRaises(AssetError) as ctx:
            reg.import_asset(self._write_src("a.png", PNG),
                             project_id="yc_p",
                             approval=ImportApproval.by_user())
        self.assertEqual(ctx.exception.code, "quota_exceeded")
        # L'orphelin sans registre n'est pas supprimé à l'aveugle.
        self.assertTrue((root / "assets" / orphan_name).exists())


if __name__ == "__main__":
    unittest.main()
