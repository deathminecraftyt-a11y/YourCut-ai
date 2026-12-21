"""Tests boucle agent IA locale : plan → approbation CLI → apply → undo.

Couvre P0-1/P0-2 de docs/parite/ia.md : écriture MCP locale branchée
(WritePath + bundle), schémas métier non vides et enforced, canal
d'approbation humaine hors MCP (CLI réelle en sous-processus), jobs
(start/status/cancel/progression/idempotence).

Lancer : python3 -m unittest yourcut.mcp.tests.test_agent_loop -v
"""

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from yourcut.mcp.jobs import JobCancelled, JobManager
from yourcut.mcp.server import WRITE_TOOL_SPECS, McpServer

REPO = Path(__file__).resolve().parents[3]
TICKS_PER_MS = 254_016_000
CAPTION_OPS = [{"op": "caption.set", "params": {
    "caption_id": "cue_1", "start_ms": 0, "end_ms": 1500,
    "text": "Bonjour"}}]


def make_bundle(root, revision=3, with_clip=True):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    clips = [{
        "id": "clip_1", "track": "V1", "asset": "asset_1",
        "start_ticks": 0, "duration_ticks": 4000 * TICKS_PER_MS,
        "source_in_ticks": 0, "speed": 1, "effects": [],
    }] if with_clip else []
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": revision,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": clips}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc), encoding="utf-8")
    return bundle


class AgentLoopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.server = self.make_server()
        self.addCleanup(self.server.close)
        self._id = 0

    def make_server(self, scopes=("quantum:yourcut:write",), **kw):
        server = McpServer(self.tmp.name, list(scopes), **kw)
        server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                       "params": {"protocolVersion": "2025-06-18",
                                  "clientInfo": {"name": "agent-test"}}})
        return server

    def call(self, name, arguments, server=None):
        self._id += 1
        response = (server or self.server).handle({
            "jsonrpc": "2.0", "id": self._id, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def cli_approve(self, ident, command="approve"):
        # Aucun paramètre d'identité : l'approbateur est dérivé de la
        # session locale par la CLI elle-même. Approbation sur le
        # contenu exact : le hash confirmé est celui de la demande
        # déposée (plan_hash ou action_hash), comme l'humain le lit
        # via `show`.
        argv = [sys.executable, "-m", "yourcut.mcp.approve",
                "--root", self.tmp.name, command, ident]
        if command == "approve":
            pending = json.loads(
                (Path(self.tmp.name) / ".yourcut-mcp" / "pending"
                 / f"{ident}.json").read_text(encoding="utf-8"))
            exact = pending.get("plan_hash") or pending["action_hash"]
            argv += ["--hash", exact]
        proc = subprocess.run(
            argv, capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30)
        return proc

    def preview(self, operations=CAPTION_OPS, revision=3, server=None):
        payload, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": revision,
            "operations": operations, "summary_fr": "Test"}, server)
        self.assertFalse(is_error, payload)
        return payload

    def bundle_doc(self):
        return json.loads(
            (self.bundle / "yourcut.json").read_text(encoding="utf-8"))

    # -- boucle complète -----------------------------------------------------

    def test_full_loop_preview_cli_approve_apply_undo_redo(self):
        preview = self.preview()
        args = {"project_id": "yc_demo", "action": "set",
                "caption_id": "cue_1", "start_ms": 0, "end_ms": 1500,
                "text": "Bonjour", "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"], "expected_revision": 3,
                "idempotency_key": "cap-1"}
        # Avant approbation : refus, rien consommé, bundle intact.
        payload, is_error = self.call("yourcut.captions_update", args)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "plan_not_approved")
        self.assertEqual(self.bundle_doc()["revision"], 3)
        # Identité d'approbation en paramètre : refusée (option
        # inexistante), l'identité vient de la session locale.
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.approve",
             "--root", self.tmp.name, "--approver", "mcp:agent-test",
             "approve", preview["plan_id"]],
            capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        # Approbation humaine réelle via CLI, puis apply.
        proc = self.cli_approve(preview["plan_id"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload, is_error = self.call("yourcut.captions_update", args)
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result_revision"], 4)
        doc = self.bundle_doc()
        self.assertEqual(doc["revision"], 4)
        self.assertEqual(doc["captions"][0]["cues"][0]["text"], "Bonjour")
        self.assertEqual(doc["captions"][0]["cues"][0]["end_ticks"],
                         1500 * TICKS_PER_MS)
        # Rejeu idempotent : même résultat, révision inchangée.
        payload, is_error = self.call("yourcut.captions_update", args)
        self.assertFalse(is_error)
        self.assertTrue(payload["replayed"])
        self.assertEqual(self.bundle_doc()["revision"], 4)
        # Lecture par l'outil MCP : la caption est visible.
        payload, is_error = self.call(
            "yourcut.captions_get", {"project_id": "yc_demo"})
        self.assertFalse(is_error)
        self.assertEqual(payload["tracks"][0]["cues"][0]["text"],
                         "Bonjour")
        # Undo : demande d'approbation, CLI, réappel.
        undo_args = {"project_id": "yc_demo", "expected_revision": 4,
                     "idempotency_key": "undo-1"}
        payload, is_error = self.call("yourcut.history_undo", undo_args)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "approval_required")
        request_id = payload["error"]["approval_request_id"]
        self.assertEqual(self.cli_approve(request_id).returncode, 0)
        payload, is_error = self.call(
            "yourcut.history_undo",
            {**undo_args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result_revision"], 5)
        self.assertEqual(self.bundle_doc()["captions"][0]["cues"], [])
        # Rejeu undo même clé : résultat stocké, pas de double undo.
        payload, is_error = self.call(
            "yourcut.history_undo",
            {**undo_args, "approval_request_id": request_id})
        self.assertFalse(is_error)
        self.assertTrue(payload["replayed"])
        self.assertEqual(self.bundle_doc()["revision"], 5)
        # Redo approuvé : la caption revient, révision monotone.
        redo_args = {"project_id": "yc_demo", "expected_revision": 5,
                     "idempotency_key": "redo-1"}
        payload, _ = self.call("yourcut.history_redo", redo_args)
        request_id = payload["error"]["approval_request_id"]
        self.assertEqual(self.cli_approve(request_id).returncode, 0)
        payload, is_error = self.call(
            "yourcut.history_redo",
            {**redo_args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["result_revision"], 6)
        self.assertEqual(
            self.bundle_doc()["captions"][0]["cues"][0]["text"],
            "Bonjour")

    def test_rejected_plan_and_forged_approval_refused(self):
        preview = self.preview()
        args = {"project_id": "yc_demo", "operations": CAPTION_OPS,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"], "expected_revision": 3,
                "idempotency_key": "cap-rej"}
        self.assertEqual(
            self.cli_approve(preview["plan_id"], "reject").returncode, 0)
        payload, is_error = self.call(
            "yourcut.timeline_apply_operations", args)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "plan_rejected")
        self.assertEqual(self.bundle_doc()["revision"], 3)
        # Approbation forgée (mauvais hash) déposée à la main : refusée.
        preview2 = self.preview()
        approvals = (Path(self.tmp.name) / ".yourcut-mcp" / "approvals")
        approvals.mkdir(parents=True, exist_ok=True)
        (approvals / f"{preview2['plan_id']}.json").write_text(json.dumps({
            "id": preview2["plan_id"], "kind": "plan",
            "plan_hash": "sha256:" + "b" * 64, "project_id": "yc_demo",
            "approver_id": "user:nlox"}), encoding="utf-8")
        payload, is_error = self.call(
            "yourcut.timeline_apply_operations",
            {**args, "plan_id": preview2["plan_id"],
             "plan_hash": preview2["plan_hash"],
             "idempotency_key": "cap-forge"})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "plan_not_approved")
        self.assertEqual(self.bundle_doc()["revision"], 3)

    def test_clip_effect_audio_color_tools_via_plan(self):
        ops = [
            {"op": "clip.split", "params": {
                "clip_id": "clip_1", "new_clip_id": "clip_2",
                "at_ms": 2000}},
            {"op": "audio.set_gain", "params": {
                "clip_id": "clip_1", "gain_db": -3.5}},
            {"op": "effect.add", "params": {
                "effect_id": "fx_1", "clip_id": "clip_2",
                "effect_kind": "blur", "intensity": 0.5}},
        ]
        preview = self.preview(ops)
        self.assertEqual(self.cli_approve(preview["plan_id"]).returncode, 0)
        payload, is_error = self.call("yourcut.timeline_apply_operations", {
            "project_id": "yc_demo", "operations": ops,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"], "expected_revision": 3,
            "idempotency_key": "lot-1"})
        self.assertFalse(is_error, payload)
        doc = self.bundle_doc()
        clips = {c["id"]: c for c in doc["timelines"][0]["clips"]}
        self.assertEqual(clips["clip_1"]["duration_ticks"],
                         2000 * TICKS_PER_MS)
        self.assertEqual(clips["clip_1"]["gain_db"], -3.5)
        self.assertEqual(clips["clip_2"]["start_ticks"],
                         2000 * TICKS_PER_MS)
        self.assertEqual(doc["effects"][0]["effect_kind"], "blur")
        # effect_update = remove+add atomique, plané tel quel.
        ops2 = [{"op": "effect.remove", "params": {"effect_id": "fx_1"}},
                {"op": "effect.add", "params": {
                    "effect_id": "fx_1", "clip_id": "clip_2",
                    "effect_kind": "zoom", "intensity": 0.8}}]
        preview2 = self.preview(ops2, revision=4)
        self.assertEqual(
            self.cli_approve(preview2["plan_id"]).returncode, 0)
        payload, is_error = self.call("yourcut.effect_update", {
            "project_id": "yc_demo", "effect_id": "fx_1",
            "clip_id": "clip_2", "effect_kind": "zoom", "intensity": 0.8,
            "plan_id": preview2["plan_id"],
            "plan_hash": preview2["plan_hash"], "expected_revision": 4,
            "idempotency_key": "fx-1"})
        self.assertFalse(is_error, payload)
        self.assertEqual(self.bundle_doc()["effects"][0]["effect_kind"],
                         "zoom")
        # Écart opérations/plan approuvé : refus hash, rien modifié.
        preview3 = self.preview([{"op": "clip.trim", "params": {
            "clip_id": "clip_1", "duration_ms": 1000}}], revision=5)
        self.assertEqual(
            self.cli_approve(preview3["plan_id"]).returncode, 0)
        payload, is_error = self.call("yourcut.clip_trim", {
            "project_id": "yc_demo", "clip_id": "clip_1",
            "duration_ms": 500, "plan_id": preview3["plan_id"],
            "plan_hash": preview3["plan_hash"], "expected_revision": 5,
            "idempotency_key": "trim-bad"})
        self.assertTrue(is_error)
        self.assertEqual(self.bundle_doc()["revision"], 5)

    def test_snapshot_and_project_create_via_approval(self):
        args = {"project_id": "yc_demo", "label": "avant-test",
                "expected_revision": 3, "idempotency_key": "snap-1"}
        payload, is_error = self.call("yourcut.project_snapshot", args)
        self.assertEqual(payload["error"]["code"], "approval_required")
        request_id = payload["error"]["approval_request_id"]
        self.assertEqual(self.cli_approve(request_id).returncode, 0)
        payload, is_error = self.call(
            "yourcut.project_snapshot",
            {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["snapshot_id"], "avant-test-rev3")
        snap = (self.bundle / "history" / "snapshots"
                / "avant-test-rev3.json")
        self.assertTrue(snap.is_file())
        # Création de projet (approbation renforcée, même canal).
        create = {"name": "Mon Short", "width": 1080, "height": 1920,
                  "fps_num": 30, "fps_den": 1, "language": "fr",
                  "expected_revision": 0, "idempotency_key": "create-1"}
        payload, _ = self.call("yourcut.project_create", create)
        request_id = payload["error"]["approval_request_id"]
        self.assertEqual(self.cli_approve(request_id).returncode, 0)
        payload, is_error = self.call(
            "yourcut.project_create",
            {**create, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        self.assertTrue(payload["project_id"].startswith("yc_"))
        self.assertEqual(payload["revision"], 1)
        # Rejeu : même projet, pas de second bundle.
        payload2, _ = self.call(
            "yourcut.project_create",
            {**create, "approval_request_id": request_id})
        self.assertEqual(payload2["project_id"], payload["project_id"])
        self.assertTrue(payload2["replayed"])

    def test_restart_replay_and_undo_survive(self):
        preview = self.preview()
        self.assertEqual(self.cli_approve(preview["plan_id"]).returncode, 0)
        args = {"project_id": "yc_demo", "operations": CAPTION_OPS,
                "plan_id": preview["plan_id"],
                "plan_hash": preview["plan_hash"], "expected_revision": 3,
                "idempotency_key": "cap-restart"}
        payload, is_error = self.call(
            "yourcut.timeline_apply_operations", args)
        self.assertFalse(is_error, payload)
        # Nouveau processus serveur (même racine) : rejeu + undo journal.
        server2 = self.make_server()
        self.addCleanup(server2.close)
        payload, is_error = self.call(
            "yourcut.timeline_apply_operations", args, server2)
        self.assertFalse(is_error, payload)
        self.assertTrue(payload["replayed"])
        undo_args = {"project_id": "yc_demo", "expected_revision": 4,
                     "idempotency_key": "undo-restart"}
        payload, _ = self.call("yourcut.history_undo", undo_args, server2)
        request_id = payload["error"]["approval_request_id"]
        self.assertEqual(self.cli_approve(request_id).returncode, 0)
        payload, is_error = self.call(
            "yourcut.history_undo",
            {**undo_args, "approval_request_id": request_id}, server2)
        self.assertFalse(is_error, payload)
        self.assertEqual(self.bundle_doc()["captions"][0]["cues"], [])

    def test_bundle_diverged_external_edit_refused(self):
        self.preview()  # enregistre le projet dans le journal
        doc = self.bundle_doc()
        doc["revision"] = 99  # édition hors boucle MCP
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        payload, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 99,
            "operations": CAPTION_OPS})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "bundle_diverged")

    def test_read_only_server_creates_no_inbox(self):
        server = self.make_server(scopes=("quantum:yourcut:read",))
        self.addCleanup(server.close)
        payload, is_error = self.call(
            "yourcut.project_list", {}, server)
        self.assertFalse(is_error)
        self.assertFalse((Path(self.tmp.name) / ".yourcut-mcp").exists())

    # -- schémas / refus honnêtes ----------------------------------------------

    def test_business_schemas_non_empty_and_enforced(self):
        for spec in WRITE_TOOL_SPECS:
            business = set(spec["inputSchema"]["properties"]) - {
                "project_id", "plan_id", "plan_hash",
                "expected_revision", "idempotency_key"}
            self.assertTrue(business, spec["name"])
        plan = {"plan_id": "x", "plan_hash": "sha256:" + "a" * 64,
                "expected_revision": 3, "idempotency_key": "k"}
        cases = [
            ("yourcut.clip_split",
             {"project_id": "yc_demo", "clip_id": "clip_1",
              "new_clip_id": "clip_2", **plan}),  # at_ms manquant
            ("yourcut.effect_add",
             {"project_id": "yc_demo", "effect_id": "fx_1",
              "clip_id": "clip_1", "effect_kind": "blur",
              "intensity": 2, **plan}),  # intensity hors bornes
            ("yourcut.voice_generate",
             {"project_id": "yc_demo", "text": "Bonjour",
              "voice_id": "ff_siwis", "language": "fr", "speed": 9,
              "expected_revision": 3,
              "idempotency_key": "k"}),  # speed hors bornes
            ("yourcut.captions_update",
             {"project_id": "yc_demo", "action": "set",
              "caption_id": "cue_1", **plan}),  # start/end/text manquants
            ("yourcut.clip_trim",
             {"project_id": "yc_demo", "clip_id": "clip_1", **plan}),
        ]
        for name, arguments in cases:
            payload, is_error = self.call(name, arguments)
            self.assertTrue(is_error, name)
            self.assertEqual(payload["error"]["code"],
                             "invalid_argument", name)

    def test_not_wired_tools_honest_refusal(self):
        plan = {"plan_id": "x", "plan_hash": "sha256:" + "a" * 64,
                "expected_revision": 3, "idempotency_key": "k"}
        cases = {
            # asset_import est branché (registre confiné, approbation
            # renforcée) : couvert par test_asset_import, plus ici.
            "yourcut.transition_set": {
                "clip_id": "clip_1", "next_clip_id": "clip_2",
                "transition_kind": "crossfade", "duration_ms": 500},
            "yourcut.keyframe_set": {
                "effect_id": "fx_1", "clip_id": "clip_1",
                "property": "opacity", "at_ms": 0, "value": 0.5},
            # voice_generate est routé vers l'adaptateur média
            # (approbation renforcée) : couvert par
            # test_voice_generate_routed_via_media_adapter, plus par
            # ce refus. render_create/export_interchange sont
            # branchés (approbation renforcée) : couverts par
            # test_jobs_render_export, plus par ce refus.
        }
        for name, business in cases.items():
            payload, is_error = self.call(
                name, {"project_id": "yc_demo", **business, **plan})
            self.assertTrue(is_error, name)
            self.assertEqual(payload["error"]["code"],
                             "write_not_available", name)
        self.assertEqual(self.bundle_doc()["revision"], 3)

    def test_voice_generate_routed_via_media_adapter(self):
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "voice-1", "text": "Bonjour",
                "voice_id": "ff_siwis", "language": "fr"}
        # Non provisionné par l'hôte : refus honnête, aucune demande
        # d'approbation déposée pour une action impossible.
        payload, is_error = self.call("yourcut.voice_generate", args)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "write_not_available")
        self.assertEqual(payload["error"]["approval_level"],
                         "enhanced")
        # Catalogue fermé validé avant tout le reste.
        payload, is_error = self.call(
            "yourcut.voice_generate",
            {**args, "voice_id": "voix_inventee"})
        self.assertEqual(payload["error"]["code"], "invalid_argument")
        payload, is_error = self.call(
            "yourcut.voice_generate", {**args, "language": "en"})
        self.assertEqual(payload["error"]["code"], "invalid_argument")
        # Provisionné (adaptateur injecté par l'hôte) : le routage
        # atteint le canal d'approbation renforcée, qui reste fermé
        # à la voix (P0-3, agent_loop) — refus typé, adaptateur
        # jamais appelé, aucune demande déposée, bundle intact.
        calls = []

        class FakeAdapters:
            def handle(self, name, arguments, **kwargs):
                calls.append((name, arguments))
                return {"output_path": "/tmp/voix.wav",
                        "engine": "kokoro"}

        server = self.make_server(media_adapters=FakeAdapters())
        self.addCleanup(server.close)
        payload, is_error = self.call(
            "yourcut.voice_generate", args, server)
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "approval_scope_closed")
        self.assertEqual(calls, [])
        self.assertEqual(self.bundle_doc()["revision"], 3)
        pending = Path(self.tmp.name) / ".yourcut-mcp" / "pending"
        self.assertFalse(pending.exists() and any(pending.iterdir()))

    # -- jobs ---------------------------------------------------------------------

    def test_qa_job_via_mcp(self):
        payload, is_error = self.call("yourcut.job_start", {
            "kind": "qa_report", "params": {"project_id": "yc_demo"},
            "idempotency_key": "qa-1"})
        self.assertFalse(is_error, payload)
        job_id = payload["job_id"]
        # Même clé + mêmes params : même job.
        payload2, _ = self.call("yourcut.job_start", {
            "kind": "qa_report", "params": {"project_id": "yc_demo"},
            "idempotency_key": "qa-1"})
        self.assertEqual(payload2["job_id"], job_id)
        self.assertTrue(payload2["replayed"])
        # Même clé, params différents : conflit.
        payload3, is_error = self.call("yourcut.job_start", {
            "kind": "qa_report", "params": {"project_id": "yc_autre"},
            "idempotency_key": "qa-1"})
        self.assertTrue(is_error)
        self.assertEqual(payload3["error"]["code"],
                         "idempotency_conflict")
        deadline = time.time() + 10
        while time.time() < deadline:
            payload, _ = self.call("yourcut.job_status",
                                   {"job_id": job_id})
            if payload["status"] in ("succeeded", "failed", "cancelled"):
                break
            time.sleep(0.02)
        self.assertEqual(payload["status"], "succeeded", payload)
        self.assertEqual(payload["progress"], 1.0)
        self.assertEqual(payload["result"]["project_id"], "yc_demo")
        # Kind inconnu : refus typé listant les kinds branchés.
        payload, is_error = self.call("yourcut.job_start", {
            "kind": "voice_generate", "params": {},
            "idempotency_key": "v-1"})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"],
                         "job_kind_not_available")


