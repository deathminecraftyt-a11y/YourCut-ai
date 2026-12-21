"""Tests du prototype inbox proof-file (simulation, stub TEST ONLY)."""
from __future__ import annotations

import json
import unittest

from ..inbox import (
    MAX_BATCH_BYTES,
    MAX_BATCH_ENTRIES,
    MAX_FILE_BYTES,
    BoundedReplayRegistry,
    ExpectedBinding,
    InboxEntry,
    ProofInbox,
    RefusalCode,
    canonical_bytes,
)
from .fixtures_test_only import (
    DUMMY_SIGNATURE,
    NOW,
    PLAN_HASH,
    PLAN_ID,
    StubVerifier,
    envelope_bytes,
)

EXPECTED = ExpectedBinding(PLAN_ID, PLAN_HASH)
SECRET = "SECRET-VALUE-DO-NOT-LOG-12345"


def make_inbox(verifier=None, registry=None):
    return ProofInbox(
        verifier=StubVerifier() if verifier is None else verifier,
        replay_registry=BoundedReplayRegistry() if registry is None else registry,
    )


_DEFAULT = object()


def entry(data=_DEFAULT, name="a.proof.json"):
    return InboxEntry(name, envelope_bytes() if data is _DEFAULT else data)


class TestAccept(unittest.TestCase):
    def test_valid_accepted_and_marked(self):
        reg = BoundedReplayRegistry()
        inbox = make_inbox(registry=reg)
        result = inbox.intake(entry(), EXPECTED, NOW)
        self.assertTrue(result.accepted)
        self.assertEqual(result.code, RefusalCode.ACCEPTED)
        self.assertEqual(result.public_code, "accepted")
        self.assertEqual(result.proof_id, "proof-sim-1")
        self.assertEqual(len(reg), 1)

    def test_trailing_newline_tolerated(self):
        inbox = make_inbox()
        self.assertTrue(
            inbox.intake(entry(envelope_bytes() + b"\n"), EXPECTED, NOW).accepted)

    def test_canonical_bytes_deterministic_without_signature(self):
        doc = json.loads(envelope_bytes())
        canon = canonical_bytes(doc)
        self.assertTrue(canon.startswith(b"yourcut.proof_inbox.sim.v1\n"))
        self.assertNotIn(DUMMY_SIGNATURE.encode(), canon)
        self.assertEqual(canon, canonical_bytes(dict(reversed(list(doc.items())))))

    def test_canonical_bytes_rejects_wrong_schema(self):
        with self.assertRaises(ValueError):
            canonical_bytes({"v": 1})


class TestDeclarationsFailClosed(unittest.TestCase):
    def test_no_verifier_refuses_without_parsing(self):
        inbox = ProofInbox(verifier=None, replay_registry=BoundedReplayRegistry())
        result = inbox.intake(entry(b"not json"), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.VERIFIER_NOT_DECLARED)
        self.assertEqual(result.public_code, "refused")

    def test_no_registry_refuses(self):
        inbox = ProofInbox(verifier=StubVerifier(), replay_registry=None)
        result = inbox.intake(entry(), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.REPLAY_NOT_DECLARED)

    def test_registry_without_contract_refuses(self):
        inbox = make_inbox(registry=object())
        self.assertEqual(inbox.intake(entry(), EXPECTED, NOW).code,
                         RefusalCode.REPLAY_NOT_DECLARED)

    def test_bad_clock_and_expected_binding_refuse(self):
        inbox = make_inbox()
        for now in (True, 1.5, "now", -1, None):
            self.assertEqual(inbox.intake(entry(), EXPECTED, now).code,
                             RefusalCode.CLOCK_INVALID, now)
        for expected in (None, ExpectedBinding("", PLAN_HASH),
                         ExpectedBinding(PLAN_ID, "sha256:XYZ"),
                         ExpectedBinding(PLAN_ID, "a" * 64)):
            self.assertEqual(inbox.intake(entry(), expected, NOW).code,
                             RefusalCode.EXPECTED_BINDING_INVALID, expected)

    def test_max_file_bytes_bounded_at_construction(self):
        for bad in (0, MAX_FILE_BYTES + 1, True, "8192"):
            with self.assertRaises(ValueError):
                ProofInbox(max_file_bytes=bad)


