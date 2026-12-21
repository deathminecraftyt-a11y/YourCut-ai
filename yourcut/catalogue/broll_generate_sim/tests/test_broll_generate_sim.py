"""Tests du prototype contrat génération B-roll IA (logique pure)."""
import dataclasses
import math
import unittest
from datetime import date, timedelta

from yourcut.catalogue.broll_generate_sim.contract import (
    BrollRequest, Disclosure, ModelLicence, PromptSpec, RiskDeclaration,
    evaluate, make_preview_receipt, placeholder_manifest,
    request_fingerprint, request_from_dict,
)
from yourcut.catalogue.broll_generate_sim.fixtures import (
    TODAY, broken_request, valid_request,
)


def codes(decision):
    return [f.code for f in decision.refusals]


def repreview(req, frames=5, **kw):
    base = dataclasses.replace(req, preview=None)
    return dataclasses.replace(
        base, preview=make_preview_receipt(base, "relecteur", frames, **kw))


class TestFixtures(unittest.TestCase):
    def test_valid_allowed_no_media(self):
        d = evaluate(valid_request(), today=TODAY)
        self.assertTrue(d.allowed, d.refusals)
        self.assertEqual(d.refusals, ())
        self.assertFalse(d.media_generated)
        self.assertEqual(len(d.fingerprint), 64)

    def test_broken_refused_many_codes(self):
        d = evaluate(broken_request(), today=TODAY)
        self.assertFalse(d.allowed)
        for code in ("PROMPT_RIGHTS_NOT_ATTESTED", "RISK_UNKNOWN",
                     "MODEL_VERSION_NOT_PINNED", "LICENCE_UNKNOWN",
                     "LICENCE_NOT_VERIFIED", "LICENCE_SOURCE_INVALID",
                     "WEIGHTS_HASH_NOT_PINNED",
                     "COMMERCIAL_USE_NOT_ALLOWED", "ATTRIBUTION_UNKNOWN",
                     "COST_CAP_MISSING", "DISCLOSURE_LABEL_MISSING",
                     "DISCLOSURE_NOT_WHOLE_CLIP",
                     "DISCLOSURE_METADATA_MISSING",
                     "DISCLOSURE_PLATFORM_MISSING", "PREVIEW_MISSING"):
            self.assertIn(code, codes(d))

    def test_deterministic(self):
        self.assertEqual(evaluate(broken_request(), today=TODAY),
                         evaluate(broken_request(), today=TODAY))
        self.assertEqual(request_fingerprint(valid_request()),
                         request_fingerprint(valid_request()))

    def test_placeholder_manifest(self):
        m = placeholder_manifest(valid_request(), today=TODAY)
        self.assertEqual(m["status"], "SIMULATED_NO_MEDIA")
        self.assertFalse(m["media_generated"])
        self.assertEqual((m["width"], m["height"], m["frame_count"]),
                         (1920, 1080, 125))
        self.assertNotIn("api_key", str(m).lower())

    def test_placeholder_refused_fail_closed(self):
        with self.assertRaises(ValueError):
            placeholder_manifest(broken_request(), today=TODAY)


class TestPromptBounds(unittest.TestCase):
    def test_too_short_and_too_long(self):
        with self.assertRaises(ValueError):
            PromptSpec(prompt="court")
        with self.assertRaises(ValueError):
            PromptSpec(prompt="x" * 1001)

    def test_negative_too_long(self):
        with self.assertRaises(ValueError):
            PromptSpec(prompt="un prompt assez long ici",
                       negative_prompt="x" * 501)

    def test_control_and_bidi_refused(self):
        with self.assertRaises(ValueError):
            PromptSpec(prompt="forêt brumeuse\x00au matin calme")
        with self.assertRaises(ValueError):
            PromptSpec(prompt="forêt brumeuse\u202eau matin calme")

    def test_duration_fps_variants_seed_bounds(self):
        base = dict(prompt="un prompt assez long ici")
        for kw in (dict(duration_seconds=0.5), dict(duration_seconds=16),
                   dict(duration_seconds=math.nan),
                   dict(duration_seconds=True), dict(fps=60),
                   dict(fps=True), dict(variants=0), dict(variants=5),
                   dict(seed=-1), dict(seed=2**31),
                   dict(aspect_ratio="21:9"), dict(resolution="4k")):
            with self.assertRaises((ValueError, TypeError), msg=str(kw)):
                PromptSpec(**base, **kw)

    def test_whitespace_normalized(self):
        p = PromptSpec(prompt="  forêt   brumeuse\n au matin  ")
        self.assertEqual(p.prompt, "forêt brumeuse au matin")


