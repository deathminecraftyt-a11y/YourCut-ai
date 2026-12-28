"""Lot wave6 migration (2026-12-27) — IDs 1222, 1223, 1136.

Preuve par appel MCP réel (McpServer.handle + approbation signée)
+ mesure/hash relus sur disque. 0 nouvel outil : actions existantes
de yourcut.media_organize (project_migrate, project_transfer,
aaf_conform).

Bornes honnêtes déclarées : 1222 migration legacy v0 (schema_version
absent/0) -> v1 + already_current + plus récent refusé intact
(aucune v2 livrée) ; 1223 aller-retour archive entre deux racines
distinctes simulant deux ordinateurs, hash identiques (pas de 2e
machine physique) ; 1136 conformation sur le fichier AAF de test
réel du repo (fixture CFB/Edit Protocol, pas un export
Avid/Premiere), inventaire + médias embarqués + plan relink, aucun
relink appliqué.
"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _bundle(root, project_id="yc_demo", schema=1):
    bundle = Path(root) / "demo.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    (media / "notes.txt").write_text("montage quantum\n" * 2000,
                                     encoding="utf-8")
    (media / "rush.mp4").write_bytes(os.urandom(8192))
    (media / "voix.wav").write_bytes(b"RIFF" + os.urandom(4096))

    def asset(aid, rel, kind):
        return {"id": aid, "kind": kind, "name": aid,
                "sha256": sha(bundle / rel), "paths": [rel]}

    doc = {
        "format": "yourcut.project",
        "project_id": project_id, "name": "Wave6Migration",
        "revision": 1,
        "settings": {"width": 640, "height": 360,
                     "fps": {"num": 30, "den": 1}},
        "documents": [],
        "assets": [asset("asset_notes", "media/notes.txt", "texte"),
                   asset("asset_rush", "media/rush.mp4", "video"),
                   asset("asset_voix", "media/voix.wav", "audio")],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1",
                       "clips": [{"id": "clip_1",
                                  "asset_id": "asset_rush"},
                                 {"id": "clip_2",
                                  "asset_id": "asset_voix"}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
        "champ_inconnu_preserve": {"x": [1, 2, 3]},
    }
    if schema is not None:
        doc["schema_version"] = schema
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class _Harness:
    def __init__(self, root, bundle, project_id="yc_demo"):
        self.root = Path(root)
        self.bundle = bundle
        self.project_id = project_id
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self._n = 0

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def write(self, args):
        self._n += 1
        args = {"project_id": self.project_id,
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w6mig-{self._n}-{id(self)}",
                **args}
        payload, err = self.call("yourcut.media_organize", args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done, err = self.call(
            "yourcut.media_organize",
            {**args, "approval_request_id": req})
        assert not err, done
        return done

    def refuse(self, args, code="invalid_argument"):
        self._n += 1
        args = {"project_id": self.project_id,
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w6mig-refus-{self._n}-{id(self)}",
                **args}
        payload, err = self.call("yourcut.media_organize", args)
        assert err, payload
        assert payload["error"]["code"] == code, payload
        return payload


class LotWave6MigrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w6mig-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ordi-a"
        self.bundle = _bundle(self.root)
        self.h = _Harness(self.root, self.bundle)
        self.addCleanup(self.h.srv.close)

    # --- 1222 migration legacy v0 -> v1, hash médias identiques ---
    def test_1222_migration_legacy_puis_current(self):
        # Projet legacy réel : schema_version retiré du fichier.
        doc = self.h.doc()
        del doc["schema_version"]
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        media_before = {p.name: sha(p) for p in
                        (self.bundle / "media").iterdir()}
        doc_before = sha(self.bundle / "yourcut.json")
        done = self.h.write({"action": "project_migrate"})
        self.assertEqual(done["matrix_id"], 1222)
        self.assertTrue(done["matrix_promotable"])
        self.assertEqual(done["status"], "migrated")
        self.assertEqual(done["from_version"], 0)
        self.assertEqual(done["target_schema_version"], 1)
        self.assertEqual(done["document_before_sha256"], doc_before)
        self.assertEqual(done["backup_sha256"], doc_before)
        self.assertTrue(done["media_hashes_identical"])
        self.assertGreaterEqual(done["media_files_verified"], 3)
        after = self.h.doc()
        self.assertEqual(after["schema_version"], 1)
        self.assertEqual(after["champ_inconnu_preserve"],
                         {"x": [1, 2, 3]})
        self.assertEqual(media_before,
                         {p.name: sha(p) for p in
                          (self.bundle / "media").iterdir()})
        # Backup jamais écrasé : 2e migration = already_current,
        # nouveau backup distinct, hash médias toujours identiques.
        again = self.h.write({"action": "project_migrate"})
        self.assertEqual(again["status"], "already_current")
        self.assertEqual(again["from_version"], 1)
        self.assertNotEqual(again["backup_path"],
                            done["backup_path"])
        self.assertTrue(again["media_hashes_identical"])
        # Plus récent refusé avant approbation, fichier intact.
        doc = self.h.doc()
        doc["schema_version"] = 99
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        intact = sha(self.bundle / "yourcut.json")
        self.h.refuse({"action": "project_migrate"})
        self.assertEqual(sha(self.bundle / "yourcut.json"), intact)

    # --- 1223 transfert aller-retour deux racines, hash identiques -
    def test_1223_transfert_aller_retour_hash_identique(self):
        originals = {"yourcut.json": sha(self.bundle / "yourcut.json")}
        for p in (self.bundle / "media").iterdir():
            originals[f"media/{p.name}"] = sha(p)
        exp = self.h.write({"action": "project_transfer",
                            "operation": "export",
                            "archive_id": "transfert-w6"})
        self.assertEqual(exp["matrix_id"], 1223)
        self.assertTrue(exp["matrix_promotable"])
        self.assertGreaterEqual(exp["files"], 4)
        detail = {e["path"]: e["sha256"]
                  for e in exp["files_detail"]}
        for path, digest in originals.items():
            self.assertEqual(detail[path], digest)
        archive = (self.bundle / "exports" / "archives"
                   / "transfert-w6.zip")
        self.assertEqual(exp["archive_sha256"], sha(archive))
        # « Autre ordinateur » : racine + bundle frais, archive
        # transportée telle quelle (copie de fichier), hash identique.
        root_b = Path(self.tmp.name) / "ordi-b"
        bundle_b = _bundle(root_b, project_id="yc_hote")
        dest = bundle_b / "exports" / "archives"
        dest.mkdir(parents=True)
        shutil.copyfile(archive, dest / "transfert-w6.zip")
        self.assertEqual(sha(dest / "transfert-w6.zip"),
                         exp["archive_sha256"])
        hb = _Harness(root_b, bundle_b, project_id="yc_hote")
        self.addCleanup(hb.srv.close)
        imp = hb.write({"action": "project_transfer",
                        "operation": "import",
                        "archive_id": "transfert-w6"})
        self.assertTrue(imp["matrix_promotable"])
        self.assertTrue(imp["integrity_ok"])
        self.assertTrue(imp["roundtrip_hash_identical"])
        self.assertEqual(imp["archive_sha256"],
                         exp["archive_sha256"])
        quarantine = bundle_b / imp["quarantine"]
        for path, digest in originals.items():
            self.assertEqual(sha(quarantine / path), digest, path)
        imported = json.loads(
            (quarantine / "yourcut.json").read_text())
        self.assertEqual(imported["project_id"], "yc_demo")
        self.assertEqual(imp["imported_project"]["project_id"],
                         "yc_demo")
        self.assertEqual(imp["imported_project"]["assets"], 3)
        self.assertEqual(imp["imported_project"]["clips"], 2)
        # Archive altérée refusée avant approbation.
        raw = bytearray((dest / "transfert-w6.zip").read_bytes())
        raw[len(raw) // 2] ^= 0xFF
        (dest / "altere.zip").write_bytes(bytes(raw))
        hb.refuse({"action": "project_transfer",
                   "operation": "import", "archive_id": "altere"},
                  code="archive_corrupt")

    # --- 1136 conformation AAF fichier de test réel parsé ----------
    def test_1136_aaf_conform_fichier_reel(self):
        fixture = (REPO / "craft/soundcraft/crates/engine/tests"
                   / "fixtures/synthetic-two-tracks.aaf")
        dest_dir = self.bundle / "exports" / "aaf"
        dest_dir.mkdir(parents=True)
        shutil.copyfile(fixture, dest_dir / "externe.aaf")
        done = self.h.write({"action": "aaf_conform",
                             "aaf_id": "externe"})
        self.assertEqual(done["matrix_id"], 1136)
        self.assertTrue(done["matrix_promotable"])
        self.assertEqual(done["container"], "cfb_ole2")
        self.assertEqual(done["aaf_sha256"],
                         sha(dest_dir / "externe.aaf"))
        self.assertEqual(done["aaf_bytes"], fixture.stat().st_size)
        self.assertGreater(done["streams"], 100)
        self.assertTrue(done["is_aaf"])
        markers = done["edit_protocol_markers"]
        self.assertGreaterEqual(markers["CompositionMob"], 1)
        self.assertGreaterEqual(markers["MasterMob"], 1)
        self.assertGreaterEqual(done["embedded_media"], 1)
        for entry in done["embedded"]:
            self.assertEqual(entry["kind"], "audio_wav")
            self.assertGreater(entry["size_bytes"], 0)
            self.assertEqual(len(entry["sha256"]), 64)
            self.assertGreater(entry["sample_rate"], 0)
            self.assertGreaterEqual(entry["channels"], 1)
        self.assertTrue(done["relink_plan"])
        self.assertTrue(all(
            e["status"] in ("embedded_ok", "relink_ok", "missing")
            for e in done["relink_plan"]))
        self.assertTrue(done["losses_fr"])
        # Fichier non AAF refusé avant approbation.
        (dest_dir / "faux.aaf").write_bytes(b"pas un aaf")
        self.h.refuse({"action": "aaf_conform", "aaf_id": "faux"})


if __name__ == "__main__":
    unittest.main()
