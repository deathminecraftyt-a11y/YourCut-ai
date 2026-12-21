"""Tests du contrat voix traduction / doublage IA (prototype pur).

Aucune synthèse, aucune traduction, aucun audio : candidat et
vérificateur de consentement sont des faux injectés.
"""
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone

from .contract import (CONSENT_SCHEMA, SCHEMA, apply_preview,
                       build_preview, validate_request)

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
ACCOUNT = "qacct_12345678"
HASH = "a" * 64
STOCK = {"stock_fr_female_01": {"fr"}, "stock_en_male_01": {"en"},
         "stock_ar_female_01": {"ar"}}


def consent(speaker="alice", voice="voice_alice001",
            usages=("preview_internal", "publication_noncommercial"),
            **over):
    claim = {
        "schema": CONSENT_SCHEMA,
        "consent_id": f"consent_{speaker}00001",
        "account_id": ACCOUNT,
        "speaker_id": speaker,
        "voice_id": voice,
        "usages": list(usages),
        "granted_at": (NOW - timedelta(days=1)).isoformat(),
        "expires_at": (NOW + timedelta(days=30)).isoformat(),
        "text_version": "3.0",
        "text_hash": HASH,
    }
    claim.update(over)
    return claim


def models(**over):
    base = {stage: {"model_id": f"{stage}-model-1",
                    "licence_spdx": "MIT", "commercial_use": True,
                    "attribution_text": None}
            for stage in ("stt", "mt", "tts")}
    for stage, patch in over.items():
        base[stage].update(patch)
    return base


def request(**over):
    req = {
        "schema": SCHEMA,
        "account_id": ACCOUNT,
        "usage": "publication_noncommercial",
        "source_language": "en",
        "target_language": "fr",
        "voice_mode": "preserve_original",
        "segments": [
            {"id": "s1", "start_ms": 0, "end_ms": 3000,
             "speaker_id": "alice",
             "text": "Hello {name}, we have 3 days left."},
            {"id": "s2", "start_ms": 3000, "end_ms": 6000,
             "speaker_id": "bob", "text": "Then we leave now."},
        ],
        "models": models(),
        "consents": [consent(),
                     consent("bob", "voice_bob00001")],
        "stock_voice_map": {},
    }
    req.update(over)
    return req


def candidate(**over):
    cand = {"segments": [
        {"id": "s1", "start_ms": 0, "end_ms": 3000,
         "speaker_id": "alice",
         "text": "Bonjour {name}, il nous reste 3 jours."},
        {"id": "s2", "start_ms": 3000, "end_ms": 6000,
         "speaker_id": "bob", "text": "Alors on part maintenant."},
    ]}
    cand.update(over)
    return cand


def ok_verifier(claim, account, usage, now):
    return True


def codes(result):
    return [e["code"] for e in result["errors"]]


class TestHappyPaths(unittest.TestCase):
    def preview(self, req=None, cand=None, verifier=ok_verifier,
                stock=STOCK, now=NOW):
        return build_preview(req or request(), cand or candidate(),
                             now=now, consent_verifier=verifier,
                             stock_registry=stock)

    def test_preserve_preview_then_apply_plan_no_synthesis(self):
        result = self.preview()
        self.assertTrue(result["ok"], result["errors"])
        preview = result["preview"]
        self.assertEqual(preview["direction"], "ltr")
        self.assertEqual(preview["stats"]["speakers"], 2)
        applied = apply_preview(preview, preview["preview_hash"],
                                now=NOW + timedelta(minutes=5),
                                consent_verifier=ok_verifier)
        self.assertTrue(applied["ok"], applied["errors"])
        plan = applied["plan"]
        self.assertEqual(plan["synthesis"], "not_executed")
        self.assertIsNone(plan["audio"])
        self.assertEqual(plan["segments"][0]["text"],
                         "Bonjour {name}, il nous reste 3 jours.")

    def test_stock_mode_needs_no_consent(self):
        req = request(voice_mode="synthetic_stock", consents=[],
                      stock_voice_map={"alice": "stock_fr_female_01",
                                       "bob": "stock_fr_female_01"})
        result = self.preview(req=req, verifier=None)
        self.assertTrue(result["ok"], result["errors"])
        applied = apply_preview(result["preview"],
                                result["preview"]["preview_hash"], now=NOW,
                                stock_registry=STOCK)
        self.assertTrue(applied["ok"], applied["errors"])

    def test_rtl_direction(self):
        req = request(target_language="ar")
        cand = candidate()
        cand["segments"][0]["text"] = "مرحبا {name}، تبقى 3 أيام."
        cand["segments"][1]["text"] = "إذن نغادر الآن."
        result = self.preview(req=req, cand=cand)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["preview"]["direction"], "rtl")

    def test_overflow_flagged_not_refused(self):
        cand = candidate()
        cand["segments"][1]["text"] = "x" * 120   # estimé >> créneau 3 s
        result = self.preview(cand=cand)
        self.assertTrue(result["ok"], result["errors"])
        self.assertIn("s2:timing_overflow_risk",
                      result["preview"]["flags"])
        self.assertEqual(
            result["preview"]["stats"]["overflow_risk_segments"], 1)

    def test_inputs_not_mutated(self):
        req, cand = request(), candidate()
        snapshot = copy.deepcopy((req, cand))
        self.preview(req=req, cand=cand)
        self.assertEqual((req, cand), snapshot)


