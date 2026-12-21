"""Tests prototype vérificateur — fixtures TEST ONLY (voir fixtures_test_only)."""
import base64
import json
import unittest

from ..verifier import (ApprovalVerificationError, ApprovalVerifier,
                        ExpectedBinding, ed25519_verify, parse_jwks)
from .fixtures_test_only import (TEST_ISSUER, TEST_KID, default_claims,
                                 mint_attacker_proof, mint_test_proof,
                                 test_jwks)

NOW = 1_700_000_000
EXPECTED = ExpectedBinding(plan_id="plan-A", plan_hash="hash-A",
                           project_id="proj-1", tool="clip.trim",
                           approval_level="plan", actor_id="agent-1")


def verifier(**kw):
    kw.setdefault("issuer", TEST_ISSUER)
    kw.setdefault("jwks_source", test_jwks())
    kw.setdefault("clock", lambda: NOW)
    return ApprovalVerifier(**kw)


class TestVerifier(unittest.TestCase):
    def assertRefused(self, proof, expected=EXPECTED, v=None, code=None):
        with self.assertRaises(ApprovalVerificationError) as cm:
            (v or verifier()).verify(proof, expected)
        if code:
            self.assertEqual(cm.exception.code, code)

    def test_valid_proof_and_callback(self):
        claims = default_claims(NOW)
        proof = mint_test_proof(claims)
        out = verifier().verify(proof, EXPECTED)
        self.assertEqual((out.sub, out.kid, out.jti),
                         ("alice", TEST_KID, "jti-00000001"))
        self.assertNotIn("session-test-only", out.sid_sha256)
        cb = verifier().as_write_path_callback(EXPECTED)
        self.assertTrue(cb(claims, proof))
        self.assertFalse(cb({**claims, "sub": "mallory"}, proof))

    def test_rfc8032_vector(self):
        # Vecteur RFC 8032 §7.1 TEST 1 (message vide).
        pk = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a"
                           "0ee172f3daa62325af021a68f707511a")
        sig = bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertTrue(ed25519_verify(pk, b"", sig))
        self.assertFalse(ed25519_verify(pk, b"x", sig))

    def test_forged_signature_and_tampered_claim(self):
        claims = default_claims(NOW)
        self.assertRefused(mint_attacker_proof(claims))  # clé hors JWKS
        body, sig = mint_test_proof(claims).split(".")
        forged = json.loads(base64.urlsafe_b64decode(body + "=="))
        forged["sub"] = forged["approver_id"] = "mallory"
        forged["approver_id"] = "user:mallory"
        tampered = base64.urlsafe_b64encode(json.dumps(forged).encode()) \
            .rstrip(b"=").decode() + "." + sig
        self.assertRefused(tampered)
        self.assertRefused("pas-une-preuve")
        self.assertRefused(None)
        self.assertRefused(mint_test_proof(claims) + ".extra")

    def test_cross_plan_tool_level_actor_scope(self):
        proof = mint_test_proof(default_claims(NOW))
        for field, value in (("plan_id", "plan-B"), ("plan_hash", "hash-B"),
                             ("project_id", "proj-2"), ("tool", "clip.delete"),
                             ("approval_level", "enhanced"),
                             ("actor_id", "agent-2")):
            with self.subTest(field=field):
                other = ExpectedBinding(**{**EXPECTED.__dict__, field: value})
                self.assertRefused(proof, expected=other)
        publish = ExpectedBinding(
            **{**EXPECTED.__dict__,
               "scope": "yourcut.export.publish.approve"})
        self.assertRefused(proof, expected=publish)  # cross-scope

    def test_iss_aud_kid_and_pinned_production_refuses_double(self):
        for over in ({"iss": "https://evil.example"}, {"aud": "autre"},
                     {"kid": "kid-inconnu"}, {"decision": "reject"}):
            with self.subTest(over=over):
                self.assertRefused(mint_test_proof(default_claims(NOW, **over)))
        # Vérificateur épinglé production : le jeton du double est refusé.
        pinned = ApprovalVerifier(jwks_source=test_jwks(),
                                  clock=lambda: NOW)
        self.assertRefused(mint_test_proof(default_claims(NOW)), v=pinned)

    def test_coherences(self):
        for over in ({"approver_id": "user:bob"}, {"nonce": "autre-nonce-1"},
                     {"expires_at": NOW + 301}, {"v": 2}):
            with self.subTest(over=over):
                self.assertRefused(mint_test_proof(default_claims(NOW, **over)))

    def test_expiry_ttl_nbf(self):
        expired = default_claims(NOW - 400, exp=NOW - 100,
                                 expires_at=NOW - 100)
        self.assertRefused(mint_test_proof(expired), code="approval_expired")
        ttl = default_claims(NOW, exp=NOW + 601, expires_at=NOW + 601)
        self.assertRefused(mint_test_proof(ttl))
        future = default_claims(NOW, nbf=NOW + 3600)
        self.assertRefused(mint_test_proof(future))

    def test_step_up_enhanced(self):
        exp_enh = ExpectedBinding(**{**EXPECTED.__dict__,
                                     "approval_level": "enhanced"})
        stale = default_claims(NOW, approval_level="enhanced",
                               auth_time=NOW - 301, amr=["webauthn"])
        self.assertRefused(mint_test_proof(stale), expected=exp_enh,
                           code="approval_step_up_required")
        weak = default_claims(NOW, approval_level="enhanced",
                              auth_time=NOW - 10, amr=["pwd"])
        self.assertRefused(mint_test_proof(weak), expected=exp_enh,
                           code="approval_step_up_required")
        ok = default_claims(NOW, approval_level="enhanced",
                            auth_time=NOW - 10, amr=["pwd", "webauthn"])
        self.assertEqual(verifier().verify(mint_test_proof(ok), exp_enh).sub,
                         "alice")

    def test_self_approval_and_replay(self):
        self_ = default_claims(NOW, sub="agent-1", approver_id="user:agent-1")
        self.assertRefused(mint_test_proof(self_),
                           code="approval_self_approval")
        seen = set()
        v = verifier(jti_consumer=lambda jti, exp: jti not in seen
                     and not seen.add(jti))
        proof = mint_test_proof(default_claims(NOW))
        v.verify(proof, EXPECTED)
        self.assertRefused(proof, v=v, code="approval_replay")

    def test_jwks_strict_and_bounded_refresh(self):
        for bad in ({"keys": []},
                    {"keys": [{"kty": "RSA", "crv": "Ed25519",
                               "kid": "k", "x": "AAAA"}]},
                    {"keys": [{"kty": "OKP", "crv": "X25519",
                               "kid": "k", "x": "AAAA"}]},
                    {"keys": [{**test_jwks()["keys"][0], "alg": "HS256"}]},
                    {"keys": test_jwks()["keys"] * 2}):
            with self.subTest(bad=str(bad)[:40]):
                with self.assertRaises(ApprovalVerificationError):
                    parse_jwks(bad)
        calls = []
        def source():
            calls.append(1)
            return test_jwks()
        v = verifier(jwks_source=source)
        v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        self.assertEqual(len(calls), 1)  # cache
        unknown = mint_test_proof(default_claims(NOW, kid="kid-inconnu"))
        self.assertRefused(unknown, v=v)
        self.assertEqual(len(calls), 2)  # un seul refresh borné


if __name__ == "__main__":
    unittest.main()
