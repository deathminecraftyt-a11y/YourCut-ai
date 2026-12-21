"""Tests prototype v2 — fixtures TEST ONLY (voir fixtures_test_only).

Chaque sonde QA P1/P2 est rejouée en test nommé : small-order [L]P,
rejeu fail-closed par défaut, cooldown JWKS, burn sans burn-on-refusal,
JWKS mixte/stale, bornes/types.
"""
import dataclasses
import json
import threading
import time
import unittest
from types import SimpleNamespace

from ...jti_store.store import JtiError, JtiStore
from ..verifier import (ApprovalVerificationError, ApprovalVerifierV2,
                        ExpectedBinding, _B, _L, _add, _decode_point,
                        _decode_subgroup_point, _encode_point, _scalarmult,
                        canonical_claims, ed25519_verify, parse_jwks)
from .fixtures_test_only import (TEST_ISSUER, TEST_KID, _ROTATED_SEED,
                                 b64url, claims_with_jti, default_claims,
                                 jwks_entry, mint_attacker_proof,
                                 mint_raw_test_proof, mint_rotated_proof,
                                 mint_test_proof, public_for_seed,
                                 seed_for_index, test_jwks)

NOW = 1_700_000_000
EXPECTED = ExpectedBinding(plan_id="plan-A", plan_hash="hash-A",
                           project_id="proj-1", tool="clip.trim",
                           approval_level="plan", actor_id="agent-1")
IDENTITY = bytes([1]) + bytes(31)
# Encodages de torsion canoniques dérivés par [L]P sur des points
# quelconques (pas recopiés d'une liste) ; leurs propriétés sont
# prouvées dans le test, l'encodage seul n'est jamais cru sur parole.
TORSION_HEX = (
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000080",
    "0100000000000000000000000000000000000000000000000000000000000000",
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
    "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85",
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
    "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa",
    "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
)


class FakeMono:
    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


def verifier(**kw):
    kw.setdefault("issuer", TEST_ISSUER)
    kw.setdefault("jwks_source", test_jwks())
    kw.setdefault("clock", lambda: NOW)
    if "replay_store" not in kw:
        kw.setdefault("pure_verify_only", True)
    return ApprovalVerifierV2(**kw)


def store_verifier(store=None, **kw):
    return verifier(replay_store=store if store is not None else JtiStore(),
                    **kw)


class VerifierTestCase(unittest.TestCase):
    def assertRefused(self, proof, expected=EXPECTED, v=None, code=None):
        with self.assertRaises(ApprovalVerificationError) as cm:
            (v or verifier()).verify(proof, expected)
        if code:
            self.assertEqual(cm.exception.code, code)
        return cm.exception