class TestConsentFailClosed(unittest.TestCase):
    def preview(self, req, verifier=ok_verifier):
        return build_preview(req, candidate(), now=NOW,
                             consent_verifier=verifier,
                             stock_registry=STOCK)

    def test_v2_schema_refused(self):
        req = request()
        req["consents"][0]["schema"] = "yourcut.voice-consent/2"
        self.assertIn("consent_schema_not_v3", codes(self.preview(req)))

    def test_missing_speaker_consent_refused(self):
        req = request(consents=[consent()])
        self.assertIn("consent_speaker_coverage_mismatch",
                      codes(self.preview(req)))

    def test_extra_consent_unknown_speaker_refused(self):
        req = request()
        req["consents"].append(consent("carol", "voice_carol001"))
        self.assertIn("consent_speaker_coverage_mismatch",
                      codes(self.preview(req)))

    def test_shared_voice_between_speakers_refused(self):
        req = request(consents=[consent(),
                                consent("bob", "voice_alice001")])
        self.assertIn("consent_voice_shared_between_speakers",
                      codes(self.preview(req)))

    def test_account_mismatch_refused(self):
        req = request()
        req["consents"][0]["account_id"] = "qacct_87654321"
        self.assertIn("consent_account_mismatch",
                      codes(self.preview(req)))

    def test_expired_at_bound_refused(self):
        req = request()
        req["consents"][0]["expires_at"] = NOW.isoformat()
        self.assertIn("consent_expired", codes(self.preview(req)))

    def test_not_yet_valid_refused(self):
        req = request()
        req["consents"][0]["granted_at"] = \
            (NOW + timedelta(hours=1)).isoformat()
        self.assertIn("consent_not_yet_valid", codes(self.preview(req)))

    def test_commercial_not_covered_distinguished(self):
        req = request(usage="publication_commercial")
        self.assertIn("usage_not_covered_commercial",
                      codes(self.preview(req)))

    def test_commercial_covered_allowed(self):
        usages = ("publication_commercial",)
        req = request(usage="publication_commercial",
                      consents=[consent(usages=usages),
                                consent("bob", "voice_bob00001",
                                        usages=usages)])
        self.assertTrue(self.preview(req)["ok"])

    def test_verifier_absent_exception_truthy_refused(self):
        for verifier, code in ((None, "consent_verifier_missing"),
                               (lambda *a: 1,
                                "consent_verification_failed"),
                               (lambda *a: (_ for _ in ()).throw(
                                   RuntimeError("boom")),
                                "consent_verification_failed")):
            with self.subTest(code=code, verifier=verifier):
                result = self.preview(request(), verifier=verifier)
                self.assertFalse(result["ok"])
                self.assertIn(code, codes(result))
                self.assertIsNone(result["preview"])

    def test_verifier_not_called_when_structure_invalid(self):
        calls = []
        req = request(target_language="EN")
        result = self.preview(
            req, verifier=lambda *a: calls.append(a) or True)
        self.assertFalse(result["ok"])
        self.assertEqual(calls, [])       # pas d'oracle sur entrée sale

    def test_secret_field_in_claim_refused(self):
        req = request()
        req["consents"][0]["proof_ref"] = "secret-a-ne-pas-faire-entrer"
        result = self.preview(req)
        self.assertIn("consent_fields_invalid", codes(result))
        self.assertNotIn("secret-a-ne-pas-faire-entrer",
                         json.dumps(result))

    def test_revocation_between_preview_and_apply_blocks(self):
        result = self.preview(request())
        self.assertTrue(result["ok"])
        preview = result["preview"]
        applied = apply_preview(preview, preview["preview_hash"], now=NOW,
                                consent_verifier=lambda *a: False)
        self.assertFalse(applied["ok"])
        self.assertIn("consent_verification_failed", codes(applied))
        self.assertIsNone(applied["plan"])

    def test_stock_mode_with_consents_refused(self):
        req = request(voice_mode="synthetic_stock",
                      stock_voice_map={"alice": "stock_fr_female_01",
                                       "bob": "stock_fr_female_01"})
        self.assertIn("consents_forbidden_in_stock_mode",
                      codes(self.preview(req)))

    def test_stock_voice_unknown_or_wrong_language_refused(self):
        for voice in ("stock_xx_unknown1", "stock_en_male_01",
                      "voice_alice001"):
            req = request(voice_mode="synthetic_stock", consents=[],
                          stock_voice_map={"alice": voice,
                                           "bob": "stock_fr_female_01"})
            result = build_preview(req, candidate(), now=NOW,
                                   stock_registry=STOCK)
            self.assertFalse(result["ok"], voice)

    def test_stock_registry_missing_refused(self):
        req = request(voice_mode="synthetic_stock", consents=[],
                      stock_voice_map={"alice": "stock_fr_female_01",
                                       "bob": "stock_fr_female_01"})
        result = build_preview(req, candidate(), now=NOW)
        self.assertIn("stock_registry_missing", codes(result))


