"""Lot wave50 (2026-12-27) — moteur_separe 910/925/1005/1011/
1012/1013/1021/1022/1024/1145/1146, aucun nouvel outil.

910 et 1011 branchés par les outils existants
yourcut.thumbnail_generate / yourcut.render_batch_create,
prouvés par appels MCP réels approuvés + fichiers mesurés
(PNG miniature, 2 conversions batch aux dimensions demandées).
Les autres IDs : sonde réelle via
yourcut.system_capability_list existant, refus typés
engine_unavailable non promouvables quand le moteur séparé est
absent/non branché (C2PA, convertisseur script, faster-whisper
non provisionné, sandbox plugins, packagers DCP/IMF).
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_jobs_render_export import make_bundle

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
IDS = [910, 925, 1005, 1011, 1012, 1013, 1021, 1022, 1024,
       1145, 1146]
PROMOTABLES = {910, 1011}


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)["streams"][0]


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave50MoteurSepareTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self._mid = 0
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        self._mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._mid,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"], r["result"]["isError"]

    def approved_call(self, name, args):
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, err = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(err, payload)
        return payload

    def test_sonde_mcp_reelle_refus_types_non_promouvables(self):
        caps, err = self.call("yourcut.system_capability_list", {})
        self.assertFalse(err, caps)
        # Aucun nouvel outil : total inchangé, wave44 préservé.
        self.assertEqual(caps["tools_wired"], 169)
        self.assertEqual(
            [r["id"] for r in caps["moteur_separe_wave44"]],
            [647, 648, 653, 663, 686, 736, 737, 757, 758, 759,
             762])
        rows = caps["moteur_separe_wave50"]
        self.assertEqual([r["id"] for r in rows], IDS)
        for row in rows:
            self.assertEqual(row["statut_matrice"],
                             "moteur_separe", row)
            if row["id"] not in PROMOTABLES:
                self.assertFalse(row["promotable"], row)
            if not row["moteur_present"]:
                self.assertFalse(row["branche"], row)
                self.assertFalse(row["promotable"], row)
                self.assertEqual(row["refus"]["code"],
                                 "engine_unavailable", row)
                self.assertTrue(row["refus"]["raison_fr"], row)
        print("Wave50 sonde:", {
            r["id"]: (r["moteur_present"], r["branche"],
                      r["promotable"]) for r in rows})

    def test_910_miniature_appel_mcp_reel_fichier_mesure(self):
        done = self.approved_call("yourcut.thumbnail_generate", {
            "project_id": "yc_demo", "asset_id": "asset_1",
            "at_ms": 500, "width": 180, "format": "png",
            "expected_revision": 3,
            "idempotency_key": "wave50-910"})
        artifact = done["artifact"]
        path = self.bundle / "exports" / (
            artifact["artifact_id"] + ".png")
        self.assertTrue(path.is_file(), done)
        data = path.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG"), path)
        self.assertEqual(
            "sha256:" + hashlib.sha256(data).hexdigest(),
            artifact["sha256"])
        stream = _probe(path)
        self.assertEqual(stream["codec_name"], "png")
        self.assertEqual(stream["width"], 180)
        print("Wave50 910 miniature:", path.name, len(data),
              stream)

    def test_1011_conversions_batch_appel_mcp_reel_fichiers(self):
        items = [
            {"preset_id": "yourcut-apercu-rapide",
             "width": 180, "height": 320,
             "fps_num": 30, "fps_den": 1},
            {"preset_id": "yourcut-shorts",
             "width": 90, "height": 160,
             "fps_num": 30, "fps_den": 1},
        ]
        done = self.approved_call("yourcut.render_batch_create", {
            "project_id": "yc_demo", "items": items,
            "expected_revision": 3,
            "idempotency_key": "wave50-1011"})
        self.assertEqual(done["total"], 2, done)
        sizes = []
        for job in done["jobs"]:
            deadline = time.time() + 120
            while True:
                status, err = self.call(
                    "yourcut.job_status",
                    {"job_id": job["job_id"]})
                self.assertFalse(err, status)
                if status["status"] in ("succeeded", "failed",
                                         "cancelled"):
                    break
                self.assertLess(time.time(), deadline, status)
                time.sleep(0.1)
            self.assertEqual(status["status"], "succeeded", status)
            result = status["result"]
            path = self.bundle / "exports" / (
                result["artifact"]["render_id"] + ".mp4")
            self.assertTrue(path.is_file(), result)
            self.assertGreater(path.stat().st_size, 0)
            stream = _probe(path)
            sizes.append((stream["width"], stream["height"]))
            print("Wave50 1011 conversion:",
                  result["preset_id"], path.name,
                  path.stat().st_size, stream)
        self.assertEqual(sizes, [(180, 320), (90, 160)])


if __name__ == "__main__":
    unittest.main()