class TestRisks(unittest.TestCase):
    def _with_risks(self, **kw):
        req = valid_request()
        req = dataclasses.replace(
            req, risks=dataclasses.replace(req.risks, **kw))
        return repreview(req)

    def test_unknown_risk_refused(self):
        d = evaluate(self._with_risks(contains_minor=None), today=TODAY)
        self.assertIn("RISK_UNKNOWN", codes(d))

    def test_declared_minor_brand_character_personal_refused(self):
        for kw, code in (
                (dict(contains_minor=True), "MINOR_DECLARED"),
                (dict(contains_brand_or_logo=True), "BRAND_DECLARED"),
                (dict(contains_copyrighted_character=True),
                 "COPYRIGHTED_CHARACTER_DECLARED"),
                (dict(contains_personal_data=True),
                 "PERSONAL_DATA_DECLARED")):
            self.assertIn(code, codes(evaluate(
                self._with_risks(**kw), today=TODAY)))

    def test_likeness_needs_consent(self):
        d = evaluate(self._with_risks(
            contains_real_person_likeness=True,
            likeness_consent_obtained=False), today=TODAY)
        self.assertIn("LIKENESS_WITHOUT_CONSENT", codes(d))
        d = evaluate(self._with_risks(
            contains_real_person_likeness=True,
            likeness_consent_obtained=True), today=TODAY)
        self.assertTrue(d.allowed, d.refusals)

    def test_tri_state_rejects_int_and_str(self):
        with self.assertRaises(TypeError):
            RiskDeclaration(contains_minor=1)
        with self.assertRaises(TypeError):
            RiskDeclaration(contains_minor="no")


class TestLicence(unittest.TestCase):
    def _with_model(self, **kw):
        req = valid_request()
        req = dataclasses.replace(
            req, model=dataclasses.replace(req.model, **kw))
        return repreview(req)

    def test_missing_model(self):
        req = repreview(dataclasses.replace(valid_request(), model=None))
        self.assertIn("MODEL_MISSING", codes(evaluate(req, today=TODAY)))

    def test_unpinned_versions(self):
        for v in ("latest", "*", ">=1.0", "1.x", "1.2", ""):
            d = evaluate(self._with_model(model_version=v), today=TODAY)
            self.assertIn("MODEL_VERSION_NOT_PINNED", codes(d), v)

    def test_nc_incoherent_even_if_allowed(self):
        d = evaluate(self._with_model(licence_id="CC-BY-NC-4.0",
                                      attribution_required=True,
                                      attribution_text="Crédit sim"),
                     today=TODAY)
        self.assertIn("NONCOMMERCIAL_LICENCE", codes(d))

    def test_nc_allowed_when_not_monetized_and_attributed(self):
        req = valid_request()
        req = dataclasses.replace(
            req, monetized_intent=False,
            model=dataclasses.replace(
                req.model, licence_id="CC-BY-NC-4.0",
                commercial_video_use="forbidden",
                attribution_required=True, attribution_text="Crédit sim"),
            disclosure=dataclasses.replace(
                req.disclosure, attribution_will_be_shown=True))
        d = evaluate(repreview(req), today=TODAY)
        self.assertTrue(d.allowed, d.refusals)

    def test_by_without_attribution_inconsistent(self):
        d = evaluate(self._with_model(licence_id="CC-BY-4.0",
                                      attribution_required=False),
                     today=TODAY)
        self.assertIn("ATTRIBUTION_INCONSISTENT", codes(d))

    def test_attribution_required_not_shown(self):
        d = evaluate(self._with_model(attribution_required=True,
                                      attribution_text="Crédit sim"),
                     today=TODAY)
        self.assertIn("ATTRIBUTION_NOT_SHOWN", codes(d))

    def test_nd_sa_review_required(self):
        for lic in ("CC-BY-ND-4.0", "CC-BY-SA-4.0"):
            d = evaluate(self._with_model(
                licence_id=lic, attribution_required=True,
                attribution_text="Crédit"), today=TODAY)
            self.assertIn("LICENCE_REVIEW_REQUIRED", codes(d), lic)

    def test_hash_and_source_and_future_date(self):
        for kw, code in (
                (dict(weights_sha256="0" * 64), "WEIGHTS_HASH_NOT_PINNED"),
                (dict(weights_sha256="A" * 64), "WEIGHTS_HASH_NOT_PINNED"),
                (dict(source_url="http://example.invalid/x"),
                 "LICENCE_SOURCE_INVALID"),
                (dict(source_url="https://user:pw@example.invalid/x"),
                 "LICENCE_SOURCE_INVALID"),
                (dict(verified_on=TODAY + timedelta(days=1)),
                 "LICENCE_VERIFIED_ON_FUTURE"),
                (dict(verified=False), "LICENCE_NOT_VERIFIED")):
            self.assertIn(code, codes(evaluate(
                self._with_model(**kw), today=TODAY)), kw)

    def test_cloud_consent_and_cost_cap(self):
        d = evaluate(self._with_model(distribution="cloud_byok",
                                      cloud_consent=False), today=TODAY)
        self.assertIn("CLOUD_CONSENT_MISSING", codes(d))
        d = evaluate(self._with_model(estimated_cost_units=101,
                                      cost_cap_units=100), today=TODAY)
        self.assertIn("COST_CAP_EXCEEDED", codes(d))

    def test_restrictions_ack(self):
        d = evaluate(self._with_model(
            restrictions=("no-political-use",),
            restrictions_acknowledged=False), today=TODAY)
        self.assertIn("RESTRICTIONS_NOT_ACKNOWLEDGED", codes(d))


