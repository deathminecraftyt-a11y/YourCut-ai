"""Tests du prototype résolveur d'approbation par appel (dry-run, non câblé)."""
import dataclasses
import pathlib
import threading
import unittest

from yourcut.catalogue.approval_policy.policy import Decision
from yourcut.catalogue.approval_scopes.inscription import (
    SCOPE_FULL, SCOPE_READ, SCOPE_WRITE,
)
from yourcut.catalogue.approval_resolver_sim.resolver import (
    CallDecision, ResolverRefusal, SimulatedExecutor,
    revalidate_before_execute, resolve_call, static_ceiling,
)

PLAN = {"plan_id": "plan-1"}
READ_NONE = {
    "publish_list", "qa_file_check", "template_list",
    "automation_rule_list", "automation_rule_check",
    "project_archive_list",
}
WRITE_DYNAMIC = {
    "publish_create", "publish_update", "thumbnail_generate",
    "publish_metadata_generate", "job_priority_set", "template_apply",
    "automation_rule_create", "project_archive_create",
}
WRITE_ENHANCED = {"publish_cancel", "project_archive_restore"}


def publish_create(visibility="private", **extra):
    args = {"platform": "yt", "account_id": "a1", "render_id": "r1",
            "visibility": visibility}
    args.update(extra)
    return args


# Appel valide minimal par outil : (scope accordé, arguments, état, niveau)
VALID_CALLS = {
    "publish_create": ([SCOPE_WRITE], publish_create(), {}, "plan"),
    "publish_update": ([SCOPE_WRITE], {"publish_id": "p1"},
                       {"revision": 3, "current_visibility": "draft"},
                       "plan"),
    "publish_cancel": ([SCOPE_WRITE], {"publish_id": "p1"},
                       {"revision": 3}, "enhanced"),
    "publish_list": ([SCOPE_READ], {}, {}, "none"),
    "thumbnail_generate": ([SCOPE_WRITE],
                           {"model_source": "local_installed"}, {}, "plan"),
    "publish_metadata_generate": ([SCOPE_WRITE],
                                  {"model_source": "local_installed"}, {},
                                  "plan"),
    "job_priority_set": ([SCOPE_WRITE], {"job_id": "j1"},
                         {"actor_id": "u1", "job_owner_id": "u1",
                          "job_project_id": "pr1",
                          "current_project_id": "pr1",
                          "actor_project_ids": ["pr1"]}, "plan"),
    "qa_file_check": ([SCOPE_READ],
                      {"asset_id": "as1", "expected_asset_hash": "h1"},
                      {"asset_project_id": "pr1", "project_id": "pr1",
                       "asset_hash": "h1", "file_size_bytes": 10}, "none"),
    "template_apply": ([SCOPE_WRITE], {"template_id": "t1"},
                       {"template_definition": {
                           "definition_hash": "d1", "source": "internal"}},
                       "plan"),
    "template_list": ([SCOPE_READ], {}, {}, "none"),
    "automation_rule_create": ([SCOPE_WRITE],
                               {"actions": ["render_create"]}, {}, "plan"),
    "automation_rule_list": ([SCOPE_READ], {}, {}, "none"),
    "automation_rule_check": ([SCOPE_READ], {}, {}, "none"),
    "project_archive_create": ([SCOPE_WRITE],
                               {"destination": "internal"}, {}, "plan"),
    "project_archive_list": ([SCOPE_READ], {}, {}, "none"),
    "project_archive_restore": ([SCOPE_WRITE], {"archive_id": "ar1"},
                                {"revision": 1}, "enhanced"),
}


