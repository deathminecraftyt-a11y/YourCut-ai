"""Tests du prototype pur « contrat sous-titres traduction IA ».

Le « moteur » est un faux candidat injecté : aucun modèle réel, aucune
I/O. Lancer : python3 -m unittest yourcut.catalogue.captions_translate_sim.test_captions_translate_sim
"""
import copy
import hashlib
import json
import unittest

from yourcut.catalogue.captions_translate_sim.contract import (
    apply_preview, build_preview, validate_request,
)


def make_request(**overrides):
    request = {
        "schema": "yourcut.captions-translate-sim/1",
        "source_language": "fr",
        "target_language": "en",
        "model": {
            "model_id": "fake-mt-sim",
            "licence_spdx": "MIT",
            "commercial_use": True,
            "attribution_text": None,
            "licence_source": "simulation: aucune licence reelle",
        },
        "segments": [
            {"id": "s1", "start_ms": 0, "end_ms": 2000,
             "text": "Bonjour {name}, tu as 3 messages."},
            {"id": "s2", "start_ms": 2500, "end_ms": 4500,
             "text": "On commence maintenant."},
        ],
    }
    request.update(overrides)
    return request


def make_candidate(texts=("Hello {name}, you have 3 messages.",
                          "We start now.")):
    base = [(0, 2000), (2500, 4500)]
    return {"segments": [
        {"id": f"s{i + 1}", "start_ms": start, "end_ms": end, "text": text}
        for i, ((start, end), text) in enumerate(zip(base, texts))
    ]}


def codes(report):
    return {e["code"] for e in report["errors"]}


class ValidateRequestTest(unittest.TestCase):
    def test_valid_request_ok(self):
        report = validate_request(make_request())
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["stats"]["segments"], 2)

    def test_touching_segments_allowed_gap_allowed(self):
        req = make_request()
        req["segments"][1]["start_ms"] = 2000  # contact exact
        self.assertTrue(validate_request(req)["ok"])

    def test_overlap_refused(self):
        req = make_request()
        req["segments"][1]["start_ms"] = 1999
        report = validate_request(req)
        self.assertFalse(report["ok"])
        self.assertIn("segments_not_monotone", codes(report))

    def test_unordered_refused(self):
        req = make_request()
        req["segments"] = list(reversed(req["segments"]))
        self.assertIn("segments_not_monotone",
                      codes(validate_request(req)))

    def test_duplicate_id_refused(self):
        req = make_request()
        req["segments"][1]["id"] = "s1"
        self.assertIn("segment_id_duplicate",
                      codes(validate_request(req)))

    def test_bool_and_float_times_refused(self):
        for bad in (True, 0.0, "0", None):
            req = make_request()
            req["segments"][0]["start_ms"] = bad
            self.assertIn("segment_time_not_int_ms",
                          codes(validate_request(req)), bad)

    def test_end_not_after_start_and_bounds_refused(self):
        req = make_request()
        req["segments"][0]["end_ms"] = 0
        self.assertIn("segment_end_not_after_start",
                      codes(validate_request(req)))
        req = make_request()
        req["segments"][0]["end_ms"] = 100  # trop court
        self.assertIn("segment_too_short", codes(validate_request(req)))
        req = make_request()
        req["segments"][0]["end_ms"] = 99_000  # trop long
        self.assertIn("segment_too_long", codes(validate_request(req)))

    def test_empty_segments_and_unknown_field_refused(self):
        self.assertIn("segments_empty",
                      codes(validate_request(make_request(segments=[]))))
        req = make_request()
        req["extra"] = 1
        self.assertIn("request_fields_invalid",
                      codes(validate_request(req)))
        self.assertFalse(validate_request(None)["ok"])
        self.assertFalse(validate_request("fr->en")["ok"])

    def test_control_and_bidi_chars_refused(self):
        for bad_text in ("Bonjour\x00", "Bonjour\u202eabc", " Bonjour "):
            req = make_request()
            req["segments"][0]["text"] = bad_text
            self.assertFalse(validate_request(req)["ok"], repr(bad_text))

    def test_non_nfc_refused(self):
        req = make_request()
        req["segments"][0]["text"] = "Cafe\u0301"  # e + accent combinant
        self.assertIn("text_not_nfc", codes(validate_request(req)))


