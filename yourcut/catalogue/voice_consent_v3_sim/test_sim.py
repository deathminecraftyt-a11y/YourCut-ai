"""Tests du contrat simulé de consentement voix v3.

Aucun clonage, aucun audio, aucun secret : preuves opaques de test et
vérificateur injecté factice. L'accent est sur les refus fail-closed.
"""

import json
import threading
import unittest
from datetime import datetime, timedelta, timezone

from .sim import (DEFAULT_TEXT_REGISTRY, ConsentRefused, IdentityProof,
                  VoiceConsentGateSim, consent_text_hash)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
ACCT = "qacct_alice0001"
OTHER = "qacct_bob000002"
VOICE = "voice_alice0001"
CID = "consent_alice001"
VERSION = "3.0"
HASH = consent_text_hash(VERSION, DEFAULT_TEXT_REGISTRY[VERSION])


def proof(account=ACCT, ref="proof-ref-opaque-1", verified=NOW,
          expires=NOW + timedelta(hours=1), assurance="session"):
    return IdentityProof(account, ref, verified, expires, assurance)


def verifier_ok(p, account, now):
    return p.account_id == account


def make_gate(verifier=verifier_ok, registry=None):
    return VoiceConsentGateSim(verifier, registry)


def grant(gate, **over):
    kw = dict(consent_id=CID, account_id=ACCT, voice_id=VOICE,
              usages={"preview_internal", "publication_noncommercial"},
              granted_at=NOW, expires_at=NOW + timedelta(days=180),
              text_version=VERSION, text_hash=HASH,
              identity_proof=proof(), now=NOW)
    kw.update(over)
    gate.grant(**kw)


def authorize(gate, **over):
    kw = dict(consent_id=CID, session_account_id=ACCT, voice_id=VOICE,
              usage="publication_noncommercial", identity_proof=proof(),
              now=NOW + timedelta(minutes=5))
    kw.update(over)
    return gate.authorize_generation(**kw)


class TestHappyPath(unittest.TestCase):
    def test_grant_then_authorize_allowed(self):
        gate = make_gate(); grant(gate)
        d = authorize(gate)
        self.assertTrue(d.allowed); self.assertEqual(d.code, "allowed")

    def test_commercial_allowed_only_when_explicitly_granted(self):
        gate = make_gate()
        grant(gate, usages={"publication_commercial"},
              identity_proof=proof(assurance="step_up"))
        self.assertTrue(authorize(
            gate, usage="publication_commercial").allowed)


class TestFailClosedAuthorization(unittest.TestCase):
    def setUp(self):
        self.gate = make_gate(); grant(self.gate)

    def test_other_account_session_refused(self):  # rejeu inter-comptes v2
        d = authorize(self.gate, session_account_id=OTHER,
                      identity_proof=proof(OTHER))
        self.assertEqual((d.allowed, d.code), (False, "account_mismatch"))

    def test_proof_of_other_account_refused(self):
        d = authorize(self.gate, identity_proof=proof(OTHER))
        self.assertEqual(d.code, "identity_account_mismatch")

    def test_other_voice_refused(self):
        d = authorize(self.gate, voice_id="voice_bob0000002")
        self.assertEqual(d.code, "voice_mismatch")

    def test_commercial_not_covered_refused(self):
        d = authorize(self.gate, usage="publication_commercial")
        self.assertEqual((d.allowed, d.code),
                         (False, "usage_not_covered_commercial"))

    def test_unknown_usage_and_case_variant_refused(self):
        self.assertEqual(authorize(self.gate, usage="ads").code,
                         "usage_unknown")
        self.assertEqual(authorize(
            self.gate, usage="Publication_Noncommercial").code,
            "usage_unknown")

    def test_unknown_consent_refused(self):
        d = authorize(self.gate, consent_id="consent_inconnu01")
        self.assertEqual(d.code, "consent_unknown")

    def test_expired_at_boundary_refused(self):
        d = authorize(self.gate, now=NOW + timedelta(days=180),
                      identity_proof=proof(
                          verified=NOW + timedelta(days=180),
                          expires=NOW + timedelta(days=180, hours=1)))
        self.assertEqual(d.code, "consent_expired")

    def test_before_grant_refused(self):
        d = authorize(self.gate, now=NOW - timedelta(seconds=1),
                      identity_proof=proof(
                          verified=NOW - timedelta(hours=1),
                          expires=NOW + timedelta(hours=1)))
        self.assertEqual(d.code, "consent_not_yet_valid")

    def test_naive_timestamp_refused(self):
        d = authorize(self.gate, now=datetime(2026, 12, 21, 12, 5))
        self.assertEqual(d.code, "timestamp_naive_or_malformed")

    def test_expired_proof_refused(self):
        d = authorize(self.gate, now=NOW + timedelta(hours=2))
        self.assertEqual(d.code, "identity_proof_expired")

    def test_missing_proof_refused(self):
        d = authorize(self.gate, identity_proof=None)
        self.assertEqual(d.code, "identity_proof_missing")