class TestNameAndSize(unittest.TestCase):
    def test_bad_names_refused(self):
        inbox = make_inbox()
        for name in ("../a.proof.json", "a/b.proof.json", "a..proof.json",
                     "a.json", ".proof.json", "a.proof.json ",
                     "x" * 65 + ".proof.json", "", None, 42):
            result = inbox.intake(entry(name=name), EXPECTED, NOW)
            self.assertEqual(result.code, RefusalCode.NAME_INVALID, name)

    def test_non_bytes_and_empty_refused(self):
        inbox = make_inbox()
        for data, code in ((bytearray(envelope_bytes()), RefusalCode.NOT_BYTES),
                           (memoryview(envelope_bytes()), RefusalCode.NOT_BYTES),
                           ("{}", RefusalCode.NOT_BYTES),
                           (None, RefusalCode.NOT_BYTES),
                           (b"", RefusalCode.EMPTY)):
            self.assertEqual(inbox.intake(entry(data), EXPECTED, NOW).code, code)

    def test_oversize_refused_before_parsing(self):
        inbox = make_inbox()
        # JSON invalide ET trop gros : la taille gagne (avant parsing).
        result = inbox.intake(entry(b"x" * (MAX_FILE_BYTES + 1)), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.TOO_LARGE)
        self.assertEqual(result.size, MAX_FILE_BYTES + 1)


class TestSchema(unittest.TestCase):
    def refuse_code(self, data):
        return make_inbox().intake(entry(data), EXPECTED, NOW).code

    def test_encoding_refusals(self):
        self.assertEqual(self.refuse_code(b"\xef\xbb\xbf" + envelope_bytes()),
                         RefusalCode.ENCODING_INVALID)
        self.assertEqual(self.refuse_code(b"\xff\xfe{}"),
                         RefusalCode.ENCODING_INVALID)
        self.assertEqual(self.refuse_code(envelope_bytes() + b"\x00"),
                         RefusalCode.ENCODING_INVALID)

    def test_json_refusals(self):
        self.assertEqual(self.refuse_code(b"{oops"), RefusalCode.JSON_INVALID)
        self.assertEqual(self.refuse_code(b"[1,2]"), RefusalCode.SCHEMA_INVALID)
        self.assertEqual(self.refuse_code(b"  " + envelope_bytes()),
                         RefusalCode.JSON_INVALID)
        nan = envelope_bytes().replace(b'"v": 1', b'"v": NaN')
        self.assertEqual(self.refuse_code(nan), RefusalCode.JSON_INVALID)

    def test_duplicate_keys_refused(self):
        raw = envelope_bytes().decode()
        dup = raw.replace('"v": 1', '"v": 1, "v": 1').encode()
        self.assertEqual(self.refuse_code(dup), RefusalCode.DUPLICATE_KEYS)

    def test_extra_and_missing_keys_refused(self):
        doc = json.loads(envelope_bytes())
        doc["extra"] = SECRET
        self.assertEqual(self.refuse_code(json.dumps(doc).encode()),
                         RefusalCode.SCHEMA_INVALID)
        doc = json.loads(envelope_bytes())
        del doc["kid"]
        self.assertEqual(self.refuse_code(json.dumps(doc).encode()),
                         RefusalCode.SCHEMA_INVALID)

    def test_strict_types_and_formats(self):
        cases = [
            {"v": True}, {"v": 2}, {"v": 1.0},
            {"kind": "yourcut.approval.v1"},
            {"proof_id": ""}, {"proof_id": "x" * 129},
            {"proof_id": "avec espace"}, {"proof_id": "épreuve"},
            {"plan_hash": "sha256:" + "A" * 64},
            {"plan_hash": "sha256:" + "a" * 63},
            {"issued_at": float(NOW)}, {"expires_at": True},
            {"kid": "k" * 65}, {"kid": "kid/1"},
            {"signature": "00" * 63}, {"signature": "AB" * 64},
            {"signature": ["00"]}, {"plan_id": {"x": 1}},
        ]
        for over in cases:
            self.assertEqual(self.refuse_code(envelope_bytes(**over)),
                             RefusalCode.SCHEMA_INVALID, over)

    def test_deep_nesting_and_huge_int_refused_not_crash(self):
        deep = b'{"v":' + b"[" * 3000 + b"]" * 3000 + b"}"
        self.assertIn(self.refuse_code(deep),
                      (RefusalCode.JSON_INVALID, RefusalCode.SCHEMA_INVALID))
        # 4000 chiffres : parsé, refusé par la sanity temporelle.
        huge = envelope_bytes().replace(
            str(NOW - 10).encode(), b"9" * 4000)
        self.assertEqual(self.refuse_code(huge), RefusalCode.SCHEMA_INVALID)
        # >4300 chiffres : limite int de Python, refusé au parsing.
        huger = envelope_bytes().replace(
            str(NOW - 10).encode(), b"9" * 5000)
        self.assertEqual(self.refuse_code(huger), RefusalCode.JSON_INVALID)

    def test_entry_none_refused(self):
        self.assertEqual(make_inbox().intake(None, EXPECTED, NOW).code,
                         RefusalCode.NAME_INVALID)

    def test_time_order_sanity(self):
        self.assertEqual(
            self.refuse_code(envelope_bytes(expires_at=NOW - 10)),
            RefusalCode.SCHEMA_INVALID)  # exp == iat
        self.assertEqual(
            self.refuse_code(envelope_bytes(issued_at=0)),
            RefusalCode.SCHEMA_INVALID)


