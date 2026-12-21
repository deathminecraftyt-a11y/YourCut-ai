"""Tests du contrat simulé de détection de logos (logique pure)."""

import copy
import json
import math
import unittest

from yourcut.catalogue.logo_detect_sim.contract import (
    MAX_PENDING_PREVIEWS,
    SCHEMA,
    LogoDetectContract,
    LogoDetectContractError,
)


def _candidate(frame=10, label="mon-logo", x=0.8, y=0.05, w=0.15, h=0.1,
               confidence=0.9):
    return {"frame": frame, "label": label,
            "box": {"x": x, "y": y, "width": w, "height": h},
            "confidence": confidence}


def _preview_request(candidates=None, **overrides):
    request = {
        "schema": SCHEMA, "asset_id": "clip-1",
        "frame_start": 0, "frame_end": 100,
        "declared_labels": ["mon-logo", "watermark"],
        "params": {"min_confidence": 0.7, "max_logos_per_frame": 4,
                   "min_box_size": 0.01, "iou_threshold": 0.5},
        "consent": {"granted": True, "purpose": "blur",
                    "scope": "boxes_only", "rights_basis": "privacy_blur",
                    "retention": "none"},
        "candidates_origin": "simulated",
        "candidates": [_candidate()] if candidates is None else candidates,
    }
    request.update(overrides)
    return request


def _apply_request(preview, request=None):
    request = _preview_request() if request is None else request
    return {"schema": SCHEMA, "preview_id": preview["preview_id"],
            "preview_reviewed": True, "asset_id": request["asset_id"],
            "frame_start": request["frame_start"],
            "frame_end": request["frame_end"],
            "declared_labels": copy.deepcopy(request["declared_labels"]),
            "params": copy.deepcopy(request["params"]),
            "consent": copy.deepcopy(request["consent"])}