class TestSubgroup(VerifierTestCase):
    def test_rfc8032_vector(self):
        pk = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a"
                           "0ee172f3daa62325af021a68f707511a")
        sig = bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertTrue(ed25519_verify(pk, b"", sig))
        self.assertFalse(ed25519_verify(pk, b"x", sig))

    def test_identity_key_forgery_refused(self):
        # Sonde QA exacte : A = identité, R = identité, S = 0.
        self.assertFalse(
            ed25519_verify(IDENTITY, b"anything", IDENTITY + bytes(32)))
        # JWKS identité seule : zéro retenue, erreur dès la construction.
        jwks = {"keys": [jwks_entry(x=b64url(IDENTITY))]}
        with self.assertRaises(ApprovalVerificationError) as cm:
            verifier(jwks_source=jwks)
        self.assertEqual(cm.exception.code, "approval_jwks_invalid")
        # JWKS mixte identité + valide : l'identité est écartée, une
        # preuve forgée sous son kid est refusée, la valide sert.
        mixed = {"keys": [jwks_entry(kid="evil", x=b64url(IDENTITY)),
                          jwks_entry()]}
        self.assertEqual(set(parse_jwks(mixed)), {TEST_KID})
        v = verifier(jwks_source=mixed)
        claims = default_claims(NOW, kid="evil")
        body = b64url(json.dumps(claims, sort_keys=True).encode())
        forged = body + "." + b64url(IDENTITY + bytes(32))
        self.assertRefused(forged, v=v)
        self.assertEqual(
            v.verify(mint_test_proof(default_claims(NOW)), EXPECTED).sub,
            "alice")

    def test_small_order_points_refused_as_a_and_r(self):
        valid_pk = public_for_seed(seed_for_index(0))
        for hex_enc in TORSION_HEX:
            enc = bytes.fromhex(hex_enc)
            with self.subTest(enc=hex_enc[:16]):
                point = _decode_point(enc)  # canonique, sur la courbe
                self.assertEqual(_encode_point(point), enc)
                # Propriété prouvée : ordre divisant le cofacteur 8.
                self.assertEqual(
                    _encode_point(_scalarmult(point, 8)), IDENTITY)
                with self.assertRaises(ValueError):
                    _decode_subgroup_point(enc)
                # Comme A : forgery R=identité, S=0 refusée.
                self.assertFalse(
                    ed25519_verify(enc, b"anything", IDENTITY + bytes(32)))
                # Comme R : refusée même avec une clé A honnête.
                self.assertFalse(ed25519_verify(
                    valid_pk, b"anything", enc + (1).to_bytes(32, "little")))
                # Dans un JWKS mixte : écartée, la clé valide sert.
                mixed = {"keys": [jwks_entry(kid="torsion", x=b64url(enc)),
                                  jwks_entry()]}
                self.assertEqual(set(parse_jwks(mixed)), {TEST_KID})

    def test_mixed_order_point_refused(self):
        # B + torsion d'ordre 2 : [8]P != identité (une liste noire ou le
        # test [8]P le laisserait passer), [L]P != identité le refuse.
        torsion = _decode_point(bytes.fromhex(TORSION_HEX[-1]))
        mixed_enc = _encode_point(_add(_B, torsion))
        mixed = _decode_point(mixed_enc)
        self.assertNotEqual(
            _encode_point(_scalarmult(mixed, 8)), IDENTITY)
        with self.assertRaises(ValueError):
            _decode_subgroup_point(mixed_enc)
        jwks = {"keys": [jwks_entry(kid="mixed", x=b64url(mixed_enc)),
                         jwks_entry()]}
        self.assertEqual(set(parse_jwks(jwks)), {TEST_KID})
        self.assertFalse(ed25519_verify(
            mixed_enc, b"anything", IDENTITY + bytes(32)))

    def test_noncanonical_points_and_signature_bounds(self):
        valid_pk = public_for_seed(seed_for_index(0))
        # Variantes non canoniques : y=1/x=0 signe 1, y=-1/x=0 signe 1,
        # y = P.
        for enc in (bytes([1]) + bytes(30) + bytes([0x80]),
                    bytes.fromhex("ec" + "ff" * 30 + "ff"),
                    bytes.fromhex("ed" + "ff" * 30 + "7f")):
            with self.subTest(enc=enc.hex()[:16]):
                with self.assertRaises(ValueError):
                    _decode_point(enc)
                self.assertFalse(ed25519_verify(
                    enc, b"m", IDENTITY + bytes(32)))
                self.assertFalse(ed25519_verify(
                    valid_pk, b"m", enc + (1).to_bytes(32, "little")))
        # S >= L, longueurs et types : False, jamais d'exception.
        self.assertFalse(ed25519_verify(
            valid_pk, b"m", IDENTITY + _L.to_bytes(32, "little")))
        for args in ((b"court", b"m", bytes(64)),
                     (valid_pk, b"m", bytes(63)),
                     ("pas-des-bytes", b"m", bytes(64)),
                     (valid_pk, "pas-des-bytes", bytes(64)),
                     (None, None, None)):
            self.assertFalse(ed25519_verify(*args))


