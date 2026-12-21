import threading
import unittest

from yourcut.catalogue.approval_policy import (
    POLICY_VERSION, PolicyRefusal, SimulatedRevisionStore, resolve,
    validate_registry,
)

PLAN = {"plan_id": "plan-1", "steps": ["s1"]}


def pub_args(**kw):
    return {"platform": "youtube", "account_id": "a1", "render_id": "r1", **kw}


class PublishTests(unittest.TestCase):
    def test_private_draft_is_plan(self):
        d = resolve("publish_create", pub_args(visibility="draft"), {"revision": 0}, PLAN)
        self.assertEqual(d.level, "plan")

    def test_scheduled_private_draft_is_enhanced(self):
        d = resolve("publish_create",
                    pub_args(visibility="private", schedule_at="2027-01-01T10:00:00Z"),
                    {"revision": 0}, PLAN)
        self.assertEqual(d.level, "enhanced")

    def test_unlisted_and_public_enhanced(self):
        for vis in ("unlisted", "public"):
            d = resolve("publish_create", pub_args(visibility=vis), {}, PLAN)
            self.assertEqual(d.level, "enhanced", vis)

    def test_missing_visibility_refused(self):
        with self.assertRaises(PolicyRefusal) as cm:
            resolve("publish_create", pub_args(), {}, PLAN)
        self.assertEqual(cm.exception.code, "missing_or_invalid_visibility")

    def test_update_private_metadata_plan_transition_enhanced(self):
        state = {"revision": 3, "current_visibility": "draft"}
        d = resolve("publish_update", {"publish_id": "p1", "metadata": {"title": "x"}}, state, PLAN)
        self.assertEqual(d.level, "plan")
        d = resolve("publish_update", {"publish_id": "p1", "visibility": "unlisted"}, state, PLAN)
        self.assertEqual(d.level, "enhanced")

    def test_update_already_public_enhanced_even_metadata(self):
        state = {"revision": 3, "current_visibility": "public"}
        d = resolve("publish_update", {"publish_id": "p1", "metadata": {"title": "x"}}, state, PLAN)
        self.assertEqual(d.level, "enhanced")

    def test_update_unknown_state_refused(self):
        with self.assertRaises(PolicyRefusal):
            resolve("publish_update", {"publish_id": "p1"}, {"revision": 0}, PLAN)
        with self.assertRaises(PolicyRefusal):  # révision absente
            resolve("publish_update", {"publish_id": "p1"},
                    {"current_visibility": "draft"}, PLAN)


class ModelConsentCostTests(unittest.TestCase):
    def test_local_installed_plan(self):
        d = resolve("thumbnail_generate", {"model_source": "local_installed"}, {}, PLAN)
        self.assertEqual(d.level, "plan")

    def test_download_on_demand_is_external_not_local(self):
        with self.assertRaises(PolicyRefusal) as cm:
            resolve("thumbnail_generate", {"model_source": "local_download_on_demand",
                                           "estimated_cost_cents": 0}, {}, PLAN)
        self.assertEqual(cm.exception.code, "provider_not_consented")

    def test_external_consented_within_cap_enhanced(self):
        state = {"provider_consented": True, "cost_cap_cents": 100}
        d = resolve("thumbnail_generate",
                    {"model_source": "external", "estimated_cost_cents": 50}, state, PLAN)
        self.assertEqual(d.level, "enhanced")

    def test_external_cost_unknown_or_over_cap_refused(self):
        state = {"provider_consented": True, "cost_cap_cents": 100}
        for args, code in [
            ({"model_source": "external"}, "cost_unknown"),
            ({"model_source": "external", "estimated_cost_cents": 101}, "cost_over_cap"),
            ({"model_source": "external", "estimated_cost_cents": -1}, "invalid_cost"),
        ]:
            with self.assertRaises(PolicyRefusal) as cm:
                resolve("thumbnail_generate", args, state, PLAN)
            self.assertEqual(cm.exception.code, code)

    def test_unknown_model_source_refused(self):
        with self.assertRaises(PolicyRefusal):
            resolve("publish_metadata_generate", {}, {}, PLAN)