class TestResolveCall(unittest.TestCase):
    def test_all_16_tools_resolve_bounded(self):
        self.assertEqual(set(VALID_CALLS),
                         READ_NONE | WRITE_DYNAMIC | WRITE_ENHANCED)
        for tool, (granted, args, state, level) in VALID_CALLS.items():
            decision = resolve_call(tool, granted, args, state, PLAN)
            self.assertEqual(decision.approval_level, level, tool)
            self.assertEqual(decision.mcp_name, "yourcut." + tool, tool)
            self.assertFalse(decision.approved, tool)
            self.assertFalse(decision.scope_grants_approval, tool)
            self.assertTrue(decision.dry_run, tool)
            self.assertEqual(decision.approval_required, level != "none",
                             tool)

    def test_dynamic_level_depends_on_arguments_and_state(self):
        private = resolve_call("publish_create", [SCOPE_WRITE],
                               publish_create("private"), {}, PLAN)
        public = resolve_call("publish_create", [SCOPE_WRITE],
                              publish_create("public"), {}, PLAN)
        scheduled = resolve_call(
            "publish_create", [SCOPE_WRITE],
            publish_create("private", schedule_at="2026-12-25T10:00:00Z"),
            {}, PLAN)
        self.assertEqual(private.approval_level, "plan")
        self.assertEqual(public.approval_level, "enhanced")
        self.assertEqual(scheduled.approval_level, "enhanced")
        self.assertTrue(private.dynamic)
        self.assertEqual((private.approval_min, private.approval_max),
                         ("plan", "enhanced"))
        # Même outil, deux niveaux, deux hash liants distincts.
        self.assertNotEqual(private.binding_hash, public.binding_hash)

    def test_write_covers_read_and_full_covers_both(self):
        for granted in ([SCOPE_READ], [SCOPE_WRITE], [SCOPE_FULL]):
            decision = resolve_call("publish_list", granted, {}, {}, PLAN)
            self.assertEqual(decision.approval_level, "none")
        decision = resolve_call("publish_create", [SCOPE_FULL],
                                publish_create("public"), {}, PLAN)
        self.assertEqual(decision.approval_level, "enhanced")

    def test_scope_never_grants_approval_even_full(self):
        decision = resolve_call("publish_cancel", [SCOPE_FULL],
                                {"publish_id": "p1"}, {"revision": 1}, PLAN)
        self.assertTrue(decision.approval_required)
        self.assertFalse(decision.approved)
        self.assertFalse(decision.scope_grants_approval)
        # Aucune preuve émise par ce prototype.
        self.assertFalse(hasattr(decision, "proof"))
        self.assertFalse(hasattr(decision, "approval_proof"))

    def test_insufficient_scope_refused_before_resolution(self):
        calls = []

        def spy(tool, args, state, plan):
            calls.append(tool)
            raise AssertionError("résolveur appelé malgré scope insuffisant")

        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("publish_create", [SCOPE_READ], publish_create(),
                         {}, PLAN, resolver=spy)
        self.assertEqual(ctx.exception.code, "insufficient_scope")
        self.assertEqual(ctx.exception.static_ceiling, "enhanced")
        self.assertEqual(calls, [])
        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("publish_create", [], publish_create(), {}, PLAN)
        self.assertEqual(ctx.exception.code, "insufficient_scope")

    def test_invalid_granted_scopes_refused(self):
        for granted in (SCOPE_WRITE, None, 42,
                        ["quantum:yourcut:enhanced"], ["quantum:*"],
                        ["quantum:search:write"], ["Quantum:YourCut:Write"],
                        [123], [SCOPE_WRITE, "quantum:yourcut:admin"],
                        {SCOPE_WRITE: False}):
            with self.assertRaises(ResolverRefusal, msg=repr(granted)):
                resolve_call("publish_create", granted, publish_create(),
                             {}, PLAN)

    def test_unknown_wildcard_and_prefixed_tools_refused(self):
        for tool in ("automation_rule_*", "*", "automation_rule_delete",
                     "yourcut.publish_create", "Publish_Create",
                     " publish_create", "", None, 42):
            with self.assertRaises(ResolverRefusal, msg=repr(tool)):
                resolve_call(tool, [SCOPE_FULL], {}, {}, PLAN)
            with self.assertRaises(ResolverRefusal, msg=repr(tool)):
                static_ceiling(tool)