class TestVerifierInjection(unittest.TestCase):
    def test_no_verifier_fails_closed_at_grant(self):
        gate = make_gate(verifier=None)
        with self.assertRaises(ConsentRefused) as ctx:
            grant(gate)
        self.assertEqual(ctx.exception.code, "identity_verifier_missing")

    def test_verifier_exception_and_truthy_non_true_refused(self):
        for bad in (lambda p, a, n: (_ for _ in ()).throw(RuntimeError()),
                    lambda p, a, n: 1, lambda p, a, n: "yes",
                    lambda p, a, n: None, lambda p, a, n: False):
            gate = make_gate(verifier=bad)
            with self.assertRaises(ConsentRefused) as ctx:
                grant(gate)
            self.assertEqual(ctx.exception.code,
                             "identity_verification_failed")


class TestGrantValidation(unittest.TestCase):
    def assert_grant_refused(self, code, **over):
        gate = make_gate()
        with self.assertRaises(ConsentRefused) as ctx:
            grant(gate, **over)
        self.assertEqual(ctx.exception.code, code)

    def test_validity_over_366_days_refused(self):
        self.assert_grant_refused(
            "consent_validity_too_long",
            expires_at=NOW + timedelta(days=367))

    def test_exactly_366_days_accepted(self):
        gate = make_gate()
        grant(gate, expires_at=NOW + timedelta(days=366))

    def test_already_expired_and_future_grant_refused(self):
        self.assert_grant_refused("consent_already_expired",
                                  expires_at=NOW)
        self.assert_grant_refused(
            "consent_not_yet_valid",
            granted_at=NOW + timedelta(days=1),
            expires_at=NOW + timedelta(days=30))

    def test_unknown_or_empty_usage_refused(self):
        self.assert_grant_refused("usage_unknown_or_empty", usages=set())
        self.assert_grant_refused("usage_unknown_or_empty",
                                  usages={"everything"})
        self.assert_grant_refused("usage_unknown_or_empty",
                                  usages="publication_commercial")

    def test_malformed_ids_refused(self):
        self.assert_grant_refused("account_id_malformed",
                                  account_id="alice@example.com")
        self.assert_grant_refused("voice_id_malformed", voice_id="alice")
        self.assert_grant_refused("consent_id_malformed", consent_id="x")

    def test_duplicate_consent_id_refused(self):
        gate = make_gate(); grant(gate)
        with self.assertRaises(ConsentRefused) as ctx:
            grant(gate)
        self.assertEqual(ctx.exception.code, "consent_id_duplicate")

    def test_proof_account_mismatch_at_grant_refused(self):
        self.assert_grant_refused("identity_account_mismatch",
                                  identity_proof=proof(OTHER))


class TestConsentText(unittest.TestCase):
    def test_unknown_version_refused(self):  # v2 ne passe pas en v3
        gate = make_gate()
        with self.assertRaises(ConsentRefused) as ctx:
            grant(gate, text_version="2.0",
                  text_hash=consent_text_hash("2.0", "ancien texte"))
        self.assertEqual(ctx.exception.code,
                         "consent_text_version_unknown")

    def test_tampered_hash_refused(self):
        gate = make_gate()
        with self.assertRaises(ConsentRefused) as ctx:
            grant(gate, text_hash="0" * 64)
        self.assertEqual(ctx.exception.code, "consent_text_hash_mismatch")

    def test_text_altered_after_grant_blocks_generation(self):
        registry = dict(DEFAULT_TEXT_REGISTRY)
        gate = make_gate(registry=registry); grant(gate)
        gate._texts[VERSION] = "texte modifié après coup"
        self.assertEqual(authorize(gate).code,
                         "consent_text_hash_mismatch")

    def test_hash_is_domain_separated_and_version_bound(self):
        text = DEFAULT_TEXT_REGISTRY[VERSION]
        self.assertNotEqual(HASH, consent_text_hash("3.1", text))
        import hashlib
        self.assertNotEqual(
            HASH, hashlib.sha256(text.encode()).hexdigest())