class LogoDetectContractTests(unittest.TestCase):
    def assertRefused(self, code, fn, *args):
        with self.assertRaises(LogoDetectContractError) as caught:
            fn(*args)
        self.assertEqual(caught.exception.code, code)

    def test_preview_then_plan_boxes_only(self):
        contract = LogoDetectContract()
        preview = contract.create_preview(_preview_request())
        self.assertEqual(preview["status"], "preview_ready")
        self.assertFalse(preview["detection_executed"])
        self.assertFalse(preview["logo_assets_stored"])
        self.assertEqual(preview["detections"], [{
            "frame": 10, "label": "mon-logo",
            "box": {"x": 0.8, "y": 0.05, "width": 0.15, "height": 0.1},
            "confidence": 0.9}])
        self.assertEqual(preview["stats"]["kept_by_label"],
                         {"mon-logo": 1})
        plan = contract.build_apply_plan(_apply_request(preview))
        self.assertEqual(plan["status"], "plan_only_no_detection")
        self.assertTrue(plan["requires_human_approval"])
        self.assertTrue(plan["requires_separate_engine"])
        self.assertEqual(contract.pending_previews, 0)

    def test_filters_and_nms_counted(self):
        candidates = [
            _candidate(confidence=0.95),
            _candidate(x=0.81, confidence=0.9),          # doublon IoU
            _candidate(frame=11, confidence=0.6),        # sous seuil
            _candidate(frame=12, w=0.005, h=0.005),      # trop petit
            _candidate(frame=13, label="watermark", x=0.02),
        ]
        preview = LogoDetectContract().create_preview(
            _preview_request(candidates))
        stats = preview["stats"]
        self.assertEqual((stats["kept"], stats["suppressed_duplicates"],
                          stats["filtered_low_confidence"],
                          stats["filtered_too_small"]), (2, 1, 1, 1))
        self.assertEqual(stats["kept_by_label"],
                         {"mon-logo": 1, "watermark": 1})
        for warning in ("duplicates_suppressed",
                        "low_confidence_filtered", "small_boxes_filtered"):
            self.assertIn(warning, preview["warnings"])

    def test_overlapping_different_labels_not_suppressed(self):
        candidates = [_candidate(), _candidate(label="watermark")]
        preview = LogoDetectContract().create_preview(
            _preview_request(candidates))
        self.assertEqual(preview["stats"]["kept"], 2)
        self.assertEqual(preview["stats"]["suppressed_duplicates"], 0)

    def test_iou_exactly_at_threshold_and_threshold_values_kept(self):
        # Boîtes [0,.75] et [.25,1] en x, même y/h : IoU = 0.5 exact.
        candidates = [
            _candidate(x=0.0, w=0.75, h=0.2, confidence=0.7),
            _candidate(x=0.25, w=0.75, h=0.2, confidence=0.7),
        ]
        preview = LogoDetectContract().create_preview(
            _preview_request(candidates))
        self.assertEqual(preview["stats"]["kept"], 2)

    def test_deterministic_regardless_of_input_order(self):
        candidates = [_candidate(frame=20, x=0.1),
                      _candidate(frame=10, label="watermark", x=0.02),
                      _candidate(frame=10, x=0.8)]
        first = LogoDetectContract().create_preview(
            _preview_request(candidates))
        second = LogoDetectContract().create_preview(
            _preview_request(list(reversed(candidates))))
        self.assertEqual(first["detections"], second["detections"])

    def test_label_not_declared_refused_in_block(self):
        self.assertRefused(
            "label_not_declared", LogoDetectContract().create_preview,
            _preview_request([_candidate(label="marque-tierce")]))

    def test_declared_labels_validation(self):
        for labels in ([], ["a"] * 2, ["Majuscule"], ["a b"],
                       [f"l{i}" for i in range(17)], "mon-logo",
                       [42], ["-bad"]):
            with self.subTest(labels=labels):
                self.assertRefused(
                    "labels_invalid",
                    LogoDetectContract().create_preview,
                    _preview_request(declared_labels=labels))

    def test_forbidden_asset_keys_everywhere(self):
        for key in ("embedding", "template", "logo_asset", "image_url",
                    "trademark_owner", "feature_vector"):
            request = _preview_request()
            request["candidates"][0][key] = "x"
            with self.subTest(key=key):
                self.assertRefused(
                    "logo_asset_forbidden",
                    LogoDetectContract().create_preview, request)
        request = _preview_request()
        request["consent"]["template"] = "x"
        self.assertRefused("logo_asset_forbidden",
                           LogoDetectContract().create_preview, request)

    def test_consent_and_rights_fail_closed(self):
        variants = [
            ({"granted": False}, "consent_required"),
            ({"granted": 1}, "consent_required"),
            ({"purpose": "identify_brands"}, "consent_invalid"),
            ({"scope": "full"}, "consent_invalid"),
            ({"rights_basis": "unknown"}, "rights_invalid"),
            ({"purpose": "replace_own"}, "rights_invalid"),
            ({"retention": "forever"}, "consent_invalid"),
        ]
        for patch, code in variants:
            request = _preview_request()
            request["consent"].update(patch)
            with self.subTest(patch=patch):
                self.assertRefused(code,
                                   LogoDetectContract().create_preview,
                                   request)
        # replace_own avec droits propres : accepté.
        request = _preview_request()
        request["consent"].update(purpose="replace_own",
                                  rights_basis="own_logo")
        self.assertEqual(
            LogoDetectContract().create_preview(request)["status"],
            "preview_ready")

    def test_model_origin_refused(self):
        for origin in ("yolo", "real_model", None):
            with self.subTest(origin=origin):
                self.assertRefused(
                    "model_not_allowed",
                    LogoDetectContract().create_preview,
                    _preview_request(candidates_origin=origin))

    def test_box_out_of_bounds_no_clipping(self):
        for patch in ({"x": 0.95, "w": 0.15}, {"y": -0.01},
                      {"w": 0.0}, {"h": 1.1}):
            with self.subTest(patch=patch):
                self.assertRefused(
                    "box_out_of_bounds",
                    LogoDetectContract().create_preview,
                    _preview_request([_candidate(**patch)]))

    def test_invalid_candidates(self):
        cases = [
            ([_candidate(frame=101)], "candidate_frame_out_of_range"),
            ([_candidate(confidence=1.1)], "candidate_invalid"),
            ([_candidate(confidence=True)], "candidate_invalid"),
            ([_candidate(confidence=math.nan)], "nan_or_inf"),
            ([_candidate(confidence=math.inf)], "nan_or_inf"),
            ([dict(_candidate(), extra=1)], "unknown_keys"),
            ([_candidate()] * 513, "too_many_candidates"),
        ]
        for candidates, code in cases:
            with self.subTest(code=code):
                self.assertRefused(
                    code, LogoDetectContract().create_preview,
                    _preview_request(candidates))

    def test_too_many_per_frame_and_total_no_truncation(self):
        candidates = [_candidate(x=i * 0.2, w=0.1) for i in range(5)]
        self.assertRefused("too_many_logos",
                           LogoDetectContract().create_preview,
                           _preview_request(candidates))
        many = [_candidate(frame=f, x=0.0, w=0.1)
                for f in range(100)]
        many += [_candidate(frame=f, label="watermark", x=0.2, w=0.1)
                 for f in range(100)]
        many += [_candidate(frame=f, x=0.4, w=0.1) for f in range(57)]
        request = _preview_request(many)
        request["params"]["max_logos_per_frame"] = 32
        self.assertRefused("too_many_logos_total",
                           LogoDetectContract().create_preview, request)

    def test_payload_bounded_at_ceiling(self):
        candidates = []
        for frame in range(64):
            for slot in range(4):
                candidates.append(_candidate(
                    frame=frame, x=slot * 0.25, y=0.0, w=0.2, h=0.2))
        preview = LogoDetectContract().create_preview(
            _preview_request(candidates))
        self.assertEqual(preview["stats"]["kept"], 256)
        size = len(json.dumps(preview).encode())
        self.assertLess(size, 65536)

    def test_schema_params_source_closed(self):
        cases = []
        request = _preview_request(); request["schema"] = "x"
        cases.append((request, "schema_invalid"))
        request = _preview_request(); request["extra"] = 1
        cases.append((request, "unknown_keys"))
        request = _preview_request(); del request["params"]
        cases.append((request, "missing_keys"))
        request = _preview_request()
        request["params"]["min_confidence"] = 0.49
        cases.append((request, "params_out_of_bounds"))
        request = _preview_request()
        request["params"]["max_logos_per_frame"] = 0
        cases.append((request, "params_out_of_bounds"))
        request = _preview_request()
        request["params"]["min_box_size"] = 0.004
        cases.append((request, "params_out_of_bounds"))
        cases.append((_preview_request(asset_id="../etc"),
                      "asset_id_invalid"))
        cases.append((_preview_request(frame_end=-1),
                      "frame_range_invalid"))
        cases.append((_preview_request(frame_start=50, frame_end=40),
                      "frame_range_invalid"))
        for request, code in cases:
            with self.subTest(code=code):
                self.assertRefused(code,
                                   LogoDetectContract().create_preview,
                                   request)

    def test_preview_mandatory_single_use_and_mismatch_consumes(self):
        contract = LogoDetectContract()
        self.assertRefused("preview_required", contract.build_apply_plan,
                           {"preview_id": "ldp-9999-x",
                            "preview_reviewed": True})
        preview = contract.create_preview(_preview_request())
        apply_req = _apply_request(preview)
        apply_req["preview_reviewed"] = False
        self.assertRefused("preview_not_reviewed",
                           contract.build_apply_plan, apply_req)
        self.assertEqual(contract.pending_previews, 1)  # non consommé
        apply_req["preview_reviewed"] = True
        apply_req["declared_labels"] = ["autre"]
        self.assertRefused("preview_mismatch",
                           contract.build_apply_plan, apply_req)
        self.assertEqual(contract.pending_previews, 0)  # consommé
        self.assertRefused("preview_required", contract.build_apply_plan,
                           _apply_request(preview))  # rejeu

    def test_preview_from_other_instance_refused(self):
        preview = LogoDetectContract().create_preview(_preview_request())
        self.assertRefused("preview_required",
                           LogoDetectContract().build_apply_plan,
                           _apply_request(preview))

    def test_apply_gates_no_logos_and_box_covers_frame(self):
        contract = LogoDetectContract()
        request = _preview_request([_candidate(confidence=0.6)])
        preview = contract.create_preview(request)
        self.assertIn("no_logos_detected", preview["warnings"])
        self.assertRefused("apply_no_logos", contract.build_apply_plan,
                           _apply_request(preview, request))
        # Aire brute 0.8000002 arrondie à 0.8 : le gate voit le brut.
        request = _preview_request(
            [_candidate(x=0.0, y=0.0, w=0.9000002, h=0.888889)])
        preview = contract.create_preview(request)
        self.assertEqual(preview["stats"]["max_box_area"], 0.8)
        self.assertRefused("apply_box_covers_frame",
                           contract.build_apply_plan,
                           _apply_request(preview, request))

    def test_failed_preview_not_registered_and_store_full(self):
        contract = LogoDetectContract()
        self.assertRefused("label_not_declared", contract.create_preview,
                           _preview_request(
                               [_candidate(label="inconnu")]))
        self.assertEqual(contract.pending_previews, 0)
        for _ in range(MAX_PENDING_PREVIEWS):
            contract.create_preview(_preview_request())
        self.assertRefused("preview_store_full", contract.create_preview,
                           _preview_request())

    def test_defensive_copy_against_caller_mutation(self):
        contract = LogoDetectContract()
        request = _preview_request()
        preview = contract.create_preview(request)
        request["candidates"][0]["box"]["x"] = 0.0
        preview["detections"][0]["box"]["x"] = 0.0
        preview["stats"]["kept_by_label"]["mon-logo"] = 99
        plan = contract.build_apply_plan(_apply_request(preview))
        self.assertEqual(plan["detections"][0]["box"]["x"], 0.8)
        self.assertEqual(
            plan["preview_stats"]["kept_by_label"]["mon-logo"], 1)

    def test_deep_nesting_refused(self):
        nested = current = {}
        for _ in range(40):
            current["a"] = {}
            current = current["a"]
        request = _preview_request()
        request["candidates"] = [nested]
        self.assertRefused("request_invalid",
                           LogoDetectContract().create_preview, request)


if __name__ == "__main__":
    unittest.main()
