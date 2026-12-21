"""Tests de la proposition P0 approbation authentifiée (logique pure).

Le double de signature ci-dessous est un HMAC de TEST uniquement :
en production le serveur Quantum signe en Ed25519 (clé privée côté
serveur, jamais partagée) et YourCut vérifie via JWKS/kid. Un secret
partagé HMAC ne doit pas être le mécanisme de production : tout
vérificateur pourrait alors forger n'importe quelle identité.
"""
import hashlib
import hmac
import unittest

from yourcut.catalogue.p0_approbation.approval import (
    AUDIENCE, ISSUER, ApprovalError, Challenge, NonceStore,
    canonical_signing_input, verify_approval,
)

NOW = 1_800_000_000
HASH = "sha256:" + "a" * 64
KEY = b"test-only-key-0123456789abcdef"
KIDS = {"quantum-2026-12": KEY}


def sign(claims, key=KEY):
    return hmac.new(key, canonical_signing_input(claims),
                    hashlib.sha256).hexdigest()


def verify_fn(data, signature, kid):
    key = KIDS.get(kid)
    return key is not None and isinstance(signature, str) and \
        hmac.compare_digest(
            hmac.new(key, data, hashlib.sha256).hexdigest(), signature)


def challenge(**kw):
    base = dict(scope="yourcut.mcp.write_path.approve", plan_id="plan-1",
                plan_hash=HASH, project_id="proj-1",
                actor_id="agent:claude", expires_at=NOW + 900,
                tool="yourcut.plan_preview", approval_level="plan")
    return Challenge(**{**base, **kw})


def claims(**kw):
    base = dict(v=1, iss=ISSUER, aud=AUDIENCE, sub="quantum:user-42",
                sid="sess-123", scope="yourcut.mcp.write_path.approve",
                plan_id="plan-1", plan_hash=HASH, project_id="proj-1",
                tool="yourcut.plan_preview", approval_level="plan",
                actor_id="agent:claude", decision="approve",
                auth_time=NOW - 60, amr=["pwd", "webauthn"],
                iat=NOW, nbf=NOW, exp=NOW + 300,
                jti="jti-0123456789abcdef", kid="quantum-2026-12")
    return {**base, **kw}


