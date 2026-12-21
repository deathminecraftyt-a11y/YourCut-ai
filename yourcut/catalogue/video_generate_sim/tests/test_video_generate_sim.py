"""Tests unittest du contrat génération vidéo IA (aucune génération)."""
import dataclasses
import math
import unittest
from datetime import date

from yourcut.catalogue.video_generate_sim import (
    MODES, Disclosure, GenerationSpec, ModelLicence, RiskDeclaration,
    SourceMedia, evaluate, make_preview_receipt, placeholder_manifest,
    request_fingerprint, request_from_dict,
)
from yourcut.catalogue.video_generate_sim.fixtures import (
    TODAY, broken_request, valid_request,
)

PROMPT = "Une forêt brumeuse au lever du soleil, caméra lente"


def codes(req, today=TODAY):
    return {f.code for f in evaluate(req, today=today).refusals}


def re_preview(req, frames=5, **kw):
    req = dataclasses.replace(req, preview=None)
    return dataclasses.replace(
        req, preview=make_preview_receipt(req, "relecteur", frames, **kw))


class TestValid(unittest.TestCase):
    def test_all_five_modes_allowed(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                d = evaluate(valid_request(mode), today=TODAY)
                self.assertTrue(d.allowed, d.refusals)
                self.assertFalse(d.media_generated)

    def test_manifest_no_media(self):
        m = placeholder_manifest(valid_request("extend"), today=TODAY)
        self.assertEqual(m["status"], "SIMULATED_NO_MEDIA")
        self.assertFalse(m["media_generated"])
        self.assertEqual((m["width"], m["height"], m["frame_count"]),
                         (1920, 1080, 125))
        self.assertEqual(m["source_sha256"], "d" * 64)

    def test_manifest_refused_raises(self):
        with self.assertRaises(ValueError):
            placeholder_manifest(broken_request(), today=TODAY)

    def test_broken_many_refusals(self):
        c = codes(broken_request())
        for expected in ("SOURCE_MISSING", "RISK_UNKNOWN",
                         "PROMPT_RIGHTS_NOT_ATTESTED",
                         "MODEL_VERSION_NOT_PINNED", "LICENCE_UNKNOWN",
                         "MODEL_MODE_UNSUPPORTED", "COST_CAP_MISSING",
                         "DISCLOSURE_LABEL_MISSING", "PREVIEW_MISSING"):
            self.assertIn(expected, c)


class TestSpecBounds(unittest.TestCase):
    def spec(self, **kw):
        return GenerationSpec(mode=kw.pop("mode", "text_to_video"),
                              prompt=kw.pop("prompt", PROMPT), **kw)

    def test_prompt_bounds(self):
        with self.assertRaises(ValueError):
            self.spec(prompt="court")  # 5 < MIN_PROMPT_CHARS=10
        with self.assertRaises(ValueError):  # jamais tronqué
            self.spec(prompt="x" * 2001)
        self.spec(prompt="x" * 2000)

    def test_prompt_control_and_bidi_refused(self):
        for bad in (PROMPT + "\x07", PROMPT + "\u202e", PROMPT + "\u200b"):
            with self.assertRaises(ValueError):
                self.spec(prompt=bad)

    def test_duration_bounds_and_types(self):
        for bad in (0.5, 30.1, math.nan, math.inf, True, "5"):
            with self.assertRaises((ValueError, TypeError)):
                self.spec(duration_seconds=bad)
        self.spec(duration_seconds=1.0)
        self.spec(duration_seconds=30.0)

    def test_dimensions_bounds(self):
        for kw in (dict(width=255), dict(width=3841), dict(height=2161),
                   dict(width=1921),            # non multiple de 16
                   dict(width=3840, height=2160),  # ratio ok, pixels ok
                   dict(width=256, height=2160),   # ratio trop faible
                   dict(width=3840, height=256),   # ratio trop grand
                   dict(width=True), dict(width=1920.0)):
            if kw == dict(width=3840, height=2160):
                self.spec(**kw)  # borne haute admise
                continue
            with self.assertRaises((ValueError, TypeError), msg=str(kw)):
                self.spec(**kw)

    def test_fps_variants_seed(self):
        for kw in (dict(fps=23), dict(fps=True), dict(variants=0),
                   dict(variants=5), dict(seed=-1), dict(seed=2**31)):
            with self.assertRaises((ValueError, TypeError), msg=str(kw)):
                self.spec(**kw)

    def test_mode_params_strict(self):
        with self.assertRaises(ValueError):   # strength requis
            self.spec(mode="video_to_video")
        with self.assertRaises(ValueError):   # strength hors mode
            self.spec(strength=0.5)
        for bad in (0.0, 1.1, math.nan):
            with self.assertRaises(ValueError):
                self.spec(mode="video_to_video", strength=bad)
        with self.assertRaises(ValueError):   # insert requis
            self.spec(mode="complementary")
        with self.assertRaises(ValueError):
            self.spec(insert_at_seconds=1.0)
        with self.assertRaises(ValueError):
            self.spec(mode="inconnu")


class TestSource(unittest.TestCase):
    def test_text_mode_forbids_source(self):
        req = valid_request("text_to_video")
        src = SourceMedia(kind="image", sha256="c" * 64, width=1920,
                          height=1080, rights_attested=True,
                          ai_generated=False)
        req = re_preview(dataclasses.replace(req, source=src))
        self.assertIn("SOURCE_FORBIDDEN", codes(req))

    def test_kind_mismatch_and_hash(self):
        req = valid_request("image_to_video")
        bad = dataclasses.replace(req.source, kind="video",
                                  duration_seconds=10.0, sha256="0" * 64)
        req = re_preview(dataclasses.replace(req, source=bad))
        c = codes(req)
        self.assertIn("SOURCE_KIND_MISMATCH", c)
        self.assertIn("SOURCE_HASH_NOT_PINNED", c)

    def test_rights_and_provenance(self):
        req = valid_request("image_to_video")
        for over, code in (
                (dict(rights_attested=None),
                 "SOURCE_RIGHTS_NOT_ATTESTED"),
                (dict(ai_generated=None), "SOURCE_PROVENANCE_UNKNOWN"),
                (dict(ai_generated=True, provenance_disclosed=False),
                 "SOURCE_PROVENANCE_NOT_DISCLOSED")):
            r = re_preview(dataclasses.replace(
                req, source=dataclasses.replace(req.source, **over)))
            self.assertIn(code, codes(r), over)
        ok = re_preview(dataclasses.replace(
            req, source=dataclasses.replace(
                req.source, ai_generated=True, provenance_disclosed=True)))
        self.assertTrue(evaluate(ok, today=TODAY).allowed)

    def test_aspect_mismatch_no_silent_crop(self):
        req = valid_request("image_to_video")
        src = dataclasses.replace(req.source, width=1080, height=1920)
        req = re_preview(dataclasses.replace(req, source=src))
        self.assertIn("SOURCE_ASPECT_MISMATCH", codes(req))

    def test_extend_total_and_insert_bounds(self):
        req = valid_request("extend")
        src = dataclasses.replace(req.source, duration_seconds=590.0)
        spec = dataclasses.replace(req.spec, duration_seconds=20.0)
        r = re_preview(dataclasses.replace(req, source=src, spec=spec),
                       frames=20)
        self.assertIn("EXTEND_TOTAL_TOO_LONG", codes(r))
        req = valid_request("complementary")
        spec = dataclasses.replace(req.spec, insert_at_seconds=61.0)
        r = re_preview(dataclasses.replace(req, spec=spec))
        self.assertIn("INSERT_BEYOND_SOURCE", codes(r))

    def test_source_structural(self):
        with self.assertRaises(ValueError):  # image avec durée
            SourceMedia(kind="image", duration_seconds=3.0)
        with self.assertRaises(ValueError):  # vidéo sans durée
            SourceMedia(kind="video")
        with self.assertRaises(ValueError):
            SourceMedia(kind="video", duration_seconds=601.0)


class TestModelLicence(unittest.TestCase):
    def with_model(self, req, **over):
        return re_preview(dataclasses.replace(
            req, model=dataclasses.replace(req.model, **over)))

    def test_capabilities(self):
        req = valid_request("extend")
        for over, code in (
                (dict(supported_modes=("text_to_video",)),
                 "MODEL_MODE_UNSUPPORTED"),
                (dict(max_duration_seconds=4.0),
                 "MODEL_DURATION_EXCEEDED"),
                (dict(max_width=1280), "MODEL_DIMENSIONS_EXCEEDED"),
                (dict(supported_modes=()), "MODEL_MODE_UNSUPPORTED")):
            self.assertIn(code, codes(self.with_model(req, **over)), over)

    def test_licence_gates(self):
        req = valid_request()
        cases = [
            (dict(model_version="latest"), "MODEL_VERSION_NOT_PINNED"),
            (dict(licence_id=""), "LICENCE_UNKNOWN"),
            (dict(verified=False), "LICENCE_NOT_VERIFIED"),
            (dict(source_url="http://example.invalid/x"),
             "LICENCE_SOURCE_INVALID"),
            (dict(source_url="https://user:pw@example.invalid/x"),
             "LICENCE_SOURCE_INVALID"),
            (dict(verified_on=None), "LICENCE_VERIFIED_ON_MISSING"),
            (dict(verified_on=date(2027, 1, 1)),
             "LICENCE_VERIFIED_ON_FUTURE"),
            (dict(weights_sha256="0" * 64), "WEIGHTS_HASH_NOT_PINNED"),
            (dict(commercial_video_use="unknown"),
             "COMMERCIAL_USE_NOT_ALLOWED"),
            (dict(licence_id="CC-BY-NC-4.0"), "NONCOMMERCIAL_LICENCE"),
            (dict(licence_id="CC-BY-ND-4.0",
                  attribution_required=True, attribution_text="Sim"),
             "LICENCE_REVIEW_REQUIRED"),
            (dict(attribution_required=None), "ATTRIBUTION_UNKNOWN"),
            (dict(licence_id="CC-BY-4.0"), "ATTRIBUTION_INCONSISTENT"),
            (dict(restrictions=("no_faces",)),
             "RESTRICTIONS_NOT_ACKNOWLEDGED"),
            (dict(cost_cap_units=0), "COST_CAP_MISSING"),
            (dict(estimated_cost_units=101), "COST_CAP_EXCEEDED"),
        ]
        for over, code in cases:
            with self.subTest(code=code):
                self.assertIn(code, codes(self.with_model(req, **over)))

    def test_cloud_requires_consent_no_weights(self):
        req = valid_request()
        cloud = self.with_model(req, distribution="cloud_byok",
                                weights_sha256="")
        self.assertIn("CLOUD_CONSENT_MISSING", codes(cloud))
        self.assertNotIn("WEIGHTS_HASH_NOT_PINNED", codes(cloud))
        ok = self.with_model(req, distribution="cloud_byok",
                             weights_sha256="", cloud_consent=True)
        self.assertTrue(evaluate(ok, today=TODAY).allowed)

    def test_attribution_shown(self):
        req = valid_request()
        req = self.with_model(req, licence_id="CC-BY-4.0",
                              attribution_required=True,
                              attribution_text="Modèle Sim")
        self.assertIn("ATTRIBUTION_NOT_SHOWN", codes(req))
        req = re_preview(dataclasses.replace(
            req, disclosure=dataclasses.replace(
                req.disclosure, attribution_will_be_shown=True)))
        self.assertTrue(evaluate(req, today=TODAY).allowed)

    def test_non_monetized_still_disclosure(self):
        req = valid_request()
        req = dataclasses.replace(
            req, monetized_intent=False,
            model=dataclasses.replace(
                req.model, licence_id="CC-BY-NC-4.0",
                commercial_video_use="forbidden",
                attribution_required=True, attribution_text="Sim"),
            disclosure=dataclasses.replace(
                req.disclosure, attribution_will_be_shown=True))
        req = re_preview(req)
        self.assertTrue(evaluate(req, today=TODAY).allowed)
        req = re_preview(dataclasses.replace(
            req, disclosure=Disclosure()))
        self.assertIn("DISCLOSURE_LABEL_MISSING", codes(req))


class TestRisksDisclosurePreview(unittest.TestCase):
    def test_risk_unknown_and_declared(self):
        req = valid_request()
        for over, code in (
                (dict(contains_minor=None), "RISK_UNKNOWN"),
                (dict(contains_minor=True), "MINOR_DECLARED"),
                (dict(contains_brand_or_logo=True), "BRAND_DECLARED"),
                (dict(contains_real_person_likeness=True),
                 "LIKENESS_WITHOUT_CONSENT")):
            r = re_preview(dataclasses.replace(
                req, risks=dataclasses.replace(req.risks, **over)))
            self.assertIn(code, codes(r), over)
        ok = re_preview(dataclasses.replace(
            req, risks=dataclasses.replace(
                req.risks, contains_real_person_likeness=True,
                likeness_consent_obtained=True)))
        self.assertTrue(evaluate(ok, today=TODAY).allowed)

    def test_tri_state_type_strict(self):
        with self.assertRaises(TypeError):
            RiskDeclaration(contains_minor=1)

    def test_disclosure_gates(self):
        req = valid_request()
        for over, code in (
                (dict(label_text=""), "DISCLOSURE_LABEL_MISSING"),
                (dict(label_text="Beau paysage de montagne"),
                 "DISCLOSURE_LABEL_UNCLEAR"),
                (dict(label_text="Vidéo IA, 100% réel, sans IA"),
                 "DISCLOSURE_MISLEADING"),
                (dict(shown_whole_clip=False),
                 "DISCLOSURE_NOT_WHOLE_CLIP"),
                (dict(metadata_flag=False),
                 "DISCLOSURE_METADATA_MISSING"),
                (dict(platform_disclosure=False),
                 "DISCLOSURE_PLATFORM_MISSING")):
            r = re_preview(dataclasses.replace(
                req, disclosure=dataclasses.replace(req.disclosure, **over)))
            self.assertIn(code, codes(r), over)

    def test_preview_stale_sparse_unconfirmed(self):
        req = valid_request("image_to_video")
        changed = dataclasses.replace(
            req, spec=dataclasses.replace(req.spec, seed=7))
        self.assertIn("PREVIEW_STALE", codes(changed))
        sparse = re_preview(req, frames=2)
        self.assertIn("PREVIEW_TOO_SPARSE", codes(sparse))
        no_src = re_preview(req, source_reviewed=False)
        self.assertIn("PREVIEW_SOURCE_NOT_REVIEWED", codes(no_src))
        # text_to_video : source_reviewed non exigé
        text = re_preview(valid_request(), source_reviewed=False)
        self.assertTrue(evaluate(text, today=TODAY).allowed)

    def test_fingerprint_deterministic_and_sensitive(self):
        a, b = valid_request(), valid_request()
        self.assertEqual(request_fingerprint(a), request_fingerprint(b))
        c = dataclasses.replace(
            a, spec=dataclasses.replace(a.spec, width=1280, height=720))
        self.assertNotEqual(request_fingerprint(a),
                            request_fingerprint(c))


class TestFromDict(unittest.TestCase):
    def payload(self):
        return {
            "spec": {"mode": "image_to_video", "prompt": PROMPT,
                     "duration_seconds": 5.0, "width": 1920,
                     "height": 1080},
            "source": {"kind": "image", "sha256": "c" * 64, "width": 1920,
                       "height": 1080, "rights_attested": True,
                       "ai_generated": False},
            "risks": {"contains_real_person_likeness": False,
                      "contains_minor": False,
                      "contains_brand_or_logo": False,
                      "contains_copyrighted_character": False,
                      "contains_personal_data": False,
                      "prompt_rights_attested": True,
                      "likeness_consent_obtained": False},
            "model": {"model_id": "sim-video", "model_version": "2.0.1",
                      "licence_id": "Apache-2.0", "verified": True,
                      "source_url": "https://example.invalid/licence",
                      "verified_on": "2026-12-01",
                      "weights_sha256": "b" * 64,
                      "supported_modes": ["image_to_video"],
                      "max_duration_seconds": 30.0, "max_width": 3840,
                      "max_height": 2160,
                      "commercial_video_use": "allowed",
                      "attribution_required": False,
                      "estimated_cost_units": 10, "cost_cap_units": 100},
            "disclosure": {"label_text": "Vidéo générée par IA",
                           "shown_whole_clip": True, "metadata_flag": True,
                           "platform_disclosure": True},
        }

    def test_roundtrip_then_preview(self):
        req = request_from_dict(self.payload())
        self.assertIn("PREVIEW_MISSING", codes(req))  # aperçu jamais transporté
        req = re_preview(req)
        self.assertTrue(evaluate(req, today=TODAY).allowed)

    def test_unknown_and_secret_keys(self):
        for mutate in (
                lambda p: p.update(extra=1),
                lambda p: p["spec"].update(api_key="x"),
                lambda p: p["model"].update(token="x"),
                lambda p: p.update(preview={"confirmed": True}),
                lambda p: p["source"].update(path="/etc/passwd")):
            p = self.payload()
            mutate(p)
            with self.assertRaises((ValueError, TypeError)):
                request_from_dict(p)


if __name__ == "__main__":
    unittest.main()