class TestRevocation(unittest.TestCase):
    def setUp(self):
        self.gate = make_gate(); grant(self.gate)

    def test_revocation_blocks_immediately_and_mid_generation(self):
        # Chunk 1 autorisé, révocation, chunk 2 refusé : immédiat.
        self.assertTrue(authorize(self.gate).allowed)
        self.gate.revoke(consent_id=CID, identity_proof=proof(),
                         now=NOW + timedelta(minutes=6))
        d = authorize(self.gate, now=NOW + timedelta(minutes=6))
        self.assertEqual((d.allowed, d.code), (False, "consent_revoked"))

    def test_revocation_by_other_account_refused_and_consent_lives(self):
        with self.assertRaises(ConsentRefused) as ctx:
            self.gate.revoke(consent_id=CID, identity_proof=proof(OTHER),
                             now=NOW + timedelta(minutes=6))
        self.assertEqual(ctx.exception.code, "identity_account_mismatch")
        self.assertTrue(authorize(self.gate).allowed)

    def test_double_revocation_refused_still_blocked(self):
        self.gate.revoke(consent_id=CID, identity_proof=proof(), now=NOW)
        with self.assertRaises(ConsentRefused) as ctx:
            self.gate.revoke(consent_id=CID, identity_proof=proof(),
                             now=NOW)
        self.assertEqual(ctx.exception.code, "consent_already_revoked")
        self.assertFalse(authorize(self.gate).allowed)

    def test_revoke_unknown_consent_refused(self):
        with self.assertRaises(ConsentRefused) as ctx:
            self.gate.revoke(consent_id="consent_inconnu01",
                             identity_proof=proof(), now=NOW)
        self.assertEqual(ctx.exception.code, "consent_unknown")

    def test_concurrent_authorize_after_revoke_all_denied(self):
        self.gate.revoke(consent_id=CID, identity_proof=proof(), now=NOW)
        results = []
        threads = [threading.Thread(
            target=lambda: results.append(authorize(self.gate).allowed))
            for _ in range(16)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(results, [False] * 16)


class TestJournal(unittest.TestCase):
    def test_journal_has_no_audio_text_or_proof_secret(self):
        gate = make_gate(); grant(gate)
        authorize(gate)
        authorize(gate, usage="publication_commercial")
        gate.revoke(consent_id=CID, identity_proof=proof(),
                    now=NOW + timedelta(minutes=7))
        blob = json.dumps(gate.journal())
        self.assertNotIn("proof-ref-opaque-1", blob)   # aucune preuve
        self.assertNotIn("Je consens", blob)            # pas le texte
        for entry in gate.journal():
            self.assertTrue(all(isinstance(v, str)
                                for v in entry.values()))
            self.assertNotIn("audio", entry)
        events = [e["event"] for e in gate.journal()]
        self.assertEqual(events, ["granted", "generation_allowed",
                                  "generation_denied", "revoked"])
        self.assertIn(HASH, blob)  # empreinte du texte, elle, est tracée

    def test_journal_is_a_copy(self):
        gate = make_gate(); grant(gate)
        gate.journal()[0]["code"] = "falsifié"
        self.assertEqual(gate.journal()[0]["code"], "granted")


if __name__ == "__main__":
    unittest.main()


class TestCriticHardening(unittest.TestCase):
    def test_commercial_grant_requires_step_up(self):
        gate = make_gate()
        with self.assertRaises(ConsentRefused) as ctx:
            grant(gate, usages={"publication_commercial"})
        self.assertEqual(ctx.exception.code,
                         "commercial_requires_step_up")

    def test_non_string_inputs_refused_not_crash(self):
        gate = make_gate(); grant(gate)
        self.assertEqual(authorize(gate, usage=["x"]).code,
                         "usage_unknown")
        self.assertEqual(authorize(gate, consent_id=123).code,
                         "consent_unknown")
        gate2 = make_gate()
        with self.assertRaises(ConsentRefused):
            grant(gate2, usages=[["publication_commercial"]])
        with self.assertRaises(ConsentRefused):
            grant(gate2, account_id=12345)

    def test_journal_never_copies_malformed_ids(self):
        gate = make_gate(); grant(gate)
        authorize(gate, session_account_id="secret-colle-par-erreur",
                  voice_id="mot de passe hunter2")
        blob = json.dumps(gate.journal())
        self.assertNotIn("secret-colle", blob)
        self.assertNotIn("hunter2", blob)
        self.assertIn("<malformed>", blob)