class TestLanguageAndCandidate(unittest.TestCase):
    def preview(self, req=None, cand=None):
        return build_preview(req or request(), cand or candidate(),
                             now=NOW, consent_verifier=ok_verifier,
                             stock_registry=STOCK)

    def test_language_variants_refused_no_normalisation(self):
        for lang in ("EN", "en-US", "english", "fr_FR", "", None, 42,
                     ["fr"]):
            with self.subTest(lang=lang):
                result = self.preview(
                    req=request(target_language=lang))
                self.assertIn("language_not_allowed", codes(result))

    def test_target_equals_source_refused(self):
        self.assertIn("target_equals_source",
                      codes(self.preview(
                          req=request(target_language="en"))))

    def test_voice_mode_unknown_refused(self):
        for mode in ("clone", "preserve", None, ["preserve_original"]):
            result = self.preview(req=request(voice_mode=mode))
            self.assertIn("voice_mode_unknown", codes(result))

    def test_usage_unknown_refused(self):
        for usage in ("commercial", "PUBLICATION_COMMERCIAL", None,
                      ["preview_internal"]):
            result = self.preview(req=request(usage=usage))
            self.assertIn("usage_unknown", codes(result))

    def test_candidate_reorder_retime_speaker_add_remove_refused(self):
        cases = []
        cand = candidate()
        cand["segments"].reverse()
        cases.append(cand)
        cand = candidate()
        cand["segments"][0]["end_ms"] = 3100
        cases.append(cand)
        cand = candidate()
        cand["segments"][0]["speaker_id"] = "bob"
        cases.append(cand)
        cand = candidate()
        cand["segments"].append(
            {"id": "s3", "start_ms": 6000, "end_ms": 8000,
             "speaker_id": "alice", "text": "En plus."})
        cases.append(cand)
        cand = candidate()
        cand["segments"] = cand["segments"][:1]
        cases.append(cand)
        for cand in cases:
            result = self.preview(cand=cand)
            self.assertFalse(result["ok"])
            self.assertIsNone(result["preview"])

    def test_placeholder_and_number_must_survive(self):
        cand = candidate()
        cand["segments"][0]["text"] = "Bonjour, il nous reste 3 jours."
        self.assertIn("placeholder_not_preserved",
                      codes(self.preview(cand=cand)))
        cand = candidate()
        cand["segments"][0]["text"] = \
            "Bonjour {name}, il nous reste 4 jours."
        self.assertIn("number_not_preserved",
                      codes(self.preview(cand=cand)))

    def test_bidi_and_control_chars_refused(self):
        cand = candidate()
        cand["segments"][1]["text"] = "Alors\u202e on part."
        self.assertIn("text_forbidden_chars",
                      codes(self.preview(cand=cand)))

    def test_strict_types_and_unknown_fields(self):
        req = request()
        req["segments"][0]["start_ms"] = True        # bool != int
        self.assertIn("segment_timing_not_int",
                      codes(self.preview(req=req)))
        req = request()
        req["segments"][0]["end_ms"] = 3000.0        # float refusé
        self.assertIn("segment_timing_not_int",
                      codes(self.preview(req=req)))
        req = request(extra="champ inconnu")
        self.assertIn("request_fields_invalid",
                      codes(self.preview(req=req)))
        req = request()
        req["segments"][1]["start_ms"] = 2500        # chevauchement
        self.assertIn("segment_overlap_or_unordered",
                      codes(self.preview(req=req)))

    def test_naive_now_refused(self):
        result = build_preview(request(), candidate(),
                               now=datetime(2026, 12, 21, 12, 0),
                               consent_verifier=ok_verifier)
        self.assertIn("timestamp_naive_or_malformed", codes(result))


