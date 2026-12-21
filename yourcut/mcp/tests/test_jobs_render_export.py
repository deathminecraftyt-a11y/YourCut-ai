"""Jobs persistants + rendu/export branchés, bout en bout local.

Lancer : python3 -m unittest yourcut.mcp.tests.test_jobs_render_export -v

Le test e2e génère un vrai média (FFmpeg lavfi), un vrai bundle,
passe par le serveur MCP en processus, simule l'approbation humaine
hors MCP via ``ApprovalInbox`` (le canal de la CLI ``approve``),
rend la vidéo, vérifie QA loudness/débit, avant/après, export
OTIO/SRT, puis redémarre le serveur et relit le job depuis le store.
Aucun réseau, aucun déploiement MCP.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.jobs import JobError, JobManager
from yourcut.mcp.jobs_render import recommended_crf
from yourcut.mcp.server import McpServer

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def wait_terminal(manager, job_id, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = manager.status(job_id)
        if status["status"] in ("succeeded", "failed", "cancelled"):
            return status
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} non terminé")


class JobStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name) / ".yourcut-mcp" / "jobs.json"

    def test_persistent_store_reload_and_idempotency(self):
        manager = JobManager(max_workers=1, store_path=self.store)
        manager.register("echo", lambda ctx, p: {"value": p["value"]})
        job = manager.start("echo", {"value": 7}, idempotency_key="k1")
        done = wait_terminal(manager, job["job_id"])
        self.assertEqual(done["status"], "succeeded")
        manager.close()
        self.assertTrue(self.store.is_file())
        # La clé brute n'est jamais persistée, seul son hash.
        self.assertNotIn('"k1"', self.store.read_text(encoding="utf-8"))

        reloaded = JobManager(max_workers=1, store_path=self.store)
        self.addCleanup(reloaded.close)
        reloaded.register("echo", lambda ctx, p: {"value": p["value"]})
        status = reloaded.status(job["job_id"])
        self.assertEqual(status["status"], "succeeded")
        self.assertEqual(status["result"], {"value": 7})
        replay = reloaded.start("echo", {"value": 7},
                                idempotency_key="k1")
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["job_id"], job["job_id"])
        with self.assertRaises(JobError) as ctx:
            reloaded.start("echo", {"value": 8}, idempotency_key="k1")
        self.assertEqual(ctx.exception.code, "idempotency_conflict")
        listing = reloaded.list()
        self.assertTrue(listing["persistent_store"])
        self.assertIsNone(listing["store_warning_fr"])

    def test_interrupted_job_never_silently_rerun(self):
        self.store.parent.mkdir(parents=True)
        self.store.write_text(json.dumps({
            "schema": "yourcut.jobs/v1",
            "jobs": [{
                "job_id": "job_" + "a" * 24, "kind": "render",
                "params": {"project_id": "yc_x"}, "request_hash": "sha256:x",
                "key_hash": "b" * 64, "status": "running",
                "progress": 0.5, "message_fr": "En cours.",
                "result": None, "error": None,
                "created_at": "2026-12-21T00:00:00+00:00",
                "started_at": "2026-12-21T00:00:01+00:00",
                "finished_at": None, "cancel_requested": False,
                "approval_ref": "req_x",
            }],
        }), encoding="utf-8")
        manager = JobManager(store_path=self.store)
        self.addCleanup(manager.close)
        status = manager.status("job_" + "a" * 24)
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["error"]["code"], "job_interrupted")
        self.assertIsNone(status["result"])

    def test_corrupt_store_quarantined_not_erased(self):
        self.store.parent.mkdir(parents=True)
        self.store.write_text("{pas du json", encoding="utf-8")
        manager = JobManager(store_path=self.store)
        self.addCleanup(manager.close)
        self.assertIsNotNone(manager.store_warning_fr)
        quarantined = list(self.store.parent.glob("jobs.json.corrupt-*"))
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(manager.list()["total"], 0)

    def test_enhanced_kind_only_via_start_approved(self):
        manager = JobManager(max_workers=1, store_path=self.store)
        self.addCleanup(manager.close)
        manager.register("render", lambda ctx, p: {"ok": True},
                         approval_level="enhanced")
        with self.assertRaises(JobError) as ctx:
            manager.start("render", {}, idempotency_key="direct")
        self.assertEqual(ctx.exception.code, "plan_approval_required")
        job = manager.start_approved("render", {},
                                     idempotency_key="approved",
                                     approval_ref="req_123")
        done = wait_terminal(manager, job["job_id"])
        self.assertEqual(done["status"], "succeeded")
        self.assertEqual(done["approval_ref"], "req_123")


class RecommendedCrfTest(unittest.TestCase):
    def test_table(self):
        self.assertEqual(
            recommended_crf("yourcut-shorts", 1080, 1920, Fraction(30))[0],
            18)
        self.assertEqual(
            recommended_crf("yourcut-youtube-1080p", 1920, 1080,
                            Fraction(30))[0], 18)
        self.assertEqual(
            recommended_crf("yourcut-youtube-4k", 3840, 2160,
                            Fraction(30))[0], 20)
        self.assertEqual(
            recommended_crf("yourcut-apercu-rapide", 960, 540,
                            Fraction(30))[0], 23)
        crf, rationale = recommended_crf(
            "yourcut-master-prores", 1920, 1080, Fraction(30))
        self.assertIsNone(crf)
        self.assertIn("pas de CRF", rationale)


def make_bundle(root: Path) -> Path:
    bundle = root / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=180x320:rate=30:duration=2",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo rendu", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 180, "height": 320,
                     "fps": {"num": 30, "den": 1},
                     "color": {"working": "rec709", "output": "rec709"},
                     "language": "fr",
                     "export_preset": "yourcut-shorts"},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video", "sha256": sha,
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [
                           {"id": "clip_1", "track": "V1",
                            "asset": "asset_1", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": 2 * TICKS, "speed": 1,
                            "effects": [], "gain_db": 0}]}],
        "effects": [],
        "captions": [{"id": "cap_1", "language": "fr", "cues": [
            {"id": "cue_1", "start_ticks": int(0.2 * TICKS),
             "end_ticks": int(1.0 * TICKS), "text": "Bonjour YourCut"},
            {"id": "cue_2", "start_ticks": int(1.1 * TICKS),
             "end_ticks": int(1.9 * TICKS),
             "text": "QA loudness et débit"}]}],
        "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class RenderExportE2ETest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = make_bundle(self.root)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "capabilities": {},
                       "clientInfo": {"name": "test-e2e",
                                      "version": "0"}}})

    def call(self, name, args, server=None):
        self._mid += 1
        response = (server or self.server).handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_call(self, name, args):
        payload, is_error = self.call(name, args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"], "approval_required")
        request_id = payload["error"]["approval_request_id"]
        # Approbation humaine hors MCP (canal CLI approve), jamais
        # un paramètre de l'outil.
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def test_render_export_restart_end_to_end(self):
        # job_start direct sur kind render : refus, pas de contournement.
        payload, is_error = self.call("yourcut.job_start", {
            "kind": "render",
            "params": {"project_id": "yc_demo",
                       "preset_id": "yourcut-shorts",
                       "expected_revision": 3},
            "idempotency_key": "direct"})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "plan_approval_required")

        started = self.approved_call("yourcut.render_create", {
            "project_id": "yc_demo", "preset_id": "yourcut-shorts",
            "width": 180, "height": 320, "expected_revision": 3,
            "idempotency_key": "render-e2e"})
        job_id = started["job_id"]
        deadline = time.time() + 120
        while time.time() < deadline:
            payload, is_error = self.call(
                "yourcut.job_status", {"job_id": job_id})
            self.assertFalse(is_error, payload)
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(payload["status"], "succeeded", payload)
        self.assertEqual(payload["progress"], 1.0)
        result = payload["result"]
        # Aucun chemin local ne fuit dans le résultat public.
        self.assertNotIn(str(self.root), json.dumps(result))
        artifact = result["artifact"]
        exported = (self.bundle / "exports"
                    / f"{artifact['render_id']}.mp4")
        self.assertTrue(exported.is_file())
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                exported.read_bytes()).hexdigest(),
            artifact["sha256"])
        self.assertEqual(result["crf_used"],
                         result["crf_recommended"])
        qa = result["qa"]
        self.assertIn(qa["status"], ("pass", "warn"))
        self.assertAlmostEqual(qa["loudness"]["integrated_lufs"],
                               -14.0, delta=1.5)
        self.assertTrue(qa["bitrate"]["within_cap"], qa["bitrate"])
        self.assertGreater(qa["bitrate"]["overall_kbps"], 0)
        self.assertEqual(qa["probe"]["video_codec"], "h264")
        self.assertEqual(qa["probe"]["audio_codec"], "aac")
        # Aperçu avant/après + sidecar sous-titres incrustés.
        self.assertIsNotNone(result["before_after"])
        self.assertGreaterEqual(
            result["before_after"]["pair_count"], 1)
        self.assertTrue(result["captions_sidecar"]["burned_in"])
        self.assertTrue(result["unverified"])

        # Export OTIO + SRT, même approbation renforcée.
        for fmt in ("otio", "srt"):
            exported_result = self.approved_call(
                "yourcut.export_interchange", {
                    "project_id": "yc_demo", "format": fmt,
                    "expected_revision": 3,
                    "idempotency_key": f"export-{fmt}"})
            self.assertEqual(exported_result["format"], fmt)
            self.assertIn("loss_report", exported_result)
            artifact_id = exported_result["artifact"]["artifact_id"]
            self.assertTrue(
                (self.bundle / "exports"
                 / f"{artifact_id}.{fmt}").is_file())

        # Redémarrage serveur : job relu du store, QA relue du bundle.
        self.server.close()
        restarted = McpServer(self.root, ["quantum:yourcut:read"])
        self.addCleanup(restarted.close)
        restarted.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "capabilities": {},
                       "clientInfo": {"name": "test-e2e",
                                      "version": "0"}}})
        payload, is_error = self.call(
            "yourcut.job_status", {"job_id": job_id}, server=restarted)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["status"], "succeeded")
        self.assertEqual(payload["result"]["artifact"]["sha256"],
                         artifact["sha256"])
        payload, is_error = self.call(
            "yourcut.qa_report",
            {"project_id": "yc_demo",
             "render_id": artifact["render_id"]}, server=restarted)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["source"], "stored")
        self.assertIn("loudness", payload["report"])
        self.assertIn("bitrate", payload["report"])

    def test_render_revision_conflict_fails_without_artifact(self):
        started = self.approved_call("yourcut.render_create", {
            "project_id": "yc_demo", "preset_id": "yourcut-shorts",
            "width": 180, "height": 320, "expected_revision": 99,
            "idempotency_key": "render-conflit"})
        deadline = time.time() + 60
        while time.time() < deadline:
            payload, _ = self.call(
                "yourcut.job_status", {"job_id": started["job_id"]})
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(payload["status"], "failed", payload)
        self.assertEqual(payload["error"]["code"], "revision_conflict")
        self.assertIsNone(payload["result"])
        exports = self.bundle / "exports"
        mp4s = list(exports.glob("*.mp4")) if exports.exists() else []
        self.assertEqual(mp4s, [])


if __name__ == "__main__":
    unittest.main()