class TestDisclosure(unittest.TestCase):
    def _with_disclosure(self, **kw):
        req = valid_request()
        req = dataclasses.replace(
            req, disclosure=dataclasses.replace(req.disclosure, **kw))
        return repreview(req)

    def test_unclear_and_misleading_label(self):
        d = evaluate(self._with_disclosure(label_text="Beau paysage nature"),
                     today=TODAY)
        self.assertIn("DISCLOSURE_LABEL_UNCLEAR", codes(d))
        d = evaluate(self._with_disclosure(
            label_text="IA mais filmée en vrai"), today=TODAY)
        self.assertIn("DISCLOSURE_MISLEADING", codes(d))

    def test_each_disclosure_leg_required(self):
        for kw, code in (
                (dict(shown_whole_clip=False), "DISCLOSURE_NOT_WHOLE_CLIP"),
                (dict(metadata_flag=False), "DISCLOSURE_METADATA_MISSING"),
                (dict(platform_disclosure=False),
                 "DISCLOSURE_PLATFORM_MISSING"),
                (dict(label_text="IA"), "DISCLOSURE_LABEL_MISSING")):
            self.assertIn(code, codes(evaluate(
                self._with_disclosure(**kw), today=TODAY)))


class TestPreview(unittest.TestCase):
    def test_stale_preview_after_prompt_change(self):
        req = valid_request()
        changed = dataclasses.replace(
            req, prompt=dataclasses.replace(
                req.prompt, prompt="Océan calme au crépuscule, vagues lentes"))
        self.assertIn("PREVIEW_STALE",
                      codes(evaluate(changed, today=TODAY)))

    def test_sparse_and_unconfirmed(self):
        req = repreview(valid_request(), frames=2)
        self.assertIn("PREVIEW_TOO_SPARSE", codes(evaluate(req, today=TODAY)))
        req = repreview(valid_request(), confirmed=False)
        self.assertIn("PREVIEW_NOT_CONFIRMED",
                      codes(evaluate(req, today=TODAY)))
        req = repreview(valid_request(), licence_reviewed=False)
        self.assertIn("PREVIEW_LICENCE_NOT_REVIEWED",
                      codes(evaluate(req, today=TODAY)))

    def test_preview_missing(self):
        req = dataclasses.replace(valid_request(), preview=None)
        self.assertIn("PREVIEW_MISSING", codes(evaluate(req, today=TODAY)))


