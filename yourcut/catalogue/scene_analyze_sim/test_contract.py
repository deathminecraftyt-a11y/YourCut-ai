"""Tests du contrat simulé d'analyse de scènes IA (logique pure)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.scene_analyze_sim.contract import (
    MAX_CANDIDATES,
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    SceneAnalyzeContract,
    SceneAnalyzeContractError,
)

PARAMS = {"min_segment_s": 1.0, "min_confidence": 0.70, "max_segments": 64}
CONSENT = {"granted": True, "purpose": "editorial_chapters",
           "scope": "segments_only", "identification_allowed": False,
           "retention": "none"}


def candidate(start=0.0, end=10.0, label="dialogue", confidence=0.9):
    return {"start_s": start, "end_s": end, "label": label,
            "confidence": confidence}


def preview_request(candidates=None, **overrides):
    request = {
        "schema": SCHEMA, "asset_id": "asset-001", "duration_s": 60.0,
        "params": dict(PARAMS), "consent": dict(CONSENT),
        "candidates_origin": "simulated",
        "candidates": [candidate(0, 20), candidate(20, 45, "action"),
                       candidate(45, 60, "credits")] if candidates is None
        else candidates,
    }
    request.update(overrides)
    return request


def apply_request(preview_id, **overrides):
    request = {"schema": SCHEMA, "preview_id": preview_id,
               "preview_reviewed": True, "asset_id": "asset-001",
               "duration_s": 60.0, "params": dict(PARAMS),
               "consent": dict(CONSENT)}
    request.update(overrides)
    return request


class SceneAnalyzeContractTest(unittest.TestCase):
    def assertRefused(self, code, fn, request):
        with self.assertRaises(SceneAnalyzeContractError) as ctx:
            fn(request)
        self.assertEqual(ctx.exception.code, code)

    # --- flux nominal -------------------------------------------------
    def test_preview_then_plan_full_coverage(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(preview_request())
        self.assertTrue(preview["simulated"])
        self.assertFalse(preview["analysis_executed"])
        self.assertFalse(preview["model_executed"])
        self.assertFalse(preview["identification_performed"])
        self.assertEqual(preview["coverage_ratio"], 1.0)
        self.assertEqual(preview["warnings"], [])
        self.assertEqual([s["index"] for s in preview["segments"]],
                         [0, 1, 2])
        self.assertEqual(preview["label_counts"],
                         {"dialogue": 1, "action": 1, "credits": 1})
        plan = contract.build_apply_plan(
            apply_request(preview["preview_id"]))
        self.assertTrue(plan["plan_only_no_analysis"])
        self.assertFalse(plan["analysis_executed"])
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertEqual(plan["segments"], preview["segments"])
        self.assertEqual(contract.pending_previews, 0)

    def test_unsorted_candidates_sorted_adjacent_allowed(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(preview_request(
            [candidate(30, 60, "exterior"), candidate(0, 30)]))
        self.assertEqual([s["start_s"] for s in preview["segments"]],
                         [0.0, 30.0])

    def test_filters_counted_not_silent_and_thresholds_inclusive(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(preview_request([
            candidate(0, 30, confidence=0.70),       # au seuil : retenu
            candidate(30, 31, "action", 0.9),        # durée == min : retenu
            candidate(31, 40, "action", 0.69),       # confiance basse
            candidate(40, 40.5, "action", 0.9),      # trop court
            candidate(41, 60, "landscape", 0.9),
        ]))
        self.assertEqual(preview["stats"],
                         {"candidates": 5, "retained": 3,
                          "filtered_low_confidence": 1,
                          "filtered_too_short": 1})
        self.assertIn("candidates_filtered", preview["warnings"])
        self.assertIn("partial_coverage", preview["warnings"])

    def test_determinism_and_payload_bounded_at_cap(self):
        candidates = [candidate(i * 10, i * 10 + 10, "action", 0.9)
                      for i in range(256)]
        request = preview_request(
            candidates, duration_s=2560.0,
            params={"min_segment_s": 1.0, "min_confidence": 0.7,
                    "max_segments": 256})
        first = SceneAnalyzeContract().create_preview(copy.deepcopy(request))
        second = SceneAnalyzeContract().create_preview(copy.deepcopy(request))
        self.assertEqual(first["segments"], second["segments"])
        self.assertIn("segment_cap_reached", first["warnings"])
        size = len(json.dumps(first).encode())
        self.assertLess(size, 65536)

    # --- segments bornés, fail-closed ---------------------------------
    def test_overlapping_and_duplicate_segments_refused(self):
        contract = SceneAnalyzeContract()
        self.assertRefused("overlapping_segments", contract.create_preview,
                           preview_request([candidate(0, 30),
                                            candidate(29, 60, "action")]))
        self.assertRefused("overlapping_segments", contract.create_preview,
                           preview_request([candidate(0, 30),
                                            candidate(0, 30)]))
        # Un candidat filtré (confiance basse) ne crée pas de chevauchement.
        preview = contract.create_preview(preview_request(
            [candidate(0, 60), candidate(10, 20, "action", 0.6)]))
        self.assertEqual(preview["stats"]["retained"], 1)

    def test_segment_out_of_bounds_no_clipping(self):
        contract = SceneAnalyzeContract()
        for bad in (candidate(-1, 10), candidate(0, 61),
                    candidate(10, 10), candidate(20, 10)):
            self.assertRefused("segment_out_of_bounds",
                               contract.create_preview,
                               preview_request([bad]))

    def test_too_many_candidates_and_segments_no_truncation(self):
        contract = SceneAnalyzeContract()
        self.assertRefused(
            "too_many_candidates", contract.create_preview,
            preview_request([candidate(0, 1)] * (MAX_CANDIDATES + 1)))
        self.assertRefused(
            "too_many_segments", contract.create_preview,
            preview_request([candidate(0, 20), candidate(20, 40, "action"),
                             candidate(40, 60, "credits")],
                            params={**PARAMS, "max_segments": 2}))

    def test_invalid_label_free_text_refused(self):
        contract = SceneAnalyzeContract()
        for label in ("personne qui parle", "Dialogue", "", None, 3):
            self.assertRefused("invalid_label", contract.create_preview,
                               preview_request([candidate(label=label)]))

    # --- schéma / types / bornes --------------------------------------
    def test_closed_schema_and_types(self):
        contract = SceneAnalyzeContract()
        self.assertRefused("unknown_keys", contract.create_preview,
                           preview_request(extra=1))
        request = preview_request()
        del request["consent"]
        self.assertRefused("missing_keys", contract.create_preview, request)
        self.assertRefused("invalid_schema", contract.create_preview,
                           preview_request(schema="yourcut.other/1"))
        self.assertRefused("invalid_asset_id", contract.create_preview,
                           preview_request(asset_id="/tmp/video.mp4"))
        self.assertRefused("invalid_asset_id", contract.create_preview,
                           preview_request(asset_id="https://x/y"))
        for bad_duration, code in ((0, "invalid_duration"),
                                   (-5, "invalid_duration"),
                                   (43201, "invalid_duration"),
                                   (True, "invalid_type"),
                                   ("60", "invalid_type"),
                                   (math.nan, "nan_or_inf"),
                                   (math.inf, "nan_or_inf")):
            self.assertRefused(code, contract.create_preview,
                               preview_request(duration_s=bad_duration))

    def test_param_bounds_no_defaults(self):
        contract = SceneAnalyzeContract()
        for params in ({**PARAMS, "min_segment_s": 0.05},
                       {**PARAMS, "min_segment_s": 61},
                       {**PARAMS, "min_confidence": 0.49},
                       {**PARAMS, "min_confidence": 1.0},
                       {**PARAMS, "max_segments": 0},
                       {**PARAMS, "max_segments": 257}):
            self.assertRefused("param_out_of_bounds",
                               contract.create_preview,
                               preview_request(params=params))
        self.assertRefused("invalid_type", contract.create_preview,
                           preview_request(
                               params={**PARAMS, "max_segments": 2.5}))
        self.assertRefused("invalid_type", contract.create_preview,
                           preview_request(
                               params={**PARAMS, "max_segments": True}))
        params = dict(PARAMS)
        del params["min_confidence"]
        self.assertRefused("missing_keys", contract.create_preview,
                           preview_request(params=params))

    def test_candidate_numeric_types(self):
        contract = SceneAnalyzeContract()
        self.assertRefused("nan_or_inf", contract.create_preview,
                           preview_request([candidate(confidence=math.nan)]))
        self.assertRefused("invalid_type", contract.create_preview,
                           preview_request([candidate(confidence="0.9")]))
        self.assertRefused("invalid_type", contract.create_preview,
                           preview_request([candidate(start=True)]))
        self.assertRefused("invalid_confidence", contract.create_preview,
                           preview_request([candidate(confidence=1.2)]))
        self.assertRefused("number_too_large", contract.create_preview,
                           preview_request(duration_s=10 ** 400))
        self.assertRefused("number_too_large", contract.create_preview,
                           preview_request([candidate(end=10 ** 400)]))

    # --- consentement / identité / modèle -----------------------------
    def test_consent_required_and_narrow(self):
        contract = SceneAnalyzeContract()
        cases = [
            ({**CONSENT, "granted": False}, "consent_required"),
            ({**CONSENT, "granted": 1}, "consent_required"),
            ({**CONSENT, "purpose": "surveillance"},
             "identification_forbidden"),
            ({**CONSENT, "purpose": "marketing"}, "invalid_purpose"),
            ({**CONSENT, "scope": "everything"}, "invalid_scope"),
            ({**CONSENT, "identification_allowed": True},
             "identification_forbidden"),
            ({**CONSENT, "retention": "30d"}, "invalid_retention"),
        ]
        for consent, code in cases:
            self.assertRefused(code, contract.create_preview,
                               preview_request(consent=consent))

    def test_identity_and_model_keys_refused_anywhere(self):
        contract = SceneAnalyzeContract()
        for key in ("person_name", "embedding", "emotion", "transcript"):
            bad = candidate()
            bad[key] = "x"
            self.assertRefused("identification_forbidden",
                               contract.create_preview,
                               preview_request([bad]))
        for key in ("model_id", "api_key", "path", "url"):
            self.assertRefused("model_not_allowed",
                               contract.create_preview,
                               preview_request(**{key: "x"}))
        nested = preview_request()
        nested["params"] = {**PARAMS, "nested": {"face_id": 1}}
        self.assertRefused("identification_forbidden",
                           contract.create_preview, nested)

    def test_real_model_origin_refused(self):
        contract = SceneAnalyzeContract()
        for origin in ("pyscenedetect", "gpt-4o", None, ""):
            self.assertRefused("model_not_allowed",
                               contract.create_preview,
                               preview_request(candidates_origin=origin))

    # --- aperçu : usage unique, dérive, registre ----------------------
    def test_preview_required_reviewed_and_single_use(self):
        contract = SceneAnalyzeContract()
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request("scene-preview-999-x"))
        preview = contract.create_preview(preview_request())
        self.assertRefused("preview_not_reviewed",
                           contract.build_apply_plan,
                           apply_request(preview["preview_id"],
                                         preview_reviewed=False))
        # preview_not_reviewed ne consomme pas : le plan passe ensuite.
        contract.build_apply_plan(apply_request(preview["preview_id"]))
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_preview_from_other_instance_refused(self):
        preview = SceneAnalyzeContract().create_preview(preview_request())
        self.assertRefused("preview_required",
                           SceneAnalyzeContract().build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_drift_refused_and_consumes_preview(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(preview_request())
        self.assertRefused(
            "preview_mismatch", contract.build_apply_plan,
            apply_request(preview["preview_id"],
                          params={**PARAMS, "min_confidence": 0.8}))
        self.assertEqual(contract.pending_previews, 0)
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_malformed_reviewed_apply_consumes_preview(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(preview_request())
        self.assertRefused("unknown_keys", contract.build_apply_plan,
                           apply_request(preview["preview_id"], extra=1))
        self.assertEqual(contract.pending_previews, 0)

    def test_failed_preview_not_registered_and_store_full(self):
        contract = SceneAnalyzeContract()
        self.assertRefused("segment_out_of_bounds",
                           contract.create_preview,
                           preview_request([candidate(0, 999)]))
        self.assertEqual(contract.pending_previews, 0)
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(preview_request())
        self.assertRefused("preview_store_full", contract.create_preview,
                           preview_request())

    # --- gates d'application ------------------------------------------
    def test_apply_no_segments_gate(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(preview_request([]))
        self.assertIn("no_segments_retained", preview["warnings"])
        self.assertEqual(preview["coverage_ratio"], 0.0)
        self.assertRefused("apply_no_segments", contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_apply_coverage_too_low_gate_and_boundary(self):
        contract = SceneAnalyzeContract()
        preview = contract.create_preview(
            preview_request([candidate(0, 20)]))  # 1/3 de couverture
        self.assertRefused("apply_coverage_too_low",
                           contract.build_apply_plan,
                           apply_request(preview["preview_id"]))
        # Exactement 50 % : gate franchi (>=).
        preview = contract.create_preview(
            preview_request([candidate(0, 30)]))
        self.assertEqual(preview["coverage_ratio"], 0.5)
        plan = contract.build_apply_plan(
            apply_request(preview["preview_id"]))
        self.assertEqual(plan["coverage_ratio"], 0.5)
        # L'arrondi d'affichage (0,5) ne franchit pas le gate brut.
        preview = contract.create_preview(
            preview_request([candidate(0, 29.99997)]))
        self.assertEqual(preview["coverage_ratio"], 0.5)
        self.assertRefused("apply_coverage_too_low",
                           contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_preview_is_deep_copied_from_caller_mutation(self):
        contract = SceneAnalyzeContract()
        request = preview_request()
        preview = contract.create_preview(request)
        request["candidates"][0]["end_s"] = 59
        preview["segments"][0]["end_s"] = 59
        plan = contract.build_apply_plan(
            apply_request(preview["preview_id"]))
        self.assertEqual(plan["segments"][0]["end_s"], 20.0)


if __name__ == "__main__":
    unittest.main()