class TestLicences(unittest.TestCase):
    def preview(self, req):
        return build_preview(req, candidate(), now=NOW,
                             consent_verifier=ok_verifier,
                             stock_registry=STOCK)

    def test_noncommercial_and_copyleft_licences_refused(self):
        for licence in ("CC-BY-NC-4.0", "GPL-3.0", "AGPL-3.0",
                        "proprietary", "", None):
            req = request(models=models(tts={"licence_spdx": licence}))
            self.assertIn("licence_not_allowed",
                          codes(self.preview(req)), licence)

    def test_cc_by_requires_attribution(self):
        req = request(models=models(
            mt={"licence_spdx": "CC-BY-4.0", "attribution_text": None}))
        self.assertIn("attribution_required", codes(self.preview(req)))
        req = request(models=models(
            mt={"licence_spdx": "CC-BY-4.0",
                "attribution_text": "Modèle X, CC-BY-4.0"}))
        self.assertTrue(self.preview(req)["ok"])

    def test_commercial_usage_requires_commercial_models(self):
        usages = ("publication_commercial",)
        req = request(usage="publication_commercial",
                      consents=[consent(usages=usages),
                                consent("bob", "voice_bob00001",
                                        usages=usages)],
                      models=models(stt={"commercial_use": False}))
        self.assertIn("commercial_use_not_granted",
                      codes(self.preview(req)))


class TestPreviewApplyIntegrity(unittest.TestCase):
    def setUp(self):
        result = build_preview(request(), candidate(), now=NOW,
                               consent_verifier=ok_verifier,
                               stock_registry=STOCK)
        assert result["ok"], result["errors"]
        self.preview = result["preview"]

    def apply(self, preview=None, approved=None, now=NOW,
              verifier=ok_verifier):
        preview = self.preview if preview is None else preview
        return apply_preview(
            preview,
            preview["preview_hash"] if approved is None else approved,
            now=now, consent_verifier=verifier, stock_registry=STOCK)

    def test_tampered_preview_refused_without_verifier_call(self):
        calls = []
        tampered = copy.deepcopy(self.preview)
        tampered["diff"][0]["target_text"] = "Texte remplacé {name} 3."
        result = self.apply(
            preview=tampered,
            verifier=lambda *a: calls.append(a) or True)
        self.assertIn("preview_hash_mismatch", codes(result))
        self.assertEqual(calls, [])

    def test_wrong_or_malformed_approved_hash_refused(self):
        self.assertIn("preview_hash_mismatch",
                      codes(self.apply(approved="b" * 64)))
        self.assertIn("approved_hash_malformed",
                      codes(self.apply(approved="pas-un-hash")))

    def test_expired_preview_refused(self):
        result = self.apply(now=NOW + timedelta(minutes=15))
        self.assertIn("preview_expired", codes(result))   # borne incluse

    def test_fabricated_preview_self_consistent_hash_still_refused(self):
        # Hash recalculé sur un contenu invalide (consentement expiré) :
        # la revalidation complète à l'application refuse quand même.
        from .contract import _canonical_hash
        forged = copy.deepcopy(self.preview)
        forged["consent_bindings"][0]["expires_at"] = NOW.isoformat()
        forged["preview_hash"] = _canonical_hash(forged)
        result = self.apply(preview=forged)
        self.assertFalse(result["ok"])
        self.assertIn("consent_expired", codes(result))

    def test_text_version_2x_refused(self):
        req = request()
        req["consents"][0]["text_version"] = "2.0"
        result = build_preview(req, candidate(), now=NOW,
                               consent_verifier=ok_verifier,
                               stock_registry=STOCK)
        self.assertIn("consent_text_version_not_v3", codes(result))

    def test_validate_request_public_entry(self):
        verdict = validate_request(request(), now=NOW,
                                   consent_verifier=ok_verifier)
        self.assertEqual(verdict, {"ok": True, "errors": []})


if __name__ == "__main__":
    unittest.main()
