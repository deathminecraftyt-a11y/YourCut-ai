"""Signed consent (v2): signature, provenance, revocation, v1 legacy.

Fail-closed contract: no valid signature from a trusted signer =>
no cloning authorization, whatever the declared name says.
"""
import copy
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.voice import (  # noqa: E402
    ConsentError, ConsentTrust, Purpose, TrustedSigner, authorize,
    ed25519_public_key, parse_consent, sign_consent)
from yourcut.engines.voice.consent import (  # noqa: E402
    _ed25519_sign, _ed25519_verify)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
GRANTED = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
SEED = bytes(range(32))
OTHER_SEED = bytes(range(32, 64))
HMAC_KEY = b"vault-test-key-" + bytes(32)


def v1_doc(**overrides):
    doc = {
        "schema": "yourcut.voice-consent/1",
        "consent_id": "consent-001",
        "subject_id": "subject-001",
        "signed_name": "Personne Exemple",
        "voice_profile_id": "profile-001",
        "reference_audio_sha256": "a" * 64,
        "purposes": ["narration"],
        "languages": ["fr"],
        "commercial_use": False,
        "granted_at": "2026-12-01T10:00:00+01:00",
        "expires_at": "2027-12-01T10:00:00+01:00",
        "status": "granted",
        "revoked_at": None,
        "statement_version": 1,
        "attestations": {
            "is_voice_owner_or_authorized": True,
            "understands_synthetic_cloning": True,
            "acknowledges_ai_disclosure": True,
        },
    }
    doc.update(overrides)
    return doc


def signed(doc=None, **kwargs):
    kwargs.setdefault("signer_id", "signer-001")
    kwargs.setdefault("key_id", "key-001")
    kwargs.setdefault("algorithm", "ed25519")
    kwargs.setdefault("key", SEED)
    kwargs.setdefault("signed_at", GRANTED)
    return sign_consent(doc or v1_doc(), **kwargs)


def trust(**kwargs):
    kwargs.setdefault("signers", (TrustedSigner(
        signer_id="signer-001", key_id="key-001", algorithm="ed25519",
        key=ed25519_public_key(SEED), subject_id="subject-001"),))
    return ConsentTrust(**kwargs)


def authorize_record(record, **kwargs):
    kwargs.setdefault("voice_profile_id", "profile-001")
    kwargs.setdefault("reference_sha256", "a" * 64)
    kwargs.setdefault("purpose", Purpose.NARRATION)
    kwargs.setdefault("language", "fr")
    kwargs.setdefault("commercial_use", False)
    kwargs.setdefault("now", NOW)
    return authorize(record, **kwargs)


class Ed25519VectorTests(unittest.TestCase):
    def test_rfc8032_test1(self):
        seed = bytes.fromhex(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031"
            "cae7f60")
        public = ed25519_public_key(seed)
        self.assertEqual(
            public.hex(),
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f"
            "707511a")
        signature = _ed25519_sign(seed, b"")
        self.assertEqual(
            signature.hex(),
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e0652"
            "24901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655"
            "141438e7a100b")
        self.assertTrue(_ed25519_verify(public, b"", signature))
        self.assertFalse(_ed25519_verify(public, b"x", signature))
        forged = signature[:-1] + bytes([signature[-1] ^ 1])
        self.assertFalse(_ed25519_verify(public, b"", forged))


