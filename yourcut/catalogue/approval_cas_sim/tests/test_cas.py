"""Tests du prototype CAS durable d'approbation (simulation tmp, non câblé)."""
import dataclasses
import multiprocessing
import os
import pathlib
import tempfile
import threading
import unittest

from yourcut.catalogue.approval_cas_sim.store import (
    CasRefusal, CasStore, PreparedApproval,
)
from yourcut.catalogue.approval_scopes.inscription import (
    SCOPE_FULL, SCOPE_READ, SCOPE_WRITE,
)

KEY = b"cle-de-test-publique-approval-cas-sim-0123456789"
PLAN = {"plan_id": "plan-1"}
ARGS = {"platform": "yt", "account_id": "a1", "render_id": "r1",
        "visibility": "private"}


def _child_execute(path, prepared, journal, queue):
    """Processus réel : ouvre le magasin, tente l'exécution, rapporte."""
    store = CasStore.open(path, KEY)

    def effect(decision, idempotency_key):
        with open(journal, "a", encoding="utf-8") as handle:
            handle.write(idempotency_key + "\n")
        return {"done": True}

    try:
        store.execute(prepared, ARGS, PLAN, effect)
        queue.put("ok")
    except CasRefusal as exc:
        queue.put(exc.code)


class CasTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "cas.json")
        self.store = CasStore.create(
            self.path, KEY, state={}, granted_scopes=[SCOPE_WRITE])
        self.effects = []

    def effect(self, decision, idempotency_key):
        self.effects.append((decision.tool, idempotency_key))
        return {"done": True}

    def prepare(self, tool="publish_create", args=None, plan=None):
        return self.store.prepare(tool, ARGS if args is None else args,
                                  PLAN if plan is None else plan)

    def assertRefusal(self, code, fn, *args, **kw):
        with self.assertRaises(CasRefusal) as ctx:
            fn(*args, **kw)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class TestPrepareExecute(CasTestCase):
    def test_happy_path_receipt_and_durable_record(self):
        prepared = self.prepare()
        self.assertEqual(prepared.store_revision, 0)
        self.assertFalse(prepared.approved)
        receipt = self.store.execute(prepared, ARGS, PLAN, self.effect)
        self.assertEqual(receipt.tool, "publish_create")
        self.assertEqual(receipt.approval_level, "plan")
        self.assertEqual(receipt.idempotency_key, receipt.binding_hash)
        self.assertFalse(receipt.approved)
        self.assertTrue(receipt.simulated)
        self.assertEqual(len(self.effects), 1)
        # Redémarrage simulé : nouvelle instance, enregistrement relu.
        reopened = CasStore.open(self.path, KEY)
        snap = reopened.snapshot()
        self.assertEqual(snap.executed_count, 1)
        self.assertEqual(snap.revision, 0)  # l'exécution ne bouge pas l'état
        self.assertGreater(snap.generation, 1)

    def test_same_decision_executes_once_even_after_restart(self):
        prepared = self.prepare()
        self.store.execute(prepared, ARGS, PLAN, self.effect)
        self.assertRefusal("already_executed", self.store.execute,
                           prepared, ARGS, PLAN, self.effect)
        reopened = CasStore.open(self.path, KEY)
        self.assertRefusal("already_executed", reopened.execute,
                           prepared, ARGS, PLAN, self.effect)
        self.assertEqual(len(self.effects), 1)

    def test_prepare_insufficient_scope_refused(self):
        store = CasStore.create(os.path.join(self._tmp.name, "ro.json"), KEY,
                                state={}, granted_scopes=[SCOPE_READ])
        exc = self.assertRefusal("insufficient_scope", store.prepare,
                                 "publish_create", ARGS, PLAN)
        self.assertEqual(exc.static_ceiling, "enhanced")

    def test_effect_failure_records_nothing_retry_ok(self):
        prepared = self.prepare()

        def boom(decision, key):
            raise RuntimeError("effet en panne")

        with self.assertRaises(RuntimeError):
            self.store.execute(prepared, ARGS, PLAN, boom)
        self.assertEqual(self.store.snapshot().executed_count, 0)
        self.store.execute(prepared, ARGS, PLAN, self.effect)
        self.assertEqual(len(self.effects), 1)

    def test_effect_non_json_result_burns_execution(self):
        prepared = self.prepare()
        self.assertRefusal(
            "effect_result_not_json_execution_burned", self.store.execute,
            prepared, ARGS, PLAN, lambda d, k: {"x": object()})
        # L'effet a eu lieu : pas de rejeu possible.
        self.assertRefusal("already_executed", self.store.execute,
                           prepared, ARGS, PLAN, self.effect)
        self.assertEqual(self.effects, [])

    def test_capacity_fail_closed_no_eviction(self):
        path = os.path.join(self._tmp.name, "cap.json")
        store = CasStore.create(path, KEY, state={},
                                granted_scopes=[SCOPE_WRITE],
                                max_executions=1)
        first = store.prepare("publish_create", ARGS, PLAN)
        store.execute(first, ARGS, PLAN, self.effect)
        other_args = dict(ARGS, render_id="r2")
        second = store.prepare("publish_create", other_args, PLAN)
        self.assertRefusal("cas_store_capacity", store.execute,
                           second, other_args, PLAN, self.effect)
        self.assertEqual(len(self.effects), 1)