class TestFromDict(unittest.TestCase):
    def _data(self):
        return {
            "prompt": {"prompt": "Forêt brumeuse au lever du soleil",
                       "duration_seconds": 5, "seed": 7},
            "risks": {"contains_real_person_likeness": False,
                      "contains_minor": False, "contains_brand_or_logo": False,
                      "contains_copyrighted_character": False,
                      "contains_personal_data": False,
                      "prompt_rights_attested": True},
            "model": {"model_id": "sim-broll", "model_version": "1.2.3",
                      "licence_id": "Apache-2.0", "verified": True,
                      "source_url": "https://example.invalid/licence",
                      "verified_on": "2026-12-01",
                      "weights_sha256": "b" * 64,
                      "commercial_video_use": "allowed",
                      "attribution_required": False,
                      "estimated_cost_units": 1, "cost_cap_units": 10},
            "disclosure": {"label_text": "Vidéo générée par IA",
                           "shown_whole_clip": True, "metadata_flag": True,
                           "platform_disclosure": True},
        }

    def test_roundtrip_then_preview_allows(self):
        req = request_from_dict(self._data())
        # Sans aperçu transporté : refusé, puis aperçu local -> autorisé.
        self.assertIn("PREVIEW_MISSING", codes(evaluate(req, today=TODAY)))
        self.assertTrue(evaluate(repreview(req), today=TODAY).allowed)

    def test_secret_and_unknown_keys_refused(self):
        for mutate in (
                lambda d: d.update(api_key="x"),
                lambda d: d["prompt"].update(token="x"),
                lambda d: d.update(preview={"confirmed": True}),
                lambda d: d["model"].update(extra=1)):
            data = self._data()
            mutate(data)
            with self.assertRaises((ValueError, TypeError)):
                request_from_dict(data)

    def test_bool_as_number_in_dict_refused(self):
        data = self._data()
        data["prompt"]["duration_seconds"] = True
        with self.assertRaises(TypeError):
            request_from_dict(data)


class TestCriticLoopFixes(unittest.TestCase):
    def test_ia_substring_is_not_disclosure(self):
        req = valid_request()
        req = dataclasses.replace(req, disclosure=dataclasses.replace(
            req.disclosure, label_text="Diagonale lumineuse nature"))
        self.assertIn("DISCLOSURE_LABEL_UNCLEAR",
                      codes(evaluate(repreview(req), today=TODAY)))

    def test_prompt_url_or_email_refused(self):
        for txt in ("Forêt voir https://example.invalid/x au matin",
                    "Forêt contacter a@b.example au matin calme"):
            req = dataclasses.replace(valid_request(), prompt=dataclasses.replace(
                valid_request().prompt, prompt=txt))
            self.assertIn("PROMPT_CONTAINS_URL_OR_CONTACT",
                          codes(evaluate(repreview(req), today=TODAY)))

    def test_seed_missing_refused(self):
        req = dataclasses.replace(valid_request(), prompt=dataclasses.replace(
            valid_request().prompt, seed=None))
        self.assertIn("SEED_MISSING",
                      codes(evaluate(repreview(req), today=TODAY)))

    def test_non_commercial_spelling_and_copyleft(self):
        req = valid_request()
        req = dataclasses.replace(req, model=dataclasses.replace(
            req.model, licence_id="LicenseRef-Non-Commercial"))
        self.assertIn("NONCOMMERCIAL_LICENCE",
                      codes(evaluate(repreview(req), today=TODAY)))
        req = dataclasses.replace(valid_request(), model=dataclasses.replace(
            valid_request().model, licence_id="AGPL-3.0",
            distribution="local"))
        self.assertIn("COPYLEFT_NOT_SEPARATE_PROCESS",
                      codes(evaluate(repreview(req), today=TODAY)))

    def test_datetime_rejected_as_date(self):
        from datetime import datetime
        with self.assertRaises(TypeError):
            ModelLicence(model_id="sim-x", verified_on=datetime(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
