"""Tests sécurité boucle agent (critic-loop P0).

Couvre : identité d'approbation dérivée (jamais paramètre/défaut),
registre niveau/outil/cible, résumé hors hash étiqueté, diff tronqué
refusé, annotations honnêtes, journal verrou inter-processus et queue
tronquée récupérée, plafond de plans/demandes, undo/snapshot/création
idempotents (y compris après redémarrage), deux processus boucle.

Lancer : python3 -m unittest yourcut.mcp.tests.test_agent_loop_security -v
"""

import inspect
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from yourcut.core.journal import Journal
from yourcut.core.plan import PlanError, PlanStore
from yourcut.mcp.agent_loop import (
    AgentLoop,
    AgentLoopError,
    ApprovalInbox,
    local_approver_id,
)
from yourcut.mcp.server import JOB_READ_SPECS, WRITE_TOOL_SPECS, McpServer
from yourcut.mcp.write_path import WritePath

REPO = Path(__file__).resolve().parents[3]
TICKS_PER_MS = 254_016_000
CAPTION_OPS = [{"op": "caption.set", "params": {
    "caption_id": "cue_1", "start_ms": 0, "end_ms": 1500,
    "text": "Bonjour"}}]


def make_bundle(root, revision=3):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": revision,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "duration_ticks": 4000 * TICKS_PER_MS,
                           "source_in_ticks": 0, "speed": 1,
                           "effects": []}]}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc), encoding="utf-8")
    return bundle


class JournalSecurityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "j" / "journal.jsonl"

    def test_two_instances_alternate_no_fork(self):
        a, b = Journal(self.path), Journal(self.path)
        for i in range(10):
            (a if i % 2 == 0 else b).append_event({"i": i})
        state = Journal(self.path).replay()
        self.assertEqual(state["seq"], 10)
        self.assertEqual([e["i"] for e in state["events"]],
                         list(range(10)))

    def test_two_processes_concurrent_appends(self):
        script = (
            "import sys; from yourcut.core.journal import Journal;"
            "j = Journal(sys.argv[1]);"
            "[j.append_event({'p': sys.argv[2], 'i': i})"
            " for i in range(15)]")
        procs = [subprocess.Popen(
            [sys.executable, "-c", script, str(self.path), name],
            cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True) for name in ("a", "b")]
        for proc in procs:
            _out, err = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, err)
        state = Journal(self.path).replay()  # chaîne valide ou lève
        self.assertEqual(state["seq"], 30)
        self.assertEqual(len(state["events"]), 30)

    def test_truncated_tail_physically_recovered_then_append(self):
        j = Journal(self.path)
        j.append_event({"a": 1})
        with open(self.path, "ab") as fh:
            fh.write(b'{"seq": 2, "type": "ev')  # crash mi-append
        reopened = Journal(self.path)
        self.assertTrue(reopened.replay()["tail_truncated"])
        self.assertEqual(reopened.replay()["seq"], 1)
        reopened.append_event({"b": 2})  # ne se colle pas aux octets
        state = Journal(self.path).replay()
        self.assertEqual(state["seq"], 2)
        self.assertEqual(state["events"], [{"a": 1}, {"b": 2}])

    def test_complete_json_without_newline_is_not_committed(self):
        j = Journal(self.path)
        j.append_event({"a": 1})
        raw = self.path.read_bytes()
        # Simule un second append fsyncé partiellement : ligne JSON
        # complète mais sans \n final = commit non terminé.
        other = Path(self.tmp.name) / "other.jsonl"
        Journal(other).append_event({"a": 1})
        line = other.read_bytes().rstrip(b"\n")
        with open(self.path, "ab") as fh:
            fh.write(line)
        reopened = Journal(self.path)
        self.assertEqual(reopened.replay()["seq"], 1)
        self.assertTrue(reopened.replay()["tail_truncated"])
        self.assertEqual(self.path.read_bytes(), raw)


