"""Lot wave2-y03 (2026-12-27) — moteur_separe/materiel_cloud_licence
IDs >= 900, fallback local réel, aucun cloud/compte/matériel.

Promus (fallback exécuté/mesuré via MCP existant) : 924, 925, 933,
952, 953, 967, 970, 971, 974, 977, 994, 999, 1005, 1012, 1013,
1021, 1022, 1024, 1053, 1306, 1309, 1319.
Bloqués honnêtes (refus typé, jamais inventés) : 930, 1015, 1057,
1065, 1145, 1146, 1162, 1163, 1164, 1167, 1291, 1293, 1300, 1303,
1307, 1308. Aucun nouvel outil MCP.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
PROMUS = {924, 925, 933, 952, 953, 967, 970, 971, 974, 977, 994,
          999, 1005, 1012, 1013, 1021, 1022, 1024, 1053, 1306,
          1309, 1319}
BLOQUES = {930, 1015, 1057, 1065, 1145, 1146, 1162, 1163, 1164,
           1167, 1291, 1293, 1300, 1303, 1307, 1308}
WORDS = [{"word": "Bonjour", "start_ms": 0, "end_ms": 500},
         {"word": "euh", "start_ms": 600, "end_ms": 900},
         {"word": "merci", "start_ms": 1000, "end_ms": 1400}]


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave2Y03Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-y03-")
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
             "color=c=blue:size=320x180:rate=10:duration=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=44100:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest",
             str(bundle / "media" / "rush.mp4")],
            check=True, capture_output=True, timeout=120)
        sha = hashlib.sha256(
            (bundle / "media" / "rush.mp4").read_bytes()).hexdigest()
        doc = {"format": "yourcut.project", "schema_version": 1,
               "project_id": "yc_demo", "name": "Démo y03",
               "revision": 3,
               "settings": {"width": 320, "height": 180,
                            "fps": {"num": 10, "den": 1}},
               "assets": [
                   {"id": "asset_rush", "kind": "video",
                    "paths": ["media/rush.mp4"], "sha256": sha},
                   {"id": "asset_music", "kind": "audio",
                    "paths": ["media/rush.mp4"], "sha256": sha,
                    "licence": "local-generated",
                    "licence_policy": {
                        "commercial_allowed": True,
                        "derivative_allowed": True,
                        "territories": ["WORLDWIDE"],
                        "purposes": ["publication"]}}],
               "timelines": [{"id": "tl_1", "name": "Principal",
                              "clips": []}],
               "history": {"head": None, "operations": [
                   {"op": "clip.add", "revision": 2},
                   {"op": "text.add", "revision": 3}]}}
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.bundle = bundle
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.n = 0

    def call(self, name, args=None):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def revision(self):
        return json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))["revision"]

    def write(self, name, args):
        self.n += 1
        args = {**args, "project_id": "yc_demo",
                "expected_revision": self.revision(),
                "idempotency_key": f"y03-{self.n}"}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args, "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def test_y03_fallbacks_mesures_et_bloques(self):
        # Équipe/présence/lien locaux d'abord (970/952/967).
        self.write("yourcut.collab_member_update", {
            "member_id": "m1", "action": "upsert", "role": "editor",
            "display_name": "Local"})
        members = self.call("yourcut.collab_member_list",
                            {"project_id": "yc_demo"})
        self.assertEqual(members["total"], 1)
        share = self.write("yourcut.share_link_create",
                           {"role": "viewer", "label": "preview"})
        self.assertIsNone(share["public_url"])  # local, honnête
        links = self.call("yourcut.share_link_list",
                          {"project_id": "yc_demo"})
        self.assertEqual(links["total"], 1)

        caps = self.call("yourcut.system_capability_list", {
            "include_local_fallbacks": True,
            "project_id": "yc_demo"})
        self.assertNotIn("error", caps, caps)
        rows = {r["id"]: r for r in caps["local_fallbacks"]}
        self.assertTrue(PROMUS <= set(rows), sorted(rows))
        self.assertTrue(BLOQUES <= set(rows), sorted(rows))
        for fid in PROMUS:
            self.assertTrue(rows[fid]["promotable"], rows[fid])
            self.assertTrue(rows[fid]["fallback_executed"],
                            rows[fid])
        for fid in BLOQUES:
            self.assertFalse(rows[fid]["promotable"], rows[fid])
            self.assertIn("refus", rows[fid], rows[fid])
        # Mesures réelles, pas des constantes.
        self.assertGreater(rows[971]["mesure"]["frames"], 0)
        self.assertGreater(rows[971]["mesure"]["elapsed_ms"], 0)
        self.assertGreater(rows[974]["mesure"]["frames"], 0)
        self.assertIsNone(rows[994]["mesure"]["vram_bytes"])
        self.assertGreater(rows[994]["mesure"]["ram_total_bytes"], 0)
        self.assertGreater(rows[977]["mesure"]["budget_bytes"], 0)
        self.assertEqual(rows[999]["mesure"]["chunks_done"],
                         rows[999]["mesure"]["chunks_total"])
        self.assertGreaterEqual(rows[1053]["mesure"]["logical_screens"],
                                1)
        self.assertFalse(rows[925]["mesure"]["signed"])
        self.assertEqual(len(rows[925]["mesure"]["sha256"]), 64)
        self.assertEqual(rows[952]["mesure"]["members"], 1)
        self.assertEqual(rows[953]["mesure"]["operations"], 2)
        self.assertEqual(rows[967]["mesure"]["active_links"], 1)
        self.assertGreater(rows[1306]["mesure"]["local_tracks"], 0)
        self.assertGreaterEqual(rows[1319]["mesure"]["items"], 0)

    def test_y03_droits_compte_stock_marketplace(self):
        proof = self.call("yourcut.asset_proof_get", {
            "project_id": "yc_demo", "asset_id": "asset_music",
            "rights_check": {"purpose": "publication",
                             "commercial": True}})
        self.assertNotIn("error", proof, proof)
        self.assertTrue(proof["usage_rights"]["allowed"], proof)
        accounts = self.call("yourcut.integration_account_list")
        self.assertTrue(
            accounts["accounts"][0]["local_without_account"])
        stock = self.call("yourcut.stock_search", {
            "query": "calme", "kind": "music", "limit": 5})
        self.assertNotIn("error", stock, stock)
        self.assertEqual(stock["source"], "local_library")
        self.assertGreater(stock["total"], 0)
        market = self.call("yourcut.marketplace_item_list",
                           {"limit": 5})
        self.assertNotIn("error", market, market)
        self.assertIn("total", market)

    def test_y03_scripts_js_json_convertis_executes(self):
        js = self.write("yourcut.automation_workflow_validate", {
            "name": "recette-js", "kind": "recipe",
            "script_language": "js",
            "script_text": "snapshot();\nprobe();", "execute": True})
        self.assertTrue(js["valid"], js)
        self.assertEqual(js["converted_steps"], 2)
        self.assertTrue(js["execution"]["executed"], js)
        bad = self.call("yourcut.automation_workflow_validate", {
            "project_id": "yc_demo",
            "expected_revision": self.revision(),
            "idempotency_key": "y03-bad-js", "name": "x",
            "kind": "recipe", "script_language": "js",
            "script_text": "require('fs').rmSync('/');"})
        self.assertIn("error", bad, bad)
        ext = self.write("yourcut.automation_workflow_validate", {
            "name": "recette-json", "kind": "recipe",
            "script_language": "json",
            "script_text": json.dumps(
                {"steps": [{"action": "snapshot"}]})})
        self.assertTrue(ext["valid"], ext)
        self.assertEqual(ext["converted_steps"], 1)

    def test_y03_plugins_declaratifs_valides_binaire_refuse(self):
        ok = self.call("yourcut.plugin_list", {"manifest": {
            "id": "mon-plugin", "name": "Mon plugin",
            "version": "1.0.0", "origin": "custom",
            "licence": "YourCut", "kind": "declarative",
            "capabilities": ["preset"]}})
        self.assertNotIn("error", ok, ok)
        self.assertTrue(ok["manifest_validation"]["valid"], ok)
        self.assertFalse(ok["manifest_validation"]["executed"], ok)
        third = self.call("yourcut.plugin_list", {"manifest": {
            "id": "tiers", "name": "Tiers", "version": "2.0.0",
            "origin": "third_party", "licence": "MIT",
            "kind": "declarative", "capabilities": ["template"]}})
        self.assertTrue(third["manifest_validation"]["valid"], third)
        binary = self.call("yourcut.plugin_list", {"manifest": {
            "id": "bin", "name": "Bin", "version": "1.0.0",
            "origin": "third_party", "licence": "MIT",
            "kind": "binary", "capabilities": ["preset"]}})
        self.assertFalse(binary["manifest_validation"]["valid"],
                         binary)

    def test_y03_sous_titres_transcription_mots_locaux(self):
        hes = self.write("yourcut.captions_generate", {
            "asset_id": "asset_rush", "mode": "hesitations",
            "words": WORDS})
        self.assertIn("hesitations", hes)
        edit = self.write("yourcut.captions_generate", {
            "asset_id": "asset_rush", "mode": "transcript_edit",
            "words": WORDS, "remove_hesitations": True})
        self.assertIn(1, edit["removed_word_indexes"])


if __name__ == "__main__":
    unittest.main()
