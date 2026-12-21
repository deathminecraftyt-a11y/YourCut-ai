"""Tests du contrat simulé de détection de blocs de texte.

Logique pure, aucun modèle, aucun média. Lancer :
    python3 -m unittest yourcut.catalogue.text_detect_sim.test_contract
"""

import copy
import json
import math
import unittest

from .contract import (
    MAX_CANDIDATES,
    MAX_KEPT_TOTAL,
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    TextDetectContract,
    TextDetectContractError,
)


def candidate(frame=10, x=0.1, y=0.8, width=0.6, height=0.05,
              kind="subtitle", angle=0.0, confidence=0.9):
    return {"frame": frame,
            "box": {"x": x, "y": y, "width": width, "height": height},
            "kind": kind, "angle_deg": angle, "confidence": confidence}


def preview_request(candidates=None, **overrides):
    request = {
        "schema": SCHEMA, "asset_id": "clip-42",
        "frame_start": 0, "frame_end": 100,
        "params": {"min_confidence": 0.6, "max_blocks_per_frame": 8,
                   "min_box_width": 0.02, "min_box_height": 0.01,
                   "iou_threshold": 0.5,
                   "include_kinds": ["subtitle", "title", "sign"]},
        "consent": {"granted": True, "purpose": "privacy_blur",
                    "scope": "boxes_only",
                    "transcription_allowed": False,
                    "retention": "none"},
        "candidates_origin": "simulated",
        "candidates": [candidate()] if candidates is None else candidates,
    }
    request.update(overrides)
    return request


def apply_request(preview, request=None, **overrides):
    base = request or preview_request()
    apply = {"schema": SCHEMA, "preview_id": preview["preview_id"],
             "preview_reviewed": True, "asset_id": base["asset_id"],
             "frame_start": base["frame_start"],
             "frame_end": base["frame_end"],
             "params": copy.deepcopy(base["params"]),
             "consent": copy.deepcopy(base["consent"])}
    apply.update(overrides)
    return apply