class SignedConsentTests(unittest.TestCase):
    def assert_code(self, code, doc, trust_store=None):
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(doc, trust=trust_store or trust())
        self.assertEqual(ctx.exception.code, code)

    def test_valid_signature_authorizes_with_provenance(self):
        record = parse_consent(signed(), trust=trust())
        self.assertTrue(record.authenticated)
        self.assertFalse(record.legacy)
        self.assertEqual(record.signer_id, "signer-001")
        self.assertEqual(record.key_id, "key-001")
        self.assertEqual(record.algorithm, "ed25519")
        self.assertEqual(record.signed_at, GRANTED)
        provenance = record.provenance()
        self.assertTrue(provenance["authenticated"])
        self.assertNotIn("Personne", str(provenance))
        self.assertIs(authorize_record(record), record)

    def test_tampering_after_signing_blocked(self):
        for mutate in (
                lambda d: d.update(signed_name="Autre Personne"),
                lambda d: d.update(purposes=["narration", "podcast"]),
                lambda d: d.update(commercial_use=True),
                lambda d: d.update(expires_at="2028-12-01T10:00:00+01:00"),
                lambda d: d.update(reference_audio_sha256="b" * 64),
                lambda d: d.update(voice_profile_id="profile-002"),
                lambda d: d["signature"].update(
                    signed_at="2026-12-02T09:00:00+00:00")):
            doc = signed()
            mutate(doc)
            with self.subTest(mutate=mutate):
                self.assert_code("consent_signature_invalid", doc)

    def test_no_trust_store_fail_closed(self):
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(signed())
        self.assertEqual(ctx.exception.code, "consent_signer_untrusted")
        self.assert_code("consent_signer_untrusted", signed(),
                         ConsentTrust())

    def test_unknown_key_and_wrong_key_blocked(self):
        self.assert_code("consent_signer_untrusted",
                         signed(key_id="key-999"))
        # Right key_id, signature from another seed.
        self.assert_code("consent_signature_invalid",
                         signed(key=OTHER_SEED))

    def test_signer_and_subject_binding_pinned_by_trust(self):
        self.assert_code("consent_signature_invalid",
                         signed(signer_id="signer-999"))
        bound_elsewhere = trust(signers=(TrustedSigner(
            signer_id="signer-001", key_id="key-001",
            algorithm="ed25519", key=ed25519_public_key(SEED),
            subject_id="subject-999"),))
        self.assert_code("consent_signature_invalid", signed(),
                         bound_elsewhere)

    def test_algorithm_confusion_blocked(self):
        # HMAC document presented under an Ed25519-pinned key_id.
        doc = signed(algorithm="hmac-sha256", key=HMAC_KEY)
        self.assert_code("consent_signature_invalid", doc)

    def test_malformed_signature_blocked(self):
        for value in ("", "!!!", "AAAA", "AAAA===="):
            doc = signed()
            doc["signature"]["signature"] = value
            with self.subTest(value=value):
                self.assert_code("consent_signature_invalid", doc)
        doc = signed()
        del doc["signature"]["key_id"]
        self.assert_code("consent_signature_invalid", doc)

    def test_signed_at_outside_validity_blocked(self):
        self.assert_code(
            "consent_signature_invalid",
            signed(signed_at=GRANTED - timedelta(days=1)))
        self.assert_code(
            "consent_signature_invalid",
            signed(signed_at=datetime(2028, 1, 1, tzinfo=timezone.utc)))

    def test_future_dated_signature_blocked_at_authorize(self):
        doc = signed(signed_at=NOW + timedelta(days=1))
        record = parse_consent(doc, trust=trust())
        with self.assertRaises(ConsentError) as ctx:
            authorize_record(record)
        self.assertEqual(ctx.exception.code, "consent_not_yet_valid")

    def test_expired_key_and_revocations_blocked(self):
        expired_key = trust(signers=(TrustedSigner(
            signer_id="signer-001", key_id="key-001",
            algorithm="ed25519", key=ed25519_public_key(SEED),
            not_after=GRANTED - timedelta(seconds=1)),))
        self.assert_code("consent_signer_untrusted", signed(),
                         expired_key)
        self.assert_code(
            "consent_revoked", signed(),
            trust(revoked_consent_ids={"consent-001"}))
        self.assert_code(
            "consent_revoked", signed(),
            trust(revoked_key_ids={"key-001"}))
        record = parse_consent(signed(), trust=trust())
        for kwargs in ({"revoked_consent_ids": {"consent-001"}},
                       {"revoked_key_ids": {"key-001"}}):
            with self.assertRaises(ConsentError) as ctx:
                authorize_record(record, **kwargs)
            self.assertEqual(ctx.exception.code, "consent_revoked")

    def test_trusted_signer_key_validation(self):
        with self.assertRaises(ValueError):
            TrustedSigner(signer_id="s", key_id="k", algorithm="ed25519",
                          key=b"short")
        with self.assertRaises(ValueError):
            TrustedSigner(signer_id="s", key_id="k",
                          algorithm="hmac-sha256", key=b"short")
        with self.assertRaises(ValueError):
            TrustedSigner(signer_id="s", key_id="k", algorithm="rsa",
                          key=bytes(32))


class HmacConsentTests(unittest.TestCase):
    def hmac_trust(self):
        return ConsentTrust(signers=(TrustedSigner(
            signer_id="collecte-001", key_id="vault-001",
            algorithm="hmac-sha256", key=HMAC_KEY),))

    def test_hmac_roundtrip_and_tamper(self):
        doc = signed(signer_id="collecte-001", key_id="vault-001",
                     algorithm="hmac-sha256", key=HMAC_KEY)
        record = parse_consent(doc, trust=self.hmac_trust())
        self.assertTrue(record.authenticated)
        self.assertEqual(record.algorithm, "hmac-sha256")
        authorize_record(record)
        tampered = copy.deepcopy(doc)
        tampered["commercial_use"] = True
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(tampered, trust=self.hmac_trust())
        self.assertEqual(ctx.exception.code, "consent_signature_invalid")

    def test_hmac_short_vault_key_refused(self):
        with self.assertRaises(ValueError):
            signed(algorithm="hmac-sha256", key=b"too-short")


class LegacyV1Tests(unittest.TestCase):
    def test_v1_parses_read_only_unauthenticated(self):
        record = parse_consent(v1_doc())
        self.assertFalse(record.authenticated)
        self.assertTrue(record.legacy)
        self.assertIsNone(record.signer_id)
        self.assertFalse(record.provenance()["authenticated"])

    def test_v1_never_authorizes_cloning(self):
        record = parse_consent(v1_doc(), trust=trust())
        with self.assertRaises(ConsentError) as ctx:
            authorize_record(record)
        self.assertEqual(ctx.exception.code, "consent_unauthenticated")

    def test_v1_with_signature_field_is_incomplete(self):
        doc = v1_doc()
        doc["signature"] = {"algorithm": "ed25519"}
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(doc, trust=trust())
        self.assertEqual(ctx.exception.code, "consent_incomplete")

    def test_migration_is_resigning_as_v2(self):
        migrated = signed(v1_doc())
        self.assertEqual(migrated["schema"], "yourcut.voice-consent/2")
        record = parse_consent(migrated, trust=trust())
        self.assertTrue(record.authenticated)
        authorize_record(record)


if __name__ == "__main__":
    unittest.main()