class TestVerifyPure(VerifierTestCase):
    def test_valid_proof_pure_and_frozen_claims(self):
        claims = default_claims(NOW)
        proof = mint_test_proof(claims)
        v = verifier()
        out = v.verify(proof, EXPECTED)
        self.assertEqual((out.sub, out.kid, out.jti),
                         ("alice", TEST_KID, "jti-000000000001"))
        self.assertNotIn("session-test-only", out.sid_sha256)
        self.assertNotIn("session-test-only", repr(out))
        self.assertEqual(out.claims["amr"], ("pwd",))  # gelé en tuple
        with self.assertRaises(TypeError):
            out.claims["sub"] = "mallory"
        # Pure : répétable, aucune consommation implicite.
        self.assertEqual(v.verify(proof, EXPECTED).jti, out.jti)

    def test_forged_tampered_cross_and_pinned(self):
        claims = default_claims(NOW)
        self.assertRefused(mint_attacker_proof(claims))
        body, sig = mint_test_proof(claims).split(".")
        forged = {**claims, "sub": "mallory",
                  "approver_id": "user:mallory"}
        tampered = b64url(json.dumps(forged).encode()) + "." + sig
        self.assertRefused(tampered)
        proof = mint_test_proof(claims)
        for field, value in (("plan_id", "plan-B"), ("plan_hash", "hash-B"),
                             ("project_id", "proj-2"),
                             ("tool", "clip.delete"),
                             ("approval_level", "enhanced"),
                             ("actor_id", "agent-2")):
            with self.subTest(field=field):
                other = ExpectedBinding(**{**EXPECTED.__dict__, field: value})
                self.assertRefused(proof, expected=other)
        publish = ExpectedBinding(
            **{**EXPECTED.__dict__,
               "scope": "yourcut.export.publish.approve"})
        self.assertRefused(proof, expected=publish)  # cross-scope
        for over in ({"iss": "https://evil.example"}, {"aud": "autre"},
                     {"kid": "kid-inconnu"}, {"decision": "reject"},
                     {"approver_id": "user:bob"},
                     {"nonce": "autre-nonce-0001"},
                     {"expires_at": NOW + 301}, {"v": 2}):
            with self.subTest(over=over):
                self.assertRefused(
                    mint_test_proof(default_claims(NOW, **over)))
        # Épinglé production : le jeton du double est refusé.
        pinned = ApprovalVerifierV2(jwks_source=test_jwks(),
                                    clock=lambda: NOW,
                                    pure_verify_only=True)
        self.assertRefused(proof, v=pinned)

    def test_tool_none_requires_plan_preview(self):
        expected = ExpectedBinding(**{**EXPECTED.__dict__, "tool": None})
        ok = default_claims(NOW, tool="yourcut.plan_preview")
        self.assertEqual(
            verifier().verify(mint_test_proof(ok), expected).sub, "alice")
        self.assertRefused(mint_test_proof(default_claims(NOW)),
                           expected=expected)

    def test_expiry_ttl_nbf_step_up_self(self):
        expired = default_claims(NOW - 400, exp=NOW - 100,
                                 expires_at=NOW - 100)
        self.assertRefused(mint_test_proof(expired),
                           code="approval_expired")
        ttl = default_claims(NOW, exp=NOW + 601, expires_at=NOW + 601)
        self.assertRefused(mint_test_proof(ttl))
        self.assertRefused(
            mint_test_proof(default_claims(NOW, nbf=NOW + 3600)))
        self.assertRefused(
            mint_test_proof(default_claims(NOW, iat=NOW + 3600,
                                           exp=NOW + 3900,
                                           expires_at=NOW + 3900)))
        exp_enh = ExpectedBinding(**{**EXPECTED.__dict__,
                                     "approval_level": "enhanced"})
        for over in ({"auth_time": NOW - 301, "amr": ["webauthn"]},
                     {"auth_time": NOW - 10, "amr": ["pwd"]}):
            self.assertRefused(
                mint_test_proof(default_claims(
                    NOW, approval_level="enhanced", **over)),
                expected=exp_enh, code="approval_step_up_required")
        ok = default_claims(NOW, approval_level="enhanced",
                            auth_time=NOW - 10, amr=["pwd", "webauthn"])
        self.assertEqual(
            verifier().verify(mint_test_proof(ok), exp_enh).sub, "alice")
        # Publish exige le step-up même en niveau plan.
        pub = ExpectedBinding(
            **{**EXPECTED.__dict__,
               "scope": "yourcut.export.publish.approve"})
        weak_pub = default_claims(
            NOW, scope="yourcut.export.publish.approve",
            auth_time=NOW - 301, amr=["pwd"],
            exp=NOW + 300, expires_at=NOW + 300)
        self.assertRefused(mint_test_proof(weak_pub), expected=pub,
                           code="approval_step_up_required")
        self_ = default_claims(NOW, sub="agent-1",
                               approver_id="user:agent-1")
        self.assertRefused(mint_test_proof(self_),
                           code="approval_self_approval")


