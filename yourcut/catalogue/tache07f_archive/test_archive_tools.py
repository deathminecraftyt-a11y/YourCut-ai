"""Tests réels tâche 7f — fichiers réels, aucun mock."""
import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from yourcut.catalogue.tache07f_archive.archive_tools import (
    build_fingerprint_index, compress_archive, differential_backup,
    execute_unused_cleanup, find_duplicate_fingerprints, full_backup,
    plan_unused_cleanup, restore_backup, search_by_fingerprint,
    storage_status, verify_archive,
)


class ArchiveToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "projet"
        (self.root / "clips").mkdir(parents=True)
        (self.root / "notes.txt").write_text("bonjour " * 500, encoding="utf-8")
        (self.root / "clips" / "a.mp4").write_bytes(os.urandom(4096))
        (self.root / "clips" / "copie.mp4").write_bytes(
            (self.root / "clips" / "a.mp4").read_bytes())
        (self.root / "clips" / "b.mp4").write_bytes(os.urandom(2048))

    def tearDown(self):
        self.tmp.cleanup()

    def test_1199_fingerprint_search_and_duplicates(self):
        index = build_fingerprint_index(self.root)
        sha = hashlib.sha256((self.root / "notes.txt").read_bytes()).hexdigest()
        self.assertEqual(index["files"]["notes.txt"]["sha256"], sha)
        exact = search_by_fingerprint(index, sha)
        self.assertEqual([m["path"] for m in exact], ["notes.txt"])
        prefix = search_by_fingerprint(index, sha[:12])
        self.assertEqual([m["path"] for m in prefix], ["notes.txt"])
        dups = find_duplicate_fingerprints(index)
        self.assertEqual(list(dups.values()), [["clips/a.mp4", "clips/copie.mp4"]])
        with self.assertRaises(ValueError):
            search_by_fingerprint(index, "abc")  # préfixe trop court
        with self.assertRaises(ValueError):
            search_by_fingerprint(index, "zzzzzzzz")

    def test_1209_compress_and_verify_archive(self):
        dest = self.base / "archive.zip"
        report = compress_archive(self.root, dest)
        self.assertEqual(report["files"], 4)
        self.assertGreater(report["saved_bytes"], 0)  # notes.txt très compressible
        with zipfile.ZipFile(dest) as zf:
            names = zf.namelist()
            self.assertIn("_yourcut_manifest.json", names)
            self.assertEqual(zf.read("notes.txt"),
                             (self.root / "notes.txt").read_bytes())
            stored = {i.filename: i.compress_type for i in zf.infolist()}
            self.assertEqual(stored["clips/a.mp4"], zipfile.ZIP_STORED)
            self.assertEqual(stored["notes.txt"], zipfile.ZIP_DEFLATED)
        ok = verify_archive(dest)
        self.assertEqual(ok["entries"], 5)
        with self.assertRaises(FileExistsError):
            compress_archive(self.root, dest)
        # Zip-bomb / traversée refusés à la vérification.
        evil = self.base / "evil.zip"
        with zipfile.ZipFile(evil, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("../dehors.txt", "x")
        with self.assertRaises(ValueError):
            verify_archive(evil)
        bomb = self.base / "bomb.zip"
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("gros.bin", b"\0" * 2_000_000)
        with self.assertRaises(ValueError):
            verify_archive(bomb, max_ratio=50)

    def test_1212_storage_status(self):
        status = storage_status(self.root)
        self.assertGreater(status["total_bytes"], 0)
        self.assertGreater(status["free_bytes"], 0)
        expected_tree = sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(status["tree_bytes"], expected_tree)
        self.assertEqual(status["verdict"], "ok")
        huge = storage_status(self.root, required_bytes=status["free_bytes"] + 1)
        self.assertEqual(huge["verdict"], "insufficient")
        with self.assertRaises(FileNotFoundError):
            storage_status(self.base / "absent")

    def test_1215_unused_cleanup_plan_and_trash(self):
        used = ["notes.txt", "clips/a.mp4", "clips/absent.mp4"]
        plan = plan_unused_cleanup(self.root, used)
        self.assertEqual(plan["unused"], ["clips/b.mp4", "clips/copie.mp4"])
        self.assertEqual(plan["used_missing"], ["clips/absent.mp4"])
        self.assertGreater(plan["unused_bytes"], 0)
        with self.assertRaises(PermissionError):
            execute_unused_cleanup(self.root, used)  # sans confirmation
        self.assertTrue((self.root / "clips" / "b.mp4").exists())
        done = execute_unused_cleanup(self.root, used, confirm=True,
                                      trash_label="menage-1")
        self.assertEqual(done["moved_to_trash"], ["clips/b.mp4", "clips/copie.mp4"])
        self.assertFalse((self.root / "clips" / "b.mp4").exists())
        trashed = self.root / ".yourcut-trash" / "menage-1" / "clips" / "b.mp4"
        self.assertTrue(trashed.is_file())  # récupérable, pas supprimé
        self.assertTrue((self.root / "notes.txt").exists())
        with self.assertRaises(ValueError):
            plan_unused_cleanup(self.root, ["../dehors"])

    def test_1220_differential_backup_chain(self):
        full = self.base / "sauvegarde-complete"
        report = full_backup(self.root, full)
        self.assertEqual(report["files"], 4)
        # Évolution du projet : 1 modifié, 1 nouveau, 1 supprimé, 2 inchangés.
        (self.root / "notes.txt").write_text("version 2 " * 100, encoding="utf-8")
        (self.root / "clips" / "c.mp4").write_bytes(os.urandom(1024))
        (self.root / "clips" / "b.mp4").unlink()
        diff = self.base / "sauvegarde-differentielle"
        dreport = differential_backup(self.root, full, diff)
        self.assertEqual(dreport["copied"], ["clips/c.mp4", "notes.txt"])
        self.assertEqual(dreport["deleted"], ["clips/b.mp4"])
        self.assertEqual(dreport["unchanged"], 2)
        self.assertFalse((diff / "clips" / "a.mp4").exists())  # inchangé non copié
        # Chaîne complète+différentielle restaurée = état actuel exact.
        dest = self.base / "restaure"
        dest.mkdir()
        (dest / "clips").mkdir()
        (dest / "clips" / "b.mp4").write_bytes(b"ancien")  # doit disparaître
        result = restore_backup(full, dest, differential_dir=diff)
        self.assertEqual(result["removed_deleted"], ["clips/b.mp4"])
        self.assertFalse((dest / "clips" / "b.mp4").exists())
        for rel in ("notes.txt", "clips/a.mp4", "clips/copie.mp4", "clips/c.mp4"):
            self.assertEqual((dest / rel).read_bytes(), (self.root / rel).read_bytes())
        with self.assertRaises(ValueError):
            differential_backup(self.root, diff, self.base / "autre")  # base non complète

    def test_1221_selective_restore(self):
        full = self.base / "complete"
        full_backup(self.root, full)
        dest = self.base / "selection"
        dest.mkdir()
        (dest / "garde.txt").write_text("intact", encoding="utf-8")
        result = restore_backup(full, dest, selection=["clips/a.mp4"])
        self.assertEqual(result["restored"], ["clips/a.mp4"])
        self.assertTrue(result["selective"])
        self.assertEqual((dest / "clips" / "a.mp4").read_bytes(),
                         (self.root / "clips" / "a.mp4").read_bytes())
        self.assertFalse((dest / "notes.txt").exists())  # non sélectionné
        self.assertEqual((dest / "garde.txt").read_text(encoding="utf-8"), "intact")
        with self.assertRaises(FileExistsError):
            restore_backup(full, dest, selection=["clips/a.mp4"])  # écrasement refusé
        with self.assertRaises(ValueError):
            restore_backup(full, dest, selection=["clips/introuvable.mp4"])
        # Sauvegarde corrompue détectée par empreinte avant écriture.
        (full / "notes.txt").write_bytes(b"corrompu")
        dest2 = self.base / "selection2"
        with self.assertRaises(ValueError):
            restore_backup(full, dest2, selection=["notes.txt"])
        self.assertFalse((dest2 / "notes.txt").exists())


if __name__ == "__main__":
    unittest.main()