class TestStateChangedRefusals(CasTestCase):
    def test_scope_revoked_between_prepare_and_execute(self):
        prepared = self.prepare()
        other = CasStore.open(self.path, KEY)  # autre instance/processus
        other.revoke_scope(SCOPE_WRITE)
        exc = self.assertRefusal("insufficient_scope", self.store.execute,
                                 prepared, ARGS, PLAN, self.effect)
        self.assertEqual(exc.static_ceiling, "enhanced")
        self.assertEqual(self.effects, [])
        # Ré-accorder ne ressuscite pas l'ancien prepare (révision CAS).
        other.grant_scope(SCOPE_WRITE)
        self.assertRefusal("state_revision_changed", self.store.execute,
                           prepared, ARGS, PLAN, self.effect)
        self.assertEqual(self.effects, [])
        # Nouveau prepare sur l'état courant : exécution possible.
        self.store.execute(self.prepare(), ARGS, PLAN, self.effect)
        self.assertEqual(len(self.effects), 1)

    def test_hash_changed_arguments_refused(self):
        prepared = self.prepare()
        changed = dict(ARGS, render_id="r2")  # même niveau, hash différent
        self.assertRefusal("binding_hash_changed_state_or_arguments",
                           self.store.execute, prepared, changed, PLAN,
                           self.effect)
        self.assertEqual(self.effects, [])

    def test_hash_changed_plan_refused(self):
        prepared = self.prepare()
        self.assertRefusal("binding_hash_changed_state_or_arguments",
                           self.store.execute, prepared, ARGS,
                           {"plan_id": "plan-2"}, self.effect)
        self.assertEqual(self.effects, [])

    def test_level_reevaluated_refused(self):
        store = CasStore.create(
            os.path.join(self._tmp.name, "lvl.json"), KEY,
            state={"revision": 3, "current_visibility": "draft"},
            granted_scopes=[SCOPE_WRITE])
        args = {"publish_id": "p1"}
        prepared = store.prepare("publish_update", args, PLAN)
        self.assertEqual(prepared.decision.approval_level, "plan")
        # Brouillon devenu public, révision policy inchangée : enhanced.
        store.set_state({"revision": 3, "current_visibility": "public"})
        self.assertRefusal("level_changed_on_reevaluation", store.execute,
                           prepared, args, PLAN, self.effect)
        self.assertEqual(self.effects, [])

    def test_revision_only_change_refused_by_cas(self):
        prepared = self.prepare()
        # Réécriture à contenu égal : niveau et hash inchangés, mais la
        # révision durable a avancé — le CAS refuse quand même.
        self.assertEqual(self.store.set_state({}), 1)
        self.assertRefusal("state_revision_changed", self.store.execute,
                           prepared, ARGS, PLAN, self.effect)
        self.assertEqual(self.effects, [])

    def test_state_content_change_refused(self):
        prepared = self.prepare()
        self.store.set_state({"compteur": 1})
        with self.assertRaises(CasRefusal) as ctx:
            self.store.execute(prepared, ARGS, PLAN, self.effect)
        self.assertIn(ctx.exception.code, (
            "binding_hash_changed_state_or_arguments",
            "state_revision_changed"))
        self.assertEqual(self.effects, [])

    def test_forged_prepared_refused(self):
        store = CasStore.create(
            os.path.join(self._tmp.name, "forge.json"), KEY,
            state={"revision": 3}, granted_scopes=[SCOPE_WRITE])
        args = {"publish_id": "p1"}
        prepared = store.prepare("publish_cancel", args, PLAN)
        self.assertEqual(prepared.decision.approval_level, "enhanced")
        forged = PreparedApproval(
            decision=dataclasses.replace(prepared.decision,
                                         approval_level="plan"),
            store_revision=prepared.store_revision)
        self.assertRefusal("resolved_level_outside_inscribed_range",
                           store.execute, forged, args, PLAN, self.effect)
        stale = PreparedApproval(decision=prepared.decision,
                                 store_revision=99)
        self.assertRefusal("state_revision_changed", store.execute,
                           stale, args, PLAN, self.effect)
        self.assertRefusal("invalid_prepared_approval", store.execute,
                           {"decision": prepared.decision}, args, PLAN,
                           self.effect)
        bool_rev = PreparedApproval(decision=prepared.decision,
                                    store_revision=True)
        self.assertRefusal("invalid_prepared_approval", store.execute,
                           bool_rev, args, PLAN, self.effect)
        self.assertEqual(self.effects, [])


