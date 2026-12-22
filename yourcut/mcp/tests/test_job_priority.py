"""``yourcut.job_priority_set`` bout en bout : core, MCP, CLI.

Preuve centrale (evidence-based) : l'ordre réel d'exécution suit la
priorité posée, y compris quand le changement vient d'un autre
processus (CLI attachée au store pendant que le propriétaire vit).
Aucun réseau, aucun déploiement MCP Quantum.
"""
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from yourcut.mcp.jobs import JobError, JobManager
from yourcut.mcp.registry_tools import CanonicalToolError, CanonicalTools
from yourcut.mcp.server import McpServer

REPO = Path(__file__).resolve().parents[3]


def wait_terminal(manager, job_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = manager.status(job_id)
        if status["status"] in ("succeeded", "failed", "cancelled"):
            return status
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} non terminé")


class BlockingQueue:
    """1 worker bloqué, puis des jobs en file dont on note l'ordre."""

    def __init__(self, manager):
        self.manager = manager
        self.started = threading.Event()
        self.release = threading.Event()
        self.order = []
        manager.register("block", self._block)
        manager.register("note", self._note)

    def _block(self, ctx, params):
        self.started.set()
        assert self.release.wait(10)
        self.order.append("block")
        return {"ok": True}

    def _note(self, ctx, params):
        self.order.append(params["name"])
        return {"name": params["name"]}

    def fill(self, names_priorities):
        blocker = self.manager.start("block", {}, idempotency_key="block")
        assert self.started.wait(5)
        jobs = {}
        for name, priority in names_priorities:
            jobs[name] = self.manager.start(
                "note", {"name": name}, idempotency_key=f"k-{name}",
                priority=priority)
        return blocker, jobs

    def drain(self, blocker, jobs):
        self.release.set()
        wait_terminal(self.manager, blocker["job_id"])
        for job in jobs.values():
            wait_terminal(self.manager, job["job_id"])
        return self.order


class JobPriorityCoreTest(unittest.TestCase):
    def test_set_priority_reorders_real_execution(self):
        manager = JobManager(max_workers=1)
        self.addCleanup(manager.close)
        queue = BlockingQueue(manager)
        blocker, jobs = queue.fill(
            [("a", 0), ("b", 0), ("c", 0)])
        # FIFO initial : a, b, c. Promouvoir c, rétrograder a.
        out = manager.set_priority(jobs["c"]["job_id"], 10)
        self.assertEqual((out["previous_priority"], out["priority"],
                          out["queue_position"], out["queued_total"]),
                         (0, 10, 1, 3))
        out = manager.set_priority(jobs["a"]["job_id"], -5)
        self.assertEqual(out["queue_position"], 3)
        status = manager.status(jobs["b"]["job_id"])
        self.assertEqual((status["priority"],
                          status["queue_position"]), (0, 2))
        self.assertEqual(queue.drain(blocker, jobs),
                         ["block", "c", "b", "a"])

    def test_initial_priority_and_fifo_tiebreak(self):
        manager = JobManager(max_workers=1)
        self.addCleanup(manager.close)
        queue = BlockingQueue(manager)
        blocker, jobs = queue.fill(
            [("low", -1), ("hi1", 5), ("hi2", 5), ("mid", 0)])
        self.assertEqual(queue.drain(blocker, jobs),
                         ["block", "hi1", "hi2", "mid", "low"])

    def test_refusals_typed_no_fake_success(self):
        manager = JobManager(max_workers=1)
        self.addCleanup(manager.close)
        queue = BlockingQueue(manager)
        blocker, jobs = queue.fill([("a", 0)])
        for bad in (11, -11, 1.5, True, "3", None):
            with self.assertRaises(JobError) as ctx:
                manager.set_priority(jobs["a"]["job_id"], bad)
            self.assertEqual(ctx.exception.code, "invalid_argument")
        with self.assertRaises(JobError) as ctx:
            manager.set_priority("job_" + "0" * 24, 3)
        self.assertEqual(ctx.exception.code, "job_not_found")
        # En cours : refusé, priorité inchangée.
        with self.assertRaises(JobError) as ctx:
            manager.set_priority(blocker["job_id"], 10)
        self.assertEqual(ctx.exception.code, "job_not_queued")
        queue.drain(blocker, jobs)
        # Terminé : refusé aussi.
        with self.assertRaises(JobError) as ctx:
            manager.set_priority(jobs["a"]["job_id"], 10)
        self.assertEqual(ctx.exception.code, "job_not_queued")
        # Démarrage avec priorité invalide : rien créé.
        with self.assertRaises(JobError):
            manager.start("note", {"name": "x"},
                          idempotency_key="bad", priority=99)

    def test_priority_persisted_and_old_store_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / ".yourcut-mcp" / "jobs.json"
            manager = JobManager(max_workers=1, store_path=store)
            queue = BlockingQueue(manager)
            blocker, jobs = queue.fill([("a", 0), ("b", 0)])
            manager.set_priority(jobs["b"]["job_id"], 7)
            entries = {e["job_id"]: e for e in json.loads(
                store.read_text(encoding="utf-8"))["jobs"]}
            self.assertEqual(entries[jobs["b"]["job_id"]]["priority"], 7)
            self.assertIn("seq", entries[jobs["b"]["job_id"]])
            queue.drain(blocker, jobs)
            manager.close()
            reloaded = JobManager(max_workers=1, store_path=store)
            self.addCleanup(reloaded.close)
            self.assertEqual(
                reloaded.status(jobs["b"]["job_id"])["priority"], 7)
            # Rejeu idempotent d'un job d'avant (priorité 0, hash
            # historique) : même job, pas de conflit.
            reloaded.register("note", lambda ctx, p: {"name": p["name"]})
            replay = reloaded.start("note", {"name": "a"},
                                    idempotency_key="k-a")
            self.assertTrue(replay["replayed"])


