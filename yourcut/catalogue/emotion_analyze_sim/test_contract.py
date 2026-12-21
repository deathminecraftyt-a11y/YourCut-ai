"""Tests du contrat simulé d'analyse d'émotions apparentes.

Logique pure : aucun modèle, aucun média, aucune identification.
"""

import copy
import json
import math
import unittest

from .contract import (
    LABELS,
    SCHEMA,
    EmotionAnalyzeContract,
    EmotionAnalyzeContractError,
)


def scores(dominant="joy", confidence=0.80, second="neutral",
           second_value=0.10):
    rest = [label for label in LABELS
            if label not in (dominant, second)]
    remaining = 1.0 - confidence - second_value
    result = {label: remaining / len(rest) for label in rest}
    result[dominant] = confidence
    result[second] = second_value
    return result


def candidate(start=0, end=2000, **score_kwargs):
    return {"start_ms": start, "end_ms": end,
            "scores": scores(**score_kwargs)}


def preview_request(candidates=None, **overrides):
    request = {
        "schema": SCHEMA,
        "asset_id": "clip-001",
        "range_start_ms": 0,
        "range_end_ms": 60_000,
        "params": {"min_confidence": 0.60, "min_margin": 0.15,
                   "min_segment_ms": 500, "max_segment_ms": 10_000,
                   "max_segments": 32},
        "consent": {"granted": True, "purpose": "edit_pacing",
                    "scope": "aggregate_segments_only",
                    "identification_allowed": False,
                    "retention": "none"},
        "candidates_origin": "simulated",
        "candidates": candidates if candidates is not None else [
            candidate(0, 2000),
            candidate(2000, 5000, dominant="surprise",
                      confidence=0.75, second="joy",
                      second_value=0.15),
        ],
    }
    request.update(overrides)
    return request


def apply_request(preview, request=None):
    base = request or preview_request()
    return {
        "schema": SCHEMA,
        "preview_id": preview["preview_id"],
        "preview_reviewed": True,
        "asset_id": base["asset_id"],
        "range_start_ms": base["range_start_ms"],
        "range_end_ms": base["range_end_ms"],
        "params": copy.deepcopy(base["params"]),
        "consent": copy.deepcopy(base["consent"]),
    }