class TestConcurrency(CasTestCase):
    def test_threads_same_instance_exactly_one(self):
        prepared = self.prepare()
        results = []

        def run():
            try:
                self.store.execute(prepared, ARGS, PLAN, self.effect)
                results.append("ok")
            except CasRefusal as exc:
                results.append(exc.code)

        threads = [threading.Thread(target=run) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("already_executed"), 15)
        self.assertEqual(len(self.effects), 1)

    def test_two_instances_same_file_exactly_one(self):
        prepared = self.prepare()
        stores = [self.store, CasStore.open(self.path, KEY)]
        results = []

        def run(store):
            try:
                store.execute(prepared, ARGS, PLAN, self.effect)
                results.append("ok")
            except CasRefusal as exc:
                results.append(exc.code)

        threads = [threading.Thread(target=run, args=(stores[i % 2],))
                   for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(len(self.effects), 1)

    def test_real_processes_exactly_one_effect(self):
        prepared = self.prepare()
        journal = os.path.join(self._tmp.name, "journal.txt")
        ctx = multiprocessing.get_context("fork")
        queue = ctx.Queue()
        procs = [ctx.Process(target=_child_execute,
                             args=(self.path, prepared, journal, queue))
                 for _ in range(8)]
        for p in procs:
            p.start()
        results = [queue.get(timeout=30) for _ in procs]
        for p in procs:
            p.join(timeout=30)
            self.assertEqual(p.exitcode, 0)
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(results.count("already_executed"), 7)
        with open(journal, encoding="utf-8") as handle:
            lines = handle.read().strip().splitlines()
        self.assertEqual(lines, [prepared.decision.binding_hash])
        self.assertEqual(self.store.snapshot().executed_count, 1)


class TestDurabilityFailClosed(CasTestCase):
    def test_create_existing_and_open_missing_refused(self):
        self.assertRefusal("cas_store_exists", CasStore.create,
                           self.path, KEY, state={}, granted_scopes=[])
        self.assertRefusal("cas_store_missing", CasStore.open,
                           os.path.join(self._tmp.name, "absent.json"), KEY)

    def test_tampered_snapshot_integrity_refused(self):
        # Forger un scope full dans le fichier : MAC invalide, refus.
        with open(self.path, encoding="utf-8") as handle:
            text = handle.read()
        forged = text.replace(SCOPE_WRITE, SCOPE_FULL)
        self.assertNotEqual(forged, text)
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(forged)
        os.chmod(self.path, 0o600)
        self.assertRefusal("cas_store_integrity", CasStore.open,
                           self.path, KEY)

    def test_truncated_and_duplicate_keys_refused(self):
        with open(self.path, "wb") as handle:
            handle.write(b'{"version":')
        os.chmod(self.path, 0o600)
        self.assertRefusal("cas_store_corrupt", CasStore.open, self.path, KEY)
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write('{"a":1,"a":2}')
        os.chmod(self.path, 0o600)
        self.assertRefusal("cas_store_corrupt", CasStore.open, self.path, KEY)

    def test_symlink_and_wide_permissions_refused(self):
        link = os.path.join(self._tmp.name, "lien.json")
        os.symlink(self.path, link)
        self.assertRefusal("cas_store_integrity", CasStore.open, link, KEY)
        os.chmod(self.path, 0o644)
        self.assertRefusal("cas_store_permissions", CasStore.open,
                           self.path, KEY)

    def test_wrong_key_refused(self):
        self.assertRefusal("cas_store_key_mismatch", CasStore.open,
                           self.path, b"autre-cle-de-test-publique-0123456789ab")

    def test_rollback_detected_with_min_generation(self):
        prepared = self.prepare()
        self.store.execute(prepared, ARGS, PLAN, self.effect)
        generation = self.store.snapshot().generation
        with open(self.path, "rb") as handle:
            current = handle.read()
        # Restaurer un instantané authentique plus ancien (avant exécution)
        # serait indétectable sans ancre ; avec min_generation, refus.
        path2 = os.path.join(self._tmp.name, "rollback.json")
        store2 = CasStore.create(path2, KEY, state={},
                                 granted_scopes=[SCOPE_WRITE])
        with open(path2, "rb") as handle:
            old = handle.read()
        store2.set_state({"x": 1})
        with open(path2, "wb") as handle:
            handle.write(old)
        os.chmod(path2, 0o600)
        self.assertRefusal("cas_store_rollback", CasStore.open, path2, KEY,
                           min_generation=2)
        self.assertGreater(generation, 1)
        self.assertTrue(current)

    def test_invalid_inputs_refused(self):
        base = os.path.join(self._tmp.name, "bad.json")
        self.assertRefusal("invalid_argument", CasStore.create, base,
                           b"trop-courte", state={}, granted_scopes=[])
        self.assertRefusal("unknown_or_wildcard_scope", CasStore.create,
                           base, KEY, state={},
                           granted_scopes=["quantum:*"])
        self.assertRefusal("invalid_argument", CasStore.create, base, KEY,
                           state=[], granted_scopes=[])
        self.assertRefusal("invalid_argument", CasStore.create, base, KEY,
                           state={"x": float("nan")}, granted_scopes=[])
        self.assertRefusal("invalid_argument", CasStore.create, base, KEY,
                           state={1: "x"}, granted_scopes=[])
        self.assertRefusal("unknown_or_wildcard_scope",
                           self.store.revoke_scope, "enhanced")
        prepared = self.prepare()
        self.assertRefusal("effect_must_be_callable", self.store.execute,
                           prepared, ARGS, PLAN, None)

    def test_grant_revoke_idempotent_no_revision_bump(self):
        self.assertEqual(self.store.grant_scope(SCOPE_WRITE), 0)
        self.assertEqual(self.store.revoke_scope(SCOPE_READ), 0)
        self.assertEqual(self.store.grant_scope(SCOPE_READ), 1)
        self.assertEqual(self.store.revoke_scope(SCOPE_READ), 2)
        snap = self.store.snapshot()
        self.assertEqual(snap.granted_scopes, frozenset({SCOPE_WRITE}))

    def test_snapshot_isolated_copy(self):
        snap = self.store.snapshot()
        snap.state["injecte"] = True
        self.assertEqual(self.store.snapshot().state, {})

    def test_no_product_imports_no_mint(self):
        import ast
        source = pathlib.Path(__file__).resolve().parent.parent / "store.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
            elif isinstance(node, ast.FunctionDef):
                self.assertNotEqual(node.name, "mint")
        for name in imported:
            self.assertFalse(name.startswith(("yourcut.mcp", "yourcut.core")),
                             name)


if __name__ == "__main__":
    unittest.main()