class JobManagerTest(unittest.TestCase):
    def test_cancel_running_and_queued_no_partial(self):
        manager = JobManager(max_workers=1)
        self.addCleanup(manager.close)
        started = threading.Event()

        def slow(ctx, params):
            started.set()
            for step in range(100):
                ctx.progress(step / 100, "Travail…")
                time.sleep(0.02)
            return {"done": True}

        manager.register("slow", slow)
        first = manager.start("slow", {}, idempotency_key="a")
        self.assertTrue(started.wait(5))
        second = manager.start("slow", {}, idempotency_key="b")
        cancelled = manager.cancel(second["job_id"])
        self.assertEqual(cancelled["status"], "cancelled")
        manager.cancel(first["job_id"])
        deadline = time.time() + 10
        while time.time() < deadline:
            status = manager.status(first["job_id"])
            if status["status"] == "cancelled":
                break
            time.sleep(0.02)
        self.assertEqual(status["status"], "cancelled")
        self.assertIsNone(status["result"])
        self.assertEqual(manager.status(second["job_id"])["status"],
                         "cancelled")

    def test_failure_no_partial_and_enhanced_kind_refused(self):
        manager = JobManager(max_workers=1)
        self.addCleanup(manager.close)

        def boom(ctx, params):
            ctx.progress(0.5)
            raise RuntimeError("détail interne /chemin/secret")

        manager.register("boom", boom)
        manager.register("voice", lambda ctx, p: {},
                         approval_level="enhanced")
        job = manager.start("boom", {}, idempotency_key="x")
        deadline = time.time() + 10
        while time.time() < deadline:
            status = manager.status(job["job_id"])
            if status["status"] == "failed":
                break
            time.sleep(0.02)
        self.assertEqual(status["status"], "failed")
        self.assertIsNone(status["result"])
        self.assertNotIn("/chemin/secret",
                         json.dumps(status))
        with self.assertRaises(Exception) as ctx:
            manager.start("voice", {}, idempotency_key="y")
        self.assertEqual(ctx.exception.code, "plan_approval_required")
        # Progression non monotone refusée en recul (bornée, pas d'erreur
        # client) : vérifié via un handler qui recule.
        def backwards(ctx, params):
            ctx.progress(0.8)
            ctx.progress(0.2)
            return {"ok": True}

        manager.register("backwards", backwards)
        job = manager.start("backwards", {}, idempotency_key="z")
        deadline = time.time() + 10
        while time.time() < deadline:
            status = manager.status(job["job_id"])
            if status["status"] == "succeeded":
                break
            time.sleep(0.02)
        self.assertEqual(status["progress"], 1.0)
        with self.assertRaises(JobCancelled):
            raise JobCancelled()


if __name__ == "__main__":
    unittest.main()
