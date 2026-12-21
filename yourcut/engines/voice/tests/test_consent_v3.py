"""Consentement v3 fail-closed : ed25519 seul, moteur+divulgation
liés par signature, épinglage min_version=3 refusant v2."""
import copy
import hashlib
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.voice import (  # noqa: E402
    ConsentError, ConsentTrust, Purpose, TrustedSigner, authorize,
    ed25519_public_key, parse_consent, sign_consent)
from yourcut.engines.voice.tests.test_consent_signature import (  # noqa: E402
    GRANTED, HMAC_KEY, NOW, SEED, signed, trust, v1_doc)

DISCLOSURE_SHA = hashlib.sha256(
    "Voix générée par IA (YourCut).".encode()).hexdigest()


def v3_doc(**overrides):
    doc = v1_doc(
        schema="yourcut.voice-consent/3",
        statement_version=2,
        engine="pocket",
        disclosure={"required": True, "text_sha256": DISCLOSURE_SHA},
        attestations={
            "is_voice_owner_or_authorized": True,
            "understands_synthetic_cloning": True,
            "acknowledges_ai_disclosure": True,
            "understands_revocation": True,
        })
    doc.update(overrides)
    return doc


def signed_v3(doc=None, **kwargs):
    kwargs.setdefault("signer_id", "signer-001")
    kwargs.setdefault("key_id", "key-001")
    kwargs.setdefault("algorithm", "ed25519")
    kwargs.setdefault("key", SEED)
    kwargs.setdefault("signed_at", GRANTED)
    kwargs.setdefault("version", 3)
    return sign_consent(doc or v3_doc(), **kwargs)


def authorize_record(record):
    return authorize(
        record, voice_profile_id="profile-001",
        reference_sha256="a" * 64, purpose=Purpose.NARRATION,
        language="fr", commercial_use=False, now=NOW)


class ConsentV3Tests(unittest.TestCase):
    def test_v3_signed_authorizes_and_provenance(self):
        record = parse_consent(signed_v3(), trust=trust(min_version=3))
        self.assertEqual(record.schema_version, 3)
        self.assertEqual(record.disclosure_text_sha256, DISCLOSURE_SHA)
        self.assertTrue(record.authenticated)
        authorize_record(record)
        self.assertEqual(record.provenance()["schema_version"], 3)

    def test_min_version_3_refuses_v2(self):
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(signed(), trust=trust(min_version=3))
        self.assertEqual(ctx.exception.code, "consent_version_too_old")

    def test_v2_still_ok_without_pin(self):
        record = parse_consent(signed(), trust=trust())
        self.assertEqual(record.schema_version, 2)
        authorize_record(record)

    def test_v3_hmac_refused_at_signing(self):
        with self.assertRaises(ValueError):
            signed_v3(algorithm="hmac-sha256", key=HMAC_KEY)

    def test_v3_hmac_document_refused(self):
        # Document v3 forgé avec signature HMAC (signé en v2 puis
        # re-étiqueté) : refus avant même la vérification.
        doc = signed(algorithm="hmac-sha256", key=HMAC_KEY)
        doc.update(schema="yourcut.voice-consent/3",
                   statement_version=2, engine="pocket",
                   disclosure={"required": True,
                               "text_sha256": DISCLOSURE_SHA})
        doc["attestations"]["understands_revocation"] = True
        hmac_trust = ConsentTrust(signers=(TrustedSigner(
            signer_id="signer-001", key_id="key-001",
            algorithm="hmac-sha256", key=HMAC_KEY),))
        with self.assertRaises(ConsentError):
            parse_consent(doc, trust=hmac_trust)

    def test_v3_tampered_disclosure_refused(self):
        doc = signed_v3()
        doc["disclosure"]["text_sha256"] = "b" * 64
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(doc, trust=trust(min_version=3))
        self.assertEqual(ctx.exception.code,
                         "consent_signature_invalid")

    def test_v3_wrong_engine_or_statement_refused(self):
        for overrides in ({"engine": "kokoro"},
                          {"statement_version": 1},
                          {"disclosure": {"required": False,
                                          "text_sha256":
                                          DISCLOSURE_SHA}}):
            with self.assertRaises(ConsentError):
                parse_consent(signed_v3(v3_doc(**overrides)),
                              trust=trust(min_version=3))

    def test_v3_missing_revocation_attestation_refused(self):
        doc = v3_doc()
        del doc["attestations"]["understands_revocation"]
        with self.assertRaises(ConsentError):
            parse_consent(signed_v3(doc), trust=trust(min_version=3))

    def test_v3_without_trust_refused(self):
        with self.assertRaises(ConsentError) as ctx:
            parse_consent(signed_v3())
        self.assertEqual(ctx.exception.code,
                         "consent_signer_untrusted")

    def test_v2_signature_cannot_be_relabelled_v3(self):
        doc = signed()  # v2 ed25519 valide
        doc.update(schema="yourcut.voice-consent/3",
                   statement_version=2, engine="pocket",
                   disclosure={"required": True,
                               "text_sha256": DISCLOSURE_SHA})
        doc["attestations"]["understands_revocation"] = True
        with self.assertRaises(ConsentError):
            parse_consent(doc, trust=trust(min_version=3))


if __name__ == "__main__":
    unittest.main()