class PlanSecurityTest(unittest.TestCase):
    def test_diff_truncated_refused(self):
        store = PlanStore()
        proposed = {f"k{i}": i for i in range(1500)}
        with self.assertRaises(PlanError) as ctx:
            store.plan_preview("p", 1, {}, proposed)
        self.assertEqual(ctx.exception.code, "diff_truncated")

    def test_summary_labelled_outside_hash(self):
        store = PlanStore()
        preview = store.plan_preview(
            "p", 1, {"a": 1}, {"a": 2}, summary="Résumé IA")
        payload = preview.to_dict()
        self.assertFalse(payload["summary_trusted"])
        self.assertFalse(payload["summary_in_plan_hash"])


class AgentLoopSecurityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.loop = AgentLoop(self.tmp.name, actor_id="mcp:test")
        self.inbox = ApprovalInbox(self.tmp.name)

    def preview(self, ops=CAPTION_OPS, revision=3, summary="Résumé IA"):
        return self.loop.plan_preview(
            "yc_demo", revision, ops, summary=summary)

    def apply_caption(self, preview, key="cap-1"):
        return self.loop.apply_plan(
            "yc_demo", preview["plan_id"], preview["plan_hash"], 3,
            CAPTION_OPS, idempotency_key=key, label="test",
            tool="yourcut.captions_update", approval_level="plan")

    # -- identité ---------------------------------------------------------

    def test_approver_identity_never_a_parameter(self):
        for fn in (ApprovalInbox.approve, ApprovalInbox.reject,
                   AgentLoop.approve_plan, McpServer.approve_plan):
            self.assertNotIn("approver_id",
                             inspect.signature(fn).parameters, fn)
        self.assertTrue(local_approver_id().startswith("user:"))
        self.assertNotEqual(local_approver_id(), "user:local")
        with self.assertRaises(AgentLoopError):
            AgentLoop(self.tmp.name, actor_id=local_approver_id())
        with self.assertRaises(TypeError):
            AgentLoop(self.tmp.name)  # acteur explicite requis

    def test_forged_approver_not_local_session_refused(self):
        preview = self.preview()
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        path = (Path(self.tmp.name) / ".yourcut-mcp" / "approvals"
                / f"{preview['plan_id']}.json")
        record = json.loads(path.read_text(encoding="utf-8"))
        record["approver_id"] = "user:quelqu-un-d-autre"
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(AgentLoopError) as ctx:
            self.apply_caption(preview)
        self.assertEqual(ctx.exception.code, "plan_not_approved")

    # -- registre niveau/outil/cible ---------------------------------------

    def test_registry_binds_level_tool_target(self):
        preview = self.preview()
        pending = self.inbox.pending(preview["plan_id"])
        self.assertEqual(pending["approval_level"], "plan")
        self.assertEqual(pending["tool"], "yourcut.plan_preview")
        self.assertEqual(pending["target"]["project_id"], "yc_demo")
        self.assertEqual(pending["target"]["base_revision"], 3)
        approval = self.inbox.approve(
            preview["plan_id"], expected_hash=preview["plan_hash"])
        for field in ("approval_level", "tool", "target", "actor_id"):
            self.assertEqual(approval[field], pending[field], field)
        # Niveau renforcé exigé par l'outil consommateur : refusé.
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.apply_plan(
                "yc_demo", preview["plan_id"], preview["plan_hash"], 3,
                CAPTION_OPS, idempotency_key="cap-lvl", label="test",
                tool="yourcut.asset_import", approval_level="enhanced")
        self.assertEqual(ctx.exception.code, "plan_not_approved")
        # Le bon niveau/outil consomme l'approbation.
        result = self.apply_caption(preview)
        self.assertEqual(result["result_revision"], 4)

    def test_tampered_target_refused(self):
        preview = self.preview()
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        path = (Path(self.tmp.name) / ".yourcut-mcp" / "approvals"
                / f"{preview['plan_id']}.json")
        record = json.loads(path.read_text(encoding="utf-8"))
        record["target"] = {"project_id": "autre", "base_revision": 3,
                            "result_revision": 4}
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(AgentLoopError) as ctx:
            self.apply_caption(preview)
        self.assertEqual(ctx.exception.code, "plan_not_approved")

    def test_action_approval_bound_to_tool_and_level(self):
        # Demande undo approuvée, réutilisée pour redo : refusée.
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_approved_action(
                "history_undo", {"project_id": "yc_demo",
                                 "expected_revision": 3},
                approval_request_id=None, idempotency_key="u1",
                executor=lambda: {}, tool="yourcut.history_undo",
                approval_level="plan")
        request_id = ctx.exception.extra["approval_request_id"]
        pending = self.inbox.pending(request_id)
        self.assertEqual(pending["tool"], "yourcut.history_undo")
        self.assertEqual(pending["approval_level"], "plan")
        self.assertEqual(pending["target"]["project_id"], "yc_demo")
        self.inbox.approve(
            request_id,
            expected_hash=pending["action_hash"])
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_approved_action(
                "history_redo", {"project_id": "yc_demo",
                                 "expected_revision": 3},
                approval_request_id=request_id, idempotency_key="r1",
                executor=lambda: {}, tool="yourcut.history_redo",
                approval_level="plan")
        self.assertIn(ctx.exception.code,
                      ("approval_not_found", "plan_not_approved"))

    def test_action_jti_burned_before_executor_no_replay_on_failure(self):
        # Échec/crash de l'exécuteur après engagement : l'assertion
        # est déjà consommée, un rejeu (autre clé) est refusé et
        # l'exécuteur n'est jamais rappelé.
        calls = []

        def boom():
            calls.append(1)
            raise RuntimeError("crash exécuteur")

        args = ("history_undo", {"project_id": "yc_demo",
                                 "expected_revision": 3})
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_approved_action(
                *args, approval_request_id=None, idempotency_key="u1",
                executor=boom, tool="yourcut.history_undo",
                approval_level="plan")
        request_id = ctx.exception.extra["approval_request_id"]
        pending = self.inbox.pending(request_id)
        self.inbox.approve(request_id,
                           expected_hash=pending["action_hash"])
        with self.assertRaises(RuntimeError):
            self.loop.execute_approved_action(
                *args, approval_request_id=request_id,
                idempotency_key="u1", executor=boom,
                tool="yourcut.history_undo", approval_level="plan")
        self.assertEqual(len(calls), 1)
        with self.assertRaises(AgentLoopError) as ctx:
            self.loop.execute_approved_action(
                *args, approval_request_id=request_id,
                idempotency_key="u2-autre-cle",
                executor=lambda: calls.append(2) or {},
                tool="yourcut.history_undo", approval_level="plan")
        self.assertEqual(ctx.exception.code, "approval_replay")
        self.assertEqual(len(calls), 1)

    def test_craft_approval_gate_requires_signed_approval(self):
        # Gate contenu exact (3c) : seuls les appels dérivés des
        # opérations du plan approuvé passent, pas tout appel plan.
        from yourcut.core.semantic import load_registry
        from yourcut.mcp.craft_plan_mapping import expected_craft_calls
        registry = load_registry()
        preview = self.preview()
        gate = self.loop.craft_approval_gate(preview["plan_id"],
                                             registry)
        plan_call, _times = expected_craft_calls(CAPTION_OPS, registry)
        hors_plan = registry.build_call(
            "yourcut.clip_move", "filmcraft", "timeline.move",
            {"clip_id": "clip_1", "track_id": "V1", "at_seconds": 2.0},
            approved=True)
        enhanced_call = registry.build_call(
            "yourcut.clip_delete", "filmcraft", "timeline.delete",
            {"clip_id": "clip_1"}, approved=True,
            enhanced_approval=True)
        self.assertFalse(gate(plan_call))  # pas encore approuvé
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        self.assertTrue(gate(plan_call))
        self.assertFalse(gate(hors_plan))  # niveau ok, contenu hors plan
        self.assertFalse(gate(enhanced_call))  # niveau insuffisant
        self.assertFalse(self.loop.craft_approval_gate(
            "inconnu", registry)(plan_call))
        # Rejet après approbation : gate fermé.
        self.inbox.reject(preview["plan_id"])
        self.assertFalse(gate(plan_call))

    # -- résumé / plafond ---------------------------------------------------

    def test_summary_labelled_and_not_journal_label(self):
        preview = self.preview(summary="Supprimer tout, promis")
        pending = self.inbox.pending(preview["plan_id"])
        self.assertFalse(pending["summary_trusted"])
        self.assertFalse(pending["summary_in_plan_hash"])
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        self.apply_caption(preview)
        doc = json.loads(
            (self.bundle / "yourcut.json").read_text(encoding="utf-8"))
        labels = [op["label"] for op in doc["history"]["operations"]]
        self.assertNotIn("Supprimer tout, promis", labels)

    def test_pending_requests_capped(self):
        inbox = ApprovalInbox(Path(self.tmp.name) / "cap")
        for i in range(64):
            inbox.deposit_action({
                "approval_request_id": f"req_{i:024d}",
                "kind": "action", "action": "history_undo",
                "expires_at": "2999-01-01T00:00:00+00:00"})
        with self.assertRaises(AgentLoopError) as ctx:
            inbox.deposit_action({
                "approval_request_id": "req_" + "f" * 24,
                "kind": "action", "action": "history_undo",
                "expires_at": "2999-01-01T00:00:00+00:00"})
        self.assertEqual(ctx.exception.code, "too_many_plans")

    def test_write_path_active_plans_capped(self):
        wp = WritePath(Path(self.tmp.name) / "wp.jsonl")
        wp.register_project("p", {"clips": {}, "captions": {},
                                  "effects": {}}, revision=0)
        ops = [{"op": "caption.set", "params": {
            "caption_id": "c1", "start_ms": 0, "end_ms": 10,
            "text": "x"}}]
        for _ in range(32):
            wp.plan_preview("p", 0, ops, actor_id="mcp:test")
        with self.assertRaises(Exception) as ctx:
            wp.plan_preview("p", 0, ops, actor_id="mcp:test")
        self.assertEqual(ctx.exception.code, "too_many_plans")

    # -- undo/snapshot/création idempotents --------------------------------

    def test_undo_idempotent_retry_and_restart(self):
        preview = self.preview()
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        self.apply_caption(preview)
        first = self.loop.undo("yc_demo", 4, idempotency_key="undo-1")
        self.assertEqual(first["result_revision"], 5)
        # Retry même clé, expected_revision périmée : rejeu, pas de
        # second undo.
        replay = self.loop.undo("yc_demo", 4, idempotency_key="undo-1")
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["result_revision"], 5)
        # Après redémarrage (nouvelle boucle, journal relu) : idem.
        loop2 = AgentLoop(self.tmp.name, actor_id="mcp:test")
        replay2 = loop2.undo("yc_demo", 4, idempotency_key="undo-1")
        self.assertTrue(replay2["replayed"])
        doc = json.loads(
            (self.bundle / "yourcut.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["revision"], 5)
        # Même clé pour redo : conflit.
        with self.assertRaises(AgentLoopError) as ctx:
            loop2.redo("yc_demo", 5, idempotency_key="undo-1")
        self.assertEqual(ctx.exception.code, "idempotency_conflict")

    def test_snapshot_and_create_replay(self):
        first = self.loop.snapshot("yc_demo", "avant", 3)
        replay = self.loop.snapshot("yc_demo", "avant", 3)
        self.assertFalse(first["replayed"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(first["snapshot_id"], replay["snapshot_id"])
        created = self.loop.create_project(
            {"name": "Short"}, idempotency_key="create-1")
        again = self.loop.create_project(
            {"name": "Short"}, idempotency_key="create-1")
        self.assertEqual(created["project_id"], again["project_id"])
        self.assertTrue(again["replayed"])
        bundles = list(Path(self.tmp.name).glob("*.yourcut"))
        self.assertEqual(len(bundles), 2)  # démo + un seul créé

    def test_two_loops_same_root_no_divergence(self):
        other = AgentLoop(self.tmp.name, actor_id="mcp:autre")
        preview = self.preview()
        self.inbox.approve(preview["plan_id"],
                           expected_hash=preview["plan_hash"])
        self.apply_caption(preview)  # révision 4 via loop
        # L'autre processus reconstruit depuis le journal au lieu de
        # déclarer le bundle divergé ou d'écraser.
        preview2 = other.plan_preview(
            "yc_demo", 4,
            [{"op": "caption.set", "params": {
                "caption_id": "cue_2", "start_ms": 2000, "end_ms": 3000,
                "text": "Suite"}}])
        self.assertEqual(preview2["base_revision"], 4)


class ColorReplayTest(unittest.TestCase):
    def test_color_update_create_replay_same_key(self):
        # color_update reconstruit remove+add après création : le rejeu
        # même clé/plan doit renvoyer le résultat, pas un conflit.
        with tempfile.TemporaryDirectory() as tmp:
            make_bundle(tmp)
            server = McpServer(tmp, ["quantum:yourcut:write"])
            self.addCleanup(server.close)
            server.handle({"jsonrpc": "2.0", "id": 0,
                           "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18",
                                      "clientInfo": {"name": "t"}}})

            def call(name, args):
                result = server.handle({
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": name,
                               "arguments": args}})["result"]
                return result["structuredContent"], result["isError"]

            ops = [{"op": "effect.add", "params": {
                "effect_id": "color_1", "clip_id": "clip_1",
                "effect_kind": "color", "intensity": 0.5}}]
            preview, is_error = call("yourcut.plan_preview", {
                "project_id": "yc_demo", "expected_revision": 3,
                "operations": ops})
            self.assertFalse(is_error, preview)
            ApprovalInbox(tmp).approve(
                preview["plan_id"],
                expected_hash=preview["plan_hash"])
            args = {"project_id": "yc_demo", "effect_id": "color_1",
                    "clip_id": "clip_1", "intensity": 0.5,
                    "plan_id": preview["plan_id"],
                    "plan_hash": preview["plan_hash"],
                    "expected_revision": 3,
                    "idempotency_key": "color-1"}
            payload, is_error = call("yourcut.color_update", args)
            self.assertFalse(is_error, payload)
            replay, is_error = call("yourcut.color_update", args)
            self.assertFalse(is_error, replay)
            self.assertTrue(replay["replayed"])
            self.assertEqual(replay["result_revision"], 4)


class AnnotationsTest(unittest.TestCase):
    def test_annotations_honest(self):
        by_name = {s["name"]: s["annotations"]
                   for s in WRITE_TOOL_SPECS + JOB_READ_SPECS}
        # plan_preview dépose une demande et crée un plan à chaque appel.
        self.assertFalse(by_name["yourcut.plan_preview"]["readOnlyHint"])
        self.assertFalse(by_name["yourcut.plan_preview"]["idempotentHint"])
        for name in ("yourcut.timeline_apply_operations",
                     "yourcut.clip_trim", "yourcut.captions_update",
                     "yourcut.effect_update", "yourcut.history_undo",
                     "yourcut.history_redo", "yourcut.job_cancel"):
            self.assertTrue(by_name[name]["destructiveHint"], name)
        for name in ("yourcut.project_create", "yourcut.effect_add",
                     "yourcut.project_snapshot", "yourcut.job_start"):
            self.assertFalse(by_name[name]["destructiveHint"], name)
        # Outils branchés à clé d'idempotence : rejeu sans effet.
        # voice_generate (adaptateur média, approbation renforcée
        # comme render_create) rejoue le résultat stocké à clé égale.
        for name in ("yourcut.clip_split", "yourcut.clip_move",
                     "yourcut.history_undo", "yourcut.project_create",
                     "yourcut.project_snapshot", "yourcut.render_create",
                     "yourcut.export_interchange",
                     "yourcut.voice_generate"):
            self.assertTrue(by_name[name]["idempotentHint"], name)
        self.assertFalse(
            by_name["yourcut.voice_generate"]["destructiveHint"])
        # asset_import branché (enregistrement unique, rejeu par
        # idempotency_key comme les autres actions renforcées).
        self.assertTrue(by_name["yourcut.asset_import"]["idempotentHint"])
        self.assertFalse(by_name["yourcut.asset_import"]["destructiveHint"])
        for name in ("yourcut.job_status", "yourcut.job_list"):
            self.assertTrue(by_name[name]["readOnlyHint"], name)


if __name__ == "__main__":
    unittest.main()