class TestReplayFailClosed(VerifierTestCase):
    def test_construction_fail_closed_by_default(self):
        with self.assertRaises(ValueError):
            ApprovalVerifierV2(issuer=TEST_ISSUER,
                               jwks_source=test_jwks(),
                               clock=lambda: NOW)
        with self.assertRaises(ValueError):  # ambigu : les deux
            verifier(replay_store=JtiStore(), pure_verify_only=True)
        with self.assertRaises(ValueError):  # flag non booléen
            verifier(pure_verify_only=1)
        with self.assertRaises(ValueError):  # magasin incomplet
            verifier(replay_store=object())
        # Callback apply sans magasin : refusé dès la création.
        with self.assertRaises(ValueError):
            verifier().as_write_path_callback(EXPECTED, phase="apply")
        with self.assertRaises(ValueError):
            verifier().as_write_path_callback(EXPECTED, phase="autre")

    def test_pure_verifier_cannot_consume_or_burn(self):
        v = verifier()
        verified = v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        for call in (lambda: v.consume(verified, EXPECTED, now=NOW),
                     lambda: v.verify_consumed(verified, EXPECTED, now=NOW),
                     lambda: v.burn(verified, EXPECTED, now=NOW)):
            with self.assertRaises(ApprovalVerificationError) as cm:
                call()
            self.assertEqual(cm.exception.code,
                             "approval_replay_unavailable")

    def test_approve_then_apply_consumes_once(self):
        v = store_verifier()
        claims = default_claims(NOW)
        proof = mint_test_proof(claims)
        approve = v.as_write_path_callback(EXPECTED, phase="approve")
        apply = v.as_write_path_callback(EXPECTED, phase="apply")
        self.assertTrue(approve(claims, proof))
        self.assertTrue(approve(claims, proof))  # pas de burn à l'approbation
        self.assertTrue(apply(claims, proof))
        self.assertFalse(apply(claims, proof))  # rejeu
        self.assertTrue(approve(claims, proof))  # verify() reste pure

    def test_altered_presented_claims_do_not_burn(self):
        # Sonde QA : altéré -> False, légitime ensuite -> True, rejeu -> False.
        v = store_verifier()
        claims = default_claims(NOW)
        proof = mint_test_proof(claims)
        apply = v.as_write_path_callback(EXPECTED)
        self.assertFalse(apply({**claims, "sub": "mallory"}, proof))
        self.assertFalse(apply("pas-un-dict", proof))
        self.assertFalse(apply(claims, mint_attacker_proof(claims)))
        self.assertTrue(apply(claims, proof))
        self.assertFalse(apply(claims, proof))

    def test_presented_claims_type_confusion_no_burn(self):
        for presented in ({"v": 1.0}, {"v": True},
                          {"extra": float("nan")},
                          {"extra": float("inf")},
                          {"iat": float(NOW)}):
            with self.subTest(presented=presented):
                v = store_verifier()
                claims = default_claims(NOW)
                proof = mint_test_proof(claims)
                apply = v.as_write_path_callback(EXPECTED)
                self.assertFalse(apply({**claims, **presented}, proof))
                self.assertTrue(apply(claims, proof))
        # amr en tuple côté présentateur = liste signée : accepté.
        v = store_verifier()
        claims = default_claims(NOW)
        proof = mint_test_proof(claims)
        apply = v.as_write_path_callback(EXPECTED)
        self.assertTrue(apply({**claims, "amr": ("pwd",)}, proof))
        self.assertIsNone(canonical_claims({"x": float("nan")}))
        self.assertNotEqual(canonical_claims({"v": 1}),
                            canonical_claims({"v": 1.0}))
        self.assertNotEqual(canonical_claims({"v": 1}),
                            canonical_claims({"v": True}))

    def test_callback_binding_dict_g2(self):
        v = store_verifier()
        claims = default_claims(NOW)
        proof = mint_test_proof(claims)
        binding = {"plan_id": "plan-A", "plan_hash": "hash-A",
                   "project_id": "proj-1", "tool": "clip.trim",
                   "approval_level": "plan", "actor_id": "agent-1"}
        apply = v.as_write_path_callback()  # liaison par appel
        self.assertFalse(apply(claims, proof, {**binding,
                                               "plan_id": "plan-B"}))
        self.assertFalse(apply(claims, proof, {"plan_id": "plan-A"}))
        self.assertFalse(apply(claims, proof))  # ni expected ni binding
        self.assertTrue(apply(claims, proof, binding))
        self.assertFalse(apply(claims, proof, binding))

    def test_consume_verify_consumed_replay(self):
        v = store_verifier()
        verified = v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        with self.assertRaises(ApprovalVerificationError) as cm:
            v.verify_consumed(verified, EXPECTED, now=NOW)
        self.assertEqual(cm.exception.code, "approval_unverified")
        # Mauvaise liaison : refus sans burn, la bonne passe ensuite.
        other = ExpectedBinding(**{**EXPECTED.__dict__, "plan_id": "plan-B"})
        with self.assertRaises(ApprovalVerificationError):
            v.consume(verified, other, now=NOW)
        receipt = v.consume(verified, EXPECTED, now=NOW)
        self.assertEqual(receipt.status, "consumed")
        self.assertEqual(
            v.verify_consumed(verified, EXPECTED, now=NOW).status,
            "consumed")
        with self.assertRaises(ApprovalVerificationError) as cm:
            v.consume(verified, EXPECTED, now=NOW)
        self.assertEqual(cm.exception.code, "approval_replay")
        for bad_now in (True, float(NOW), "maintenant"):
            with self.assertRaises(ApprovalVerificationError):
                v.consume(verified, EXPECTED, now=bad_now)

    def test_forged_verified_approval_cannot_burn(self):
        v = store_verifier()
        verified = v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        forged = dataclasses.replace(verified, _origin=object())
        for call in (lambda: v.consume(forged, EXPECTED, now=NOW),
                     lambda: v.burn(forged, EXPECTED, now=NOW)):
            with self.assertRaises(ApprovalVerificationError):
                call()
        # Le jti légitime n'a pas été grillé.
        self.assertEqual(
            v.consume(verified, EXPECTED, now=NOW).status, "consumed")

    def test_superseded_proof_burned_not_executable(self):
        v = store_verifier()
        first = v.verify(
            mint_test_proof(claims_with_jti(NOW, "jti-000000000001")),
            EXPECTED)
        second = v.verify(
            mint_test_proof(claims_with_jti(NOW, "jti-000000000002")),
            EXPECTED)
        receipt = v.burn(second, EXPECTED, now=NOW, reason="superseded")
        self.assertEqual(receipt.status, "burned")
        self.assertEqual(receipt.underlying_status, "revoked")
        # Idempotent, et jamais exécutable.
        self.assertTrue(
            v.burn(second, EXPECTED, now=NOW, reason="superseded").already)
        with self.assertRaises(ApprovalVerificationError) as cm:
            v.consume(second, EXPECTED, now=NOW)
        self.assertEqual(cm.exception.code, "jti_revoked")
        with self.assertRaises(ApprovalVerificationError) as cm:
            v.verify_consumed(second, EXPECTED, now=NOW)
        # Magasin actuel : tombstone jamais consommé -> approval_unverified
        # (le plan vise jti_revoked avec le statut burned, extension
        # jti_store hors zone) ; refusé et non exécutable dans les deux cas.
        self.assertEqual(cm.exception.code, "approval_unverified")
        # La première approbation reste exécutable.
        self.assertEqual(
            v.consume(first, EXPECTED, now=NOW).status, "consumed")
        with self.assertRaises(ValueError):
            v.burn(first, EXPECTED, now=NOW, reason="nimporte")

    def test_burn_after_consume_refused_without_mutation(self):
        v = store_verifier()
        verified = v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        v.consume(verified, EXPECTED, now=NOW)
        with self.assertRaises(ApprovalVerificationError) as cm:
            v.burn(verified, EXPECTED, now=NOW, reason="revoked")
        self.assertEqual(cm.exception.code, "approval_already_consumed")
        self.assertEqual(
            v.verify_consumed(verified, EXPECTED, now=NOW).status,
            "consumed")

    def test_store_receipt_and_error_mapping(self):
        class TruthyStore:
            def consume(self, *a, **kw):
                return True  # truthy ne suffit pas

            def verify_consumed(self, *a, **kw):
                return True

            def revoke(self, *a, **kw):
                return True

        v = store_verifier(TruthyStore())
        verified = v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        with self.assertRaises(ApprovalVerificationError) as cm:
            v.consume(verified, EXPECTED, now=NOW)
        self.assertEqual(cm.exception.code, "approval_unverified")

        class RaisingStore:
            def __init__(self, exc):
                self.exc = exc

            def consume(self, *a, **kw):
                raise self.exc

            def verify_consumed(self, *a, **kw):
                raise self.exc

            def revoke(self, *a, **kw):
                raise self.exc

        for exc, code in ((RuntimeError("boom"), "jti_store_unavailable"),
                          (JtiError("jti_store_full", "plein"),
                           "jti_store_unavailable"),
                          (JtiError("approval_replay", "rejeu"),
                           "approval_replay")):
            with self.subTest(code=code):
                v = store_verifier(RaisingStore(exc))
                verified = v.verify(
                    mint_test_proof(default_claims(NOW)), EXPECTED)
                with self.assertRaises(ApprovalVerificationError) as cm:
                    v.consume(verified, EXPECTED, now=NOW)
                self.assertEqual(cm.exception.code, code)

    def test_store_with_native_burn(self):
        class BurnStore:
            def __init__(self):
                self.burned = []

            def consume(self, *a, **kw):
                raise AssertionError("non appelé")

            def verify_consumed(self, jti, *, binding, now):
                raise JtiError("approval_unverified", "jamais consommé")

            def burn(self, jti, *, binding, exp, reason, **kw):
                self.burned.append((jti, reason))
                return SimpleNamespace(
                    status="burned", binding_fingerprint=binding,
                    expires_at=exp, already=False)

        store = BurnStore()
        v = store_verifier(store)
        verified = v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        receipt = v.burn(verified, EXPECTED, now=NOW, reason="rejected")
        self.assertEqual((receipt.status, receipt.underlying_status),
                         ("burned", "burned"))
        self.assertEqual(store.burned, [("jti-000000000001", "rejected")])


