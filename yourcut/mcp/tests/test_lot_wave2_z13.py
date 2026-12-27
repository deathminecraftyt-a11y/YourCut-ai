"""Lot wave2-z13 (2026-12-27) — fallback local réel, sans compte,
sans cloud, sans réseau, IDs 543, 720, 728, 930, 1015, 1065,
1303, 1307, 1308. Aucun nouvel outil MCP (167).

- 543/720 bibliothèque musicale : library_list section=music
  (catalogue local synthétisé + audios du projet) et
  stock_search kind=music, import local mesuré (sha256).
- 728 partage de templates : custom_template share_export écrit
  un fichier de partage local confiné (sha256/bytes mesurés),
  share_import le relit et crée le template partagé.
- 930 analyse des performances : publish_list analysis=local
  agrège le journal local (statuts/plateformes/paquets) ;
  métriques plateforme = null, jamais inventées, aucun réseau.
- 1015 automatisation des publications : automation_trigger /
  recurring acceptent yourcut.publish_create (paquet local,
  approbation requise, published=false dit honnêtement).
- 1065 stockage cloud facultatif : préférence
  cloud_storage_enabled=false par défaut, workspace_get
  section=storage mesure le stockage local, cloud non connecté
  dit tel quel, aucun envoi.
- 1303 générateurs IA : integration_account_list
  provider_check=ai_generation inventorie les générateurs
  locaux déterministes, externe non connecté.
- 1307/1308 banques vidéo/image : stock_search
  source=local_library cherche les médias déjà sur l'appareil
  (assets des projets), aucun réseau, droits non revendiqués.

Limites honnêtes : harnais local, aucun test tablette ; le
fallback local ne remplace ni un compte plateforme, ni un
cloud, ni une banque distante — il dit ce qu'il fait.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    assets = []
    for aid, kind, name, ext in (
            ("asset_vid", "video", "ocean sunset clip", "mp4"),
            ("asset_img", "image", "ocean sunset photo", "png"),
            ("asset_aud", "audio", "ocean waves music", "wav")):
        data = (name.encode() * 64)
        (bundle / "media" / f"{aid}.{ext}").write_bytes(data)
        assets.append({"id": aid, "kind": kind, "name": name,
                       "sha256": hashlib.sha256(data).hexdigest(),
                       "paths": [f"media/{aid}.{ext}"]})
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2 Z13",
        "revision": 1,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test-z13",
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr",
                     "export_preset": "default"},
        "documents": [], "assets": assets,
        "timelines": [{"id": "tl_01", "name": "Principale",
                       "sequence_id": "seq1", "clips": []}],
        "effects": [], "captions": [], "ai_generations": [],
        "extensions": {},
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl",
                    "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class _Mcp:
    def __init__(self, root):
        self.root = Path(root)
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0
        self.n = 0

    def call(self, name, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def ok(self, name, args):
        payload, err = self.call(name, args)
        assert not err, payload
        return payload

    def revision(self):
        return self.ok("yourcut.project_get",
                       {"project_id": "yc_demo"})["revision"]

    def approved(self, name, args, project=True):
        self.n += 1
        base = {"idempotency_key": f"z13-{self.n}"}
        if project:
            base.update({"project_id": "yc_demo",
                         "expected_revision": self.revision()})
        args = {**base, **args}
        payload, err = self.call(name, args)
        assert err, payload
        assert payload["error"]["code"] == "approval_required", \
            payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        return self.ok(name, {**args, "approval_request_id": req})

    def close(self):
        self.srv.close()


class LotWave2Z13Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.bundle = _bundle(self.root)
        self.mcp = _Mcp(self.root)

    def tearDown(self):
        self.mcp.close()
        self.tmp.cleanup()

    def test_543_720_bibliotheque_musicale_locale(self):
        lib = self.mcp.ok("yourcut.library_list", {
            "section": "music", "project_id": "yc_demo"})
        self.assertFalse(lib["network_used"], lib)
        self.assertFalse(lib["account_required"], lib)
        ids = [e["id"] for e in lib["music"]]
        self.assertIn("mus_pad_calme", ids, lib)
        self.assertTrue(all(
            e["licence"] == "local-generated"
            for e in lib["music"] if e["source"] == "local_library"),
            lib)
        self.assertIn("asset_aud",
                      [a["asset_id"] for a in lib["project_audio"]],
                      lib)
        found = self.mcp.ok("yourcut.stock_search", {
            "query": "calme", "kind": "music"})
        self.assertEqual(found["source"], "local_library", found)
        self.assertGreaterEqual(found["total"], 1, found)
        imported = self.mcp.approved("yourcut.stock_import_create", {
            "source": "local_library", "source_id": "mus_pad_calme",
            "kind": "audio"})
        self.assertEqual(imported["licence"], "local-generated",
                         imported)
        self.assertRegex(imported["sha256"], r"^[0-9a-f]{64}$")
        self.assertGreater(imported["duration_s"], 0, imported)

    def test_728_partage_template_fichier_local(self):
        created = self.mcp.approved(
            "yourcut.template_montage_create", {
                "custom_template": {
                    "action": "create", "template_id": "z13-tpl",
                    "name": "Titre partagé Z13", "mode": "montage",
                    "text": "Bonjour {nom}"}}, project=False)
        self.assertEqual(created["template"]["id"], "z13-tpl",
                         created)
        shared = self.mcp.approved(
            "yourcut.template_montage_create", {
                "custom_template": {
                    "action": "share_export",
                    "template_id": "z13-tpl"}}, project=False)
        share = shared["share"]
        self.assertFalse(share["network_used"], share)
        self.assertFalse(share["published"], share)
        self.assertRegex(share["sha256"], r"^[0-9a-f]{64}$")
        self.assertGreater(share["bytes"], 0, share)
        # Mesure : le fichier confiné existe et son hash correspond.
        files = list(Path(self.root).rglob(
            f"*{share['share_id']}*"))
        self.assertTrue(files, share)
        data = files[0].read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         share["sha256"])
        self.assertEqual(len(data), share["bytes"])
        imported = self.mcp.approved(
            "yourcut.template_montage_create", {
                "custom_template": {
                    "action": "share_import",
                    "share_id": share["share_id"],
                    "template_id": "z13-tpl-importe"}},
            project=False)
        self.assertEqual(imported["template"]["id"],
                         "z13-tpl-importe", imported)
        self.assertEqual(imported["template"]["name"],
                         "Titre partagé Z13", imported)
        listed = self.mcp.ok("yourcut.template_unified_list", {})
        self.assertIn("z13-tpl-importe",
                      [t["id"] for t in listed["templates"]],
                      listed)

    def test_930_analyse_performances_locale_honnete(self):
        payload = self.mcp.ok("yourcut.publish_list", {
            "project_id": "yc_demo", "analysis": "local"})
        analysis = payload["analysis"]
        self.assertFalse(analysis["network_used"], analysis)
        self.assertFalse(analysis["platform_metrics_available"],
                         analysis)
        self.assertIsNone(analysis["platform_metrics"], analysis)
        self.assertEqual(analysis["total_publications"],
                         payload["total"], analysis)
        self.assertIn("by_status", analysis)
        self.assertIn("by_platform", analysis)
        self.assertGreaterEqual(
            analysis["local_packages_prepared"], 0, analysis)

    def test_1015_automatisation_publication_locale(self):
        trigger = self.mcp.approved(
            "yourcut.automation_trigger_create", {
                "event": "export_done",
                "action": "yourcut.publish_create",
                "conditions": {"platform": "youtube"},
                "sample_event": {"type": "export_done",
                                 "platform": "youtube"}})
        self.assertTrue(trigger["sample_matched"], trigger)
        self.assertTrue(trigger["approval_required_before_run"],
                        trigger)
        self.assertFalse(trigger["network_used"], trigger)
        self.assertFalse(trigger["published"], trigger)
        recurring = self.mcp.approved(
            "yourcut.automation_recurring_create", {
                "name": "Paquet local hebdo Z13",
                "action": "yourcut.publish_create",
                "interval_s": 604800})
        self.assertEqual(len(recurring["next_runs"]), 3, recurring)
        self.assertFalse(recurring["published"], recurring)
        log = self.mcp.ok("yourcut.automation_log_list", {
            "project_id": "yc_demo"})
        self.assertGreaterEqual(log["summary"]["total"], 2, log)

    def test_1065_stockage_cloud_facultatif_local(self):
        storage = self.mcp.ok("yourcut.workspace_get",
                              {"section": "storage"})
        info = storage["storage"]
        self.assertFalse(info["cloud_storage_enabled"], info)
        self.assertFalse(info["cloud_connected"], info)
        self.assertFalse(info["network_used"], info)
        self.assertGreater(info["local_bytes"], 0, info)
        self.assertGreaterEqual(info["local_projects"], 1, info)
        self.mcp.approved("yourcut.workspace_set", {
            "action": "preferences_update",
            "preferences": {"cloud_storage_enabled": True}},
            project=False)
        storage = self.mcp.ok("yourcut.workspace_get",
                              {"section": "storage"})
        info = storage["storage"]
        # Option activée ≠ cloud branché : dit honnêtement.
        self.assertTrue(info["cloud_storage_enabled"], info)
        self.assertFalse(info["cloud_connected"], info)
        self.assertFalse(info["network_used"], info)

    def test_1303_generateurs_ia_locaux(self):
        payload = self.mcp.ok("yourcut.integration_account_list", {
            "provider_check": "ai_generation"})
        check = payload["provider_check"]
        self.assertFalse(check["external_provider_connected"],
                         check)
        self.assertFalse(check["external_call_made"], check)
        self.assertGreaterEqual(
            len(check["local_generators"]), 5, check)
        self.assertTrue(all(
            g["cloud"] is False for g in check["local_generators"]),
            check)

    def test_1307_1308_banques_video_image_locales(self):
        for kind, asset_id in (("video", "asset_vid"),
                               ("image", "asset_img")):
            found = self.mcp.ok("yourcut.stock_search", {
                "query": "ocean", "kind": kind,
                "source": "local_library"})
            self.assertEqual(found["source"], "local_library",
                             found)
            self.assertFalse(found["network_used"], found)
            self.assertIn(asset_id,
                          [r["source_id"]
                           for r in found["results"]], found)
            entry = next(r for r in found["results"]
                         if r["source_id"] == asset_id)
            self.assertGreater(entry["bytes"], 0, entry)
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            # Droits non revendiqués pour un média de l'appareil.
            self.assertIn("droits", entry["licence_detail_fr"],
                          entry)


if __name__ == "__main__":
    unittest.main()
