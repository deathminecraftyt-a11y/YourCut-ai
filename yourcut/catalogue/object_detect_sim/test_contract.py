"""Tests unittest du prototype pur object_detect_sim (logique pure)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.object_detect_sim import (
    CLASSES,
    MAX_CANDIDATES,
    MAX_PENDING_PREVIEWS,
    ObjectDetectContract,
    ObjectDetectContractError,
)


def candidate(frame=10, label="vehicle", x=0.1, y=0.2, w=0.3, h=0.4,
              confidence=0.9):
    return {"frame": frame, "label": label,
            "box": {"x": x, "y": y, "width": w, "height": h},
            "confidence": confidence}


def preview_request(candidates=None, **overrides):
    request = {
        "schema": "yourcut.object-detect/1",
        "asset_id": "clip-001",
        "frame_start": 0,
        "frame_end": 100,
        "params": {"min_confidence": 0.7, "max_objects_per_frame": 8,
                   "min_box_size": 0.02, "iou_threshold": 0.5,
                   "allowed_classes": ["vehicle", "person", "animal"]},
        "authorization": {"granted": True, "purpose": "search_index",
                          "scope": "boxes_and_classes_only",
                          "identification_allowed": False,
                          "retention": "none"},
        "candidates_origin": "simulated",
        "candidates": [candidate()] if candidates is None else candidates,
    }
    request.update(overrides)
    return request


def apply_request(preview, request=None, **overrides):
    base = request or preview_request()
    apply_req = {
        "schema": "yourcut.object-detect/1",
        "preview_id": preview["preview_id"],
        "preview_reviewed": True,
        "asset_id": base["asset_id"],
        "frame_start": base["frame_start"],
        "frame_end": base["frame_end"],
        "params": copy.deepcopy(base["params"]),
        "authorization": copy.deepcopy(base["authorization"]),
    }
    apply_req.update(overrides)
    return apply_req


class ObjectDetectContractTests(unittest.TestCase):
    def assertRefused(self, code, fn, *args):
        with self.assertRaises(ObjectDetectContractError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, code)

    # --- chemin nominal -------------------------------------------------
    def test_preview_then_plan(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request())
        self.assertEqual(preview["status"], "preview_ready")
        self.assertTrue(preview["simulated"])
        self.assertFalse(preview["detection_executed"])
        self.assertFalse(preview["identification_performed"])
        self.assertFalse(preview["cross_frame_linking"])
        self.assertEqual(preview["stats"]["kept"], 1)
        self.assertEqual(preview["stats"]["kept_by_class"], {"vehicle": 1})
        det = preview["detections"][0]
        self.assertEqual((det["frame"], det["local_index"], det["label"]),
                         (10, 0, "vehicle"))
        # allowed_classes normalisé dans l'ordre de CLASSES
        self.assertEqual(preview["params"]["allowed_classes"],
                         ["person", "vehicle", "animal"])
        plan = contract.build_apply_plan(apply_request(preview))
        self.assertEqual(plan["status"], "plan_only_no_detection")
        self.assertFalse(plan["detection_executed"])
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertEqual(contract.pending_previews, 0)

    def test_classes_closed_set(self):
        self.assertEqual(len(CLASSES), 10)
        self.assertEqual(len(set(CLASSES)), 10)

    def test_unknown_label_refused_not_filtered(self):
        contract = ObjectDetectContract()
        self.assertRefused(
            "class_unknown", contract.create_preview,
            preview_request([candidate(label="spaceship")]))
        self.assertRefused(
            "class_unknown", contract.create_preview,
            preview_request([candidate(label="Vehicle")]))  # casse stricte
        self.assertRefused(
            "class_unknown", contract.create_preview,
            preview_request([candidate(label="")]))
        self.assertEqual(contract.pending_previews, 0)

    def test_known_but_not_allowed_class_filtered_with_counter(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request(
            [candidate(label="food"), candidate()]))
        self.assertEqual(preview["stats"]["kept"], 1)
        self.assertEqual(preview["stats"]["filtered_class_not_allowed"], 1)
        self.assertIn("class_not_allowed_filtered", preview["warnings"])

    def test_allowed_classes_validation(self):
        contract = ObjectDetectContract()
        for bad, code in (([], "params_invalid"),
                          (["vehicle", "vehicle"], "params_invalid"),
                          (["spaceship"], "class_unknown"),
                          ("vehicle", "params_invalid"),
                          ([1], "class_unknown")):
            req = preview_request()
            req["params"]["allowed_classes"] = bad
            self.assertRefused(code, contract.create_preview, req)

    def test_allowed_classes_order_insensitive_for_apply(self):
        contract = ObjectDetectContract()
        req = preview_request()
        preview = contract.create_preview(req)
        apply_req = apply_request(preview, req)
        apply_req["params"]["allowed_classes"] = ["animal", "person",
                                                  "vehicle"]
        plan = contract.build_apply_plan(apply_req)
        self.assertEqual(plan["status"], "plan_only_no_detection")

    # --- boîtes bornées ---------------------------------------------------
    def test_box_out_of_bounds_refused_no_clipping(self):
        contract = ObjectDetectContract()
        for kwargs in ({"x": -0.1}, {"y": 1.1}, {"w": 0}, {"h": -0.2},
                       {"x": 0.8, "w": 0.3}, {"y": 0.9, "h": 0.2}):
            self.assertRefused(
                "box_out_of_bounds", contract.create_preview,
                preview_request([candidate(**kwargs)]))

    def test_box_exact_frame_edge_accepted(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request(
            [candidate(x=0.7, y=0.6, w=0.3, h=0.4)]))
        self.assertEqual(preview["stats"]["kept"], 1)

    def test_nan_inf_bool_string_refused(self):
        contract = ObjectDetectContract()
        for bad in (math.nan, math.inf, -math.inf):
            self.assertRefused("nan_or_inf", contract.create_preview,
                               preview_request([candidate(x=bad)]))
        self.assertRefused("box_invalid", contract.create_preview,
                           preview_request([candidate(x=True)]))
        self.assertRefused("candidate_invalid", contract.create_preview,
                           preview_request([candidate(confidence="0.9")]))
        req = preview_request()
        req["params"]["min_confidence"] = math.nan
        self.assertRefused("nan_or_inf", contract.create_preview, req)

    def test_confidence_and_size_filters(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(confidence=0.69),
            candidate(x=0.5, w=0.01),
            candidate(x=0.5, y=0.7, w=0.2, h=0.2),
        ]))
        self.assertEqual(preview["stats"]["filtered_low_confidence"], 1)
        self.assertEqual(preview["stats"]["filtered_too_small"], 1)
        self.assertEqual(preview["stats"]["kept"], 1)

    def test_nms_same_class_only(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(confidence=0.95),
            candidate(x=0.11, confidence=0.9),               # doublon vehicle
            candidate(label="person", x=0.11, confidence=0.85),  # autre classe
        ]))
        self.assertEqual(preview["stats"]["suppressed_duplicates"], 1)
        self.assertEqual(preview["stats"]["kept"], 2)
        self.assertEqual(preview["stats"]["kept_by_class"],
                         {"person": 1, "vehicle": 1})
        # la plus confiante de la classe survit
        vehicle = [d for d in preview["detections"]
                   if d["label"] == "vehicle"][0]
        self.assertEqual(vehicle["confidence"], 0.95)

    def test_local_index_resets_per_frame_no_linking(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request([
            candidate(frame=10), candidate(frame=11)]))
        self.assertEqual([d["local_index"] for d in preview["detections"]],
                         [0, 0])

    def test_too_many_per_frame_refused_no_truncation(self):
        contract = ObjectDetectContract()
        req = preview_request([
            candidate(x=i * 0.12, w=0.1, h=0.1) for i in range(3)])
        req["params"]["max_objects_per_frame"] = 2
        self.assertRefused("too_many_objects", contract.create_preview, req)

    def test_too_many_candidates_refused(self):
        contract = ObjectDetectContract()
        req = preview_request([candidate() for _ in range(MAX_CANDIDATES + 1)])
        self.assertRefused("too_many_candidates",
                           contract.create_preview, req)

    def test_too_many_kept_total_refused(self):
        contract = ObjectDetectContract()
        cands = [candidate(frame=f) for f in range(257)]
        req = preview_request(cands, frame_end=1000)
        self.assertRefused("too_many_objects_total",
                           contract.create_preview, req)

    def test_candidate_frame_out_of_range(self):
        contract = ObjectDetectContract()
        self.assertRefused(
            "candidate_frame_out_of_range", contract.create_preview,
            preview_request([candidate(frame=101)]))
        self.assertRefused(
            "candidate_invalid", contract.create_preview,
            preview_request([candidate(frame=True)]))

    # --- autorisation / identification / modèle --------------------------
    def test_authorization_fail_closed(self):
        contract = ObjectDetectContract()
        cases = [
            ({"granted": False}, "authorization_required"),
            ({"granted": 1}, "authorization_required"),
            ({"purpose": "surveillance"}, "identification_forbidden"),
            ({"purpose": "identify"}, "identification_forbidden"),
            ({"purpose": "whatever"}, "authorization_invalid"),
            ({"scope": "everything"}, "authorization_invalid"),
            ({"identification_allowed": True}, "identification_forbidden"),
            ({"identification_allowed": 0}, "identification_forbidden"),
            ({"retention": "30d"}, "authorization_invalid"),
        ]
        for patch, code in cases:
            req = preview_request()
            req["authorization"].update(patch)
            self.assertRefused(code, contract.create_preview, req)

    def test_identity_and_model_keys_refused_anywhere(self):
        contract = ObjectDetectContract()
        req = preview_request()
        req["candidates"][0]["track_id"] = 7
        self.assertRefused("identification_forbidden",
                           contract.create_preview, req)
        req = preview_request()
        req["candidates"][0]["box"]["license_plate"] = "XX"
        self.assertRefused("identification_forbidden",
                           contract.create_preview, req)
        req = preview_request()
        req["model_path"] = "/tmp/yolo.onnx"
        self.assertRefused("model_not_allowed",
                           contract.create_preview, req)
        req = preview_request(candidates_origin="yolo")
        self.assertRefused("model_not_allowed",
                           contract.create_preview, req)

    def test_closed_schema_unknown_missing(self):
        contract = ObjectDetectContract()
        req = preview_request()
        req["extra"] = 1
        self.assertRefused("unknown_keys", contract.create_preview, req)
        req = preview_request()
        del req["params"]["iou_threshold"]
        self.assertRefused("missing_keys", contract.create_preview, req)
        self.assertRefused("schema_invalid", contract.create_preview,
                           preview_request(schema="yourcut.object-detect/2"))
        self.assertRefused("request_invalid", contract.create_preview, [])
        self.assertRefused("asset_id_invalid", contract.create_preview,
                           preview_request(asset_id="../etc/passwd"))
        # régression critic-loop : « $ » regex acceptait un \n final
        self.assertRefused("asset_id_invalid", contract.create_preview,
                           preview_request(asset_id="clip-001\n"))
        # clés inconnues de types mixtes : refus contractuel, pas TypeError
        req = preview_request()
        req[1] = "x"
        req["extra"] = 1
        self.assertRefused("unknown_keys", contract.create_preview, req)
        self.assertRefused("frame_range_invalid", contract.create_preview,
                           preview_request(frame_start=50, frame_end=10))

    def test_params_bounds_no_defaults(self):
        contract = ObjectDetectContract()
        for name, bad in (("min_confidence", 0.49),
                          ("min_confidence", 1.0),
                          ("min_box_size", 0.001),
                          ("iou_threshold", 0.95),
                          ("max_objects_per_frame", 0),
                          ("max_objects_per_frame", 65),
                          ("max_objects_per_frame", True)):
            req = preview_request()
            req["params"][name] = bad
            code = ("params_invalid" if isinstance(bad, bool)
                    else "params_out_of_bounds")
            self.assertRefused(code, contract.create_preview, req)

    # --- aperçu obligatoire, usage unique --------------------------------
    def test_apply_without_preview_refused(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request())
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request({"preview_id": "odp-9999-x"}))
        other = ObjectDetectContract()
        self.assertRefused("preview_required", other.build_apply_plan,
                           apply_request(preview))

    def test_not_reviewed_does_not_consume_then_reviewed_works(self):
        contract = ObjectDetectContract()
        preview = contract.create_preview(preview_request())
        self.assertRefused(
            "preview_not_reviewed", contract.build_apply_plan,
            apply_request(preview, preview_reviewed=False))
        self.assertEqual(contract.pending_previews, 1)
        plan = contract.build_apply_plan(apply_request(preview))
        self.assertEqual(plan["status"], "plan_only_no_detection")
        # usage unique
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(preview))

    def test_mismatch_consumes_preview(self):
        contract = ObjectDetectContract()
        req = preview_request()
        preview = contract.create_preview(req)
        bad = apply_request(preview, req)
        bad["params"]["min_confidence"] = 0.8
        self.assertRefused("preview_mismatch",
                           contract.build_apply_plan, bad)
        self.assertEqual(contract.pending_previews, 0)
        self.assertRefused("preview_required", contract.build_apply_plan,
                           apply_request(preview, req))

    def test_apply_gates_no_objects_and_huge_box(self):
        contract = ObjectDetectContract()
        req = preview_request([])
        preview = contract.create_preview(req)
        self.assertIn("no_objects_detected", preview["warnings"])
        self.assertRefused("apply_no_objects", contract.build_apply_plan,
                           apply_request(preview, req))
        req = preview_request([candidate(x=0.0, y=0.0, w=0.99, h=0.99)])
        preview = contract.create_preview(req)
        self.assertIn("large_box_present", preview["warnings"])
        self.assertRefused("apply_box_covers_frame",
                           contract.build_apply_plan,
                           apply_request(preview, req))

    def test_preview_store_full_no_eviction(self):
        contract = ObjectDetectContract()
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(preview_request())
        self.assertRefused("preview_store_full", contract.create_preview,
                           preview_request())
        self.assertEqual(contract.pending_previews, MAX_PENDING_PREVIEWS)

    def test_returned_structures_are_copies(self):
        contract = ObjectDetectContract()
        req = preview_request()
        preview = contract.create_preview(req)
        preview["detections"][0]["box"]["x"] = 0.99
        preview["params"]["allowed_classes"].append("food")
        preview["stats"]["kept_by_class"]["vehicle"] = 99
        plan = contract.build_apply_plan(apply_request(preview, req))
        self.assertEqual(plan["detections"][0]["box"]["x"], 0.1)
        self.assertNotIn("food", plan["params"]["allowed_classes"])
        self.assertEqual(plan["preview_stats"]["kept_by_class"],
                         {"vehicle": 1})

    def test_preview_response_size_bounded_at_cap(self):
        contract = ObjectDetectContract()
        cands = []
        for frame in range(64):
            for i in range(4):
                cands.append(candidate(frame=frame, x=i * 0.25, y=0.1,
                                       w=0.2, h=0.2))
        req = preview_request(cands, frame_end=1000)
        preview = contract.create_preview(req)
        self.assertEqual(preview["stats"]["kept"], 256)
        size = len(json.dumps(preview).encode())
        self.assertLess(size, 65536, f"aperçu {size} octets")


if __name__ == "__main__":
    unittest.main()