class JobPriorityAttachedCliTest(unittest.TestCase):
    """CLI subprocess pendant que le propriétaire de la file vit."""

    def test_cli_priority_change_reorders_live_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / ".yourcut-mcp" / "jobs.json"
            manager = JobManager(max_workers=1, store_path=store)
            self.addCleanup(manager.close)
            queue = BlockingQueue(manager)
            blocker, jobs = queue.fill([("a", 0), ("b", 0)])
            # Appel CLI réel, autre processus : attaché au store.
            proc = subprocess.run(
                [sys.executable, "-m", "yourcut.cli", "--root", tmp,
                 "--scope", "quantum:yourcut:write", "--json",
                 "call", "yourcut.job_priority_set", "--args",
                 json.dumps({"job_id": jobs["b"]["job_id"],
                             "priority": 10})],
                cwd=REPO, capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual((payload["priority"],
                              payload["previous_priority"],
                              payload["queue_position"]), (10, 0, 1))
            # Le propriétaire exécute b avant a : pas un faux succès.
            self.assertEqual(queue.drain(blocker, jobs),
                             ["block", "b", "a"])

    def test_attached_manager_never_interrupts_or_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / ".yourcut-mcp" / "jobs.json"
            owner = JobManager(max_workers=1, store_path=store)
            self.addCleanup(owner.close)
            queue = BlockingQueue(owner)
            blocker, jobs = queue.fill([("a", 0)])
            attached = JobManager(max_workers=1, store_path=store)
            self.addCleanup(attached.close)
            self.assertTrue(attached.attached)
            # Pas de conversion job_interrupted par l'attaché.
            self.assertEqual(
                attached.status(jobs["a"]["job_id"])["status"],
                "queued")
            attached.register("note", lambda ctx, p: {})
            with self.assertRaises(JobError) as ctx:
                attached.start("note", {}, idempotency_key="x")
            self.assertEqual(ctx.exception.code, "job_store_owned")
            attached.close()  # n'annule rien chez le propriétaire
            self.assertEqual(
                owner.status(jobs["a"]["job_id"])["status"], "queued")
            self.assertEqual(queue.drain(blocker, jobs),
                             ["block", "a"])


class JobPriorityMcpTest(unittest.TestCase):
    def call(self, server, msg_id, name, arguments):
        resp = server.handle({
            "jsonrpc": "2.0", "id": msg_id, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}})
        return resp["result"]

    def test_mcp_write_scope_and_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = McpServer(tmp, ["quantum:yourcut:write"])
            self.addCleanup(server.close)
            server.handle({"jsonrpc": "2.0", "id": 0,
                           "method": "initialize",
                           "params": {"protocolVersion": "2025-03-26",
                                      "clientInfo": {"name": "test"}}})
            # Job qa_report en file derrière... pas de bloqueur MCP :
            # on pose la priorité sur un job inconnu (refus typé) et
            # on vérifie schéma/scope via tools/list + appel invalide.
            tools = server.handle({
                "jsonrpc": "2.0", "id": 1, "method": "tools/list",
                "params": {}})["result"]["tools"]
            spec = next(t for t in tools
                        if t["name"] == "yourcut.job_priority_set")
            self.assertEqual(spec["_meta"]["quantum/scope"],
                             "quantum:yourcut:write")
            self.assertEqual(
                spec["inputSchema"]["properties"]["priority"],
                {"type": "integer", "minimum": -10, "maximum": 10})
            result = self.call(server, 2, "yourcut.job_priority_set",
                               {"job_id": "job_" + "0" * 24,
                                "priority": 3})
            self.assertTrue(result["isError"])
            self.assertEqual(
                result["structuredContent"]["error"]["code"],
                "job_not_found")
            result = self.call(server, 3, "yourcut.job_priority_set",
                               {"job_id": "job_" + "0" * 24,
                                "priority": 99})
            self.assertEqual(
                result["structuredContent"]["error"]["code"],
                "invalid_argument")

    def test_mcp_read_only_scope_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = McpServer(tmp)  # lecture seule par défaut
            self.addCleanup(server.close)
            server.handle({"jsonrpc": "2.0", "id": 0,
                           "method": "initialize",
                           "params": {"protocolVersion": "2025-03-26",
                                      "clientInfo": {"name": "test"}}})
            result = self.call(server, 1, "yourcut.job_priority_set",
                               {"job_id": "job_" + "0" * 24,
                                "priority": 3})
            self.assertTrue(result["isError"])
            error = result["structuredContent"]["error"]
            self.assertEqual(error["code"], "insufficient_scope")
            self.assertEqual(error["missing_scope"],
                             "quantum:yourcut:write")

    def test_canonical_without_live_manager_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = CanonicalTools(tmp)  # aucun JobManager injecté
            with self.assertRaises(CanonicalToolError) as ctx:
                tools.call("yourcut.job_priority_set",
                           {"job_id": "job_" + "0" * 24, "priority": 1})
            self.assertEqual(ctx.exception.code, "engine_unavailable")


if __name__ == "__main__":
    unittest.main()
