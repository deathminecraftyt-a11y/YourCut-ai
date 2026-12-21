#!/usr/bin/env python3
"""Tests migrations YourCut : fixtures pas à pas, refus, backup, bundle atomique.

La chaîne v1->v2->v3 ci-dessous est la fixture de démonstration du moteur
(le schéma livré est v1, MIGRATIONS vide) : chaque vrai bump devra ajouter
sa fixture ici, ancien format + attendu, avant d'enregistrer sa migration.
Lancer : python3 -m unittest yourcut.core.test_migrations -v
"""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from yourcut.core import migrations
from yourcut.core.migrations import (
    CURRENT_SCHEMA_VERSION, FAULT_PHASES, InvalidProjectError, Migration,
    MigrationLockError, MigrationPathError, RecoveryError, SchemaTooNewError,
    migrate_bundle, migrate_document, migrate_file, recover_bundle,
    validate_migrations,
)

# ---------------------------------------------------------------------------
# Fixtures : un projet v1 (modèle etape7), son attendu v2, son attendu v3.
# "champ_futur" simule un champ d'un build plus récent : il doit traverser
# toutes les migrations intact (t13-b faille 3).
# ---------------------------------------------------------------------------

FIXTURE_V1 = {
    "format": "yourcut.project",
    "schema_version": 1,
    "generator": "YourCut AI by Quantum 0.1.0",
    "project_id": "yc_01JEXAMPLE",
    "revision": 42,
    "settings": {
        "width": 1080, "height": 1920,
        "fps": {"num": 30, "den": 1},
        "color": {"working": "ACEScg", "output": "Rec.709"},
    },
    "documents": [
        {"id": "doc_film", "engine": "filmcraft",
         "path": "documents/main.fcproj", "schema_version": 22,
         "sha256": "ancien-hash", "role": "timeline-principale"},
        {"id": "doc_fx", "engine": "effectcraft",
         "path": "documents/titre.ecproj", "schema_version": 5,
         "sha256": "hash-fx", "role": "motion"},
    ],
    "assets": [
        {"id": "asset_01", "kind": "video", "sha256": "abc",
         "paths": ["media/rush.mp4"],
         "rights": {"source": "utilisateur", "license": "propriétaire",
                    "consent": True}},
    ],
    "timelines": [
        {"id": "tl_main", "document": "doc_film", "name": "Short principal",
         "clips": [{"id": "clip_01", "asset": "asset_01", "track": "V1",
                    "start_ticks": 0, "duration_ticks": 762048000000}]},
    ],
    "extensions": {},
    "champ_futur": {"nouveau": [1, 2, 3]},
}


def _v1_to_v2(doc):
    """v2 : settings.color.output renommé en delivery."""
    color = doc.get("settings", {}).get("color", {})
    if "output" in color:
        color["delivery"] = color.pop("output")
    return doc


def _v2_to_v3(doc):
    """v3 : rights.consent booléen -> consent_status ; clips.speed par défaut."""
    for asset in doc.get("assets", []):
        rights = asset.get("rights", {})
        if "consent" in rights:
            rights["consent_status"] = "granted" if rights.pop("consent") \
                else "refused"
    for timeline in doc.get("timelines", []):
        for clip in timeline.get("clips", []):
            clip.setdefault("speed", {"num": 1, "den": 1})
    return doc


CHAIN = {
    1: Migration(1, "color.output -> color.delivery", _v1_to_v2),
    2: Migration(2, "consent booléen -> consent_status, speed défaut",
                 _v2_to_v3),
}

EXPECTED_V2 = copy.deepcopy(FIXTURE_V1)
EXPECTED_V2["schema_version"] = 2
EXPECTED_V2["settings"]["color"] = {"working": "ACEScg", "delivery": "Rec.709"}

EXPECTED_V3 = copy.deepcopy(EXPECTED_V2)
EXPECTED_V3["schema_version"] = 3
EXPECTED_V3["assets"][0]["rights"] = {
    "source": "utilisateur", "license": "propriétaire",
    "consent_status": "granted"}
EXPECTED_V3["timelines"][0]["clips"][0]["speed"] = {"num": 1, "den": 1}


def write_json(path: Path, doc: dict) -> bytes:
    data = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


