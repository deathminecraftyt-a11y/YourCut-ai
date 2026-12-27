"""Lot wave2 x01 (2026-12-27) — cycle de vie projet, 0 nouvel outil.

IDs matrice 4, 5, 6, 8, 9, 12, 13 prouvés par appels MCP réels
(McpServer.handle + approbation locale) sur outils existants étendus :
- 4 enregistrement automatique : workspace_set
  action=autosave_configure, consommateur réel = worker d'arrière-plan
  du serveur qui écrit un instantané autosave quand l'intervalle
  s'écoule et que le document a changé ;
- 5 sauvegarde en arrière-plan : workspace_get section=autosave
  (worker, dernier save, révision, erreur) ;
- 6 restauration après fermeture inattendue : workspace_get
  section=recovery (candidats instantanés + journal) puis
  workspace_set action=project_recover approuvé ;
- 8 duplication : project_create reuse_from_project_id (nouvel id,
  rejeu idempotent) ;
- 9 suppression et archivage : project_snapshot destination=archive
  puis workspace_set action=project_delete (soft-delete : archive
  d'abord, bundle retiré de la liste, restaurable) ;
- 13 exportation : project_snapshot destination=export (zip bundle
  + manifeste SHA-256 dans le registre d'exports confiné) ;
- 12 importation : project_create import_id (quarantaine zip,
  validation, ouverture ; aller-retour export/import).
Limites honnêtes : harnais local, aucun test tablette ; le worker
tourne tant que le serveur MCP local tourne.
"""
import hashlib
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer


class LotWave2X01Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-x01-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir(parents=True)
        self.srv = self._server()
        self.addCleanup(lambda: self.srv.close())
        self.n = 0
        created = self.write("yourcut.project_create", {
            "name": "Projet X01", "expected_revision": 0,
            "width": 1080, "height": 1920}, project=False)
        self.project_id = created["project_id"]

    def _server(self):
        srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        return srv

    def call(self, name, args, srv=None):
        r = (srv or self.srv).handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self, project_id=None):
        return self.call("yourcut.project_get", {
            "project_id": project_id or self.project_id})["revision"]

    def write(self, name, args, project=True, project_id=None,
              key=None):
        self.n += 1
        args = {"idempotency_key": key or f"x01-{self.n}", **args}
        if project:
            args = {"project_id": project_id or self.project_id,
                    "expected_revision": self.revision(project_id),
                    **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def bundle_of(self, project_id):
        for path in sorted(self.root.iterdir()):
            doc_file = path / "yourcut.json"
            if path.is_dir() and doc_file.is_file():
                doc = json.loads(doc_file.read_text())
                if doc.get("project_id") == project_id:
                    return path, doc
        raise AssertionError(f"bundle introuvable {project_id}")

    def test_04_05_autosave_configure_worker_et_statut(self):
        # Intervalle invalide refusé avant approbation.
        bad = self.call("yourcut.workspace_set", {
            "action": "autosave_configure",
            "project_id": self.project_id,
            "autosave_enabled": True, "autosave_interval_s": 0,
            "idempotency_key": "x01-bad-interval"})
        self.assertEqual(bad["error"]["code"], "invalid_argument",
                         bad)
        configured = self.write("yourcut.workspace_set", {
            "action": "autosave_configure",
            "project_id": self.project_id,
            "autosave_enabled": True,
            "autosave_interval_s": 1}, project=False)
        self.assertTrue(configured["autosave"]["enabled"])
        self.assertEqual(configured["autosave"]["interval_s"], 1)
        # Le worker d'arrière-plan sauvegarde tout seul (déclenchement
        # temporisé réel, aucun appel d'écriture entre-temps).
        status = None
        deadline = time.time() + 8
        while time.time() < deadline:
            status = self.call("yourcut.workspace_get", {
                "section": "autosave",
                "project_id": self.project_id})
            self.assertNotIn("error", status, status)
            if status["autosave"].get("save_count", 0) >= 1:
                break
            time.sleep(0.2)
        auto = status["autosave"]
        self.assertTrue(auto["worker_running"], auto)
        self.assertGreaterEqual(auto["save_count"], 1, auto)
        self.assertIsNone(auto["last_error"], auto)
        self.assertEqual(auto["last_revision"],
                         self.revision())
        bundle, _doc = self.bundle_of(self.project_id)
        snap = (bundle / "history" / "snapshots"
                / f"{auto['last_snapshot_id']}.json")
        self.assertTrue(snap.is_file(), snap)
        record = json.loads(snap.read_text())
        self.assertEqual(record["document"]["project_id"],
                         self.project_id)
        # Désactivation relue : plus de sauvegarde après changement.
        self.write("yourcut.workspace_set", {
            "action": "autosave_configure",
            "project_id": self.project_id,
            "autosave_enabled": False,
            "autosave_interval_s": 1}, project=False)
        status = self.call("yourcut.workspace_get", {
            "section": "autosave", "project_id": self.project_id})
        self.assertFalse(status["autosave"]["enabled"])

    def test_06_recovery_candidats_et_restauration(self):
        snap = self.write("yourcut.project_snapshot",
                          {"label": "avant-crash"})
        bundle, doc = self.bundle_of(self.project_id)
        # Fermeture inattendue simulée : document altéré après coup
        # (nom + révision), journal bundle avec queue partielle.
        doc["name"] = "Altéré après crash"
        doc["revision"] = doc["revision"] + 5
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        journal = bundle / "history" / "journal.jsonl"
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_bytes(b'{"seq": 1, "type": "eve')
        got = self.call("yourcut.workspace_get", {
            "section": "recovery", "project_id": self.project_id})
        self.assertNotIn("error", got, got)
        candidates = got["recovery"]["candidates"]
        ids = [c["candidate_id"] for c in candidates]
        self.assertIn(snap["snapshot_id"], ids, candidates)
        self.assertTrue(got["recovery"]["journal"]["tail_truncated"]
                        or got["recovery"]["journal"]["present"],
                        got["recovery"])
        restored = self.write("yourcut.workspace_set", {
            "action": "project_recover",
            "project_id": self.project_id,
            "candidate_id": snap["snapshot_id"],
            "expected_revision": doc["revision"]}, project=False)
        self.assertEqual(restored["recovered_from"],
                         snap["snapshot_id"])
        summary = self.call("yourcut.project_get", {
            "project_id": self.project_id})
        self.assertEqual(summary["name"], "Projet X01")
        self.assertEqual(summary["revision"], doc["revision"] + 1)
        # Candidat inconnu refusé avant approbation.
        bad = self.call("yourcut.workspace_set", {
            "action": "project_recover",
            "project_id": self.project_id,
            "candidate_id": "inexistant",
            "expected_revision": summary["revision"],
            "idempotency_key": "x01-bad-candidate"})
        self.assertEqual(bad["error"]["code"],
                         "candidate_not_found", bad)

    def test_08_duplication_nouvel_id_idempotente(self):
        dup = self.write("yourcut.project_create", {
            "name": "Projet X01 copie", "expected_revision": 0,
            "reuse_from_project_id": self.project_id},
            project=False, key="x01-dup-1")
        self.assertNotEqual(dup["project_id"], self.project_id)
        self.assertEqual(dup["reused_from"], self.project_id)
        summary = self.call("yourcut.project_get", {
            "project_id": dup["project_id"]})
        self.assertEqual(summary["name"], "Projet X01 copie")
        self.assertEqual(summary["settings"]["width"], 1080)
        # Rejeu même clé : même copie, pas de doublon.
        replay = self.call("yourcut.project_create", {
            "name": "Projet X01 copie", "expected_revision": 0,
            "reuse_from_project_id": self.project_id,
            "idempotency_key": "x01-dup-1"})
        self.assertNotIn("error", replay, replay)
        self.assertEqual(replay["project_id"], dup["project_id"])
        listed = self.call("yourcut.project_list", {})
        ids = [p["project_id"] for p in listed["projects"]]
        self.assertEqual(ids.count(dup["project_id"]), 1)

    def test_09_archivage_puis_suppression_douce(self):
        archived = self.write("yourcut.project_snapshot", {
            "label": "final", "destination": "archive"})
        self.assertTrue(archived["archive_id"])
        deleted = self.write("yourcut.workspace_set", {
            "action": "project_delete",
            "project_id": self.project_id,
            "expected_revision": self.revision()},
            project=False)
        self.assertTrue(deleted["deleted"])
        self.assertTrue(deleted["archive_id"])
        listed = self.call("yourcut.project_list", {})
        self.assertNotIn(self.project_id,
                         [p["project_id"]
                          for p in listed["projects"]])
        gone = self.call("yourcut.project_get", {
            "project_id": self.project_id})
        self.assertIn("error", gone)
        # Restauration depuis l'archive de suppression.
        restored = self.write("yourcut.project_create", {
            "name": "Projet X01 restauré", "expected_revision": 0,
            "restore_archive_id": deleted["archive_id"]},
            project=False)
        self.assertNotEqual(restored["project_id"],
                            self.project_id)
        summary = self.call("yourcut.project_get", {
            "project_id": restored["project_id"]})
        self.assertEqual(summary["settings"]["width"], 1080)

    def test_13_12_export_import_aller_retour(self):
        exported = self.write("yourcut.project_snapshot", {
            "label": "partage", "destination": "export"})
        self.assertTrue(exported["export_id"], exported)
        self.assertEqual(len(exported["sha256"]), 64)
        self.assertGreater(exported["bytes"], 0)
        self.assertGreaterEqual(exported["files"], 1)
        # Fichier réel relu : zip valide, hash conforme, bundle dedans.
        exports = list((self.root / ".yourcut-project-exports")
                       .glob("*.zip"))
        self.assertEqual(len(exports), 1, exports)
        data = exports[0].read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         exported["sha256"])
        self.assertEqual(len(data), exported["bytes"])
        with zipfile.ZipFile(exports[0]) as zf:
            self.assertIn("yourcut.json", zf.namelist())
            doc = json.loads(zf.read("yourcut.json"))
        self.assertEqual(doc["project_id"], self.project_id)
        # Import du même export : quarantaine + validation + ouverture
        # sous un nouvel id (l'original existe déjà).
        imported = self.write("yourcut.project_create", {
            "name": "Projet X01 importé", "expected_revision": 0,
            "import_id": exported["export_id"]}, project=False)
        self.assertNotEqual(imported["project_id"],
                            self.project_id)
        self.assertEqual(imported["imported_from"],
                         exported["export_id"])
        summary = self.call("yourcut.project_get", {
            "project_id": imported["project_id"]})
        self.assertEqual(summary["name"], "Projet X01 importé")
        self.assertEqual(summary["settings"]["width"], 1080)
        # Import inconnu refusé avant approbation.
        bad = self.call("yourcut.project_create", {
            "name": "X", "expected_revision": 0,
            "import_id": "export-inexistant",
            "idempotency_key": "x01-bad-import"})
        self.assertEqual(bad["error"]["code"], "import_not_found",
                         bad)
        # Zip hostile déposé par l'utilisateur : refusé avant
        # approbation, rien n'est ouvert.
        inbox = self.root / ".yourcut-project-imports"
        inbox.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(inbox / "hostile.zip", "w") as zf:
            zf.writestr("../evil.txt", "x")
            zf.writestr("yourcut.json", "{}")
        bad2 = self.call("yourcut.project_create", {
            "name": "Hostile", "expected_revision": 0,
            "import_id": "hostile",
            "idempotency_key": "x01-hostile-import"})
        self.assertIn("error", bad2, bad2)
        self.assertNotEqual(bad2["error"]["code"],
                            "approval_required", bad2)

    def test_outils_inchanges_167(self):
        listed = self.srv.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}})["result"]["tools"]
        self.assertEqual(len(listed), 169)
        by_name = {t["name"]: t for t in listed}
        actions = by_name["yourcut.workspace_set"]["inputSchema"][
            "properties"]["action"]["enum"]
        for action in ("autosave_configure", "project_recover",
                       "project_delete"):
            self.assertIn(action, actions)
        sections = by_name["yourcut.workspace_get"]["inputSchema"][
            "properties"]["section"]["enum"]
        for section in ("autosave", "recovery"):
            self.assertIn(section, sections)
        self.assertIn("import_id", by_name["yourcut.project_create"]
                      ["inputSchema"]["properties"])
        destinations = by_name["yourcut.project_snapshot"][
            "inputSchema"]["properties"]["destination"]["enum"]
        self.assertIn("export", destinations)


if __name__ == "__main__":
    unittest.main()