class TestCeilingFailClosed(unittest.TestCase):
    def test_static_ceiling_never_plan(self):
        for tool in WRITE_DYNAMIC | WRITE_ENHANCED:
            self.assertEqual(static_ceiling(tool), "enhanced", tool)
        for tool in READ_NONE:
            self.assertEqual(static_ceiling(tool), "none", tool)

    def test_policy_refusal_falls_back_to_enhanced_ceiling(self):
        args = publish_create()
        del args["visibility"]  # visibilité absente : refus policy
        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("publish_create", [SCOPE_WRITE], args, {}, PLAN)
        self.assertEqual(ctx.exception.code,
                         "missing_or_invalid_visibility")
        self.assertEqual(ctx.exception.static_ceiling, "enhanced")
        self.assertTrue(ctx.exception.approval_required_at_ceiling)

    def test_resolver_unavailable_fails_closed_at_ceiling(self):
        def boom(tool, args, state, plan):
            raise RuntimeError("panne simulée")

        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("thumbnail_generate", [SCOPE_WRITE],
                         {"model_source": "local_installed"}, {}, PLAN,
                         resolver=boom)
        self.assertEqual(ctx.exception.code,
                         "resolver_unavailable_fail_closed")
        self.assertEqual(ctx.exception.static_ceiling, "enhanced")
        # Lecture : plafond none, mais refus quand même (pas de passe-droit).
        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("publish_list", [SCOPE_READ], {}, {}, PLAN,
                         resolver=boom)
        self.assertEqual(ctx.exception.static_ceiling, "none")
        self.assertFalse(ctx.exception.approval_required_at_ceiling)

    def test_resolver_drift_outside_bounds_refused(self):
        def fake(level):
            def resolver(tool, args, state, plan):
                return Decision(tool, level, "approval-policy/1",
                                "0" * 64, ("fake",), None)
            return resolver

        # Rétrogradation : renforcé fixe rendu en plan.
        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("publish_cancel", [SCOPE_WRITE],
                         {"publish_id": "p1"}, {"revision": 1}, PLAN,
                         resolver=fake("plan"))
        self.assertEqual(ctx.exception.code,
                         "resolved_level_outside_inscribed_range")
        self.assertEqual(ctx.exception.static_ceiling, "enhanced")
        # Dérive au-dessus du maximum : lecture rendue en enhanced.
        with self.assertRaises(ResolverRefusal) as ctx:
            resolve_call("publish_list", [SCOPE_READ], {}, {}, PLAN,
                         resolver=fake("enhanced"))
        self.assertEqual(ctx.exception.code,
                         "resolved_level_outside_inscribed_range")
        # Écriture dynamique rendue en none : sous le minimum.
        with self.assertRaises(ResolverRefusal):
            resolve_call("publish_create", [SCOPE_WRITE], publish_create(),
                         {}, PLAN, resolver=fake("none"))

    def test_resolver_incoherent_decision_refused(self):
        base = dict(tool="publish_create", level="plan",
                    policy_version="approval-policy/1",
                    binding_hash="0" * 64, reasons=("r",),
                    state_revision=None)
        variants = [
            "pas une décision",
            Decision(**{**base, "tool": "publish_cancel"}),
            Decision(**{**base, "policy_version": "approval-policy/2"}),
            Decision(**{**base, "level": "admin"}),
            Decision(**{**base, "binding_hash": "xyz"}),
            Decision(**{**base, "reasons": "r"}),
            Decision(**{**base, "reasons": ()}),
            Decision(**{**base, "reasons": ("secret value!",)}),
            Decision(**{**base, "state_revision": -1}),
            Decision(**{**base, "state_revision": True}),
        ]
        for variant in variants:
            with self.assertRaises(ResolverRefusal, msg=repr(variant)):
                resolve_call("publish_create", [SCOPE_WRITE],
                             publish_create(), {}, PLAN,
                             resolver=lambda *a, v=variant: v)