class TestJwksFilter(VerifierTestCase):
    def test_mixed_jwks_filters_not_rejects(self):
        mixed = {"keys": [
            None,
            "pas-un-dict",
            {"kty": "RSA", "kid": "rsa", "n": "AAAA", "e": "AQAB"},
            {"kty": "EC", "crv": "P-256", "kid": "ec", "x": "AAAA"},
            {"kty": "OKP", "crv": "X25519", "kid": "x25519", "x": "AAAA"},
            jwks_entry(kid="enc", use="enc"),
            jwks_entry(kid="hs", alg="HS256"),
            jwks_entry(kid="sign-only", key_ops=["sign"]),
            jwks_entry(kid="ops-bad", key_ops="verify"),
            jwks_entry(kid="x" * 129),
            jwks_entry(kid="x-trop-long", x="A" * 10000),
            jwks_entry(kid="x-court", x=b64url(b"court")),
            jwks_entry(),  # la seule retenue
        ]}
        self.assertEqual(set(parse_jwks(mixed)), {TEST_KID})
        v = verifier(jwks_source=mixed)
        self.assertEqual(
            v.verify(mint_test_proof(default_claims(NOW)), EXPECTED).sub,
            "alice")

    def test_alg_use_key_ops_absent_or_verify_accepted(self):
        entry = jwks_entry()
        for field in ("alg", "use"):
            del entry[field]
        self.assertEqual(set(parse_jwks({"keys": [entry]})), {TEST_KID})
        entry = jwks_entry(key_ops=["verify"])
        self.assertEqual(set(parse_jwks({"keys": [entry]})), {TEST_KID})

    def test_duplicate_and_zero_retained(self):
        with self.assertRaises(ApprovalVerificationError):
            parse_jwks({"keys": [jwks_entry(), jwks_entry()]})
        # Doublon écartée + retenue même kid : la retenue sert.
        mixed = {"keys": [jwks_entry(x=b64url(IDENTITY)), jwks_entry()]}
        self.assertEqual(set(parse_jwks(mixed)), {TEST_KID})
        for bad in ({"keys": []}, {"keys": "pas-une-liste"}, {},
                    {"keys": [{"kty": "RSA", "kid": "k"}]},
                    {"keys": [jwks_entry(alg="HS256")]},
                    "pas-un-dict", None):
            with self.subTest(bad=str(bad)[:40]):
                with self.assertRaises(ApprovalVerificationError) as cm:
                    parse_jwks(bad)
                self.assertEqual(cm.exception.code, "approval_jwks_invalid")

    def test_jwks_caps(self):
        too_many = {"keys": [{"kty": "RSA", "kid": f"k{i}"}
                             for i in range(257)]}
        with self.assertRaises(ApprovalVerificationError):
            parse_jwks(too_many)
        retained = {"keys": [jwks_entry(kid=f"kid-{i}",
                                        seed=seed_for_index(i))
                             for i in range(65)]}
        with self.assertRaises(ApprovalVerificationError):
            parse_jwks(retained)


