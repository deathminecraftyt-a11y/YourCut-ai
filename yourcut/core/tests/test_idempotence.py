"""Tests idempotence/révision (t14-b §5). Lancer depuis la racine du dépôt :
python3 -m unittest yourcut.core.tests.test_idempotence -v
"""
import json
import threading
import unittest

from yourcut.core.idempotence import (
    HeadState,
    IdempotenceError,
    IdempotencyConflict,
    IdempotencyStore,
    InvalidResult,
    MissingIdempotencyKey,
    OutcomeUnknown,
    RevisionConflict,
    StateHashMismatch,
    canonical_json,
    check_expected_head,
    compute_request_hash,
    compute_state_hash,
)

REQ = {"ops": [{"kind": "clip.split", "at_ms": 1200}], "plan_hash": "sha256:" + "a" * 64}
HASH0 = compute_state_hash({"timeline": []})
HASH1 = compute_state_hash({"timeline": ["clip-1"]})


def counter_op(counter, result=None):
    def op():
        counter[0] += 1
        return {"revision": counter[0]} if result is None else result
    return op


class CleObligatoireEtPortee(unittest.TestCase):
    def test_missing_or_invalid_key_is_refused_without_executing(self):
        store, counter = IdempotencyStore(), [0]
        for bad in (None, "", "   ", 123, b"cle", "x" * 256, "cle\ninjection"):
            with self.subTest(key=repr(bad)):
                with self.assertRaises((MissingIdempotencyKey, ValueError)):
                    store.execute("prj-1", "quantum-mcp", bad, REQ,
                                  counter_op(counter))
        self.assertEqual(counter[0], 0)

    def test_project_and_actor_are_required(self):
        store, counter = IdempotencyStore(), [0]
        for project, actor in (("", "a"), ("prj", ""), (None, "a"), ("prj", None)):
            with self.assertRaises(ValueError):
                store.execute(project, actor, "k1", REQ, counter_op(counter))
        self.assertEqual(counter[0], 0)

    def test_key_scope_is_project_and_actor(self):
        # t14-b idempotence n°4 : même clé, autre projet/acteur = pas de collision
        store, counter = IdempotencyStore(), [0]
        for project, actor in (("prj-1", "ia"), ("prj-2", "ia"), ("prj-1", "humain")):
            out = store.execute(project, actor, "meme-cle", REQ, counter_op(counter))
            self.assertFalse(out.replayed)
        self.assertEqual(counter[0], 3)
        out = store.execute("prj-1", "ia", "meme-cle", REQ, counter_op(counter))
        self.assertTrue(out.replayed)
        self.assertEqual(counter[0], 3)