class TestRevalidateStateChanged(unittest.TestCase):
    def test_unchanged_revalidates(self):
        decision = resolve_call("publish_create", [SCOPE_WRITE],
                                publish_create(), {}, PLAN)
        fresh = revalidate_before_execute(decision, [SCOPE_WRITE],
                                          publish_create(), {}, PLAN)
        self.assertEqual(fresh, decision)

    def test_revision_changed_refused(self):
        args = {"publish_id": "p1"}
        decision = resolve_call(
            "publish_update", [SCOPE_WRITE], args,
            {"revision": 3, "current_visibility": "draft"}, PLAN)
        with self.assertRaises(ResolverRefusal) as ctx:
            revalidate_before_execute(
                decision, [SCOPE_WRITE], args,
                {"revision": 4, "current_visibility": "draft"}, PLAN)
        self.assertEqual(ctx.exception.code, "state_revision_changed")
        self.assertEqual(ctx.exception.static_ceiling, "enhanced")

    def test_level_changed_on_reevaluation_refused(self):
        # Même révision déclarée, mais brouillon devenu public entre-temps :
        # le niveau réévalué passe plan -> enhanced, refus.
        args = {"publish_id": "p1"}
        decision = resolve_call(
            "publish_update", [SCOPE_WRITE], args,
            {"revision": 3, "current_visibility": "draft"}, PLAN)
        self.assertEqual(decision.approval_level, "plan")
        with self.assertRaises(ResolverRefusal) as ctx:
            revalidate_before_execute(
                decision, [SCOPE_WRITE], args,
                {"revision": 3, "current_visibility": "public"}, PLAN)
        self.assertEqual(ctx.exception.code,
                         "level_changed_on_reevaluation")

    def test_state_changed_same_level_refused_by_hash(self):
        decision = resolve_call("publish_create", [SCOPE_WRITE],
                                publish_create(), {"note": "a"}, PLAN)
        with self.assertRaises(ResolverRefusal) as ctx:
            revalidate_before_execute(decision, [SCOPE_WRITE],
                                      publish_create(), {"note": "b"}, PLAN)
        self.assertEqual(ctx.exception.code,
                         "binding_hash_changed_state_or_arguments")

    def test_arguments_or_plan_changed_refused_by_hash(self):
        decision = resolve_call("publish_create", [SCOPE_WRITE],
                                publish_create("private"), {}, PLAN)
        # private -> draft : même niveau plan, hash différent.
        with self.assertRaises(ResolverRefusal):
            revalidate_before_execute(decision, [SCOPE_WRITE],
                                      publish_create("draft"), {}, PLAN)
        with self.assertRaises(ResolverRefusal):
            revalidate_before_execute(decision, [SCOPE_WRITE],
                                      publish_create("private"), {},
                                      {"plan_id": "plan-2"})

    def test_scope_revoked_before_execute_refused(self):
        decision = resolve_call("publish_create", [SCOPE_WRITE],
                                publish_create(), {}, PLAN)
        for granted in ([SCOPE_READ], [], ["quantum:yourcut:enhanced"]):
            with self.assertRaises(ResolverRefusal, msg=repr(granted)):
                revalidate_before_execute(decision, granted,
                                          publish_create(), {}, PLAN)

    def test_forged_claimed_decision_refused(self):
        decision = resolve_call("publish_cancel", [SCOPE_WRITE],
                                {"publish_id": "p1"}, {"revision": 1}, PLAN)
        args, state = {"publish_id": "p1"}, {"revision": 1}
        forged = [
            dataclasses.replace(decision, approval_level="plan"),
            dataclasses.replace(decision, binding_hash="0" * 64),
            dataclasses.replace(decision, required_scope=SCOPE_READ),
            dataclasses.replace(decision, static_ceiling="plan"),
            dataclasses.replace(decision, approval_max="plan"),
            dataclasses.replace(decision, policy_version="approval-policy/2"),
            "pas une décision",
            None,
        ]
        for claim in forged:
            with self.assertRaises(ResolverRefusal, msg=repr(claim)):
                revalidate_before_execute(claim, [SCOPE_WRITE], args,
                                          state, PLAN)

    def test_decision_is_immutable(self):
        decision = resolve_call("publish_list", [SCOPE_READ], {}, {}, PLAN)
        self.assertIsInstance(decision, CallDecision)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            decision.approval_level = "enhanced"


class TestSimulatedExecutor(unittest.TestCase):
    def test_effect_only_if_unchanged(self):
        state = {"revision": 3, "current_visibility": "draft"}
        args = {"publish_id": "p1"}
        decision = resolve_call("publish_update", [SCOPE_WRITE], args,
                                dict(state), PLAN)
        executor = SimulatedExecutor(lambda: dict(state))
        seen = []
        result = executor.execute(decision, [SCOPE_WRITE], args, PLAN,
                                  lambda fresh: seen.append(fresh) or "ok")
        self.assertEqual(result, "ok")
        self.assertEqual(seen, [decision])

        state["revision"] = 4
        state["current_visibility"] = "public"
        with self.assertRaises(ResolverRefusal):
            executor.execute(decision, [SCOPE_WRITE], args, PLAN,
                             lambda fresh: seen.append(fresh))
        self.assertEqual(len(seen), 1)  # effet non rejoué

    def test_concurrent_executions_exactly_one_passes(self):
        state = {"revision": 3, "current_visibility": "draft"}
        args = {"publish_id": "p1"}
        decision = resolve_call("publish_update", [SCOPE_WRITE], args,
                                dict(state), PLAN)
        executor = SimulatedExecutor(lambda: dict(state))
        outcomes = []

        def effect(fresh):
            state["revision"] += 1  # transition simulée sous verrou
            return "executed"

        def run():
            try:
                outcomes.append(executor.execute(
                    decision, [SCOPE_WRITE], args, PLAN, effect))
            except ResolverRefusal as exc:
                outcomes.append(exc.code)

        threads = [threading.Thread(target=run) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("executed"), 1)
        self.assertEqual(len(outcomes), 8)


class TestNoWiring(unittest.TestCase):
    def test_no_product_import_no_mint(self):
        source = pathlib.Path(__file__).resolve().parents[1] / "resolver.py"
        text = source.read_text(encoding="utf-8")
        imports = [line for line in text.splitlines()
                   if line.startswith(("import ", "from "))]
        for line in imports:
            for forbidden in ("yourcut.mcp", "yourcut.core", "socket",
                              "urllib", "requests"):
                self.assertNotIn(forbidden, line, line)
        for forbidden in ("mint_approval", "TOOL_SCOPES", "TOOL_APPROVAL"):
            self.assertNotIn(forbidden, text, forbidden)


if __name__ == "__main__":
    unittest.main()