class EmotionAnalyzeContractTests(unittest.TestCase):
    def assertRefused(self, code, fn, request):
        with self.assertRaises(EmotionAnalyzeContractError) as ctx:
            fn(request)
        self.assertEqual(ctx.exception.code, code)

    def test_preview_then_plan_aggregate_only(self):
        contract = EmotionAnalyzeContract()
        preview = contract.create_preview(preview_request())
        self.assertEqual(preview["status"], "preview_ready")
        self.assertTrue(preview["simulated"])
        self.assertFalse(preview["analysis_executed"])
        self.assertFalse(preview["identification_performed"])
        self.assertFalse(preview["per_person_analysis"])
        self.assertFalse(preview["inner_state_inferred"])
        self.assertIn("apparent_emotion_not_inner_state",
                      preview["warnings"])
        self.assertEqual(
            [(s["start_ms"], s["apparent_emotion"])
             for s in preview["segments"]],
            [(0, "joy"), (2000, "surprise")])
        self.assertEqual(preview["stats"]["kept"], 2)
        self.assertEqual(preview["stats"]["coverage_ms"], 5000)
        self.assertEqual(preview["stats"]["label_counts"],
                         {"joy": 1, "surprise": 1})
        plan = contract.build_apply_plan(apply_request(preview))
        self.assertEqual(plan["status"], "plan_only_no_analysis")
        self.assertFalse(plan["analysis_executed"])
        self.assertFalse(plan["emotion_profile_stored"])
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertTrue(plan["requires_bias_validation"])
        self.assertEqual(contract.pending_previews, 0)

    def test_filters_counted_duration_confidence_margin(self):
        # min_confidence abaissé à 0,50 : le filtre marge ne peut
        # mordre que là (dominant >= 0,60 et somme = 1 impliquent
        # une marge >= 0,20).
        candidates = [
            candidate(0, 2000),                       # retenu
            candidate(2000, 2300),                    # trop court
            candidate(3000, 20_000),                  # trop long
            candidate(21_000, 23_000, confidence=0.45,
                      second_value=0.30),             # confiance faible
            {"start_ms": 24_000, "end_ms": 26_000,   # marge 0,12 < 0,15
             "scores": {"neutral": 0.40, "joy": 0.52,
                        "sadness": 0.02, "anger": 0.02,
                        "fear": 0.02, "surprise": 0.01,
                        "disgust": 0.01}},
        ]
        request = preview_request(candidates)
        request["params"]["min_confidence"] = 0.50
        preview = EmotionAnalyzeContract().create_preview(request)
        stats = preview["stats"]
        self.assertEqual(stats["kept"], 1)
        self.assertEqual(stats["filtered_duration"], 2)
        self.assertEqual(stats["filtered_low_confidence"], 1)
        self.assertEqual(stats["filtered_uncertain_margin"], 1)
        for warning in ("duration_filtered", "low_confidence_filtered",
                        "uncertain_segments_filtered",
                        "single_label_only"):
            self.assertIn(warning, preview["warnings"])

    def test_exact_thresholds_kept(self):
        # Confiance = seuil, marge = seuil, durées = bornes.
        # Confiance 0,60 = seuil, marge 0,20 = seuil, durée 500 =
        # min_segment_ms ; second segment durée 10 000 = max.
        exact = {"start_ms": 0, "end_ms": 500,
                 "scores": {"neutral": 0.40, "joy": 0.60,
                            "sadness": 0.0, "anger": 0.0, "fear": 0.0,
                            "surprise": 0.0, "disgust": 0.0}}
        request = preview_request([exact, candidate(500, 10_500)])
        request["params"].update({"min_confidence": 0.60,
                                  "min_margin": 0.20,
                                  "max_segment_ms": 10_000})
        preview = EmotionAnalyzeContract().create_preview(request)
        self.assertEqual(preview["stats"]["kept"], 2)

    def test_overlapping_kept_segments_refused_adjacent_ok(self):
        contract = EmotionAnalyzeContract()
        preview = contract.create_preview(preview_request(
            [candidate(0, 2000), candidate(2000, 4000)]))
        self.assertEqual(preview["stats"]["kept"], 2)  # adjacents OK
        self.assertRefused(
            "overlapping_segments", contract.create_preview,
            preview_request([candidate(0, 3000),
                             candidate(2000, 4000)]))
        # Chevauchement dont un segment est filtré : pas de refus.
        preview = contract.create_preview(preview_request(
            [candidate(0, 3000),
             candidate(2000, 2300)]))  # trop court, filtré
        self.assertEqual(preview["stats"]["kept"], 1)

    def test_identity_and_health_keys_refused_everywhere(self):
        contract = EmotionAnalyzeContract()
        for key in ("person_id", "name", "face_id", "embedding",
                    "landmarks", "age", "gender", "ethnicity",
                    "mental_state", "diagnosis", "box", "track_id"):
            request = preview_request()
            request["candidates"][0][key] = "x"
            self.assertRefused("identification_forbidden",
                               contract.create_preview, request)
        request = preview_request()
        request["consent"]["person_id"] = "x"
        self.assertRefused("identification_forbidden",
                           contract.create_preview, request)
        # Profondeur excessive refusée, pas de récursion infinie.
        deep = current = {}
        for _ in range(40):
            current["a"] = {}
            current = current["a"]
        request = preview_request()
        request["candidates"] = deep
        self.assertRefused("request_invalid",
                           contract.create_preview, request)

    def test_consent_and_forbidden_purposes(self):
        contract = EmotionAnalyzeContract()
        for purpose in ("surveillance", "workplace_monitoring",
                        "education_monitoring", "hiring", "insurance",
                        "policing", "advertising_targeting",
                        "manipulation", "health_diagnosis",
                        "identification"):
            request = preview_request()
            request["consent"]["purpose"] = purpose
            self.assertRefused("purpose_forbidden",
                               contract.create_preview, request)
        variants = [
            ({"granted": False}, "consent_required"),
            ({"granted": 1}, "consent_required"),
            ({"purpose": "marketing"}, "consent_invalid"),
            ({"scope": "per_person"}, "consent_invalid"),
            ({"identification_allowed": True},
             "identification_forbidden"),
            ({"retention": "profile"}, "consent_invalid"),
        ]
        for patch, code in variants:
            request = preview_request()
            request["consent"].update(patch)
            self.assertRefused(code, contract.create_preview, request)

    def test_model_origin_refused(self):
        for origin in ("mediapipe", "fer", "real_model", None):
            self.assertRefused(
                "model_not_allowed",
                EmotionAnalyzeContract().create_preview,
                preview_request(candidates_origin=origin))

    def test_scores_closed_distribution(self):
        contract = EmotionAnalyzeContract()
        bad = []
        missing = candidate()
        del missing["scores"]["disgust"]
        bad.append(missing)
        extra = candidate()
        extra["scores"]["contempt"] = 0.0
        bad.append(extra)
        not_sum = candidate()
        not_sum["scores"]["joy"] = 0.50  # somme 0,70
        bad.append(not_sum)
        over = candidate()
        over["scores"]["joy"] = 1.20
        bad.append(over)
        nan = candidate()
        nan["scores"]["joy"] = math.nan
        bad.append(nan)
        boolean = candidate()
        boolean["scores"]["joy"] = True
        bad.append(boolean)
        for item in bad:
            with self.assertRaises(EmotionAnalyzeContractError):
                contract.create_preview(preview_request([item]))

    def test_candidate_bounds_no_clipping(self):
        contract = EmotionAnalyzeContract()
        cases = [
            ([candidate(-1000, 1000)], "candidate_out_of_range"),
            ([candidate(59_000, 61_000)], "candidate_out_of_range"),
            ([candidate(2000, 2000)], "candidate_invalid"),
            ([candidate(3000, 2000)], "candidate_invalid"),
            ([{"start_ms": True, "end_ms": 2000,
               "scores": scores()}], "candidate_invalid"),
            ([candidate(0, 2000)] * 257, "too_many_candidates"),
        ]
        for candidates, code in cases:
            self.assertRefused(code, contract.create_preview,
                               preview_request(candidates))

    def test_too_many_segments_refused_no_truncation(self):
        candidates = [candidate(i * 1000, i * 1000 + 1000)
                      for i in range(33)]
        self.assertRefused(
            "too_many_segments",
            EmotionAnalyzeContract().create_preview,
            preview_request(candidates))  # max_segments=32

    def test_schema_params_source_closed(self):
        contract = EmotionAnalyzeContract()
        cases = []
        request = preview_request()
        request["schema"] = "yourcut.emotion/9"
        cases.append((request, "schema_invalid"))
        request = preview_request()
        request["extra"] = 1
        cases.append((request, "unknown_keys"))
        request = preview_request()
        del request["params"]["min_margin"]
        cases.append((request, "missing_keys"))
        for patch in ({"min_confidence": 0.49},
                      {"min_confidence": 1.0},
                      {"min_margin": 0.01},
                      {"min_segment_ms": 100},
                      {"max_segment_ms": 120_000},
                      {"max_segments": 0},
                      {"max_segments": 129},
                      {"min_segment_ms": 5000,
                       "max_segment_ms": 1000}):
            request = preview_request()
            request["params"].update(patch)
            cases.append((request, "params_out_of_bounds"))
        request = preview_request()
        request["params"]["min_confidence"] = "0.6"
        cases.append((request, "params_invalid"))
        request = preview_request(asset_id="../etc/passwd")
        cases.append((request, "asset_id_invalid"))
        request = preview_request(range_end_ms=0)
        cases.append((request, "range_invalid"))
        request = preview_request(range_end_ms=99_000_000)
        cases.append((request, "range_invalid"))
        for request, code in cases:
            self.assertRefused(code, contract.create_preview, request)

    def test_preview_required_single_use_and_drift(self):
        contract = EmotionAnalyzeContract()
        self.assertRefused("preview_required",
                           contract.build_apply_plan,
                           {"preview_reviewed": True})
        preview = contract.create_preview(preview_request())
        # Non revu : refus sans consommer.
        request = apply_request(preview)
        request["preview_reviewed"] = False
        self.assertRefused("preview_not_reviewed",
                           contract.build_apply_plan, request)
        self.assertEqual(contract.pending_previews, 1)
        # Autre instance : aperçu inconnu.
        self.assertRefused("preview_required",
                           EmotionAnalyzeContract().build_apply_plan,
                           apply_request(preview))
        # Dérive params : refus et consommation.
        request = apply_request(preview)
        request["params"]["min_confidence"] = 0.70
        self.assertRefused("preview_mismatch",
                           contract.build_apply_plan, request)
        self.assertEqual(contract.pending_previews, 0)
        self.assertRefused("preview_required",
                           contract.build_apply_plan,
                           apply_request(preview))
        # Rejeu après succès.
        preview = contract.create_preview(preview_request())
        contract.build_apply_plan(apply_request(preview))
        self.assertRefused("preview_required",
                           contract.build_apply_plan,
                           apply_request(preview))

    def test_apply_gates(self):
        contract = EmotionAnalyzeContract()
        # Aucun segment retenu.
        request = preview_request([candidate(0, 2000, confidence=0.55,
                                             second_value=0.20)])
        preview = contract.create_preview(request)
        self.assertEqual(preview["stats"]["kept"], 0)
        self.assertRefused("apply_no_segments",
                           contract.build_apply_plan,
                           apply_request(preview, request))
        # Confiance moyenne sous le gate (seuil appelant bas).
        request = preview_request([candidate(0, 2000, confidence=0.62,
                                             second_value=0.20)])
        request["params"]["min_confidence"] = 0.50
        preview = contract.create_preview(request)
        self.assertEqual(preview["stats"]["kept"], 1)
        self.assertRefused("apply_low_confidence",
                           contract.build_apply_plan,
                           apply_request(preview, request))
        # Plus de la moitié incertains/faibles.
        candidates = [candidate(0, 2000, confidence=0.90,
                                second_value=0.05),
                      candidate(2000, 4000, confidence=0.55,
                                second_value=0.20),
                      candidate(4000, 6000, confidence=0.55,
                                second_value=0.20)]
        request = preview_request(candidates)
        preview = contract.create_preview(request)
        self.assertEqual(preview["stats"]["kept"], 1)
        self.assertRefused("apply_too_uncertain",
                           contract.build_apply_plan,
                           apply_request(preview, request))

    def test_failed_preview_not_registered_and_store_full(self):
        contract = EmotionAnalyzeContract()
        with self.assertRaises(EmotionAnalyzeContractError):
            contract.create_preview(preview_request(asset_id="bad/id"))
        self.assertEqual(contract.pending_previews, 0)
        for _ in range(64):
            contract.create_preview(preview_request())
        self.assertRefused("preview_store_full",
                           contract.create_preview, preview_request())

    def test_determinism_and_defensive_copy(self):
        request = preview_request()
        first = EmotionAnalyzeContract().create_preview(
            copy.deepcopy(request))
        second = EmotionAnalyzeContract().create_preview(
            copy.deepcopy(request))
        self.assertEqual(first["preview_id"], second["preview_id"])
        self.assertEqual(first["segments"], second["segments"])
        contract = EmotionAnalyzeContract()
        preview = contract.create_preview(request)
        request["candidates"][0]["scores"]["joy"] = 0.01
        preview["segments"][0]["scores"]["joy"] = 0.01
        plan = contract.build_apply_plan(apply_request(
            preview, preview_request()))
        self.assertEqual(plan["segments"][0]["confidence"], 0.80)
        self.assertEqual(plan["segments"][0]["scores"]["joy"], 0.80)

    def test_payload_bounded_at_cap(self):
        candidates = [candidate(i * 500, i * 500 + 500)
                      for i in range(128)]
        request = preview_request(candidates, range_end_ms=64_000)
        request["params"].update({"min_segment_ms": 200,
                                  "max_segments": 128})
        preview = EmotionAnalyzeContract().create_preview(request)
        self.assertEqual(preview["stats"]["kept"], 128)
        payload = len(json.dumps(preview).encode())
        self.assertLess(payload, 65_536)


if __name__ == "__main__":
    unittest.main()