class RejeuEtConflit(unittest.TestCase):
    def test_replay_same_key_same_request_returns_stored_result_without_reexecuting(self):
        store, counter = IdempotencyStore(), [0]
        results = [store.execute("prj-1", "ia", "k1", REQ, counter_op(counter))
                   for _ in range(3)]
        self.assertEqual(counter[0], 1)  # t14-b : compteur = 1 après 3 envois
        self.assertEqual([r.replayed for r in results], [False, True, True])
        self.assertEqual([r.result for r in results], [{"revision": 1}] * 3)

    def test_same_key_different_request_is_idempotency_conflict(self):
        store, counter = IdempotencyStore(), [0]
        store.execute("prj-1", "ia", "k1", REQ, counter_op(counter))
        other = {"ops": [{"kind": "clip.split", "at_ms": 9999}]}
        with self.assertRaises(IdempotencyConflict) as ctx:
            store.execute("prj-1", "ia", "k1", other, counter_op(counter))
        self.assertEqual(ctx.exception.code, "idempotency_conflict")
        self.assertEqual(counter[0], 1)

    def test_request_key_order_does_not_change_hash(self):
        a = {"ops": [1, 2], "base": {"revision": 3, "state_hash": HASH0}}
        b = {"base": {"state_hash": HASH0, "revision": 3}, "ops": [1, 2]}
        self.assertEqual(compute_request_hash(a), compute_request_hash(b))
        store, counter = IdempotencyStore(), [0]
        store.execute("prj-1", "ia", "k1", a, counter_op(counter))
        out = store.execute("prj-1", "ia", "k1", b, counter_op(counter))
        self.assertTrue(out.replayed)
        self.assertEqual(counter[0], 1)

    def test_mutating_returned_result_does_not_contaminate_stored_result(self):
        store = IdempotencyStore()
        first = store.execute("prj-1", "ia", "k1", REQ,
                              lambda: {"clips": ["a"]})
        first.result["clips"].append("pirate")
        replay = store.execute("prj-1", "ia", "k1", REQ, lambda: {"clips": []})
        self.assertEqual(replay.result, {"clips": ["a"]})
        replay.result["clips"].append("pirate-2")
        again = store.lookup("prj-1", "ia", "k1", REQ)
        self.assertEqual(again.result, {"clips": ["a"]})

    def test_failed_operation_releases_key_for_retry(self):
        store, counter = IdempotencyStore(), [0]

        def flaky():
            counter[0] += 1
            if counter[0] == 1:
                raise RuntimeError("échec connu, non commité")
            return {"ok": True}

        with self.assertRaises(RuntimeError):
            store.execute("prj-1", "ia", "k1", REQ, flaky)
        out = store.execute("prj-1", "ia", "k1", REQ, flaky)
        self.assertFalse(out.replayed)
        out = store.execute("prj-1", "ia", "k1", REQ, flaky)
        self.assertTrue(out.replayed)
        self.assertEqual(counter[0], 2)

    def test_undo_and_redo_are_idempotent_too(self):
        # t14-b idempotence n°6 : double undo même clé = un seul pas annulé
        store, counter = IdempotencyStore(), [0]
        for _ in range(2):
            store.execute("prj-1", "ia", "undo-42", {"kind": "history.undo"},
                          counter_op(counter, {"head_revision": 7}))
        self.assertEqual(counter[0], 1)

    def test_non_json_result_is_outcome_unknown_not_reexecuted(self):
        # L'opération a retourné (elle a pu commiter) : libérer la clé
        # réexécuterait. Issue inconnue jusqu'à record_committed.
        store, counter = IdempotencyStore(), [0]
        with self.assertRaises(InvalidResult):
            store.execute("prj-1", "ia", "k1", REQ,
                          counter_op(counter, object()))
        with self.assertRaises(OutcomeUnknown):
            store.execute("prj-1", "ia", "k1", REQ,
                          counter_op(counter, {"ok": True}))
        self.assertEqual(counter[0], 1)
        store.record_committed("prj-1", "ia", "k1", REQ, {"ok": True})
        out = store.execute("prj-1", "ia", "k1", REQ,
                            counter_op(counter, {"ok": True}))
        self.assertTrue(out.replayed)
        self.assertEqual(counter[0], 1)

    def test_reentrant_write_same_project_is_refused_not_deadlocked(self):
        store = IdempotencyStore()

        def recursive():
            return store.execute("prj-1", "ia", "k2", REQ, lambda: {}).result

        with self.assertRaises(IdempotenceError):
            store.execute("prj-1", "ia", "k1", REQ, recursive)
        out = store.execute("prj-1", "ia", "k1", REQ, lambda: {"ok": True})
        self.assertFalse(out.replayed)