class T(unittest.TestCase):
    def setUp(self):
        self.nonces = NonceStore()

    def ok(self, c=None, ch=None, **kw):
        c = claims() if c is None else c
        return verify_approval(c, sign(c), challenge=ch or challenge(),
                               now=NOW, verify_fn=verify_fn,
                               nonces=self.nonces, **kw)

    def code(self, c=None, ch=None, sig=None, **kw):
        c = claims() if c is None else c
        with self.assertRaises(ApprovalError) as ctx:
            verify_approval(c, sign(c) if sig is None else sig,
                            challenge=ch or challenge(), now=NOW,
                            verify_fn=kw.pop("verify_fn", verify_fn),
                            nonces=self.nonces, **kw)
        return ctx.exception.code

    def test_valid_identity_comes_from_signed_sub(self):
        rec = self.ok()
        self.assertEqual(rec["approver_id"], "quantum:user-42")
        self.assertNotIn("sid", rec)  # audit: empreinte, pas la session
        self.assertTrue(rec["session_fingerprint"].startswith("sha256:"))

    def test_declarative_approver_cannot_rename(self):
        self.assertEqual(self.code(declared_approver="user:nlox"),
                         "approval_unverified")
        # Même valeur que le sub : toléré, mais l'identité reste le sub.
        self.assertEqual(self.ok(declared_approver="quantum:user-42")
                         ["approver_id"], "quantum:user-42")

    def test_no_verifier_fail_closed(self):
        self.assertEqual(self.code(verify_fn=None), "approval_unverified")

    def test_forged_signature_and_unknown_kid(self):
        self.assertEqual(self.code(sig=sign(claims(), b"x" * 32)),
                         "approval_unverified")
        self.assertEqual(self.code(claims(kid="quantum-2099-01")),
                         "approval_unverified")

    def test_tampered_claim_breaks_signature(self):
        c = claims()
        sig = sign(c)
        c["sub"] = "quantum:attacker"
        self.assertEqual(self.code(c, sig=sig), "approval_unverified")

    def test_cross_scope_replay_refused(self):
        pub = challenge(scope="yourcut.export.publish.approve",
                        tool=None, approval_level="enhanced")
        self.assertEqual(self.code(ch=pub), "approval_unverified")

    def test_plan_hash_project_tool_level_actor_binding(self):
        for kw in (dict(plan_hash="sha256:" + "b" * 64),
                   dict(plan_id="plan-2"), dict(project_id="proj-2"),
                   dict(tool="yourcut.other"),
                   dict(approval_level="enhanced"),
                   dict(actor_id="agent:other")):
            self.assertEqual(self.code(claims(**kw)),
                             "approval_unverified", kw)

    def test_self_approval_refused(self):
        self.assertEqual(
            self.code(claims(sub="agent:claude")), "approval_refused")

    def test_expired_and_not_yet_valid(self):
        self.assertEqual(self.code(claims(iat=NOW - 400, nbf=NOW - 400,
                                          exp=NOW - 1,
                                          auth_time=NOW - 460)),
                         "approval_expired")
        self.assertEqual(self.code(claims(iat=NOW + 3600, nbf=NOW + 3600,
                                          exp=NOW + 3900,
                                          auth_time=NOW + 3540)),
                         "approval_unverified")

    def test_ttl_capped_and_bounded_by_plan_expiry(self):
        self.assertEqual(self.code(claims(exp=NOW + 601)),
                         "approval_unverified")  # > MAX_TTL write_path
        ch = challenge(expires_at=NOW + 120)
        self.assertEqual(self.code(ch=ch), "approval_unverified")

    def test_replay_single_use(self):
        self.ok()
        self.assertEqual(self.code(), "approval_replay")

    def test_corrupted_copy_does_not_burn_jti(self):
        self.assertEqual(self.code(sig="00" * 32), "approval_unverified")
        self.assertEqual(self.ok()["approver_id"], "quantum:user-42")

    def test_publish_requires_recent_step_up(self):
        ch = challenge(scope="yourcut.export.publish.approve",
                       tool=None, approval_level="enhanced")
        stale = claims(scope="yourcut.export.publish.approve", tool=None,
                       approval_level="enhanced", auth_time=NOW - 3600,
                       exp=NOW + 240)
        self.assertEqual(self.code(stale, ch=ch),
                         "approval_step_up_required")
        fresh = claims(scope="yourcut.export.publish.approve", tool=None,
                       approval_level="enhanced", auth_time=NOW - 30,
                       exp=NOW + 240, jti="jti-fedcba9876543210")
        rec = verify_approval(fresh, sign(fresh), challenge=ch, now=NOW,
                              verify_fn=verify_fn, nonces=self.nonces)
        self.assertEqual(rec["scope"], "yourcut.export.publish.approve")

    def test_enhanced_write_requires_step_up(self):
        ch = challenge(approval_level="enhanced")
        c = claims(approval_level="enhanced", auth_time=NOW - 3600)
        self.assertEqual(self.code(c, ch=ch),
                         "approval_step_up_required")

    def test_foreign_issuer_audience_and_unknown_fields(self):
        self.assertEqual(self.code(claims(iss="https://evil.example")),
                         "approval_unverified")
        self.assertEqual(self.code(claims(aud="autre-app")),
                         "approval_unverified")
        c = claims()
        c["admin"] = True
        self.assertEqual(self.code(c), "approval_unverified")
        c = claims()
        del c["sub"]
        self.assertEqual(self.code(c), "approval_unverified")

    def test_types_bool_is_not_int(self):
        self.assertEqual(self.code(claims(exp=True)),
                         "approval_unverified")
        self.assertEqual(self.code(claims(v=True)), "approval_unverified")


if __name__ == "__main__":
    unittest.main()