class ClosedLanguageTest(unittest.TestCase):
    def test_closed_target_language(self):
        for bad in ("EN", "en-US", "english", "xx", "", None, 42):
            report = validate_request(make_request(target_language=bad))
            self.assertIn("target_language_not_allowed", codes(report), bad)

    def test_target_equals_source_refused(self):
        report = validate_request(make_request(target_language="fr"))
        self.assertIn("target_equals_source", codes(report))

    def test_each_closed_language_accepted(self):
        for lang in ("ar", "de", "en", "es", "fr", "it", "ja", "ko",
                     "nl", "pt", "zh"):
            if lang == "fr":
                continue
            report = validate_request(make_request(target_language=lang))
            self.assertTrue(report["ok"], (lang, report))


class ModelLicenceGateTest(unittest.TestCase):
    def with_model(self, **model_overrides):
        req = make_request()
        req["model"].update(model_overrides)
        return validate_request(req)

    def test_permissive_licences_allowed(self):
        for licence in ("MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"):
            self.assertTrue(
                self.with_model(licence_spdx=licence)["ok"], licence)

    def test_noncommercial_and_copyleft_and_unknown_refused(self):
        for licence in ("CC-BY-NC-4.0", "GPL-3.0-only", "AGPL-3.0-only",
                        "proprietary", "unknown", "", None):
            report = self.with_model(licence_spdx=licence)
            self.assertIn("licence_not_allowed", codes(report), licence)

    def test_commercial_use_must_be_true(self):
        for bad in (False, None, "yes", 1):
            report = self.with_model(commercial_use=bad)
            self.assertIn("licence_commercial_use_required",
                          codes(report), bad)

    def test_cc_by_requires_attribution(self):
        report = self.with_model(licence_spdx="CC-BY-4.0",
                                 attribution_text=None)
        self.assertIn("licence_attribution_required", codes(report))
        report = self.with_model(licence_spdx="CC-BY-4.0",
                                 attribution_text="Modele X, CC BY 4.0")
        self.assertTrue(report["ok"], report)

    def test_licence_source_required(self):
        report = self.with_model(licence_source="  ")
        self.assertIn("licence_source_required", codes(report))


class PreviewTest(unittest.TestCase):
    def test_preview_ok_diff_and_hash_deterministic(self):
        first = build_preview(make_request(), make_candidate())
        second = build_preview(make_request(), make_candidate())
        self.assertTrue(first["ok"], first)
        preview = first["preview"]
        self.assertEqual(preview["preview_hash"],
                         second["preview"]["preview_hash"])
        self.assertEqual(len(preview["preview_hash"]), 64)
        self.assertEqual(preview["diff"][0]["source_text"],
                         "Bonjour {name}, tu as 3 messages.")
        self.assertEqual(preview["diff"][0]["target_text"],
                         "Hello {name}, you have 3 messages.")
        self.assertEqual(preview["direction"], "ltr")
        self.assertEqual(preview["stats"]["segments"], 2)

    def test_rtl_direction_for_arabic(self):
        req = make_request(target_language="ar")
        cand = make_candidate(("\u0645\u0631\u062d\u0628\u0627 {name} 3",
                               "\u0646\u0628\u062f\u0623 \u0627\u0644\u0622\u0646"))
        result = build_preview(req, cand)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["preview"]["direction"], "rtl")
        self.assertNotIn("target_script_mismatch",
                         {f["code"] for f in result["flags"]})

    def test_script_mismatch_flagged_not_refused(self):
        req = make_request(target_language="ja")
        result = build_preview(req, make_candidate())
        self.assertTrue(result["ok"], result)
        self.assertIn("target_script_mismatch",
                      {f["code"] for f in result["flags"]})

    def test_candidate_count_id_timing_mismatch_refused(self):
        cand = make_candidate()
        cand["segments"] = cand["segments"][:1]
        self.assertIn("candidate_segment_count_mismatch",
                      codes(build_preview(make_request(), cand)))
        cand = make_candidate()
        cand["segments"][1]["id"] = "autre"
        result = build_preview(make_request(), cand)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["preview"])
        self.assertIn("candidate_id_mismatch", codes(result))
        cand = make_candidate()
        cand["segments"][0]["end_ms"] = 2100  # retiming interdit
        self.assertIn("candidate_timing_changed",
                      codes(build_preview(make_request(), cand)))

    def test_placeholder_and_number_loss_refused(self):
        cand = make_candidate(("Hello, you have 3 messages.",
                               "We start now."))
        self.assertIn("placeholder_lost",
                      codes(build_preview(make_request(), cand)))
        cand = make_candidate(("Hello {name}, you have messages.",
                               "We start now."))
        self.assertIn("number_lost",
                      codes(build_preview(make_request(), cand)))

    def test_empty_or_forbidden_candidate_text_refused_no_partial(self):
        cand = make_candidate(("", "We start now."))
        result = build_preview(make_request(), cand)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["preview"])
        cand = make_candidate(("Hello {name} 3\u202e", "We start now."))
        self.assertFalse(build_preview(make_request(), cand)["ok"])

    def test_invalid_request_never_previews(self):
        req = make_request(target_language="xx")
        result = build_preview(req, make_candidate())
        self.assertFalse(result["ok"])
        self.assertIsNone(result["preview"])

    def test_high_cps_and_expansion_flagged(self):
        cand = make_candidate(
            ("Hello {name}, you have 3 messages, and this sentence is "
             "deliberately far too long to read in two seconds flat.",
             "We start now."))
        result = build_preview(make_request(), cand)
        self.assertTrue(result["ok"], result)
        flag_codes = {f["code"] for f in result["flags"]}
        self.assertIn("high_cps", flag_codes)
        self.assertIn("text_expansion_high", flag_codes)