class MembershipTests(unittest.TestCase):
    STATE = {"actor_id": "u1", "job_owner_id": "u1", "job_project_id": "pr1",
             "current_project_id": "pr1", "actor_project_ids": ["pr1"]}

    def test_own_job_plan_other_owner_enhanced(self):
        d = resolve("job_priority_set", {"job_id": "j1"}, self.STATE, PLAN)
        self.assertEqual(d.level, "plan")
        d = resolve("job_priority_set", {"job_id": "j1"},
                    {**self.STATE, "job_owner_id": "u2"}, PLAN)
        self.assertEqual(d.level, "enhanced")

    def test_non_member_refused_and_membership_unknown_refused(self):
        with self.assertRaises(PolicyRefusal) as cm:
            resolve("job_priority_set", {"job_id": "j1"},
                    {**self.STATE, "job_project_id": "prX"}, PLAN)
        self.assertEqual(cm.exception.code, "not_project_member")
        state = {k: v for k, v in self.STATE.items() if k != "actor_project_ids"}
        with self.assertRaises(PolicyRefusal):
            resolve("job_priority_set", {"job_id": "j1"}, state, PLAN)


class QaAndTemplateTests(unittest.TestCase):
    QA_STATE = {"asset_project_id": "pr1", "project_id": "pr1",
                "asset_hash": "h1", "file_size_bytes": 1024}

    def test_qa_project_asset_none(self):
        d = resolve("qa_file_check", {"asset_id": "a1", "expected_asset_hash": "h1"},
                    self.QA_STATE, PLAN)
        self.assertEqual(d.level, "none")

    def test_qa_raw_path_url_and_replaced_asset_refused(self):
        for args, code in [
            ({"asset_id": "a1", "expected_asset_hash": "h1", "path": "/tmp/x"},
             "raw_path_or_url_refused"),
            ({"asset_id": "a1", "expected_asset_hash": "OLD"},
             "asset_replaced_since_import"),
        ]:
            with self.assertRaises(PolicyRefusal) as cm:
                resolve("qa_file_check", args, self.QA_STATE, PLAN)
            self.assertEqual(cm.exception.code, code)

    def test_template_internal_plan_external_definition_enhanced(self):
        internal = {"template_definition": {"source": "internal", "definition_hash": "d1"}}
        d = resolve("template_apply", {"template_id": "t1"}, internal, PLAN)
        self.assertEqual(d.level, "plan")
        external = {"template_definition": {"source": "internal", "definition_hash": "d1",
                                            "external_refs": ["https://example.invalid/x"]},
                    "template_source_consented": True}
        d = resolve("template_apply", {"template_id": "t1"}, external, PLAN)
        self.assertEqual(d.level, "enhanced")

    def test_template_definition_unknown_or_unconsented_refused(self):
        with self.assertRaises(PolicyRefusal):  # appel seul insuffisant
            resolve("template_apply", {"template_id": "t1"}, {}, PLAN)
        external = {"template_definition": {"source": "url", "definition_hash": "d1"}}
        with self.assertRaises(PolicyRefusal) as cm:
            resolve("template_apply", {"template_id": "t1"}, external, PLAN)
        self.assertEqual(cm.exception.code, "template_source_not_consented")


class WildcardAndRegistryTests(unittest.TestCase):
    def test_wildcard_and_unenumerated_refused(self):
        for tool in ("automation_rule_*", "project_archive_*",
                     "automation_rule_delete", "publish_*", "inconnu"):
            with self.assertRaises(PolicyRefusal, msg=tool):
                resolve(tool, {}, {}, PLAN)

    def test_enumerated_automation_and_archive(self):
        self.assertEqual(resolve("automation_rule_list", {}, {}, PLAN).level, "none")
        self.assertEqual(resolve("automation_rule_check", {}, {}, PLAN).level, "none")
        d = resolve("automation_rule_create", {"actions": ["render_create"]}, {}, PLAN)
        self.assertEqual(d.level, "plan")
        d = resolve("automation_rule_create",
                    {"actions": ["render_create", "publish_create"]}, {}, PLAN)
        self.assertEqual(d.level, "enhanced")
        with self.assertRaises(PolicyRefusal):
            resolve("automation_rule_create", {"actions": ["publish_*"]}, {}, PLAN)
        self.assertEqual(resolve("project_archive_create",
                                 {"destination": "internal"}, {}, PLAN).level, "plan")
        self.assertEqual(resolve("project_archive_create",
                                 {"destination": "external"}, {}, PLAN).level, "enhanced")

    def test_registry_mismatch_and_wildcard_declared_refused(self):
        validate_registry()  # cohérent par défaut
        with self.assertRaises(PolicyRefusal):
            validate_registry({"publish_create": POLICY_VERSION})
        with self.assertRaises(PolicyRefusal):
            validate_registry({"automation_rule_*": POLICY_VERSION})