class TestJwksCooldown(VerifierTestCase):
    def counting_source(self, behavior):
        calls = []

        def source():
            calls.append(1)
            return behavior(len(calls))

        return source, calls

    def test_unknown_kid_burst_single_fetch_then_rotation(self):
        mono = FakeMono()
        rotated = {"keys": [jwks_entry(),
                            jwks_entry(kid="kid-rotated",
                                       seed=_ROTATED_SEED)]}
        state = {"jwks": test_jwks()}
        source, calls = self.counting_source(lambda n: state["jwks"])
        v = verifier(jwks_source=source, monotonic_clock=mono)
        v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        self.assertEqual(len(calls), 1)
        # Rafale de kid inconnus : aucun fetch supplémentaire (cooldown,
        # le premier chargement est la référence).
        for i in range(5):
            self.assertRefused(
                mint_test_proof(default_claims(NOW, kid=f"inconnu-{i}")),
                v=v)
        self.assertEqual(len(calls), 1)
        # Kid connu servi du cache pendant le cooldown.
        v.verify(mint_test_proof(default_claims(NOW)), EXPECTED)
        self.assertEqual(len(calls), 1)
        # Rotation pendant le cooldown : refusée, servie après +61 s.
        state["jwks"] = rotated
        rotated_claims = default_claims(NOW, kid="kid-rotated")
        self.assertRefused(mint_rotated_proof(rotated_claims), v=v)
        self.assertEqual(len(calls), 1)
        mono.advance(61)
        self.assertEqual(
            v.verify(mint_rotated_proof(rotated_claims), EXPECTED).kid,
            "kid-rotated")
        self.assertEqual(len(calls), 2)

    def test_first_load_failure_cools_down_then_recovers(self):
        mono = FakeMono()
        def behavior(n):
            if n == 1:
                raise RuntimeError("réseau en panne")
            return test_jwks()

        source, calls = self.counting_source(behavior)
        v = verifier(jwks_source=source, monotonic_clock=mono)
        proof = mint_test_proof(default_claims(NOW))
        self.assertRefused(proof, v=v, code="approval_jwks_unavailable")
        self.assertRefused(proof, v=v, code="approval_jwks_unavailable")
        self.assertEqual(len(calls), 1)  # pas de rafale de retry
        mono.advance(61)
        self.assertEqual(v.verify(proof, EXPECTED).sub, "alice")
        self.assertEqual(len(calls), 2)

    def test_expired_cache_failure_no_stale_then_recovers(self):
        mono = FakeMono()
        state = {"fail": False}

        def behavior(n):
            if state["fail"]:
                raise RuntimeError("réseau en panne")
            return test_jwks()

        source, calls = self.counting_source(behavior)
        v = verifier(jwks_source=source, monotonic_clock=mono)
        proof = mint_test_proof(default_claims(NOW))
        v.verify(proof, EXPECTED)
        mono.advance(301)  # cache expiré
        state["fail"] = True
        # Erreur codée, jamais RuntimeError brute, aucun stale servi.
        self.assertRefused(proof, v=v, code="approval_jwks_unavailable")
        self.assertRefused(proof, v=v, code="approval_jwks_unavailable")
        self.assertEqual(len(calls), 2)
        mono.advance(61)
        state["fail"] = False
        self.assertEqual(v.verify(proof, EXPECTED).sub, "alice")
        self.assertEqual(len(calls), 3)

    def test_failed_refresh_keeps_fresh_cache(self):
        mono = FakeMono()
        state = {"fail": False}

        def behavior(n):
            if state["fail"]:
                raise RuntimeError("réseau en panne")
            return test_jwks()

        source, calls = self.counting_source(behavior)
        v = verifier(jwks_source=source, monotonic_clock=mono)
        proof = mint_test_proof(default_claims(NOW))
        v.verify(proof, EXPECTED)
        mono.advance(61)  # hors cooldown, cache encore frais
        state["fail"] = True
        unknown = mint_test_proof(default_claims(NOW, kid="inconnu"))
        self.assertRefused(unknown, v=v, code="approval_jwks_unavailable")
        self.assertEqual(len(calls), 2)
        # Cache frais non écrasé : le kid connu sert toujours.
        self.assertEqual(v.verify(proof, EXPECTED).sub, "alice")
        # Pendant le cooldown d'échec : kid inconnu, aucun fetch.
        self.assertRefused(unknown, v=v, code="approval_unverified")
        self.assertEqual(len(calls), 2)

    def test_source_malformed_is_coded_unavailable(self):
        for raw in ({"keys": []}, ["pas-un-dict"], None, 42):
            with self.subTest(raw=str(raw)[:30]):
                v = verifier(jwks_source=lambda raw=raw: raw,
                             monotonic_clock=FakeMono())
                self.assertRefused(
                    mint_test_proof(default_claims(NOW)), v=v,
                    code="approval_jwks_unavailable")

    def test_static_source_parsed_once_no_fetch(self):
        jwks = test_jwks()
        v = verifier(jwks_source=jwks)
        jwks["keys"] = []  # mutation après construction : sans effet
        self.assertEqual(
            v.verify(mint_test_proof(default_claims(NOW)), EXPECTED).sub,
            "alice")
        self.assertEqual(v.fetch_count, 0)
        self.assertRefused(
            mint_test_proof(default_claims(NOW, kid="inconnu")), v=v)
        self.assertEqual(v.fetch_count, 0)

    def test_concurrent_unknown_kid_single_fetch(self):
        calls = []
        barrier = threading.Barrier(8)

        def source():
            calls.append(1)
            time.sleep(0.2)
            return test_jwks()

        v = verifier(jwks_source=source, monotonic_clock=FakeMono())
        proof = mint_test_proof(default_claims(NOW, kid="inconnu"))
        results = []

        def worker():
            barrier.wait()
            try:
                v.verify(proof, EXPECTED)
                results.append("accepté")
            except ApprovalVerificationError as exc:
                results.append(exc.code)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        self.assertEqual(len(calls), 1)
        self.assertEqual(results, ["approval_unverified"] * 8)

    def test_cache_hit_not_blocked_by_slow_fetch(self):
        mono = FakeMono()
        entered, release = threading.Event(), threading.Event()
        state = {"slow": False}

        def source():
            if state["slow"]:
                entered.set()
                release.wait(timeout=10)
            return test_jwks()

        v = verifier(jwks_source=source, monotonic_clock=mono)
        proof = mint_test_proof(default_claims(NOW))
        v.verify(proof, EXPECTED)
        mono.advance(61)
        state["slow"] = True
        unknown = mint_test_proof(default_claims(NOW, kid="inconnu"))
        outcome = []
        thread = threading.Thread(
            target=lambda: outcome.append(
                self._code_of(v, unknown)))
        thread.start()
        self.assertTrue(entered.wait(timeout=5))
        # Hit cache frais : répond pendant que le fetch est bloqué.
        self.assertEqual(v.verify(proof, EXPECTED).sub, "alice")
        self.assertTrue(thread.is_alive())
        release.set()
        thread.join(timeout=10)
        self.assertEqual(outcome, ["approval_unverified"])
        self.assertEqual(v.fetch_count, 2)

    @staticmethod
    def _code_of(v, proof):
        try:
            v.verify(proof, EXPECTED)
            return "accepté"
        except ApprovalVerificationError as exc:
            return exc.code

    def test_reentrant_source_refused_not_deadlocked(self):
        holder = {}
        inner_codes = []

        def source():
            try:
                holder["v"].verify(
                    mint_test_proof(default_claims(NOW)), EXPECTED)
                inner_codes.append("accepté")
            except ApprovalVerificationError as exc:
                inner_codes.append(exc.code)
            return test_jwks()

        v = verifier(jwks_source=source, monotonic_clock=FakeMono())
        holder["v"] = v
        self.assertEqual(
            v.verify(mint_test_proof(default_claims(NOW)), EXPECTED).sub,
            "alice")
        self.assertEqual(inner_codes, ["approval_jwks_unavailable"])


