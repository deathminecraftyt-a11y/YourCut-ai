"""Lot wave6 INTEGRATIONS2 (2026-12-27) — IDs 1304, 1310,
1311, 1312, 1313, 1314, 1015, 1065 (+ 1190 non promu).

Preuve par appel MCP réel (McpServer.handle + approbation signée
locale) + mesure relue (fichiers JSON/CSV relus, hash SHA-256,
compteurs). Adaptateurs locaux formats ouverts seulement :
aucun réseau, aucun compte externe, aucune plateforme/cloud/
fournisseur contacté, rien publié, auto_publish=false.
1065 = dossier synchronisé local confiné opt-in. 1190 reste
a_creer sans casque réel (vérifié dans la matrice).
"""
import csv
import hashlib
import io
import json
import struct
import tempfile
import unittest
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]


def png_bytes(width=64, height=64):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x20\x40\xc0" * width
                   for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


class LotWave6Integrations2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yc-w6int2-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir(parents=True)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.n = 0
        created = self.write("yourcut.project_create", {
            "name": "Wave6 integrations2", "expected_revision": 0},
            project=False)
        self.project_id = created["project_id"]
        self.bundle = next(
            p for p in self.root.iterdir()
            if (p / "yourcut.json").is_file()
            and json.loads((p / "yourcut.json").read_text(
                encoding="utf-8")).get("project_id")
            == self.project_id)

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def revision(self, project_id=None):
        return self.call("yourcut.project_get", {
            "project_id": project_id or self.project_id})["revision"]

    def write(self, name, args, project=True, project_id=None):
        self.n += 1
        args = {"idempotency_key": f"w6int2-{self.n}", **args}
        if project:
            pid = project_id or self.project_id
            args = {"project_id": pid,
                    "expected_revision": self.revision(pid), **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(self.root)
        loop.approve(req, expected_hash=loop.pending(req)[
            "action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def doc(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))

    def import_png(self):
        src = Path(self.tmp.name) / "seed.png"
        src.write_bytes(png_bytes())
        dep = deposit(self.root, self.project_id, src, kind="image")
        result = self.write("yourcut.asset_import", {
            "asset_id": dep["asset_id"], "kind": "image",
            "sha256": dep["sha256"]})
        entry = next(a for a in self.doc()["assets"]
                     if a.get("sha256") == dep["sha256"]
                     or a["id"] == result.get("asset_id"))
        return dep, entry

    # -- 1304 voix ----------------------------------------------------
    def test_1304_voice_provider_package_json_csv(self):
        result = self.write("yourcut.media_organize", {
            "action": "voice_provider_package",
            "integration_id": "voix-locale", "direction": "export",
            "entries": [
                {"request_id": "req-1", "voice_id": "ff_siwis",
                 "language": "fr", "text": "Bonjour Quantum."},
                {"request_id": "req-2",
                 "provider_voice_label": "Voix externe déclarée",
                 "provider_label": "fournisseur-declare",
                 "language": "fr", "text": "Deuxième ligne."}]})
        self.assertEqual(result["matrix_id"], 1304)
        self.assertFalse(result["network_used"])
        self.assertFalse(result["external_provider_contacted"])
        self.assertFalse(result["synthesis_claimed"])
        self.assertEqual(result["exported"], ["req-1", "req-2"])
        self.assertEqual(result["voices_count"], 4)
        directory = (self.root / "integrations-wave6" / "voice"
                     / "voix-locale")
        manifest = json.loads((directory / "voices.json").read_text(
            encoding="utf-8"))
        self.assertEqual(
            hashlib.sha256((directory / "voices.json")
                           .read_bytes()).hexdigest(),
            result["manifest_sha256"])
        self.assertIn("ff_siwis",
                      [v["voice_id"] for v in manifest["voices"]])
        rows = list(csv.DictReader(io.StringIO(
            (directory / "requests.csv").read_text(
                encoding="utf-8"))))
        self.assertEqual(len(rows), 2)
        # Édition côté outil fournisseur, puis import mesuré.
        rows[0]["status"] = "done_externally"
        rows[0]["result_label"] = "voix-req-1.wav"
        with (directory / "requests.csv").open(
                "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        imported = self.write("yourcut.media_organize", {
            "action": "voice_provider_package",
            "integration_id": "voix-locale", "direction": "import"})
        self.assertEqual(imported["imported"], ["req-1"])
        by_id = {r["request_id"]: r for r in imported["requests"]}
        self.assertEqual(by_id["req-1"]["status"], "done_externally")
        self.assertTrue(by_id["req-1"]["declared_not_verified"])
        self.assertEqual(by_id["req-2"]["status"], "queued_local")
        # Secret refusé avant approbation.
        refused = self.call("yourcut.media_organize", {
            "project_id": self.project_id,
            "expected_revision": self.revision(),
            "idempotency_key": "w6int2-secret",
            "action": "voice_provider_package",
            "integration_id": "voix-locale",
            "entries": [{"request_id": "req-3",
                         "voice_id": "ff_siwis", "text": "x",
                         "api_key": "ne-doit-pas-passer"}]})
        self.assertEqual(refused["error"]["code"],
                         "invalid_argument", refused)
        self.assertNotIn("ne-doit-pas-passer", json.dumps(refused))

    # -- 1310 publication ---------------------------------------------
    def test_1310_publish_service_package_json_csv(self):
        result = self.write("yourcut.media_organize", {
            "action": "publish_service_package",
            "integration_id": "publication-locale",
            "direction": "export",
            "entries": [{"publication_id": "pub-1",
                         "title": "Short Quantum",
                         "platform_label": "plateforme-declaree",
                         "description": "Description",
                         "hashtags": ["#quantum"],
                         "schedule_at":
                             "2027-01-05T18:00:00+01:00"}]})
        self.assertEqual(result["matrix_id"], 1310)
        self.assertFalse(result["published"])
        self.assertFalse(result["platform_contacted"])
        directory = (self.root / "integrations-wave6" / "publish"
                     / "publication-locale")
        manifest = json.loads(
            (directory / "publications.json").read_text(
                encoding="utf-8"))
        self.assertEqual(manifest["publications"][0]["status"],
                         "awaiting_manual_upload")
        rows = list(csv.DictReader(io.StringIO(
            (directory / "publications.csv").read_text(
                encoding="utf-8"))))
        rows[0]["status"] = "published_externally"
        rows[0]["external_id"] = "ext-123"
        with (directory / "publications.csv").open(
                "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        imported = self.write("yourcut.media_organize", {
            "action": "publish_service_package",
            "integration_id": "publication-locale",
            "direction": "import"})
        self.assertEqual(imported["imported"], ["pub-1"])
        pub = imported["publications"][0]
        self.assertEqual(pub["external_id"], "ext-123")
        self.assertTrue(pub["declared_not_verified"])
        self.assertFalse(imported["published"])

    # -- 1015 automatisation ------------------------------------------
    def test_1015_publish_automation_file_planifiee(self):
        start = (datetime.now(timezone.utc)
                 + timedelta(days=1)).isoformat()
        result = self.write("yourcut.media_organize", {
            "action": "publish_automation",
            "integration_id": "auto-locale", "horizon_days": 7,
            "entries": [{"rule_id": "short-quotidien",
                         "title": "Short du jour",
                         "platform_label": "plateforme-declaree",
                         "cadence": "daily", "start_at": start}]})
        self.assertEqual(result["matrix_id"], 1015)
        self.assertFalse(result["auto_publish"])
        self.assertFalse(result["published"])
        self.assertGreaterEqual(result["queue_count"], 6)
        self.assertEqual(len(result["generated"]),
                         result["queue_count"])
        self.assertTrue(all(
            q["status"] == "awaiting_manual_upload"
            and q["auto_publish"] is False
            for q in result["queue"]))
        directory = (self.root / "integrations-wave6" / "automation"
                     / "auto-locale")
        rows = list(csv.DictReader(io.StringIO(
            (directory / "calendar.csv").read_text(
                encoding="utf-8"))))
        self.assertEqual(len(rows), result["queue_count"])
        again = self.write("yourcut.media_organize", {
            "action": "publish_automation",
            "integration_id": "auto-locale", "horizon_days": 7,
            "entries": [{"rule_id": "short-quotidien",
                         "title": "Short du jour",
                         "platform_label": "plateforme-declaree",
                         "cadence": "daily", "start_at": start}]})
        self.assertEqual(again["generated"], [])
        self.assertEqual(again["queue_count"],
                         result["queue_count"])

    # -- 1065 dossier synchronisé --------------------------------------
    def test_1065_cloud_folder_sync_optin_et_import(self):
        dep, entry = self.import_png()
        disabled = self.write("yourcut.media_organize", {
            "action": "cloud_folder_sync",
            "integration_id": "dossier-sync", "enabled": False})
        self.assertEqual(disabled["matrix_id"], 1065)
        self.assertFalse(disabled["enabled"])
        self.assertEqual(disabled["synced"], 0)
        self.assertFalse(
            (self.root / "cloud-sync" / "dossier-sync").exists())
        exported = self.write("yourcut.media_organize", {
            "action": "cloud_folder_sync",
            "integration_id": "dossier-sync", "enabled": True,
            "direction": "export"})
        self.assertTrue(exported["enabled"])
        self.assertFalse(exported["cloud_provider_contacted"])
        self.assertEqual(exported["synced"], 1)
        self.assertGreater(exported["total_bytes"], 0)
        directory = self.root / "cloud-sync" / "dossier-sync"
        manifest = json.loads((directory / "manifest.json")
                              .read_text(encoding="utf-8"))
        self.assertEqual(manifest["assets"][0]["sha256"],
                         dep["sha256"])
        stored = directory / "media" / manifest["assets"][0]["file"]
        self.assertEqual(
            hashlib.sha256(stored.read_bytes()).hexdigest(),
            dep["sha256"])
        self.assertTrue((directory / "assets.csv").is_file())
        # Import dans un second projet : média recopié, hash vérifié.
        created = self.write("yourcut.project_create", {
            "name": "Projet import cloud",
            "expected_revision": 0}, project=False)
        other_id = created["project_id"]
        imported = self.write("yourcut.media_organize", {
            "action": "cloud_folder_sync",
            "integration_id": "dossier-sync", "enabled": True,
            "direction": "import"}, project_id=other_id)
        self.assertEqual(len(imported["imported"]), 1, imported)
        self.assertEqual(imported["conflicts"], [])
        # Confinement : dossier synchronisé symlinké refusé.
        sentinel = Path(self.tmp.name) / "sentinelle-cloud"
        sentinel.mkdir()
        (sentinel / "intact.txt").write_text("INTACT\n",
                                             encoding="utf-8")
        (self.root / "cloud-sync" / "lien-cloud").symlink_to(
            sentinel)
        refused = self.call("yourcut.media_organize", {
            "project_id": self.project_id,
            "expected_revision": self.revision(),
            "idempotency_key": "w6int2-cloud-symlink",
            "action": "cloud_folder_sync",
            "integration_id": "lien-cloud", "enabled": True})
        self.assertEqual(refused["error"]["code"],
                         "invalid_argument", refused)
        self.assertEqual((sentinel / "intact.txt").read_text(
            encoding="utf-8"), "INTACT\n")

    # -- 1311-1314 re-preuve bornée ------------------------------------
    def test_1311_1312_1313_1314_syncs_locales_reprouvees(self):
        dep, entry = self.import_png()
        self.write("yourcut.comment_create", {
            "author_id": "mahmoudi", "kind": "task",
            "text": "Livrer le montage", "status": "a_faire",
            "fields": {"assignee": "mahmoudi"}})
        synced = self.write("yourcut.media_organize", {
            "action": "project_mgmt_sync",
            "project_mgmt_id": "gestion-w6"})
        self.assertGreaterEqual(synced["exported_tasks"], 1)
        self.assertFalse(synced.get("network_used", False))

        self.write("yourcut.collab_member_update", {
            "member_id": "mahmoudi", "action": "upsert",
            "role": "admin"})
        synced = self.write("yourcut.media_organize", {
            "action": "collab_sync", "collab_id": "equipe-w6"})
        self.assertGreaterEqual(synced["exported_members"], 1)

        synced = self.write("yourcut.media_organize", {
            "action": "dam_sync", "dam_id": "dam-w6"})
        manifest = json.loads(
            (self.root / ".yourcut-dam" / "dam-w6"
             / "dam-manifest.json").read_text(encoding="utf-8"))
        self.assertIn(entry["id"], manifest["assets"])

        synced = self.write("yourcut.media_organize", {
            "action": "production_sync",
            "production_id": "prod-w6"})
        remote = json.loads(
            (self.root / ".yourcut-production-sync" / "prod-w6"
             / "production.json").read_text(encoding="utf-8"))
        self.assertTrue(remote["entries"])

    # -- 1190 non promu -------------------------------------------------
    def test_1190_vr_non_promu_sans_casque(self):
        matrice = (REPO / "docs" / "catalogue"
                   / "MATRICE-1320.md").read_text(encoding="utf-8")
        row = next(line for line in matrice.splitlines()
                   if line.startswith("| 1190 |"))
        self.assertIn("| a_creer |", row)
        self.assertIn("headset_connected=false", row)


if __name__ == "__main__":
    unittest.main()
