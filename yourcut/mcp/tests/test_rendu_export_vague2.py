"""Vague 2 agent 7 — rendu/export : presets utilisateur rendables,
batch avec rollback, interchange applicable, voix sans Kokoro.

Lancer : python3 -m unittest yourcut.mcp.tests.test_rendu_export_vague2 -v
Médias réels FFmpeg, serveur MCP en processus, approbation hors MCP
simulée par ApprovalInbox (comme test_jobs_render_export).
"""
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.registry_tools import (
    CanonicalToolError, CanonicalTools, execute_write,
    validate_write_params)
from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_jobs_render_export import make_bundle

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class RenduExportVague2Test(unittest.TestCase):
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
                       "clientInfo": {"name": "test-vague2",
                                      "version": "0"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_call(self, name, args):
        payload, is_error = self.call(name, args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def wait_job(self, job_id, timeout=120):
        deadline = time.time() + timeout
        while time.time() < deadline:
            payload, is_error = self.call(
                "yourcut.job_status", {"job_id": job_id})
            self.assertFalse(is_error, payload)
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                return payload
            time.sleep(0.1)
        self.fail(f"job {job_id} non terminé")

    def create_user_preset(self):
        params = validate_write_params("preset_create", self.root, {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "preset-v2",
            "preset_id": "user-vertical-petit",
            "name": "Vertical petit",
            "base_preset_id": "yourcut-shorts",
            "width": 180, "height": 320,
            "video_bitrate_mbps": 2.0})
        return execute_write("preset_create", self.root, params)

    # -- presets utilisateur -------------------------------------------

    def test_preset_utilisateur_rendu_reel(self):
        created = self.create_user_preset()
        self.assertIn("render_create", created["note_fr"])
        started = self.approved_call("yourcut.render_create", {
            "project_id": "yc_demo",
            "preset_id": "user-vertical-petit",
            "expected_revision": 3,
            "idempotency_key": "render-user-preset"})
        done = self.wait_job(started["job_id"])
        self.assertEqual(done["status"], "succeeded", done)
        result = done["result"]
        self.assertEqual(result["preset_id"], "user-vertical-petit")
        exported = (self.bundle / "exports"
                    / f"{result['artifact']['render_id']}.mp4")
        self.assertTrue(exported.is_file())
        self.assertGreater(exported.stat().st_size, 0)
        self.assertEqual(result["qa"]["probe"]["width"], 180)
        self.assertEqual(result["qa"]["probe"]["height"], 320)

    def test_preset_utilisateur_inconnu_refuse_avant_approbation(self):
        payload, is_error = self.call("yourcut.render_create", {
            "project_id": "yc_demo", "preset_id": "user-absent",
            "expected_revision": 3, "idempotency_key": "render-absent"})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "preset_not_found")

    def test_export_preview_alias_et_preset_utilisateur(self):
        self.create_user_preset()
        tools = CanonicalTools(self.root)
        for preset_id in ("shorts-1080x1920", "user-vertical-petit"):
            payload = tools.call("yourcut.export_preview", {
                "project_id": "yc_demo", "preset_id": preset_id})
            self.assertEqual(payload["preset"]["id"]
                             if preset_id.startswith("user")
                             else payload["params_valides"]["preset_id"],
                             preset_id)
        with self.assertRaises(CanonicalToolError) as ctx:
            tools.call("yourcut.export_preview", {
                "project_id": "yc_demo", "preset_id": "user-absent"})
        self.assertEqual(ctx.exception.code, "preset_not_found")

    # -- batch ----------------------------------------------------------

    def test_batch_rollback_echec_partiel(self):
        started, cancelled = [], []

        def starter(clean, index):
            if index == 1:
                raise RuntimeError("démarrage impossible (test)")
            started.append(clean)
            return {"job_id": f"job_test_{index}"}

        params = validate_write_params(
            "render_batch_create", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "batch-rollback",
                "items": [{"preset_id": "yourcut-shorts",
                           "priority": 5, "memory_budget_mb": 512},
                          {"preset_id": "yourcut-apercu-rapide"}]})
        with self.assertRaises(CanonicalToolError) as ctx:
            execute_write("render_batch_create", self.root, params,
                          render_starter=starter,
                          render_canceller=cancelled.append)
        self.assertEqual(ctx.exception.code,
                         "render_batch_partial_failure")
        self.assertIn("job_test_0", ctx.exception.message_fr)
        self.assertEqual(cancelled, ["job_test_0"])
        # priority transmise au démarreur, budget mémoire dans params.
        self.assertEqual(started[0]["priority"], 5)
        self.assertEqual(started[0]["memory_budget_mb"], 512)

    def test_batch_preset_utilisateur_et_inconnu(self):
        self.create_user_preset()
        params = validate_write_params(
            "render_batch_create", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "batch-user",
                "items": [{"preset_id": "user-vertical-petit"}]})
        payload = execute_write(
            "render_batch_create", self.root, params,
            render_starter=lambda clean, index: {
                "job_id": "job_test_user",
                "preset_id": clean["preset_id"]})
        self.assertEqual(payload["total"], 1)
        with self.assertRaises(CanonicalToolError) as ctx:
            validate_write_params("render_batch_create", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "batch-absent",
                "items": [{"preset_id": "user-absent"}]})
        self.assertEqual(ctx.exception.code, "preset_not_found")

    # -- interchange ------------------------------------------------------

    def _write_otio(self, media):
        otio = {"OTIO_SCHEMA": "Timeline.1", "name": "Import vague2",
                "tracks": {"OTIO_SCHEMA": "Stack.1", "markers": [],
                           "children": [{
                               "OTIO_SCHEMA": "Track.1", "name": "V1",
                               "kind": "Video", "children": [{
                                   "OTIO_SCHEMA": "Clip.2",
                                   "name": "plan1",
                                   "source_range": {
                                       "start_time": {"value": 0,
                                                      "rate": 30},
                                       "duration": {"value": 60,
                                                    "rate": 30}},
                                   "media_references": {
                                       "DEFAULT_MEDIA": {
                                           "target_url": media}},
                                   "active_media_reference_key":
                                   "DEFAULT_MEDIA",
                                   "effects": []}]}]}}
        (self.root / "montage.otio").write_text(
            json.dumps(otio), encoding="utf-8")

    def test_interchange_apply_ajoute_timeline(self):
        # Ids au format core (save_bundle valide tout le document) :
        # la fixture partagée utilise des ids courts historiques.
        doc_path = self.bundle / "yourcut.json"
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
        doc["assets"][0]["id"] = "asset_01"
        doc["timelines"][0]["id"] = "tl_01"
        doc["timelines"][0]["clips"][0].update(
            {"id": "clip_01", "asset": "asset_01"})
        doc["captions"][0]["id"] = "cap_01"
        for i, cue in enumerate(doc["captions"][0]["cues"], 1):
            cue["id"] = f"cue_0{i}"
        doc_path.write_text(json.dumps(doc), encoding="utf-8")
        self._write_otio("media/clip1.mp4")
        payload = self.approved_call("yourcut.interchange_import", {
            "project_id": "yc_demo", "file": "montage.otio",
            "apply": True, "expected_revision": 3,
            "idempotency_key": "ix-apply"})
        self.assertTrue(payload["applied_to_project_timeline"])
        self.assertEqual(payload["applied_clip_count"], 1)
        self.assertEqual(payload["result_revision"], 4)
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["revision"], 4)
        timelines = {t["id"]: t for t in doc["timelines"]}
        self.assertIn("tl_01", timelines)  # existante intacte
        applied = timelines[payload["applied_timeline_id"]]
        self.assertEqual(len(applied["clips"]), 1)
        clip = applied["clips"][0]
        self.assertEqual(clip["asset"], "asset_01")
        self.assertEqual(clip["track"], "V1")
        self.assertEqual(clip["duration_ticks"], 2 * 254_016_000_000)

    def test_interchange_apply_media_absent_refuse_avant_approbation(
            self):
        self._write_otio("media/introuvable.mp4")
        payload, is_error = self.call("yourcut.interchange_import", {
            "project_id": "yc_demo", "file": "montage.otio",
            "apply": True, "expected_revision": 3,
            "idempotency_key": "ix-absent"})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "interchange_media_unmatched")
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        self.assertEqual(doc["revision"], 3)
        self.assertEqual(len(doc["timelines"]), 1)

    def test_export_interchange_fichier_reel(self):
        payload = self.approved_call("yourcut.export_interchange", {
            "project_id": "yc_demo", "format": "otio",
            "expected_revision": 3, "idempotency_key": "export-v2"})
        artifact_id = payload["artifact"]["artifact_id"]
        exported = self.bundle / "exports" / f"{artifact_id}.otio"
        self.assertTrue(exported.is_file())
        self.assertIn("loss_report", payload)

    # -- voix sans Kokoro -------------------------------------------------

    def test_voix_sans_kokoro_refus_honnete_documente(self):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("YOURCUT_KOKORO")}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(CanonicalToolError) as ctx:
                validate_write_params("voice_synthesize", self.root, {
                    "project_id": "yc_demo", "expected_revision": 3,
                    "idempotency_key": "voix-1",
                    "text": "Bonjour", "voice_id": "ff_siwis",
                    "language": "fr"})
            self.assertEqual(ctx.exception.code, "engine_unavailable")
            self.assertIn("kokoro-v1.0.onnx",
                          ctx.exception.message_fr)
            self.assertIn("YOURCUT_KOKORO_PYTHON",
                          ctx.exception.message_fr)
            payload, is_error = self.call("yourcut.voice_generate", {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "voix-2", "text": "Bonjour",
                "voice_id": "ff_siwis", "language": "fr"})
            self.assertTrue(is_error)
            self.assertEqual(payload["error"]["code"],
                             "write_not_available")
            message = json.dumps(payload, ensure_ascii=False)
            self.assertIn("YOURCUT_KOKORO_MODEL_DIR", message)
            self.assertIn("voices-v1.0.bin", message)


if __name__ == "__main__":
    unittest.main()