class TestBoundsAndTypes(VerifierTestCase):
    def test_proof_bounds_and_types(self):
        valid = mint_test_proof(default_claims(NOW))
        for proof in (None, b"bytes", ["liste"], "", "pas-une-preuve",
                      valid + ".extra", valid + "x", "x" * 8193,
                      "." + valid.split(".")[1],
                      valid.split(".")[0] + "."):
            with self.subTest(proof=str(proof)[:30]):
                self.assertRefused(proof)
        # Claim extra énorme : refusé par la borne de taille/chaîne.
        huge = mint_test_proof(default_claims(NOW, extra="x" * 9000))
        self.assertRefused(huge)
        self.assertRefused(
            mint_test_proof(default_claims(NOW, extra="x" * 2000)))

    def test_claims_types_strict(self):
        for over in ({"v": 1.0}, {"v": True}, {"v": "1"},
                     {"scope": ["yourcut.mcp.write_path.approve"]},
                     {"scope": "autre.scope"}, {"decision": ["approve"]},
                     {"iss": [TEST_ISSUER]}, {"aud": None},
                     {"iat": float(NOW)}, {"iat": True},
                     {"exp": str(NOW + 300)}, {"auth_time": -5},
                     {"kid": "k" * 129}, {"plan_hash": "h" * 513},
                     {"amr": []}, {"amr": ["pwd", "pwd"]},
                     {"amr": ["pwd"] * 17}, {"amr": [42]},
                     {"amr": "pwd"}):
            with self.subTest(over=str(over)[:50]):
                self.assertRefused(
                    mint_test_proof(default_claims(NOW, **over)))

    def test_jti_and_id_alignment_with_store(self):
        # 15 caractères : refusé (magasin >= 16) ; 16 : accepté.
        self.assertRefused(mint_test_proof(
            claims_with_jti(NOW, "jti-00000000001")))
        self.assertEqual(
            verifier().verify(
                mint_test_proof(claims_with_jti(NOW, "jti-000000000001")),
                EXPECTED).sub, "alice")
        for over in ({"jti": "jti!000000000001", "nonce": "jti!000000000001"},
                     {"sub": "alice+1", "approver_id": "user:alice+1"},
                     {"sid": "session avec espaces"}):
            with self.subTest(over=over):
                self.assertRefused(
                    mint_test_proof(default_claims(NOW, **over)))

    def test_claims_shape_bounds(self):
        many = {f"extra_{i}": i for i in range(50)}
        self.assertRefused(mint_test_proof(default_claims(NOW, **many)))
        deep = {"a": {"a": {"a": {"a": {"a": 1}}}}}
        self.assertRefused(
            mint_test_proof(default_claims(NOW, extra=deep)))
        self.assertRefused(mint_test_proof(
            default_claims(NOW, extra=list(range(40)))))

    def test_duplicate_keys_and_nan_constant_refused(self):
        claims = default_claims(NOW)
        body = json.dumps(claims, sort_keys=True).encode()
        dup = body.replace(b'"v": 1', b'"v": 1, "v": 1', 1)
        self.assertNotEqual(dup, body)
        self.assertRefused(mint_raw_test_proof(dup))
        nan_body = body.replace(b"{", b'{"extra": NaN, ', 1)
        self.assertRefused(mint_raw_test_proof(nan_body))
        self.assertRefused(mint_raw_test_proof(b"pas du json"))
        self.assertRefused(mint_raw_test_proof(b"[1, 2, 3]"))

    def test_expected_binding_types(self):
        proof = mint_test_proof(default_claims(NOW))
        for expected in (
                ExpectedBinding(**{**EXPECTED.__dict__,
                                   "plan_id": ["plan-A"]}),
                ExpectedBinding(**{**EXPECTED.__dict__, "scope": ["x"]}),
                ExpectedBinding(**{**EXPECTED.__dict__, "tool": 42}),
                ExpectedBinding(**{**EXPECTED.__dict__,
                                   "approval_level": "admin"}),
                {"plan_id": "plan-A"}, None):
            with self.subTest(expected=str(expected)[:40]):
                self.assertRefused(proof, expected=expected)

    def test_clock_and_constructor_validation(self):
        proof = mint_test_proof(default_claims(NOW))
        def boom():
            raise RuntimeError("horloge cassée")

        self.assertRefused(proof, v=verifier(clock=boom))
        self.assertRefused(proof, v=verifier(clock=lambda: "maintenant"))
        self.assertRefused(
            proof, v=verifier(jwks_source=lambda: test_jwks(),
                              monotonic_clock=boom),
            code="approval_jwks_unavailable")
        for kw in ({"jwks_cache_ttl": 0}, {"jwks_cache_ttl": True},
                   {"jwks_refresh_cooldown": -1},
                   {"strong_amr": frozenset()},
                   {"strong_amr": {"webauthn", 42}},
                   {"clock": "pas-callable"}, {"issuer": ""},
                   {"audience": None}, {"jwks_source": 42}):
            with self.subTest(kw=str(kw)[:40]):
                with self.assertRaises((ValueError,
                                        ApprovalVerificationError)):
                    verifier(**kw)


if __name__ == "__main__":
    unittest.main()