class RevisionEtStateHash(unittest.TestCase):
    def test_stale_expected_revision_is_refused_with_current_revision(self):
        store, counter = IdempotencyStore(), [0]
        with self.assertRaises(RevisionConflict) as ctx:
            store.execute("prj-1", "ia", "k1", REQ, counter_op(counter),
                          expected_revision=3, expected_state_hash=HASH0,
                          head=HeadState(4, HASH1))
        self.assertEqual(ctx.exception.code, "revision_conflict")
        self.assertEqual(ctx.exception.current_revision, 4)
        self.assertEqual(ctx.exception.current_state_hash, HASH1)
        self.assertEqual(counter[0], 0)  # zéro écriture

    def test_state_hash_mismatch_at_same_revision_is_refused(self):
        store, counter = IdempotencyStore(), [0]
        with self.assertRaises(StateHashMismatch) as ctx:
            store.execute("prj-1", "ia", "k1", REQ, counter_op(counter),
                          expected_revision=4, expected_state_hash=HASH0,
                          head=HeadState(4, HASH1))
        self.assertEqual(ctx.exception.code, "state_hash_mismatch")
        self.assertEqual(counter[0], 0)

    def test_matching_expected_head_executes_once(self):
        store, counter = IdempotencyStore(), [0]
        out = store.execute("prj-1", "ia", "k1", REQ, counter_op(counter),
                            expected_revision=4, expected_state_hash=HASH1,
                            head=HeadState(4, HASH1),
                            result_revision=lambda r: 5)
        self.assertFalse(out.replayed)
        self.assertEqual(out.result_revision, 5)
        self.assertEqual(counter[0], 1)

    def test_replay_after_revision_moved_returns_stored_result(self):
        # Retry après timeout : la tête a avancé, le rejeu doit réussir
        # sans re-contrôler la révision ni relire la tête.
        store, counter, head_reads = IdempotencyStore(), [0], [0]

        def head():
            head_reads[0] += 1
            return HeadState(4, HASH1) if head_reads[0] == 1 else HeadState(9, HASH0)

        store.execute("prj-1", "ia", "k1", REQ, counter_op(counter),
                      expected_revision=4, expected_state_hash=HASH1, head=head)
        out = store.execute("prj-1", "ia", "k1", REQ, counter_op(counter),
                            expected_revision=4, expected_state_hash=HASH1, head=head)
        self.assertTrue(out.replayed)
        self.assertEqual(counter[0], 1)
        self.assertEqual(head_reads[0], 1)

    def test_expected_revision_and_state_hash_go_together_with_head(self):
        store, counter = IdempotencyStore(), [0]
        bad_calls = [
            dict(expected_revision=1),
            dict(expected_state_hash=HASH0),
            dict(expected_revision=1, expected_state_hash=HASH0),  # head manquant
            dict(head=HeadState(1, HASH0)),  # head sans expected_*
        ]
        for kwargs in bad_calls:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    store.execute("prj-1", "ia", "k1", REQ,
                                  counter_op(counter), **kwargs)
        self.assertEqual(counter[0], 0)

    def test_revision_and_hash_validation_rejects_bool_and_garbage(self):
        for bad_revision in (True, -1, 1.5, "3", None):
            with self.subTest(revision=bad_revision):
                with self.assertRaises(ValueError):
                    HeadState(bad_revision, HASH0)
        for bad_hash in ("", "abc", "sha256:xyz", "sha256:" + "A" * 64, None):
            with self.subTest(hash=bad_hash):
                with self.assertRaises(ValueError):
                    HeadState(1, bad_hash)
        with self.assertRaises(ValueError):
            check_expected_head(HeadState(1, HASH0), expected_revision=True,
                                expected_state_hash=HASH0)

    def test_state_hash_is_stable_across_serialization_round_trips(self):
        state = {"documents": [{"id": "doc_film", "clips": [1, 2.5, "é"]}],
                 "revision_note": None, "zero": -0.0}
        round_tripped = json.loads(json.dumps(state))
        self.assertEqual(compute_state_hash(state),
                         compute_state_hash(round_tripped))
        self.assertEqual(canonical_json({"b": 1, "a": 2}), '{"a":2,"b":1}')

    def test_canonical_json_rejects_ambiguous_or_non_json_values(self):
        for bad in ({"a": float("nan")}, {"a": float("inf")}, {1: "x"},
                    {"a": (1, 2)}, {"a": {1, 2}}, {"a": b"bytes"},
                    {"a": object()}):
            with self.subTest(value=repr(bad)):
                with self.assertRaises(ValueError):
                    canonical_json(bad)
        deep = current = {}
        for _ in range(150):
            current["x"] = {}
            current = current["x"]
        with self.assertRaises(ValueError):
            canonical_json(deep)