class DocumentChainTests(unittest.TestCase):
    def test_current_schema_is_v1_with_empty_registry(self):
        self.assertEqual(CURRENT_SCHEMA_VERSION, 1)
        self.assertEqual(migrations.MIGRATIONS, {})

    def test_step_by_step_fixtures(self):
        self.assertEqual(
            migrate_document(copy.deepcopy(FIXTURE_V1), target_version=2,
                             migrations=CHAIN), EXPECTED_V2)
        self.assertEqual(
            migrate_document(copy.deepcopy(FIXTURE_V1), target_version=3,
                             migrations=CHAIN), EXPECTED_V3)
        # Depuis v2 aussi : chaque pas est rejouable isolément.
        self.assertEqual(
            migrate_document(copy.deepcopy(EXPECTED_V2), target_version=3,
                             migrations=CHAIN), EXPECTED_V3)

    def test_unknown_fields_preserved_and_input_not_mutated(self):
        original = copy.deepcopy(FIXTURE_V1)
        result = migrate_document(FIXTURE_V1, target_version=3,
                                  migrations=CHAIN)
        self.assertEqual(FIXTURE_V1, original)
        self.assertEqual(result["champ_futur"], {"nouveau": [1, 2, 3]})

    def test_already_current_is_identity(self):
        self.assertEqual(
            migrate_document(copy.deepcopy(FIXTURE_V1), target_version=1,
                             migrations=CHAIN), FIXTURE_V1)

    def test_newer_document_refused(self):
        doc = copy.deepcopy(FIXTURE_V1)
        doc["schema_version"] = 99
        with self.assertRaises(SchemaTooNewError):
            migrate_document(doc, target_version=3, migrations=CHAIN)

    def test_missing_link_refused(self):
        with self.assertRaises(MigrationPathError):
            migrate_document(copy.deepcopy(FIXTURE_V1), target_version=3,
                             migrations={1: CHAIN[1]})

    def test_registry_gap_and_mismatch_refused(self):
        with self.assertRaises(MigrationPathError):
            validate_migrations({1: CHAIN[1], 3: Migration(3, "x", lambda d: d)})
        with self.assertRaises(MigrationPathError):
            validate_migrations({1: CHAIN[2]})

    def test_migration_cannot_skip_or_change_format(self):
        def skip(doc):
            doc["schema_version"] = 3
            return doc

        def reformat(doc):
            doc["format"] = "autre.format"
            return doc

        for bad in (skip, reformat):
            with self.assertRaises(MigrationPathError):
                migrate_document(copy.deepcopy(FIXTURE_V1), target_version=2,
                                 migrations={1: Migration(1, "bad", bad)})

    def test_invalid_documents_refused(self):
        for mutate in (
                lambda d: d.pop("schema_version"),
                lambda d: d.update(schema_version=True),
                lambda d: d.update(schema_version="1"),
                lambda d: d.update(schema_version=0),
                lambda d: d.update(format="filmcraft.project"),
        ):
            doc = copy.deepcopy(FIXTURE_V1)
            mutate(doc)
            with self.assertRaises(InvalidProjectError):
                migrate_document(doc, target_version=3, migrations=CHAIN)


class FileMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "yourcut.json"

    def test_migrate_file_with_backup(self):
        original = write_json(self.path, FIXTURE_V1)
        report = migrate_file(self.path, target_version=3, migrations=CHAIN)
        self.assertTrue(report.changed)
        self.assertEqual((report.from_version, report.to_version), (1, 3))
        self.assertEqual(json.loads(self.path.read_text()), EXPECTED_V3)
        self.assertEqual(report.backup_path.name,
                         "yourcut (schema v1 backup).json")
        self.assertEqual(report.backup_path.read_bytes(), original)

    def test_backup_never_overwritten_on_collision(self):
        sentinel = self.dir / "yourcut (schema v1 backup).json"
        sentinel.write_text("premier backup, ne pas perdre")
        write_json(self.path, FIXTURE_V1)
        report = migrate_file(self.path, target_version=2, migrations=CHAIN)
        self.assertEqual(sentinel.read_text(), "premier backup, ne pas perdre")
        self.assertNotEqual(report.backup_path, sentinel)
        self.assertTrue(report.backup_path.exists())

    def test_newer_file_refused_untouched_no_backup(self):
        doc = copy.deepcopy(FIXTURE_V1)
        doc["schema_version"] = 99
        original = write_json(self.path, doc)
        with self.assertRaises(SchemaTooNewError):
            migrate_file(self.path, target_version=3, migrations=CHAIN)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["yourcut.json"])

    def test_current_file_is_noop(self):
        original = write_json(self.path, FIXTURE_V1)
        report = migrate_file(self.path)  # cible = schéma courant v1
        self.assertFalse(report.changed)
        self.assertIsNone(report.backup_path)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["yourcut.json"])

    def test_invalid_json_duplicate_keys_and_nan_refused_untouched(self):
        for raw in (b"{pas du json",
                    b'{"format": "yourcut.project", "format": "x",'
                    b' "schema_version": 1}',
                    b'{"format": "yourcut.project", "schema_version": 1,'
                    b' "x": NaN}',
                    b'[1, 2, 3]'):
            self.path.write_bytes(raw)
            with self.assertRaises(InvalidProjectError):
                migrate_file(self.path, target_version=3, migrations=CHAIN)
            self.assertEqual(self.path.read_bytes(), raw)

    def test_bom_tolerated(self):
        self.path.write_bytes(b"\xef\xbb\xbf" + write_json(
            self.dir / "tmp.json", FIXTURE_V1))
        report = migrate_file(self.path, target_version=2, migrations=CHAIN)
        self.assertTrue(report.changed)
        self.assertEqual(json.loads(self.path.read_text()), EXPECTED_V2)

    def test_atomic_write_failure_keeps_original(self):
        original = write_json(self.path, FIXTURE_V1)
        with mock.patch.object(migrations.os, "replace",
                               side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                migrate_file(self.path, target_version=2, migrations=CHAIN)
        self.assertEqual(self.path.read_bytes(), original)
        leftovers = [p.name for p in self.dir.iterdir()
                     if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])


def build_bundle(root: Path) -> Path:
    bundle = root / "mon-projet.yourcut"
    write_json(bundle / "yourcut.json", FIXTURE_V1)
    write_json(bundle / "documents" / "main.fcproj",
               {"format": "filmcraft.project", "schema_version": 22,
                "project": {"name": "Short"}})
    write_json(bundle / "documents" / "titre.ecproj",
               {"schema_version": 5, "items": []})
    (bundle / "media").mkdir(parents=True)
    (bundle / "media" / "rush.mp4").write_bytes(b"FAKE-MP4")
    (bundle / "history").mkdir()
    return bundle


def migrate_fcproj(doc):
    doc["schema_version"] = 23
    doc["project"]["migrated"] = True
    return doc


DOC_MIGRATORS = {"documents/main.fcproj": migrate_fcproj,
                 "documents/titre.ecproj": lambda doc: doc}  # inchangé


def bundle_state(bundle: Path):
    """(version overlay, version fcproj, média) ou None si bundle absent."""
    if not bundle.is_dir():
        return None
    overlay = json.loads((bundle / "yourcut.json").read_text())
    fcproj = json.loads((bundle / "documents" / "main.fcproj").read_text())
    media = (bundle / "media" / "rush.mp4").read_bytes()
    return overlay["schema_version"], fcproj["schema_version"], media


OLD_STATE = (1, 22, b"FAKE-MP4")
NEW_STATE = (3, 23, b"FAKE-MP4")


class BundleMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = build_bundle(self.root)

    def siblings(self):
        return sorted(p.name for p in self.root.iterdir())

    def test_bundle_migration_complete_with_whole_backup(self):
        report = migrate_bundle(self.bundle, target_version=3,
                                migrations=CHAIN,
                                document_migrators=DOC_MIGRATORS)
        self.assertTrue(report.changed)
        self.assertEqual(report.migrated_documents,
                         ("documents/main.fcproj",))
        self.assertEqual(bundle_state(self.bundle), NEW_STATE)
        # Overlay : sha256 + schema_version du document migré à jour.
        overlay = json.loads((self.bundle / "yourcut.json").read_text())
        fc_bytes = (self.bundle / "documents" / "main.fcproj").read_bytes()
        entry = overlay["documents"][0]
        self.assertEqual(entry["sha256"], hashlib.sha256(fc_bytes).hexdigest())
        self.assertEqual(entry["schema_version"], 23)
        self.assertEqual(overlay["champ_futur"], {"nouveau": [1, 2, 3]})
        # Backup = bundle entier ancien, daté, média compris.
        self.assertTrue(report.backup_path.name.startswith(
            "mon-projet.yourcut.backup-schema-v1-"))
        self.assertEqual(bundle_state(report.backup_path), OLD_STATE)
        # Aucun résidu journal/verrou/staging.
        self.assertEqual(self.siblings(),
                         sorted([self.bundle.name, report.backup_path.name]))

    def test_bundle_document_only_migration_updates_overlay_hash(self):
        report = migrate_bundle(
            self.bundle,
            document_migrators={"documents/main.fcproj": migrate_fcproj})
        self.assertTrue(report.changed)
        self.assertEqual(bundle_state(self.bundle), (1, 23, b"FAKE-MP4"))
        overlay = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertNotEqual(overlay["documents"][0]["sha256"], "ancien-hash")
        self.assertEqual(bundle_state(report.backup_path), OLD_STATE)

    def test_bundle_noop_creates_nothing(self):
        report = migrate_bundle(self.bundle)
        self.assertFalse(report.changed)
        self.assertIsNone(report.backup_path)
        self.assertEqual(self.siblings(), [self.bundle.name])
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)

    def test_bundle_newer_overlay_refused_untouched(self):
        doc = copy.deepcopy(FIXTURE_V1)
        doc["schema_version"] = 99
        write_json(self.bundle / "yourcut.json", doc)
        with self.assertRaises(SchemaTooNewError):
            migrate_bundle(self.bundle, target_version=3, migrations=CHAIN,
                           document_migrators=DOC_MIGRATORS)
        self.assertEqual(self.siblings(), [self.bundle.name])
        self.assertEqual(bundle_state(self.bundle), (99, 22, b"FAKE-MP4"))

    def test_document_migrator_failure_leaves_bundle_untouched(self):
        def boom(doc):
            raise RuntimeError("moteur Craft en échec")

        with self.assertRaises(RuntimeError):
            migrate_bundle(self.bundle, target_version=3, migrations=CHAIN,
                           document_migrators={"documents/main.fcproj": boom})
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)
        self.assertEqual(self.siblings(), [self.bundle.name])

    def test_path_traversal_and_symlink_document_refused(self):
        with self.assertRaises(InvalidProjectError):
            migrate_bundle(self.bundle, document_migrators={
                "../dehors.json": lambda d: d})
        outside = self.root / "dehors.fcproj"
        write_json(outside, {"schema_version": 22})
        link = self.bundle / "documents" / "lien.fcproj"
        try:
            link.symlink_to(outside)
        except OSError:
            self.skipTest("liens symboliques non supportés ici")
        with self.assertRaises(InvalidProjectError):
            migrate_bundle(self.bundle, document_migrators={
                "documents/lien.fcproj": migrate_fcproj})
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)

    def test_crash_at_each_phase_never_mixed_then_recovers(self):
        for phase in FAULT_PHASES:
            with self.subTest(phase=phase):
                root = Path(tempfile.mkdtemp(dir=self.root))
                bundle = build_bundle(root)

                def hook(current, phase=phase):
                    if current == phase:
                        raise RuntimeError(f"crash simulé à {phase}")

                with self.assertRaises(RuntimeError):
                    migrate_bundle(bundle, target_version=3, migrations=CHAIN,
                                   document_migrators=DOC_MIGRATORS,
                                   fault_hook=hook)
                # Avant récupération : absent (échange en cours) ou complet,
                # jamais un mélange ancien/nouveau.
                self.assertIn(bundle_state(bundle),
                              (None, OLD_STATE, NEW_STATE))
                # Une nouvelle migration sans récupération est refusée.
                with self.assertRaises(MigrationLockError):
                    migrate_bundle(bundle, target_version=3, migrations=CHAIN)
                report = recover_bundle(bundle)
                expected = OLD_STATE if phase in ("journal", "staged") \
                    else NEW_STATE
                self.assertEqual(bundle_state(bundle), expected)
                if expected == NEW_STATE:
                    self.assertEqual(report.action, "completed")
                    self.assertEqual(bundle_state(report.backup_path),
                                     OLD_STATE)
                else:
                    self.assertEqual(report.action, "discarded-staging")
                # Récupération idempotente, aucun résidu.
                self.assertEqual(recover_bundle(bundle).action, "none")
                leftovers = [p.name for p in root.iterdir()
                             if "migrating" in p.name
                             or p.name.endswith((".migration.json",
                                                 ".migration.lock"))]
                self.assertEqual(leftovers, [])

    def test_corrupt_staging_after_swap_out_rolls_back(self):
        def hook(phase):
            if phase == "swapped-out":
                raise RuntimeError("crash")

        with self.assertRaises(RuntimeError):
            migrate_bundle(self.bundle, target_version=3, migrations=CHAIN,
                           document_migrators=DOC_MIGRATORS, fault_hook=hook)
        staging = next(p for p in self.root.iterdir()
                       if "migrating" in p.name)
        (staging / "documents" / "main.fcproj").write_bytes(b"corrompu")
        report = recover_bundle(self.bundle)
        self.assertEqual(report.action, "rolled-back")
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)
        self.assertEqual(self.siblings(), [self.bundle.name])

    def test_tampered_journal_refused_nothing_touched(self):
        def hook(phase):
            if phase == "staged":
                raise RuntimeError("crash")

        with self.assertRaises(RuntimeError):
            migrate_bundle(self.bundle, target_version=3, migrations=CHAIN,
                           document_migrators=DOC_MIGRATORS, fault_hook=hook)
        journal_path = self.root / ".mon-projet.yourcut.migration.json"
        journal = json.loads(journal_path.read_text())
        journal["staging"] = "../ailleurs"
        journal_path.write_text(json.dumps(journal))
        with self.assertRaises(RecoveryError):
            recover_bundle(self.bundle)
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)
        self.assertTrue(journal_path.exists())

    def test_recover_without_journal_and_stale_lock(self):
        self.assertEqual(recover_bundle(self.bundle).action, "none")
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        lock = self.root / ".mon-projet.yourcut.migration.lock"
        lock.write_text(json.dumps({"pid": dead.pid, "token": "x"}))
        self.assertEqual(recover_bundle(self.bundle).action, "none")
        self.assertFalse(lock.exists())

    def test_non_normalized_relpath_and_nan_result_refused(self):
        for migrators in (
                {"documents//main.fcproj": migrate_fcproj},
                {"./documents/main.fcproj": migrate_fcproj},
                {"documents/main.fcproj":
                 lambda d: {**d, "schema_version": 23, "x": float("nan")}},
        ):
            with self.assertRaises(InvalidProjectError):
                migrate_bundle(self.bundle, target_version=3,
                               migrations=CHAIN,
                               document_migrators=migrators)
            self.assertEqual(bundle_state(self.bundle), OLD_STATE)
            self.assertEqual(self.siblings(), [self.bundle.name])

    def test_preexisting_staging_orphan_never_deleted(self):
        orphan = self.root / ".mon-projet.yourcut.migrating-abcdef12"
        orphan.mkdir()
        (orphan / "sentinelle.txt").write_text("ne pas supprimer")
        fake_uuid = mock.Mock(hex="abcdef12" + "0" * 24)
        with mock.patch.object(migrations.uuid, "uuid4",
                               return_value=fake_uuid):
            with self.assertRaises(migrations.MigrationError):
                migrate_bundle(self.bundle, target_version=3,
                               migrations=CHAIN,
                               document_migrators=DOC_MIGRATORS)
        self.assertEqual((orphan / "sentinelle.txt").read_text(),
                         "ne pas supprimer")
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)

    def test_live_lock_refuses_migration_and_recovery(self):
        lock = self.root / ".mon-projet.yourcut.migration.lock"
        lock.write_text(json.dumps({"pid": os.getppid(), "token": "x"}))
        with self.assertRaises(MigrationLockError):
            migrate_bundle(self.bundle, target_version=3, migrations=CHAIN)
        with self.assertRaises(MigrationLockError):
            recover_bundle(self.bundle)
        self.assertEqual(bundle_state(self.bundle), OLD_STATE)


if __name__ == "__main__":
    unittest.main()
