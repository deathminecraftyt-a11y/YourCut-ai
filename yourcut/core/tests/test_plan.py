"""Tests plan_preview / approbation par hash (tâche 28, vague 3).

Couvre t16-b : T-04 (vecteurs de canonicalisation), T-05 (mismatch /
résumé hors hash), T-08 (plan invalide = pas de hash), T-09 (expiré /
consommé / autre projet), T-10 (conflit de révision), T-12 (champs
interdits), T-16 (bornes), plus concurrence sur l'usage unique.
Lancer : python3 -m unittest yourcut.core.tests.test_plan -v
"""

import hashlib
import threading
import unittest
from datetime import datetime, timedelta, timezone

from yourcut.core.plan import (
    PLAN_TTL_SECONDS,
    PlanError,
    PlanStore,
    canonical_json,
    compute_plan_hash,
    diff_states,
)

BASE = {
    "tracks": [{"id": "V1", "clips": [{"id": "c1", "start": 0, "end": 300}]}],
    "title": "Intro",
}
PROPOSED = {
    "tracks": [{"id": "V1", "clips": [{"id": "c1", "start": 0, "end": 240}]}],
    "title": "Intro",
}
OPS = [{"op": "clip_trim", "clip_id": "c1", "end_tick": 240}]


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 12, 21, 1, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


def code_of(fn):
    try:
        fn()
    except PlanError as exc:
        return exc.code
    raise AssertionError("PlanError attendue, aucune levée")


class CanonicalHashTests(unittest.TestCase):
    def test_hash_format_and_known_vector(self):
        # Vecteur figé : forme canonique exacte du schéma yourcut.plan/v1.
        payload = (
            b'{"base_revision":42,"base_state":{"a":1},"operations":[],'
            b'"project_id":"p1","proposed_state":{"a":2},'
            b'"schema":"yourcut.plan/v1"}'
        )
        expected = "sha256:" + hashlib.sha256(payload).hexdigest()
        self.assertEqual(
            compute_plan_hash("p1", 42, {"a": 1}, {"a": 2}), expected
        )

    def test_key_order_and_tuple_do_not_change_hash(self):
        a = compute_plan_hash("p", 1, {"x": 1, "y": [1, 2]}, {"x": 2, "y": (1, 2)})
        b = compute_plan_hash("p", 1, {"y": [1, 2], "x": 1}, {"y": [1, 2], "x": 2})
        self.assertEqual(a, b)

    def test_unicode_nfc_same_hash(self):
        composed = "caf\u00e9"       # é en un codepoint
        decomposed = "cafe\u0301"    # e + accent combinant
        self.assertEqual(
            compute_plan_hash("p", 1, {"t": composed}, {"t": "x"}),
            compute_plan_hash("p", 1, {"t": decomposed}, {"t": "x"}),
        )

    def test_bool_is_not_int(self):
        self.assertNotEqual(
            compute_plan_hash("p", 1, {"a": 1}, {"a": 2}),
            compute_plan_hash("p", 1, {"a": True}, {"a": 2}),
        )
        self.assertEqual(canonical_json({"a": True}), b'{"a":true}')

    def test_hash_binds_project_revision_states_operations(self):
        ref = compute_plan_hash("p1", 42, BASE, PROPOSED, OPS)
        variants = [
            compute_plan_hash("p2", 42, BASE, PROPOSED, OPS),
            compute_plan_hash("p1", 43, BASE, PROPOSED, OPS),
            compute_plan_hash("p1", 42, PROPOSED, PROPOSED, OPS),
            compute_plan_hash(
                "p1", 42, BASE,
                {"tracks": BASE["tracks"], "title": "Autre"}, OPS,
            ),
            compute_plan_hash("p1", 42, BASE, PROPOSED, []),
            # Un tick d'écart = autre plan (T-05).
            compute_plan_hash(
                "p1", 42, BASE, PROPOSED,
                [{"op": "clip_trim", "clip_id": "c1", "end_tick": 241}],
            ),
        ]
        for variant in variants:
            self.assertNotEqual(ref, variant)

    def test_operations_none_equals_empty(self):
        self.assertEqual(
            compute_plan_hash("p", 1, BASE, PROPOSED),
            compute_plan_hash("p", 1, BASE, PROPOSED, []),
        )


class DiffTests(unittest.TestCase):
    def test_added_removed_changed_nested(self):
        diff = diff_states(
            {"a": 1, "b": {"c": [1, 2, 3]}, "gone": True},
            {"a": 2, "b": {"c": [1, 9]}, "new": "x"},
        )
        self.assertEqual(
            (diff["added"], diff["removed"], diff["changed"]), (1, 2, 2)
        )
        by_path = {tuple(c["path"]): c for c in diff["changes"]}
        self.assertEqual(by_path[("a",)]["kind"], "changed")
        self.assertEqual(by_path[("b", "c", 1)]["after"], 9)
        self.assertEqual(by_path[("b", "c", 2)]["kind"], "removed")
        self.assertEqual(by_path[("gone",)]["kind"], "removed")
        self.assertEqual(by_path[("new",)]["kind"], "added")
        self.assertFalse(diff["truncated"])

    def test_int_to_bool_is_a_change(self):
        diff = diff_states({"a": 1}, {"a": True})
        self.assertEqual(diff["changed"], 1)

    def test_identical_states_empty_diff(self):
        diff = diff_states(BASE, dict(BASE))
        self.assertEqual(
            (diff["added"], diff["removed"], diff["changed"]), (0, 0, 0)
        )


class PreviewValidationTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.store = PlanStore(clock=self.clock)

    def preview(self, **overrides):
        kwargs = dict(
            project_id="proj-1",
            base_revision=42,
            current_state=BASE,
            proposed_state=PROPOSED,
            operations=OPS,
            summary="Raccourcir l'intro",
        )
        kwargs.update(overrides)
        return self.store.plan_preview(**kwargs)

    def test_preview_shape_and_expiry(self):
        preview = self.preview()
        self.assertTrue(preview.plan_hash.startswith("sha256:"))
        self.assertEqual(len(preview.plan_hash), len("sha256:") + 64)
        self.assertEqual(preview.base_revision, 42)
        self.assertEqual(preview.result_revision, 43)
        self.assertEqual(
            preview.expires_at - preview.created_at,
            timedelta(seconds=PLAN_TTL_SECONDS),
        )
        self.assertEqual(preview.diff["changed"], 1)
        as_dict = preview.to_dict()
        self.assertEqual(as_dict["plan_id"], preview.plan_id)
        self.assertIn("expires_at", as_dict)

    def test_summary_not_in_hash_but_plan_ids_differ(self):
        # T-05 : résumé seul modifié -> hash inchangé, plans distincts.
        a = self.preview(summary="Raccourcir l'intro")
        b = self.preview(summary="Autre résumé, même action")
        self.assertEqual(a.plan_hash, b.plan_hash)
        self.assertNotEqual(a.plan_id, b.plan_id)

    def test_no_change_plan_refused_without_hash(self):
        self.assertEqual(
            code_of(lambda: self.preview(proposed_state=BASE)), "invalid_plan"
        )

    def test_float_time_refused(self):
        # T-08 / F-03 : 2.0 s n'est pas un temps canonique.
        bad = {"tracks": [], "title": "Intro", "end_s": 2.0}
        self.assertEqual(
            code_of(lambda: self.preview(proposed_state=bad)), "invalid_plan"
        )
        self.assertEqual(
            code_of(
                lambda: self.preview(
                    operations=[{"op": "clip_trim", "end_s": 2.0}]
                )
            ),
            "invalid_plan",
        )

    def test_invalid_project_and_revision(self):
        for overrides in (
            {"project_id": ""},
            {"project_id": "x" * 129},
            {"project_id": "a\x00b"},
            {"base_revision": -1},
            {"base_revision": True},
            {"base_revision": "42"},
        ):
            self.assertEqual(
                code_of(lambda o=overrides: self.preview(**o)), "invalid_plan"
            )

    def test_forbidden_operation_fields(self):
        # T-12 / F-01 : pas de commande, chemin ni auto-approbation.
        for field in ("command_run", "path", "shell", "filtergraph", "approved"):
            ops = [{"op": "clip_trim", "clip_id": "c1", field: "x"}]
            self.assertEqual(
                code_of(lambda o=ops: self.preview(operations=o)),
                "invalid_plan",
            )
        nested = [{"op": "x", "params": {"path": "/etc/passwd"}}]
        self.assertEqual(
            code_of(lambda: self.preview(operations=nested)), "invalid_plan"
        )

    def test_operation_without_op_refused(self):
        self.assertEqual(
            code_of(lambda: self.preview(operations=[{"clip_id": "c1"}])),
            "invalid_plan",
        )

    def test_bounds(self):
        deep = current = {}
        for _ in range(40):
            current["a"] = {}
            current = current["a"]
        self.assertEqual(
            code_of(lambda: self.preview(proposed_state=deep)), "invalid_plan"
        )
        many_ops = [{"op": "x"}] * 1001
        self.assertEqual(
            code_of(lambda: self.preview(operations=many_ops)), "invalid_plan"
        )

    def test_inputs_detached_after_preview(self):
        proposed = {"tracks": [], "title": "Intro"}
        preview = self.preview(proposed_state=proposed, operations=[])
        proposed["title"] = "Muté après coup"
        result = self.store.apply(
            preview.plan_id,
            project_id="proj-1",
            plan_hash=preview.plan_hash,
            expected_revision=42,
            current_revision=42,
            current_state=BASE,
            proposed_state={"tracks": [], "title": "Intro"},
            operations=[],
        )
        self.assertEqual(result.proposed_state["title"], "Intro")

    def test_too_many_active_plans(self):
        store = PlanStore(clock=self.clock, max_plans=2)
        for _ in range(2):
            store.plan_preview("p", 1, BASE, PROPOSED)
        self.assertEqual(
            code_of(lambda: store.plan_preview("p", 1, BASE, PROPOSED)),
            "too_many_plans",
        )
        self.clock.advance(PLAN_TTL_SECONDS + 1)
        store.plan_preview("p", 1, BASE, PROPOSED)  # expirés : place libre

    def test_ttl_capped_at_ten_minutes(self):
        with self.assertRaises(ValueError):
            PlanStore(ttl_seconds=PLAN_TTL_SECONDS + 1)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.store = PlanStore(clock=self.clock)
        self.preview = self.store.plan_preview(
            "proj-1", 42, BASE, PROPOSED, operations=OPS,
            summary="Raccourcir l'intro",
        )

    def apply(self, **overrides):
        kwargs = dict(
            project_id="proj-1",
            plan_hash=self.preview.plan_hash,
            expected_revision=42,
            current_revision=42,
            current_state=BASE,
            proposed_state=PROPOSED,
            operations=OPS,
        )
        kwargs.update(overrides)
        return self.store.apply(self.preview.plan_id, **kwargs)

    def test_apply_success_then_replay_consumed(self):
        result = self.apply()
        self.assertEqual(result.result_revision, 43)
        self.assertEqual(result.proposed_state, PROPOSED)
        self.assertEqual(code_of(self.apply), "plan_consumed")

    def test_apply_just_before_expiry_ok_at_expiry_refused(self):
        self.clock.advance(PLAN_TTL_SECONDS - 1)
        self.apply()  # encore valide
        other = self.store.plan_preview("proj-1", 42, BASE, PROPOSED, OPS)
        self.clock.advance(PLAN_TTL_SECONDS)
        self.assertEqual(
            code_of(
                lambda: self.store.apply(
                    other.plan_id,
                    project_id="proj-1",
                    plan_hash=other.plan_hash,
                    expected_revision=42,
                    current_revision=42,
                    current_state=BASE,
                    proposed_state=PROPOSED,
                    operations=OPS,
                )
            ),
            "plan_expired",
        )

    def test_wrong_hash_mismatch_and_plan_still_usable(self):
        self.assertEqual(
            code_of(lambda: self.apply(plan_hash="sha256:" + "0" * 64)),
            "plan_hash_mismatch",
        )
        self.apply()  # le refus n'a pas consommé le plan

    def test_swapped_proposed_state_mismatch(self):
        swapped = {"tracks": [], "title": "Intro"}
        self.assertEqual(
            code_of(lambda: self.apply(proposed_state=swapped)),
            "plan_hash_mismatch",
        )

    def test_other_project_refused(self):
        self.assertEqual(
            code_of(lambda: self.apply(project_id="proj-2")),
            "plan_hash_mismatch",
        )

    def test_revision_conflicts(self):
        # T-10 : écriture humaine entre preview et apply.
        self.assertEqual(
            code_of(lambda: self.apply(current_revision=43)),
            "revision_conflict",
        )
        self.assertEqual(
            code_of(lambda: self.apply(expected_revision=41)),
            "revision_conflict",
        )
        self.apply()  # toujours utilisable après refus

    def test_state_mutated_same_revision_conflict(self):
        # F-04 : même révision, état différent = conflit quand même.
        mutated = {"tracks": BASE["tracks"], "title": "Titre humain"}
        self.assertEqual(
            code_of(lambda: self.apply(current_state=mutated)),
            "revision_conflict",
        )

    def test_unknown_plan(self):
        self.assertEqual(
            code_of(
                lambda: self.store.apply(
                    "plan-inconnu",
                    project_id="proj-1",
                    plan_hash=self.preview.plan_hash,
                    expected_revision=42,
                    current_revision=42,
                    current_state=BASE,
                    proposed_state=PROPOSED,
                    operations=OPS,
                )
            ),
            "plan_not_found",
        )

    def test_apply_fn_called_once_with_detached_state(self):
        seen = []
        self.apply(apply_fn=lambda state: seen.append(state))
        self.assertEqual(seen, [PROPOSED])
        seen[0]["title"] = "Muté"
        self.assertEqual(code_of(self.apply), "plan_consumed")

    def test_apply_fn_failure_consumes_plan_fail_closed(self):
        def boom(_state):
            raise RuntimeError("disque plein")

        with self.assertRaises(RuntimeError):
            self.apply(apply_fn=boom)
        self.assertEqual(code_of(self.apply), "plan_consumed")

    def test_apply_fn_not_called_on_refusal(self):
        seen = []
        code_of(lambda: self.apply(current_revision=99, apply_fn=seen.append))
        self.assertEqual(seen, [])

    def test_concurrent_apply_exactly_one_wins(self):
        outcomes = []

        def attempt():
            try:
                self.apply()
                outcomes.append("ok")
            except PlanError as exc:
                outcomes.append(exc.code)

        threads = [threading.Thread(target=attempt) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertEqual(outcomes.count("plan_consumed"), 7)

    def test_error_messages_leak_no_state(self):
        try:
            self.apply(proposed_state={"secret_title": "NE-PAS-FUITER"})
        except PlanError as exc:
            self.assertNotIn("NE-PAS-FUITER", str(exc))
            self.assertNotIn("secret_title", str(exc))
        else:
            self.fail("PlanError attendue")


if __name__ == "__main__":
    unittest.main()