class ApplyPreviewTest(unittest.TestCase):
    def setUp(self):
        self.preview = build_preview(make_request(),
                                     make_candidate())["preview"]

    def test_apply_with_approved_hash(self):
        result = apply_preview(self.preview, self.preview["preview_hash"])
        self.assertTrue(result["ok"], result)
        track = result["track"]
        self.assertEqual(track["language"], "en")
        self.assertEqual(track["segments"][0]["text"],
                         "Hello {name}, you have 3 messages.")
        self.assertEqual(track["licence_spdx"], "MIT")

    def test_apply_without_or_wrong_approval_refused(self):
        for bad in (None, "", "0" * 64, 42):
            result = apply_preview(self.preview, bad)
            self.assertFalse(result["ok"], bad)
            self.assertIsNone(result["track"])

    def test_tampered_preview_refused_even_with_old_hash(self):
        tampered = copy.deepcopy(self.preview)
        tampered["target_segments"][0]["text"] = "Texte remplace {name} 3"
        result = apply_preview(tampered, self.preview["preview_hash"])
        self.assertFalse(result["ok"])
        self.assertIn("preview_hash_mismatch_tampered", codes(result))
        tampered = copy.deepcopy(self.preview)
        tampered["licence_spdx"] = "CC-BY-NC-4.0"
        self.assertFalse(
            apply_preview(tampered, self.preview["preview_hash"])["ok"])

    def test_apply_returns_deep_copy(self):
        track = apply_preview(self.preview,
                              self.preview["preview_hash"])["track"]
        track["segments"][0]["text"] = "mute"
        self.assertNotEqual(self.preview["target_segments"][0]["text"],
                            "mute")

    def test_malformed_preview_refused(self):
        self.assertFalse(apply_preview(None, "x")["ok"])
        self.assertFalse(apply_preview({}, "x")["ok"])
        broken = copy.deepcopy(self.preview)
        broken["extra"] = 1
        self.assertFalse(
            apply_preview(broken, self.preview["preview_hash"])["ok"])


class CriticLoopRegressionTest(unittest.TestCase):
    """Failles trouvées en passe adversariale, corrigées + prouvées."""

    def test_number_substring_does_not_satisfy_preservation(self):
        cand = make_candidate(("Hello {name}, you have 13 messages.",
                               "We start now."))
        self.assertIn("number_lost",
                      codes(build_preview(make_request(), cand)))

    def test_untranslated_text_flagged(self):
        cand = make_candidate(("Bonjour {name}, tu as 3 messages.",
                               "On commence maintenant."))
        result = build_preview(make_request(), cand)
        self.assertTrue(result["ok"], result)
        self.assertIn("target_equals_source_text",
                      {f["code"] for f in result["flags"]})

    def test_forged_coherent_hash_incoherent_preview_refused(self):
        preview = build_preview(make_request(),
                                make_candidate())["preview"]
        preview["direction"] = "rtl"               # cible en = ltr
        preview["licence_spdx"] = "CC-BY-4.0"      # attribution absente
        preview["attribution_text"] = None
        payload = {k: v for k, v in preview.items()
                   if k != "preview_hash"}
        preview["preview_hash"] = hashlib.sha256(json.dumps(
            payload, ensure_ascii=False, sort_keys=True,
            separators=(",", ":")).encode("utf-8")).hexdigest()
        result = apply_preview(preview, preview["preview_hash"])
        self.assertFalse(result["ok"])
        self.assertIn("direction_inconsistent", codes(result))
        self.assertIn("licence_attribution_required", codes(result))

    def test_model_id_path_like_refused(self):
        req = make_request()
        req["model"]["model_id"] = "../evil"
        self.assertIn("model_id_invalid", codes(validate_request(req)))


if __name__ == "__main__":
    unittest.main()