class TestBindingAndExpiry(unittest.TestCase):
    def test_plan_and_hash_mismatch(self):
        inbox = make_inbox()
        self.assertEqual(
            inbox.intake(entry(envelope_bytes(plan_id="plan-autre")),
                         EXPECTED, NOW).code,
            RefusalCode.BINDING_MISMATCH)
        self.assertEqual(
            inbox.intake(entry(envelope_bytes(plan_hash="sha256:" + "b" * 64)),
                         EXPECTED, NOW).code,
            RefusalCode.BINDING_MISMATCH)

    def test_mismatch_does_not_burn_proof_id(self):
        inbox = make_inbox()
        inbox.intake(entry(envelope_bytes(plan_id="plan-autre")), EXPECTED, NOW)
        self.assertTrue(inbox.intake(entry(), EXPECTED, NOW).accepted)

    def test_expiry_boundary_exp_exclusive(self):
        data = envelope_bytes(expires_at=NOW + 300)
        self.assertTrue(make_inbox().intake(entry(data), EXPECTED, NOW + 299).accepted)
        self.assertEqual(
            make_inbox().intake(entry(data), EXPECTED, NOW + 300).code,
            RefusalCode.EXPIRED)

    def test_future_iat_skew_boundary(self):
        ok = envelope_bytes(issued_at=NOW + 30, expires_at=NOW + 330)
        self.assertTrue(make_inbox().intake(entry(ok), EXPECTED, NOW).accepted)
        late = envelope_bytes(issued_at=NOW + 31, expires_at=NOW + 331)
        self.assertEqual(make_inbox().intake(entry(late), EXPECTED, NOW).code,
                         RefusalCode.NOT_YET_VALID)

    def test_ttl_too_long(self):
        data = envelope_bytes(issued_at=NOW - 10, expires_at=NOW + 591)
        self.assertEqual(make_inbox().intake(entry(data), EXPECTED, NOW).code,
                         RefusalCode.TTL_TOO_LONG)
        edge = envelope_bytes(issued_at=NOW - 10, expires_at=NOW + 590)
        self.assertTrue(make_inbox().intake(entry(edge), EXPECTED, NOW).accepted)


