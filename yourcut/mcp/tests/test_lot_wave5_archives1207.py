"""Lot wave5 archives (2026-12-27) — IDs 1207-1224 + 384 + 1136.

Preuve par appel MCP réel (McpServer.handle + approbation signée)
+ mesure/hash relus sur disque. 0 nouvel outil (167) : actions de
yourcut.media_organize + motion_action realtime_preview existant.

Promus visés : 1207,1208,1209,1214,1218,1219,1220,1221,1224,384
(borné pleine résolution CPU mesurée). NON promus : 1222/1223
(orphelins, décision non choisie) et 1136 (pas d'AAF Avid/Premiere
réel ; aller-retour YourCut + fixture CFB synthétique seulement).
1210-1213/1215-1217 déjà disponible_prouvee_ia, inchangés.
"""
import hashlib
import json
import os
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    # Média compressible (texte répété) + média "déjà compressé".
    (media / "notes.txt").write_text("montage quantum\n" * 4000,
                                     encoding="utf-8")
    (media / "rush.mp4").write_bytes(os.urandom(8192))
    (media / "logo.png").write_bytes(b"\x89PNG" + os.urandom(2048))
    (media / "voix.wav").write_bytes(b"RIFF" + os.urandom(4096))
    (media / "vieux.txt").write_text("ancien rush inutilisé\n" * 100,
                                     encoding="utf-8")
    old = time.time() - 400 * 86400
    os.utime(media / "vieux.txt", (old, old))

    def asset(aid, rel, kind):
        return {"id": aid, "kind": kind, "name": aid,
                "sha256": sha(bundle / rel), "paths": [rel]}

    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave5Archives",
        "revision": 1,
        "settings": {"width": 640, "height": 360,
                     "fps": {"num": 30, "den": 1}},
        "documents": [],
        "assets": [asset("asset_notes", "media/notes.txt", "texte"),
                   asset("asset_rush", "media/rush.mp4", "video"),
                   asset("asset_logo", "media/logo.png", "image"),
                   asset("asset_voix", "media/voix.wav", "audio"),
                   asset("asset_vieux", "media/vieux.txt", "texte")],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1",
                       "clips": [{"id": "clip_1",
                                  "asset_id": "asset_rush"},
                                 {"id": "clip_2",
                                  "asset_id": "asset_voix"}]}],
        "effects": [{"id": "fx_1", "kind": "lut",
                     "asset_id": "asset_logo"}],
        "captions": [{"id": "cap_1", "asset_id": "asset_notes"}],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class LotWave5ArchivesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w5arch-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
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

    def write(self, name, args):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w5arch-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done, err = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(err, done)
        return done

    def refuse(self, args, code="invalid_argument"):
        self._n += 1
        args = {"project_id": "yc_demo",
                "expected_revision": self.doc()["revision"],
                "idempotency_key": f"w5arch-refus-{self._n}", **args}
        payload, err = self.call("yourcut.media_organize", args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"], code, payload)

    def organize(self, **args):
        return self.write("yourcut.media_organize", args)

    # --- 1209 compression + 1207 réouverture + 1208 restauration --
    def test_1209_1207_1208_archive_cycle(self):
        done = self.organize(action="archive_compress",
                             archive_id="saison1")
        self.assertEqual(done["matrix_id"], 1209)
        archive = (self.bundle / "exports" / "archives"
                   / "saison1.zip")
        self.assertTrue(archive.is_file())
        self.assertEqual(sha(archive), done["archive_sha256"])
        self.assertLess(done["compressed_bytes"],
                        done["original_bytes"])  # texte compressé
        self.assertGreater(done["saved_bytes"], 0)
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            manifest = json.loads(z.read("manifest.json"))
        self.assertIn("media/notes.txt", names)
        entry = next(e for e in manifest["files"]
                     if e["path"] == "media/notes.txt")
        self.assertEqual(entry["sha256"],
                         sha(self.bundle / "media/notes.txt"))
        self.assertEqual(entry["method"], "deflate")
        rush = next(e for e in manifest["files"]
                    if e["path"] == "media/rush.mp4")
        self.assertEqual(rush["method"], "store")  # déjà compressé

        opened = self.organize(action="archive_open",
                               archive_id="saison1")
        self.assertEqual(opened["matrix_id"], 1207)
        self.assertTrue(opened["integrity_ok"])
        self.assertEqual(opened["files_verified"],
                         len(manifest["files"]))
        extracted = (self.bundle / "archives-open" / "saison1"
                     / "media" / "notes.txt")
        self.assertEqual(sha(extracted),
                         sha(self.bundle / "media/notes.txt"))

        # Archive piégée zip-slip : refus avant approbation.
        evil_dir = self.bundle / "exports" / "archives"
        with zipfile.ZipFile(evil_dir / "piege.zip", "w") as z:
            z.writestr("../evasion.txt", "x")
            z.writestr("manifest.json", json.dumps({"files": []}))
        self.refuse({"action": "archive_open",
                     "archive_id": "piege"})
        self.assertFalse((self.bundle / "evasion.txt").exists())

        # Restauration sélective sans écrasement silencieux.
        (self.bundle / "media/notes.txt").write_text(
            "modifié après archive", encoding="utf-8")
        self.refuse({"action": "archive_restore",
                     "archive_id": "saison1",
                     "asset_ids": ["asset_notes"],
                     "conflict_policy": "refuse"},
                    code="restore_conflict")
        restored = self.organize(
            action="archive_restore", archive_id="saison1",
            asset_ids=["asset_notes"],
            conflict_policy="rename")
        self.assertEqual(restored["matrix_id"], 1208)
        self.assertEqual(len(restored["restored"]), 1)
        target = self.bundle / restored["restored"][0]["path"]
        self.assertEqual(restored["restored"][0]["sha256"],
                         entry["sha256"])
        self.assertEqual(sha(target), entry["sha256"])
        # Original modifié intact (pas d'écrasement).
        self.assertEqual(
            (self.bundle / "media/notes.txt").read_text(),
            "modifié après archive")

    # --- 1214 cycle de vie ----------------------------------------
    def test_1214_cycle_de_vie(self):
        done = self.organize(action="media_lifecycle",
                             retention_days=30,
                             archive_after_days=90,
                             purge_after_days=365, purge=False)
        self.assertEqual(done["matrix_id"], 1214)
        states = {a["asset_id"]: a["state"]
                  for a in done["assets"]}
        self.assertEqual(states["asset_vieux"], "archive_due")
        self.assertEqual(states["asset_rush"], "active")  # utilisé
        self.assertEqual(done["purged"], [])
        doc = self.doc()
        vieux = next(a for a in doc["assets"]
                     if a["id"] == "asset_vieux")
        self.assertEqual(vieux["lifecycle"]["state"],
                         "archived")
        self.assertTrue(vieux["lifecycle"]["archive_sha256"])
        # Purge explicite : corbeille confinée, jamais suppression.
        done2 = self.organize(action="media_lifecycle",
                              retention_days=30,
                              archive_after_days=90,
                              purge_after_days=365, purge=True)
        self.assertEqual(len(done2["purged"]), 1)
        trash = self.bundle / done2["purged"][0]["trash_path"]
        self.assertTrue(trash.is_file())
        self.assertFalse(
            (self.bundle / "media/vieux.txt").exists())

    # --- 1218 plusieurs bibliothèques -----------------------------
    def test_1218_plusieurs_bibliotheques(self):
        self.organize(action="library_create",
                      library_id="bib-a", library_name="A")
        self.organize(action="library_create",
                      library_id="bib-b", library_name="B")
        self.organize(action="library_add", library_id="bib-a",
                      asset_id="asset_logo")
        shared = self.organize(action="libraries_manage",
                               operation="share",
                               asset_id="asset_logo",
                               target_library_id="bib-b")
        self.assertEqual(shared["matrix_id"], 1218)
        self.assertEqual(shared["sha256"],
                         sha(self.bundle / "media/logo.png"))
        listed = self.organize(action="libraries_manage",
                               operation="list")
        libs = {l["library_id"]: l for l in listed["libraries"]}
        self.assertEqual(set(libs), {"bib-a", "bib-b"})
        self.assertEqual(libs["bib-a"]["assets"], 1)
        self.assertEqual(libs["bib-b"]["assets"], 1)
        doc = self.doc()
        logo = next(a for a in doc["assets"]
                    if a["id"] == "asset_logo")
        self.assertEqual(
            sorted(logo["storage"]["library_ids"]),
            ["bib-a", "bib-b"])

    # --- 1219/1220/1221 sauvegardes -------------------------------
    def test_1219_1220_1221_sauvegardes(self):
        full = self.organize(action="backup_incremental",
                             backup_id="quotidienne")
        self.assertEqual(full["matrix_id"], 1219)
        self.assertEqual(full["kind"], "full")
        self.assertGreater(full["files_copied"], 0)
        # Rien ne change : incrémental vide.
        inc0 = self.organize(action="backup_incremental",
                             backup_id="quotidienne")
        self.assertEqual(inc0["kind"], "incremental")
        self.assertEqual(inc0["files_copied"], 0)
        # Un fichier change : incrémental = 1 fichier seulement.
        (self.bundle / "media/notes.txt").write_text(
            "nouvelle version\n" * 10, encoding="utf-8")
        inc1 = self.organize(action="backup_incremental",
                             backup_id="quotidienne")
        self.assertEqual(inc1["files_copied"], 1)
        self.assertLess(inc1["bytes_copied"],
                        full["bytes_copied"])
        # Différentielle vs dernière complète : notes changé aussi.
        (self.bundle / "media/voix.wav").write_bytes(
            b"RIFF" + os.urandom(1024))
        diff = self.organize(action="backup_differential",
                             backup_id="quotidienne")
        self.assertEqual(diff["matrix_id"], 1220)
        self.assertEqual(diff["kind"], "differential")
        self.assertGreaterEqual(diff["files_changed"], 2)
        # Restauration sélective depuis la chaîne, hash vérifié.
        (self.bundle / "media/notes.txt").write_text(
            "cassé", encoding="utf-8")
        restored = self.organize(
            action="backup_restore_selective",
            backup_id="quotidienne",
            paths=["media/notes.txt"],
            conflict_policy="rename")
        self.assertEqual(restored["matrix_id"], 1221)
        target = self.bundle / restored["restored"][0]["path"]
        self.assertIn("nouvelle version", target.read_text())
        self.assertEqual(sha(target),
                         restored["restored"][0]["sha256"])

    # --- 1224 collecte des dépendances ----------------------------
    def test_1224_collecte_dependances(self):
        done = self.organize(action="collect_dependencies",
                             label="livraison")
        self.assertEqual(done["matrix_id"], 1224)
        self.assertGreaterEqual(done["dependencies"], 4)
        folder = self.bundle / "collected-deps" / "livraison"
        manifest = json.loads(
            (folder / "manifest.json").read_text())
        for entry in manifest["files"]:
            self.assertFalse(Path(entry["path"]).is_absolute())
            self.assertEqual(sha(folder / entry["path"]),
                             entry["sha256"])
        kinds = {e["dependency_kind"]
                 for e in manifest["files"]}
        self.assertTrue({"media", "effect", "caption"} <= kinds)
        # Média inutilisé non collecté.
        paths = {e["source_path"] for e in manifest["files"]}
        self.assertNotIn("media/vieux.txt", paths)

    # --- 1222/1223 non promus -------------------------------------
    def test_1222_1223_non_promus(self):
        mig = self.organize(action="project_migrate")
        self.assertEqual(mig["matrix_id"], 1222)
        self.assertFalse(mig["matrix_promotable"])
        self.assertEqual(mig["status"], "already_current")
        self.assertTrue(mig["backup_sha256"])
        exp = self.organize(action="project_transfer",
                            operation="export",
                            archive_id="transfert1")
        self.assertEqual(exp["matrix_id"], 1223)
        self.assertFalse(exp["matrix_promotable"])
        imp = self.organize(action="project_transfer",
                            operation="import",
                            archive_id="transfert1")
        self.assertTrue(imp["integrity_ok"])
        self.assertFalse(imp["matrix_promotable"])
        self.assertEqual(imp["same_machine"], True)

    # --- 1136 AAF conformation (non promu) ------------------------
    def test_1136_aaf_conform(self):
        fixture = (REPO / "craft/soundcraft/crates/engine/tests"
                   / "fixtures/synthetic-two-tracks.aaf")
        dest_dir = self.bundle / "exports" / "aaf"
        dest_dir.mkdir(parents=True)
        shutil.copyfile(fixture, dest_dir / "externe.aaf")
        done = self.organize(action="aaf_conform",
                             aaf_id="externe")
        self.assertEqual(done["matrix_id"], 1136)
        self.assertFalse(done["matrix_promotable"])
        self.assertEqual(done["container"], "cfb_ole2")
        self.assertGreater(done["streams"], 0)
        self.assertGreaterEqual(done["embedded_media"], 1)
        self.assertEqual(done["aaf_sha256"],
                         sha(dest_dir / "externe.aaf"))
        self.assertTrue(done["losses_fr"])
        # Fichier non AAF refusé avant approbation.
        (dest_dir / "faux.aaf").write_bytes(b"pas un aaf")
        self.refuse({"action": "aaf_conform", "aaf_id": "faux"})

    # --- 384 prévisualisation pleine résolution mesurée -----------
    def test_384_previsualisation_pleine_resolution(self):
        done = self.write("yourcut.template_render_create", {
            "width": 640, "height": 360,
            "motion_action": {"action": "realtime_preview",
                              "frames": 30, "fps": 30,
                              "budget": "full",
                              "text": "Aperçu"}})
        m = done["measurements"]
        self.assertEqual(m["matrix_id"], 384)
        self.assertEqual((m["preview_width"],
                          m["preview_height"]), (640, 360))
        self.assertTrue(m["full_resolution"])
        self.assertGreater(m["ms_per_frame"], 0)
        self.assertTrue(m["within_realtime_budget"], m)
        self.assertGreaterEqual(m["achieved_fps"], 30)


if __name__ == "__main__":
    unittest.main()