class Concurrence(unittest.TestCase):
    def test_two_writers_same_revision_exactly_one_wins(self):
        store = IdempotencyStore()
        head = [HeadState(4, HASH1)]
        counter = [0]
        barrier = threading.Barrier(2)
        outcomes, errors = [], []

        def writer(key):
            def op():
                counter[0] += 1
                head[0] = HeadState(5, HASH0)
                return {"revision": 5}
            barrier.wait(timeout=10)
            try:
                outcomes.append(store.execute(
                    "prj-1", "ia", key, {"ops": [key]}, op,
                    expected_revision=4, expected_state_hash=HASH1,
                    head=lambda: head[0]))
            except RevisionConflict as exc:
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(f"k{i}",))
                   for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(counter[0], 1)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].current_revision, 5)

    def test_concurrent_same_key_executes_once(self):
        store, counter = IdempotencyStore(), [0]
        barrier = threading.Barrier(4)
        outcomes = []

        def send():
            barrier.wait(timeout=10)
            outcomes.append(store.execute("prj-1", "ia", "k1", REQ,
                                          counter_op(counter)))

        threads = [threading.Thread(target=send) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(counter[0], 1)
        self.assertEqual(sorted(o.replayed for o in outcomes),
                         [False, True, True, True])
        self.assertEqual({json.dumps(o.result) for o in outcomes},
                         {'{"revision": 1}'})


class PersistanceEtReprise(unittest.TestCase):
    def test_idempotency_survives_restart_via_export_restore(self):
        store, counter = IdempotencyStore(), [0]
        store.execute("prj-1", "ia", "cle-secrete-123", REQ,
                      counter_op(counter), result_revision=5)
        records = store.export_records()
        # La clé brute ne doit jamais apparaître dans le journal.
        self.assertNotIn("cle-secrete-123", json.dumps(records))

        restarted = IdempotencyStore()
        restarted.restore_records(records)
        out = restarted.execute("prj-1", "ia", "cle-secrete-123", REQ,
                                counter_op(counter))
        self.assertTrue(out.replayed)
        self.assertEqual(out.result, {"revision": 1})
        self.assertEqual(out.result_revision, 5)
        self.assertEqual(counter[0], 1)
        with self.assertRaises(IdempotencyConflict):
            restarted.execute("prj-1", "ia", "cle-secrete-123",
                              {"ops": []}, counter_op(counter))

    def test_prepared_record_is_outcome_unknown_until_record_committed(self):
        store = IdempotencyStore()
        store.execute("prj-1", "ia", "k1", REQ, lambda: {"revision": 5})
        records = store.export_records()
        records[0]["status"] = "prepared"
        records[0]["result"] = None

        restarted, counter = IdempotencyStore(), [0]
        restarted.restore_records(records)
        with self.assertRaises(OutcomeUnknown):
            restarted.execute("prj-1", "ia", "k1", REQ, counter_op(counter))
        self.assertEqual(counter[0], 0)
        # La reprise journal retrouve le commit : résolution sans réexécution.
        restarted.record_committed("prj-1", "ia", "k1", REQ,
                                   {"revision": 5}, result_revision=5)
        out = restarted.execute("prj-1", "ia", "k1", REQ, counter_op(counter))
        self.assertTrue(out.replayed)
        self.assertEqual(out.result_revision, 5)
        self.assertEqual(counter[0], 0)

    def test_restore_rejects_contradictory_or_invalid_records(self):
        store = IdempotencyStore()
        store.execute("prj-1", "ia", "k1", REQ, lambda: {"revision": 1})
        records = store.export_records()
        contradictory = records + [dict(records[0], result={"revision": 2})]
        with self.assertRaises(ValueError):
            IdempotencyStore().restore_records(contradictory)
        with self.assertRaises(ValueError):
            IdempotencyStore().restore_records(
                [dict(records[0], request_hash="pas-un-hash")])
        with self.assertRaises(ValueError):
            IdempotencyStore().restore_records(
                [dict(records[0], status="in_flight")])
        non_empty = IdempotencyStore()
        non_empty.restore_records(records)
        with self.assertRaises(ValueError):
            non_empty.restore_records(records)

    def test_lookup_unknown_key_returns_none(self):
        store = IdempotencyStore()
        self.assertIsNone(store.lookup("prj-1", "ia", "inconnue", REQ))


if __name__ == "__main__":
    unittest.main()