class TestReplayAndSignature(unittest.TestCase):
    def test_replay_refused_second_time(self):
        inbox = make_inbox()
        self.assertTrue(inbox.intake(entry(), EXPECTED, NOW).accepted)
        result = inbox.intake(entry(name="b.proof.json"), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.REPLAY)

    def test_bad_signature_refused_and_not_burned(self):
        inbox = make_inbox()
        bad = envelope_bytes(signature="11" * 64)
        self.assertEqual(inbox.intake(entry(bad), EXPECTED, NOW).code,
                         RefusalCode.SIGNATURE_UNVERIFIED)
        self.assertTrue(inbox.intake(entry(), EXPECTED, NOW).accepted)

    def test_verifier_must_return_exact_true(self):
        for verdict in ("yes", 1, [True], None, False):
            inbox = make_inbox(verifier=lambda *_a, v=verdict: v)
            self.assertEqual(inbox.intake(entry(), EXPECTED, NOW).code,
                             RefusalCode.SIGNATURE_UNVERIFIED, verdict)

    def test_verifier_exception_refuses_without_leak(self):
        def boom(*_a):
            raise RuntimeError(SECRET)
        result = make_inbox(verifier=boom).intake(entry(), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.SIGNATURE_UNVERIFIED)
        self.assertNotIn(SECRET, result.log_line() + repr(result))

    def test_verifier_receives_canonical_and_kid(self):
        stub = StubVerifier()
        make_inbox(verifier=stub).intake(entry(), EXPECTED, NOW)
        (canon, sig, kid), = stub.calls
        self.assertEqual(sig, DUMMY_SIGNATURE)
        self.assertEqual(kid, "kid-sim-1")
        self.assertIn(b'"proof_id":"proof-sim-1"', canon)

    def test_registry_full_fails_closed_no_eviction(self):
        reg = BoundedReplayRegistry(capacity=1)
        inbox = make_inbox(registry=reg)
        self.assertTrue(inbox.intake(entry(), EXPECTED, NOW).accepted)
        other = envelope_bytes(proof_id="proof-sim-2")
        result = inbox.intake(entry(other, "b.proof.json"), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.REPLAY_STORE_FULL)
        # La première entrée n'a pas été évincée : son rejeu reste refusé.
        self.assertEqual(inbox.intake(entry(), EXPECTED, NOW).code,
                         RefusalCode.REPLAY)

    def test_registry_expired_entries_pruned(self):
        reg = BoundedReplayRegistry(capacity=1)
        inbox = make_inbox(registry=reg)
        self.assertTrue(inbox.intake(entry(), EXPECTED, NOW).accepted)
        later = envelope_bytes(proof_id="proof-sim-2",
                               issued_at=NOW + 400, expires_at=NOW + 700)
        result = inbox.intake(entry(later, "b.proof.json"), EXPECTED, NOW + 400)
        self.assertTrue(result.accepted)

    def test_registry_exception_and_garbage_refuse(self):
        class Exploding:
            def peek(self, *_a):
                raise RuntimeError(SECRET)
            def check_and_mark(self, *_a):
                return None
        result = make_inbox(registry=Exploding()).intake(entry(), EXPECTED, NOW)
        self.assertEqual(result.code, RefusalCode.REPLAY_STORE_UNAVAILABLE)
        self.assertNotIn(SECRET, result.log_line() + repr(result))

        class Garbage:
            def peek(self, *_a):
                return "maybe"
            def check_and_mark(self, *_a):
                return None
        self.assertEqual(
            make_inbox(registry=Garbage()).intake(entry(), EXPECTED, NOW).code,
            RefusalCode.REPLAY_STORE_UNAVAILABLE)

    def test_proof_id_reusable_after_expiry_only(self):
        inbox = make_inbox()
        self.assertTrue(inbox.intake(entry(), EXPECTED, NOW).accepted)
        fresh = envelope_bytes(issued_at=NOW + 400, expires_at=NOW + 700)
        # Avant expiration de la première : rejeu. Après : réutilisable.
        self.assertEqual(
            inbox.intake(entry(fresh, "b.proof.json"), EXPECTED, NOW + 100).code,
            RefusalCode.NOT_YET_VALID)
        self.assertTrue(
            inbox.intake(entry(fresh, "b.proof.json"), EXPECTED, NOW + 400).accepted)

    def test_concurrent_same_proof_exactly_one_accepted(self):
        import threading
        barrier = threading.Barrier(2)

        def slow_verifier(*_a):
            barrier.wait(timeout=5)
            return True

        inbox = make_inbox(verifier=slow_verifier)
        results = []
        threads = [threading.Thread(
            target=lambda: results.append(inbox.intake(entry(), EXPECTED, NOW)))
            for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertEqual(sorted(r.accepted for r in results), [False, True])
        self.assertIn(RefusalCode.REPLAY, [r.code for r in results])

    def test_registry_capacity_bounds(self):
        for bad in (0, -1, 10001, True, "10"):
            with self.assertRaises(ValueError):
                BoundedReplayRegistry(capacity=bad)


class TestBatch(unittest.TestCase):
    def test_batch_accepts_distinct_and_refuses_replay(self):
        inbox = make_inbox()
        entries = [
            entry(name="a.proof.json"),
            entry(name="b.proof.json"),  # même proof_id : rejeu
            entry(envelope_bytes(proof_id="proof-sim-2"), "c.proof.json"),
        ]
        results = inbox.intake_batch(entries, EXPECTED, NOW)
        self.assertEqual([r.code for r in results],
                         [RefusalCode.ACCEPTED, RefusalCode.REPLAY,
                          RefusalCode.ACCEPTED])

    def test_batch_duplicate_name_refused(self):
        inbox = make_inbox()
        entries = [entry(name="a.proof.json"),
                   entry(envelope_bytes(proof_id="proof-sim-2"), "a.proof.json")]
        results = inbox.intake_batch(entries, EXPECTED, NOW)
        self.assertEqual(results[1].code, RefusalCode.NAME_DUPLICATE)

    def test_batch_too_many_entries_marks_nothing(self):
        reg = BoundedReplayRegistry()
        inbox = make_inbox(registry=reg)
        entries = [entry(envelope_bytes(proof_id=f"p-{i}"), f"f{i}.proof.json")
                   for i in range(MAX_BATCH_ENTRIES + 1)]
        results = inbox.intake_batch(entries, EXPECTED, NOW)
        self.assertTrue(all(r.code is RefusalCode.BATCH_TOO_LARGE
                            for r in results))
        self.assertEqual(len(reg), 0)
        # Rien n'a été brûlé : l'admission unitaire passe ensuite.
        self.assertTrue(inbox.intake(entries[0], EXPECTED, NOW).accepted)

    def test_batch_total_bytes_bound_marks_nothing(self):
        reg = BoundedReplayRegistry()
        inbox = make_inbox(registry=reg)
        big = b"x" * MAX_FILE_BYTES
        count = MAX_BATCH_BYTES // MAX_FILE_BYTES + 1
        entries = [entry(big, f"f{i}.proof.json") for i in range(count)]
        results = inbox.intake_batch(entries, EXPECTED, NOW)
        self.assertTrue(all(r.code is RefusalCode.BATCH_TOO_LARGE
                            for r in results))
        self.assertEqual(len(reg), 0)

    def test_batch_invalid_type(self):
        results = make_inbox().intake_batch("nope", EXPECTED, NOW)
        self.assertEqual(results[0].code, RefusalCode.BATCH_INVALID)


class TestNoSecretLogged(unittest.TestCase):
    def test_secret_nowhere_in_result_surfaces(self):
        doc = json.loads(envelope_bytes())
        doc["api_key"] = SECRET
        result = make_inbox().intake(
            entry(json.dumps(doc).encode(), name="a.proof.json"), EXPECTED, NOW)
        for surface in (result.log_line(), repr(result), str(result),
                        result.public_code):
            self.assertNotIn(SECRET, surface)
            self.assertNotIn(DUMMY_SIGNATURE, surface)

    def test_accepted_log_line_has_no_ids_or_signature(self):
        result = make_inbox().intake(entry(), EXPECTED, NOW)
        line = result.log_line()
        self.assertNotIn("proof-sim-1", line)
        self.assertNotIn("a.proof.json", line)
        self.assertNotIn(DUMMY_SIGNATURE, line)
        self.assertNotIn("proof-sim-1", repr(result))

    def test_all_refusals_share_public_code(self):
        inbox = make_inbox()
        refusals = [
            inbox.intake(entry(b"{}"), EXPECTED, NOW),
            inbox.intake(entry(envelope_bytes(plan_id="x")), EXPECTED, NOW),
            inbox.intake(entry(b"x" * 9000), EXPECTED, NOW),
        ]
        self.assertEqual({r.public_code for r in refusals}, {"refused"})
        self.assertEqual(len({r.code for r in refusals}), 3)


if __name__ == "__main__":
    unittest.main()