class TextDetectContractTests(unittest.TestCase):
    def setUp(self):
        self.contract = TextDetectContract()

    def assertRefused(self, code, func, request):
        with self.assertRaises(TextDetectContractError) as caught:
            func(request)
        self.assertEqual(caught.exception.code, code)

    # -- flux nominal ------------------------------------------------
    def test_preview_then_plan_boxes_only(self):
        request = preview_request([
            candidate(y=0.8),                       # sous-titre bas
            candidate(y=0.05, kind="title", confidence=0.95),
            candidate(frame=11, y=0.8),
        ])
        preview = self.contract.create_preview(request)
        self.assertTrue(preview["simulated"])
        self.assertFalse(preview["detection_executed"])
        self.assertFalse(preview["transcription_performed"])
        self.assertFalse(preview["text_content_stored"])
        self.assertFalse(preview["cross_frame_linking"])
        # Ordre de lecture : titre (y petit) avant sous-titre, indices
        # par frame repartant à zéro.
        self.assertEqual(
            [(b["frame"], b["block_index"], b["kind"])
             for b in preview["blocks"]],
            [(10, 0, "title"), (10, 1, "subtitle"), (11, 0, "subtitle")])
        self.assertEqual(preview["stats"]["kept"], 3)
        plan = self.contract.build_apply_plan(
            apply_request(preview, request))
        self.assertEqual(plan["status"], "plan_only_no_detection")
        self.assertFalse(plan["detection_executed"])
        self.assertFalse(plan["transcription_performed"])
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertEqual(plan["blocks"], preview["blocks"])

    def test_filters_counted_never_silent(self):
        request = preview_request([
            candidate(),                                   # retenu
            candidate(y=0.2, confidence=0.59),             # sous seuil
            candidate(y=0.3, width=0.01),                  # trop étroit
            candidate(y=0.4, height=0.005),                # trop bas
            candidate(y=0.5, kind="document"),             # type exclu
            candidate(y=0.81, confidence=0.85),            # doublon IoU
        ])
        preview = self.contract.create_preview(request)
        self.assertEqual(preview["stats"], {
            "candidates_received": 6, "filtered_low_confidence": 1,
            "filtered_too_small": 2, "filtered_kind_excluded": 1,
            "suppressed_duplicates": 1, "kept": 1,
            "frames_with_blocks": 1, "max_blocks_in_frame": 1})
        for warning in ("low_confidence_filtered", "too_small_filtered",
                        "kind_excluded_filtered", "duplicates_suppressed"):
            self.assertIn(warning, preview["warnings"])

    def test_threshold_equality_kept_and_iou_equality_kept(self):
        # Confiance exactement au seuil, tailles exactement aux minima.
        edge = candidate(confidence=0.6, width=0.02, height=0.01)
        preview = self.contract.create_preview(preview_request([edge]))
        self.assertEqual(preview["stats"]["kept"], 1)
        # IoU exactement 0,5 = seuil : conservé (doublon si > seuil).
        a = candidate(x=0.0, y=0.0, width=0.6, height=0.1)
        b = candidate(x=0.2, y=0.0, width=0.6, height=0.1,
                      confidence=0.8)
        preview = self.contract.create_preview(preview_request([a, b]))
        self.assertEqual(preview["stats"]["kept"], 2)
        self.assertEqual(preview["stats"]["suppressed_duplicates"], 0)

    def test_duplicate_across_kinds_suppressed_not_across_frames(self):
        same_region_other_kind = candidate(kind="title", confidence=0.8)
        next_frame = candidate(frame=11, confidence=0.8)
        preview = self.contract.create_preview(preview_request(
            [candidate(), same_region_other_kind, next_frame]))
        self.assertEqual(preview["stats"]["suppressed_duplicates"], 1)
        self.assertEqual(preview["stats"]["kept"], 2)

    def test_deterministic_regardless_of_input_order(self):
        cands = [candidate(y=0.1 * i, confidence=0.7 + 0.01 * i)
                 for i in range(5)]
        first = TextDetectContract().create_preview(
            preview_request(cands))
        second = TextDetectContract().create_preview(
            preview_request(list(reversed(cands))))
        self.assertEqual(first["blocks"], second["blocks"])
        self.assertEqual(first["stats"], second["stats"])

    def test_payload_bounded_at_ceiling(self):
        # Plafond exact : 512 blocs retenus (64/frame × 8 frames),
        # grille sans recouvrement.
        cands = []
        for frame in range(8):
            for i in range(64):
                cands.append(candidate(
                    frame=frame, x=(i % 8) * 0.12, y=(i // 8) * 0.12,
                    width=0.1, height=0.1, confidence=0.9))
        request = preview_request(cands)
        request["params"]["max_blocks_per_frame"] = 64
        preview = self.contract.create_preview(request)
        self.assertEqual(preview["stats"]["kept"], MAX_KEPT_TOTAL)
        size = len(json.dumps(preview).encode())
        self.assertLess(size, 131072, f"payload {size} octets")

    def test_warnings_large_and_rotated(self):
        big = candidate(x=0.0, y=0.0, width=0.8, height=0.7, angle=12.0)
        preview = self.contract.create_preview(preview_request([big]))
        self.assertIn("large_block_present", preview["warnings"])
        self.assertIn("rotated_blocks_present", preview["warnings"])

    # -- transcription / contenu interdits ---------------------------
    def test_content_keys_refused_anywhere(self):
        for key in ("text", "content", "transcription", "ocr_text",
                    "recognized_text", "words", "language", "plate"):
            request = preview_request()
            request["candidates"][0][key] = "secret"
            self.assertRefused("transcription_forbidden",
                               self.contract.create_preview, request)
        request = preview_request()
        request["consent"]["transcript"] = "x"
        self.assertRefused("transcription_forbidden",
                           self.contract.create_preview, request)
        # Majuscules aussi.
        request = preview_request()
        request["candidates"][0]["Text"] = "x"
        self.assertRefused("transcription_forbidden",
                           self.contract.create_preview, request)

    def test_consent_and_forbidden_purposes_refused(self):
        variants = []
        for purpose in ("transcribe", "ocr", "read_text", "translation"):
            req = preview_request()
            req["consent"]["purpose"] = purpose
            variants.append((req, "transcription_forbidden"))
        req = preview_request()
        req["consent"]["transcription_allowed"] = True
        variants.append((req, "transcription_forbidden"))
        req = preview_request()
        req["consent"]["granted"] = False
        variants.append((req, "consent_required"))
        req = preview_request()
        req["consent"]["granted"] = 1  # pas un vrai booléen
        variants.append((req, "consent_required"))
        req = preview_request()
        req["consent"]["scope"] = "full"
        variants.append((req, "consent_invalid"))
        req = preview_request()
        req["consent"]["retention"] = "30d"
        variants.append((req, "consent_invalid"))
        req = preview_request()
        req["consent"]["purpose"] = "marketing"
        variants.append((req, "consent_invalid"))
        for request, code in variants:
            self.assertRefused(code, self.contract.create_preview, request)

    def test_model_origin_refused(self):
        for origin in ("easyocr", "paddleocr", "tesseract", None, 42):
            self.assertRefused(
                "model_not_allowed", self.contract.create_preview,
                preview_request(candidates_origin=origin))

    # -- candidats / boîtes bornés ------------------------------------
    def test_box_out_of_bounds_no_clipping(self):
        for box in ({"x": -0.01, "y": 0.5, "width": 0.5, "height": 0.1},
                    {"x": 0.6, "y": 0.5, "width": 0.41, "height": 0.1},
                    {"x": 0.1, "y": 0.95, "width": 0.5, "height": 0.06},
                    {"x": 0.1, "y": 0.5, "width": 0.0, "height": 0.1}):
            cand = candidate()
            cand["box"] = box
            self.assertRefused("box_out_of_bounds",
                               self.contract.create_preview,
                               preview_request([cand]))

    def test_invalid_candidates_refused(self):
        cases = []
        cand = candidate(frame=101)
        cases.append(cand)                                  # hors plage
        cand = candidate(confidence=1.01)
        cases.append(cand)
        cand = candidate(confidence=True)
        cases.append(cand)                                  # booléen
        cand = candidate(confidence=math.nan)
        cases.append(cand)
        cand = candidate(angle=91.0)
        cases.append(cand)
        cand = candidate(confidence=10 ** 400)
        cases.append(cand)                                  # débordement
        cand = candidate(kind="logo")
        cases.append(cand)                                  # type fermé
        cand = candidate()
        cand["extra"] = 1
        cases.append(cand)                                  # clé inconnue
        cand = candidate()
        del cand["angle_deg"]
        cases.append(cand)                                  # clé manquante
        for cand in cases:
            with self.assertRaises(TextDetectContractError):
                self.contract.create_preview(preview_request([cand]))
        # NaN a son code stable.
        self.assertRefused("nan_or_inf", self.contract.create_preview,
                           preview_request([candidate(confidence=math.inf)]))

    def test_too_many_candidates_and_blocks_refused_not_truncated(self):
        many = [candidate(frame=i % 100, y=0.01 * (i % 90))
                for i in range(MAX_CANDIDATES + 1)]
        self.assertRefused("too_many_candidates",
                           self.contract.create_preview,
                           preview_request(many))
        # 9 blocs distincts même frame, plafond déclaré 8.
        nine = [candidate(y=0.1 * i, height=0.05) for i in range(9)]
        self.assertRefused("too_many_blocks",
                           self.contract.create_preview,
                           preview_request(nine))
        # Total > 512 retenus (9 frames × 64 = 576, plafond/frame 64).
        cands = [candidate(frame=f, x=(i % 8) * 0.12, y=(i // 8) * 0.12,
                           width=0.1, height=0.1)
                 for f in range(9) for i in range(64)]
        request = preview_request(cands)
        request["params"]["max_blocks_per_frame"] = 64
        self.assertRefused("too_many_blocks_total",
                           self.contract.create_preview, request)

    def test_schema_params_source_closed_and_bounded(self):
        cases = []
        req = preview_request(schema="yourcut.text-detect/2")
        cases.append((req, "schema_invalid"))
        req = preview_request(asset_id="../etc/passwd")
        cases.append((req, "asset_id_invalid"))
        req = preview_request(asset_id="https://example.invalid/x")
        cases.append((req, "asset_id_invalid"))
        req = preview_request(frame_start=50, frame_end=49)
        cases.append((req, "frame_range_invalid"))
        req = preview_request()
        req["surprise"] = True
        cases.append((req, "unknown_keys"))
        req = preview_request()
        del req["params"]["iou_threshold"]     # aucun défaut
        cases.append((req, "missing_keys"))
        for name, value in (("min_confidence", 0.49),
                            ("min_confidence", 1.0),
                            ("max_blocks_per_frame", 0),
                            ("max_blocks_per_frame", 65),
                            ("max_blocks_per_frame", True),
                            ("min_box_width", 0.001),
                            ("min_box_height", 0.3),
                            ("iou_threshold", 0.2),
                            ("include_kinds", []),
                            ("include_kinds", ["subtitle", "subtitle"]),
                            ("include_kinds", ["logo"]),
                            ("include_kinds", "subtitle")):
            req = preview_request()
            req["params"][name] = value
            cases.append((req, "params_invalid"))
        for request, code in cases:
            self.assertRefused(code, self.contract.create_preview, request)
        self.assertRefused("request_invalid",
                           self.contract.create_preview, ["pas", "un", "dict"])

    def test_deep_nesting_refused(self):
        request = preview_request()
        nested = current = {}
        for _ in range(40):
            current["a"] = {}
            current = current["a"]
        request["candidates"][0]["box"] = nested
        self.assertRefused("request_invalid",
                           self.contract.create_preview, request)

    # -- aperçu obligatoire, usage unique -----------------------------
    def test_apply_requires_known_reviewed_preview(self):
        request = preview_request()
        preview = self.contract.create_preview(request)
        fake = apply_request({"preview_id": "tdp_inconnu"}, request)
        self.assertRefused("preview_required",
                           self.contract.build_apply_plan, fake)
        other = TextDetectContract()
        self.assertRefused("preview_required", other.build_apply_plan,
                           apply_request(preview, request))
        # Non revu : refus sans consommation, puis succès.
        not_reviewed = apply_request(preview, request,
                                     preview_reviewed=False)
        self.assertRefused("preview_not_reviewed",
                           self.contract.build_apply_plan, not_reviewed)
        plan = self.contract.build_apply_plan(
            apply_request(preview, request))
        self.assertEqual(plan["status"], "plan_only_no_detection")
        # Rejeu après succès : consommé.
        self.assertRefused("preview_required",
                           self.contract.build_apply_plan,
                           apply_request(preview, request))

    def test_drift_refused_and_consumes_preview(self):
        request = preview_request()
        preview = self.contract.create_preview(request)
        drifted = apply_request(preview, request)
        drifted["params"]["min_confidence"] = 0.7
        self.assertRefused("preview_drift",
                           self.contract.build_apply_plan, drifted)
        # Consommé malgré le refus : même la demande fidèle échoue.
        self.assertRefused("preview_required",
                           self.contract.build_apply_plan,
                           apply_request(preview, request))
        # Dérive source et consentement, chacune sur aperçu frais.
        for mutate in (
                lambda a: a.update(asset_id="autre-clip"),
                lambda a: a["consent"].update(purpose="subtitle_qc"),
                lambda a: a.update(frame_end=99)):
            preview = self.contract.create_preview(request)
            apply = apply_request(preview, request)
            mutate(apply)
            self.assertRefused("preview_drift",
                               self.contract.build_apply_plan, apply)
        # Ordre d'écriture de include_kinds différent = pas une dérive
        # (forme canonique comparée).
        preview = self.contract.create_preview(request)
        apply = apply_request(preview, request)
        apply["params"]["include_kinds"] = ["sign", "subtitle", "title"]
        plan = self.contract.build_apply_plan(apply)
        self.assertEqual(plan["status"], "plan_only_no_detection")

    def test_malformed_apply_after_review_consumes(self):
        request = preview_request()
        preview = self.contract.create_preview(request)
        apply = apply_request(preview, request)
        apply["text"] = "contenu interdit"
        self.assertRefused("transcription_forbidden",
                           self.contract.build_apply_plan, apply)
        self.assertRefused("preview_required",
                           self.contract.build_apply_plan,
                           apply_request(preview, request))

    def test_failed_preview_not_registered_and_store_full(self):
        self.assertRefused("model_not_allowed",
                           self.contract.create_preview,
                           preview_request(candidates_origin="easyocr"))
        for _ in range(MAX_PENDING_PREVIEWS):
            self.contract.create_preview(preview_request())
        self.assertRefused("preview_store_full",
                           self.contract.create_preview,
                           preview_request())

    # -- gates d'application -------------------------------------------
    def test_apply_gates_no_blocks_and_covers_frame(self):
        empty = preview_request([])
        preview = self.contract.create_preview(empty)
        self.assertIn("no_blocks_detected", preview["warnings"])
        self.assertRefused("apply_no_blocks",
                           self.contract.build_apply_plan,
                           apply_request(preview, empty))
        huge = preview_request([candidate(
            x=0.0, y=0.0, width=0.96, height=0.95)])
        preview = self.contract.create_preview(huge)
        self.assertRefused("apply_box_covers_frame",
                           self.contract.build_apply_plan,
                           apply_request(preview, huge))
        # Aire brute 0,9000002 arrondie à 0,9 : le gate juge le brut.
        sneaky = preview_request([candidate(
            x=0.0, y=0.0, width=0.9000002, height=1.0)])
        preview = self.contract.create_preview(sneaky)
        self.assertRefused("apply_box_covers_frame",
                           self.contract.build_apply_plan,
                           apply_request(preview, sneaky))

    def test_defensive_copy_against_caller_mutation(self):
        request = preview_request()
        preview = self.contract.create_preview(request)
        preview["blocks"][0]["box"]["x"] = 0.99
        request["candidates"][0]["box"]["x"] = 0.99
        plan = self.contract.build_apply_plan(
            apply_request(preview, preview_request()))
        self.assertEqual(plan["blocks"][0]["box"]["x"], 0.1)


if __name__ == "__main__":
    unittest.main()
