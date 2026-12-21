"""Tests du contrat détection de visages anonymes (logique pure)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.face_detect_sim.contract import (
    MAX_CANDIDATES,
    MAX_PENDING_PREVIEWS,
    FaceDetectContract,
    FaceDetectContractError,
)


def candidate(frame=10, x=0.1, y=0.2, width=0.2, height=0.3, confidence=0.9):
    return {"frame": frame,
            "box": {"x": x, "y": y, "width": width, "height": height},
            "confidence": confidence}


def preview_request(candidates=None, **overrides):
    request = {
        "schema": "yourcut.face-detect/1",
        "asset_id": "clip-001",
        "frame_start": 0,
        "frame_end": 100,
        "params": {"min_confidence": 0.7, "max_faces_per_frame": 4,
                   "min_box_size": 0.05, "iou_threshold": 0.5},
        "consent": {"granted": True, "purpose": "privacy_blur",
                    "scope": "boxes_only",
                    "identification_allowed": False, "retention": "none"},
        "candidates_origin": "simulated",
        "candidates": [candidate()] if candidates is None else candidates,
    }
    request.update(overrides)
    return request


def apply_request(preview_id, **overrides):
    request = {
        "schema": "yourcut.face-detect/1",
        "preview_id": preview_id,
        "preview_reviewed": True,
        "asset_id": "clip-001",
        "frame_start": 0,
        "frame_end": 100,
        "params": {"min_confidence": 0.7, "max_faces_per_frame": 4,
                   "min_box_size": 0.05, "iou_threshold": 0.5},
        "consent": {"granted": True, "purpose": "privacy_blur",
                    "scope": "boxes_only",
                    "identification_allowed": False, "retention": "none"},
    }
    request.update(overrides)
    return request


class FaceDetectContractTest(unittest.TestCase):
    def assertRefused(self, code, fn, *args):
        with self.assertRaises(FaceDetectContractError) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)

    # --- flux nominal -------------------------------------------------
    def test_preview_then_plan_anonymous_boxes_only(self):
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(frame=10, x=0.6, confidence=0.8),
            candidate(frame=10, x=0.1, confidence=0.9),
            candidate(frame=20, x=0.3, confidence=0.95),
        ]))
        self.assertEqual(preview["status"], "preview_ready")
        self.assertFalse(preview["detection_executed"])
        self.assertFalse(preview["identification_performed"])
        self.assertFalse(preview["cross_frame_linking"])
        # Ordre spatial dans la frame ; indice anonyme repart par frame.
        self.assertEqual(
            [(d["frame"], d["anonymous_index"]) for d in preview["detections"]],
            [(10, 0), (10, 1), (20, 0)])
        self.assertEqual(preview["stats"]["kept"], 3)
        self.assertEqual(preview["stats"]["frames_with_faces"], 2)
        plan = contract.build_apply_plan(apply_request(preview["preview_id"]))
        self.assertEqual(plan["status"], "plan_only_no_detection")
        self.assertFalse(plan["detection_executed"])
        self.assertFalse(plan["embeddings_stored"])
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertEqual(plan["detections"], preview["detections"])
        self.assertEqual(contract.pending_previews, 0)

    def test_filters_and_nms_counted_not_silent(self):
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(confidence=0.9),
            candidate(x=0.11, confidence=0.85),      # doublon IoU élevé
            candidate(x=0.6, confidence=0.6),        # sous le seuil
            candidate(x=0.6, y=0.7, width=0.04, confidence=0.95),  # trop petit
        ]))
        stats = preview["stats"]
        self.assertEqual((stats["candidates"], stats["kept"]), (4, 1))
        self.assertEqual(stats["suppressed_duplicates"], 1)
        self.assertEqual(stats["filtered_low_confidence"], 1)
        self.assertEqual(stats["filtered_too_small"], 1)
        self.assertIn("duplicates_suppressed", preview["warnings"])
        # La boîte gardée est la plus confiante du doublon.
        self.assertEqual(preview["detections"][0]["confidence"], 0.9)

    def test_nms_iou_equal_threshold_kept_and_other_frame_untouched(self):
        # Deux boîtes identiques sur deux frames : aucun doublon inter-frame.
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(frame=10), candidate(frame=11)]))
        self.assertEqual(preview["stats"]["kept"], 2)
        self.assertEqual(preview["stats"]["suppressed_duplicates"], 0)

    def test_iou_exactly_at_threshold_and_boundary_values_kept(self):
        # IoU = 0,2/0,4 = 0,5 = seuil : suppression seulement si strict >.
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(x=0.0, width=0.3, confidence=0.9),
            candidate(x=0.1, width=0.3, confidence=0.85),
            # Confiance et taille exactement aux seuils : retenue.
            candidate(frame=11, x=0.5, width=0.05, height=0.05,
                      confidence=0.7),
        ]))
        self.assertEqual(preview["stats"]["kept"], 3)
        self.assertEqual(preview["stats"]["suppressed_duplicates"], 0)

    def test_too_many_faces_total_and_deep_nesting_refused(self):
        candidates = [candidate(frame=i, x=0.1) for i in range(101)]
        candidates += [candidate(frame=i, x=0.5) for i in range(101)]
        candidates += [candidate(frame=i, x=0.1, y=0.6) for i in range(60)]
        self.assertRefused("too_many_faces_total",
                           FaceDetectContract().create_preview,
                           preview_request(candidates))
        nested = current = []
        for _ in range(100):
            child = []
            current.append(child)
            current = child
        self.assertRefused("request_invalid",
                           FaceDetectContract().create_preview,
                           preview_request(nested))

    def test_apply_gate_uses_raw_area_not_rounded(self):
        # Aire brute 0,8000002 > 0,80 mais arrondie 0,8 : gate refuse.
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(x=0.0, y=0.0, width=0.999999, height=0.800001)]))
        self.assertEqual(preview["stats"]["max_box_area"], 0.8)
        self.assertRefused("apply_box_covers_frame",
                           contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_deterministic(self):
        results = []
        for _ in range(2):
            contract = FaceDetectContract()
            preview = contract.create_preview(preview_request([
                candidate(x=0.5, confidence=0.8),
                candidate(x=0.1, confidence=0.8)]))
            results.append(preview["detections"])
        self.assertEqual(results[0], results[1])

    def test_payload_bounded_at_max_candidates(self):
        # 512 candidats, exactement 256 retenues (plafond) : pire payload.
        candidates = [candidate(frame=i % 101, x=(i % 10) * 0.09,
                                y=(i // 10 % 10) * 0.09,
                                width=0.08, height=0.08,
                                confidence=0.9 if i < 256 else 0.6)
                      for i in range(MAX_CANDIDATES)]
        request = preview_request(candidates)
        request["params"]["max_faces_per_frame"] = 32
        request["params"]["min_box_size"] = 0.01
        preview = FaceDetectContract().create_preview(request)
        payload = len(json.dumps(preview).encode())
        self.assertLess(payload, 65536)

    # --- aucune identification ---------------------------------------
    def test_identity_keys_refused_anywhere(self):
        for poison in (
                {"name": "X"}, {"person_id": 1}, {"embedding": [0.1]},
                {"landmarks": []}, {"age": 30}, {"gender": "f"},
                {"emotion": "happy"}, {"track_id": 7}):
            bad = candidate()
            bad.update(poison)
            self.assertRefused("identification_forbidden",
                               FaceDetectContract().create_preview,
                               preview_request([bad]))
        request = preview_request()
        request["consent"]["identity"] = "x"
        self.assertRefused("identification_forbidden",
                           FaceDetectContract().create_preview, request)

    def test_identification_consent_and_purpose_refused(self):
        for consent, code in (
                ({"granted": True, "purpose": "recognition",
                  "scope": "boxes_only", "identification_allowed": False,
                  "retention": "none"}, "identification_forbidden"),
                ({"granted": True, "purpose": "privacy_blur",
                  "scope": "boxes_only", "identification_allowed": True,
                  "retention": "none"}, "identification_forbidden"),
                ({"granted": False, "purpose": "privacy_blur",
                  "scope": "boxes_only", "identification_allowed": False,
                  "retention": "none"}, "consent_required"),
                ({"granted": 1, "purpose": "privacy_blur",
                  "scope": "boxes_only", "identification_allowed": False,
                  "retention": "none"}, "consent_required"),
                ({"granted": True, "purpose": "marketing",
                  "scope": "boxes_only", "identification_allowed": False,
                  "retention": "none"}, "consent_invalid"),
                ({"granted": True, "purpose": "privacy_blur",
                  "scope": "full", "identification_allowed": False,
                  "retention": "none"}, "consent_invalid"),
                ({"granted": True, "purpose": "privacy_blur",
                  "scope": "boxes_only", "identification_allowed": False,
                  "retention": "30d"}, "consent_invalid")):
            self.assertRefused(code, FaceDetectContract().create_preview,
                               preview_request(consent=consent))

    def test_no_real_model_origin(self):
        self.assertRefused("model_not_allowed",
                           FaceDetectContract().create_preview,
                           preview_request(candidates_origin="mediapipe"))

    # --- boîtes et candidats bornés -----------------------------------
    def test_box_out_of_bounds_no_clipping(self):
        for bad in (candidate(x=0.9, width=0.2), candidate(y=-0.1),
                    candidate(width=0.0), candidate(height=1.5),
                    candidate(x=1.0, width=0.1)):
            self.assertRefused("box_out_of_bounds",
                               FaceDetectContract().create_preview,
                               preview_request([bad]))

    def test_candidate_invalid_values(self):
        self.assertRefused("candidate_frame_out_of_range",
                           FaceDetectContract().create_preview,
                           preview_request([candidate(frame=101)]))
        self.assertRefused("candidate_invalid",
                           FaceDetectContract().create_preview,
                           preview_request([candidate(confidence=1.2)]))
        self.assertRefused("candidate_invalid",
                           FaceDetectContract().create_preview,
                           preview_request([candidate(frame=True)]))
        self.assertRefused("nan_or_inf",
                           FaceDetectContract().create_preview,
                           preview_request([candidate(confidence=math.nan)]))
        self.assertRefused("nan_or_inf",
                           FaceDetectContract().create_preview,
                           preview_request([candidate(x=math.inf)]))
        bad = candidate()
        bad["extra"] = 1
        self.assertRefused("unknown_keys",
                           FaceDetectContract().create_preview,
                           preview_request([bad]))
        self.assertRefused("too_many_candidates",
                           FaceDetectContract().create_preview,
                           preview_request([candidate()] * (MAX_CANDIDATES + 1)))

    def test_too_many_faces_refused_not_truncated(self):
        candidates = [candidate(x=i * 0.15, width=0.1) for i in range(5)]
        self.assertRefused("too_many_faces",
                           FaceDetectContract().create_preview,
                           preview_request(candidates))

    # --- schéma / params / source -------------------------------------
    def test_closed_schema_and_bounds(self):
        request = preview_request()
        request["model"] = "whatever"
        self.assertRefused("unknown_keys",
                           FaceDetectContract().create_preview, request)
        request = preview_request()
        del request["consent"]
        self.assertRefused("missing_keys",
                           FaceDetectContract().create_preview, request)
        self.assertRefused("schema_invalid",
                           FaceDetectContract().create_preview,
                           preview_request(schema="yourcut.face-detect/2"))
        self.assertRefused("asset_id_invalid",
                           FaceDetectContract().create_preview,
                           preview_request(asset_id="/tmp/clip.mp4"))
        self.assertRefused("frame_range_invalid",
                           FaceDetectContract().create_preview,
                           preview_request(frame_start=50, frame_end=10))
        for params in (
                {"min_confidence": 0.4, "max_faces_per_frame": 4,
                 "min_box_size": 0.05, "iou_threshold": 0.5},
                {"min_confidence": 0.7, "max_faces_per_frame": 0,
                 "min_box_size": 0.05, "iou_threshold": 0.5},
                {"min_confidence": 0.7, "max_faces_per_frame": True,
                 "min_box_size": 0.05, "iou_threshold": 0.5},
                {"min_confidence": 0.7, "max_faces_per_frame": 4,
                 "min_box_size": 0.001, "iou_threshold": 0.5},
                {"min_confidence": 0.7, "max_faces_per_frame": 4,
                 "min_box_size": 0.05, "iou_threshold": 0.95}):
            code = ("params_invalid" if params["max_faces_per_frame"] is True
                    else "params_out_of_bounds")
            self.assertRefused(code, FaceDetectContract().create_preview,
                               preview_request(params=params))

    # --- aperçu obligatoire, usage unique ------------------------------
    def test_apply_without_preview_refused(self):
        contract = FaceDetectContract()
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(""))
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request("fdp-9999-unknown"))
        other = FaceDetectContract()
        preview = other.create_preview(preview_request())
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_not_reviewed_does_not_consume_then_replay_refused(self):
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request())
        self.assertRefused("preview_not_reviewed", contract.build_apply_plan,
                           apply_request(preview["preview_id"],
                                         preview_reviewed=False))
        self.assertEqual(contract.pending_previews, 1)
        contract.build_apply_plan(apply_request(preview["preview_id"]))
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_mismatch_consumes_preview(self):
        for mutate in (
                lambda r: r["params"].update(min_confidence=0.8),
                lambda r: r.update(asset_id="clip-002"),
                lambda r: r["consent"].update(purpose="reframe")):
            contract = FaceDetectContract()
            preview = contract.create_preview(preview_request())
            request = apply_request(preview["preview_id"])
            mutate(request)
            self.assertRefused("preview_mismatch",
                               contract.build_apply_plan, request)
            self.assertEqual(contract.pending_previews, 0)

    def test_failed_preview_not_registered_and_store_full(self):
        contract = FaceDetectContract()
        self.assertRefused("box_out_of_bounds", contract.create_preview,
                           preview_request([candidate(x=0.95, width=0.2)]))
        self.assertEqual(contract.pending_previews, 0)
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(preview_request())
        self.assertRefused("preview_store_full", contract.create_preview,
                           preview_request())

    # --- gates d'application -------------------------------------------
    def test_apply_no_faces_gate(self):
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([]))
        self.assertIn("no_faces_detected", preview["warnings"])
        self.assertRefused("apply_no_faces", contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_apply_box_covers_frame_gate(self):
        contract = FaceDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(x=0.0, y=0.0, width=0.95, height=0.95)]))
        self.assertIn("large_box_present", preview["warnings"])
        self.assertRefused("apply_box_covers_frame",
                           contract.build_apply_plan,
                           apply_request(preview["preview_id"]))

    def test_preview_is_deep_copied_from_caller_mutation(self):
        contract = FaceDetectContract()
        request = preview_request()
        preview = contract.create_preview(request)
        request["candidates"][0]["box"]["x"] = 0.99
        preview["detections"][0]["box"]["x"] = 0.99
        plan = contract.build_apply_plan(apply_request(preview["preview_id"]))
        self.assertEqual(plan["detections"][0]["box"]["x"], 0.1)


if __name__ == "__main__":
    unittest.main()