class HashBindingTests(unittest.TestCase):
    def test_same_level_different_state_different_hash(self):
        a = resolve("publish_create", pub_args(visibility="public"),
                    {"revision": 0, "platform_state": "youtube"}, PLAN)
        b = resolve("publish_create", pub_args(visibility="public"),
                    {"revision": 0, "platform_state": "tiktok"}, PLAN)
        self.assertEqual(a.level, b.level)
        self.assertNotEqual(a.binding_hash, b.binding_hash)

    def test_plan_and_arguments_bound_and_deterministic(self):
        a = resolve("publish_create", pub_args(visibility="draft"), {"revision": 0}, PLAN)
        b = resolve("publish_create", pub_args(visibility="draft"), {"revision": 0}, PLAN)
        c = resolve("publish_create", pub_args(visibility="draft"), {"revision": 0},
                    {"plan_id": "plan-2", "steps": ["s1"]})
        self.assertEqual(a.binding_hash, b.binding_hash)
        self.assertNotEqual(a.binding_hash, c.binding_hash)
        self.assertEqual(a.policy_version, POLICY_VERSION)

    def test_secret_and_bad_types_refused(self):
        for args in (pub_args(visibility="draft", api_key="x"),
                     pub_args(visibility="draft", ratio=float("nan")),
                     pub_args(visibility="draft", blob=b"bytes")):
            with self.assertRaises(PolicyRefusal):
                resolve("publish_create", args, {}, PLAN)

    def test_missing_plan_refused(self):
        with self.assertRaises(PolicyRefusal):
            resolve("publish_list", {}, {}, {})


class AtomicReevaluationTests(unittest.TestCase):
    def _setup(self):
        store = SimulatedRevisionStore()
        store.put("pub1", {"current_visibility": "draft"})
        state = store.snapshot("pub1")
        args = {"publish_id": "pub1", "metadata": {"title": "x"}}
        decision = resolve("publish_update", args, state, PLAN)
        return store, args, decision

    def test_unchanged_executes_and_bumps_revision(self):
        store, args, decision = self._setup()
        self.assertEqual(decision.level, "plan")
        store.execute_if_unchanged(decision, "pub1", args, PLAN,
                                   lambda s: {**s, "title": "x"})
        self.assertEqual(store.snapshot("pub1")["revision"], decision.state_revision + 1)

    def test_concurrent_public_transition_blocks_without_mutation(self):
        store, args, decision = self._setup()
        store.put("pub1", {"current_visibility": "public"})  # concurrent
        with self.assertRaises(PolicyRefusal):
            store.execute_if_unchanged(decision, "pub1", args, PLAN,
                                       lambda s: {**s, "title": "pirate"})
        snap = store.snapshot("pub1")
        self.assertEqual(snap["current_visibility"], "public")
        self.assertNotIn("title", snap)

    def test_same_revision_state_change_detected_by_hash(self):
        # Même révision forcée dans la décision, état différent : le hash
        # réévalué diverge même si le niveau reste « plan ».
        store, args, decision = self._setup()
        store.put("pub1", {"current_visibility": "private"})
        forged = type(decision)(decision.tool, decision.level,
                                decision.policy_version, decision.binding_hash,
                                decision.reasons, store.snapshot("pub1")["revision"])
        with self.assertRaises(PolicyRefusal) as cm:
            store.execute_if_unchanged(forged, "pub1", args, PLAN, lambda s: s)
        self.assertEqual(cm.exception.code, "binding_hash_changed")

    def test_transition_failure_mutates_nothing(self):
        store, args, decision = self._setup()
        def boom(_s):
            raise RuntimeError("échec simulé")
        with self.assertRaises(RuntimeError):
            store.execute_if_unchanged(decision, "pub1", args, PLAN, boom)
        self.assertEqual(store.snapshot("pub1")["revision"], decision.state_revision)

    def test_concurrent_executions_exactly_one_wins(self):
        store, args, decision = self._setup()
        results = []
        def attempt():
            try:
                store.execute_if_unchanged(decision, "pub1", args, PLAN,
                                           lambda s: {**s, "title": "x"})
                results.append("ok")
            except PolicyRefusal:
                results.append("refused")
        threads = [threading.Thread(target=attempt) for _ in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sorted(results), ["ok"] + ["refused"] * 7)


if __name__ == "__main__":
    unittest.main()
