"""Tests du prototype pur « contrat analyse mouvement caméra IA »."""
import copy
import unittest

from yourcut.catalogue.camera_motion_sim.contract import (
    SCHEMA, ContractError, analyze_camera_motion, validate_request,
)


def seg(seg_id="s1", motion="pan", start=0, end=2000, direction="right",
        amplitude=(30, 1), speed=(20, 1), confidence=(9, 10)):
    return {"id": seg_id, "type": motion, "start_ms": start, "end_ms": end,
            "direction": direction,
            "amplitude": {"num": amplitude[0], "den": amplitude[1]},
            "speed": {"num": speed[0], "den": speed[1]},
            "confidence": {"num": confidence[0], "den": confidence[1]}}


def request(segments, duration=10000, **extra):
    req = {"schema": SCHEMA, "duration_ms": duration, "segments": segments}
    req.update(extra)
    return req


def nominal():
    return request([
        seg("pan-1", "pan", 0, 2000, "right", (30, 1), (20, 1), (9, 10)),
        seg("pan-2", "pan", 2000, 4000, "left", (10, 1), (10, 1), (4, 5)),
        seg("shake-1", "shake", 5000, 6000, "multi", (3, 2), (15, 1), (2, 5)),
        seg("zoom-1", "zoom", 6000, 10000, "in", (1, 2), (1, 4), (1, 1)),
    ])


def codes(req):
    return [e["code"] for e in validate_request(req)["errors"]]


class NominalExact(unittest.TestCase):
    def setUp(self):
        self.result = analyze_camera_motion(nominal())

    def test_proposal_only_never_applied(self):
        r = self.result
        self.assertTrue(r["proposal_only"])
        self.assertFalse(r["applied"])
        self.assertFalse(r["auto_correction"])
        self.assertFalse(r["proposal"]["applied"])
        self.assertEqual(r["proposal"]["kind"], "review_only")

    def test_coverage_and_gaps_exact(self):
        r = self.result
        self.assertEqual(r["covered_ms"], 9000)
        self.assertEqual(r["uncovered_ms"], 1000)
        self.assertEqual(r["coverage_ratio"], "9/10")
        self.assertEqual(r["gap_count"], 1)
        self.assertEqual(r["largest_gap_ms"], 1000)

    def test_duration_by_type(self):
        self.assertEqual(self.result["duration_by_type_ms"], {
            "pan": 4000, "tilt": 0, "roll": 0, "dolly": 0,
            "zoom": 4000, "shake": 1000})
        self.assertEqual(self.result["count_by_type"]["pan"], 2)

    def test_speed_max_median_per_type_exact(self):
        speed = self.result["speed_by_type"]
        self.assertEqual(speed["pan"]["max"], "20/1")
        self.assertEqual(speed["pan"]["median"], "15/1")  # (20+10)/2
        self.assertEqual(speed["shake"]["median"], "15/1")
        self.assertEqual(speed["zoom"]["max"], "1/4")
        self.assertIsNone(speed["tilt"]["max"])
        self.assertIsNone(speed["tilt"]["median"])
        self.assertEqual(speed["dolly"]["unit"], "m_per_s")

    def test_amplitude_gross_and_net(self):
        self.assertEqual(
            self.result["amplitude_gross_by_type"]["pan"], "40/1")
        self.assertEqual(
            self.result["amplitude_net_by_type"]["pan"], "20/1")  # 30-10
        self.assertEqual(
            self.result["amplitude_gross_by_type"]["shake"], "3/2")
        self.assertIsNone(self.result["amplitude_net_by_type"]["shake"])
        self.assertEqual(
            self.result["amplitude_net_by_type"]["zoom"], "1/2")

    def test_confidence_exact(self):
        conf = self.result["confidence"]
        self.assertEqual(conf["min"], "2/5")
        self.assertEqual(conf["median"], "17/20")  # (4/5 + 9/10)/2
        self.assertEqual(conf["low_count"], 1)
        self.assertEqual(conf["low_segment_ids"], ["shake-1"])
        self.assertFalse(conf["low_segment_ids_truncated"])

    def test_shake_above_threshold(self):
        shake = self.result["shake"]
        self.assertEqual(shake["threshold_speed"], "10/1")
        self.assertEqual(shake["above_count"], 1)
        self.assertEqual(shake["above_duration_ms"], 1000)
        self.assertEqual(shake["above_segment_ids"], ["shake-1"])

    def test_direction_change_and_rapid_reversal(self):
        changes = self.result["direction_changes"]
        self.assertEqual(changes["count"], 1)
        self.assertEqual(changes["items"][0]["from_segment_id"], "pan-1")
        self.assertEqual(changes["items"][0]["to_segment_id"], "pan-2")
        self.assertEqual(changes["items"][0]["gap_ms"], 0)
        warning_codes = [w["code"] for w in self.result["warnings"]]
        self.assertIn("rapid_direction_reversal", warning_codes)
        self.assertIn("low_confidence_segment", warning_codes)
        self.assertIn("shake_above_threshold", warning_codes)

    def test_verdict_and_actions(self):
        self.assertEqual(self.result["verdict"], "review_recommended")
        actions = [(a["action"], a["segment_id"])
                   for a in self.result["proposal"]["actions"]]
        self.assertEqual(actions, [
            ("review_direction_reversal", "pan-2"),
            ("confirm_segment_declaration", "shake-1"),
            ("review_shake_segment", "shake-1"),
        ])

    def test_segment_summaries_mean_speed(self):
        by_id = {s["id"]: s for s in self.result["segments"]}
        self.assertEqual(by_id["pan-1"]["mean_speed"], "15/1")
        self.assertEqual(by_id["zoom-1"]["mean_speed"], "1/8")
        self.assertIsNone(by_id["shake-1"]["mean_speed"])  # pic, pas trajet

    def test_idempotent_and_hash_stable(self):
        again = analyze_camera_motion(nominal())
        self.assertEqual(self.result, again)
        self.assertEqual(len(self.result["proposal_hash"]), 64)

    def test_non_mutation_and_output_isolation(self):
        req = nominal()
        snapshot = copy.deepcopy(req)
        first = analyze_camera_motion(req)
        self.assertEqual(req, snapshot)
        first["warnings"].append({"code": "x", "segment_id": None})
        first["segments"][0]["id"] = "mutated"
        second = analyze_camera_motion(req)
        self.assertEqual(req, snapshot)
        self.assertEqual(second["segments"][0]["id"], "pan-1")
        self.assertNotIn("x", [w["code"] for w in second["warnings"]])


class Verdicts(unittest.TestCase):
    def test_clean_no_review_flag(self):
        r = analyze_camera_motion(request(
            [seg("p", "pan", 0, 10000, "right", (20, 1), (5, 1), (1, 1))]))
        self.assertEqual(r["verdict"], "no_review_flag")
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["proposal"]["actions"],
                         [{"action": "no_action_proposed",
                           "segment_id": None}])
        self.assertEqual(r["coverage_ratio"], "1/1")
        self.assertEqual(r["gap_count"], 0)

    def test_excessive_by_speed_double_threshold(self):
        r = analyze_camera_motion(request([
            seg("p", "pan", 0, 9000, "right", (20, 1), (5, 1), (1, 1)),
            seg("sh", "shake", 9000, 10000, "multi", (2, 1), (20, 1),
                (1, 1))]))
        self.assertEqual(r["verdict"], "excessive_shake_review")

    def test_excessive_by_shake_duration_ratio(self):
        r = analyze_camera_motion(request([
            seg("sh", "shake", 0, 3000, "multi", (2, 1), (11, 1), (1, 1)),
            seg("p", "pan", 3000, 10000, "right", (20, 1), (5, 1), (1, 1))]))
        # 3000*4 >= 10000 couverts, vitesse < 2x seuil : ratio seul.
        self.assertEqual(r["verdict"], "excessive_shake_review")

    def test_shake_exactly_at_threshold_not_above(self):
        r = analyze_camera_motion(request([
            seg("sh", "shake", 0, 10000, "multi", (2, 1), (10, 1), (1, 1))]))
        self.assertEqual(r["shake"]["above_count"], 0)
        self.assertEqual(r["verdict"], "no_review_flag")

    def test_custom_thresholds(self):
        r = analyze_camera_motion(request(
            [seg("sh", "shake", 0, 10000, "multi", (2, 1), (15, 1),
                 (3, 5))],
            shake_speed_threshold={"num": 20, "den": 1},
            low_confidence_threshold={"num": 3, "den": 4}))
        self.assertEqual(r["shake"]["above_count"], 0)
        self.assertEqual(r["confidence"]["low_count"], 1)
        self.assertEqual(r["verdict"], "review_recommended")

    def test_confidence_at_threshold_not_low_but_zero_always_warns(self):
        r = analyze_camera_motion(request([
            seg("a", "pan", 0, 5000, "right", (10, 1), (5, 1), (1, 2)),
            seg("b", "pan", 5000, 10000, "right", (10, 1), (5, 1), (0, 1))],
            low_confidence_threshold={"num": 0, "den": 1}))
        warning_codes = [w["code"] for w in r["warnings"]]
        self.assertNotIn("low_confidence_segment", warning_codes)
        self.assertIn("zero_confidence_segment", warning_codes)

    def test_coverage_low_and_long_gap_warnings(self):
        r = analyze_camera_motion(request(
            [seg("p", "pan", 0, 1000, "right", (5, 1), (10, 1), (1, 1))],
            duration=60000))
        warning_codes = [w["code"] for w in r["warnings"]]
        self.assertIn("coverage_low", warning_codes)
        self.assertIn("long_uncovered_gap", warning_codes)
        self.assertEqual(r["largest_gap_ms"], 59000)
        actions = [a["action"] for a in r["proposal"]["actions"]]
        self.assertEqual(actions, ["confirm_uncovered_intervals"])

    def test_leading_and_trailing_gaps_counted(self):
        r = analyze_camera_motion(request(
            [seg("p", "pan", 2000, 8000, "right", (12, 1), (5, 1), (1, 1))]))
        self.assertEqual(r["gap_count"], 2)
        self.assertEqual(r["largest_gap_ms"], 2000)

    def test_near_bound_and_spike_warnings(self):
        # pan amplitude 170/180 >= 90 %, vitesse 115/120 >= 90 %,
        # moyenne 170/10s = 17, pic/moyenne > 4.
        r = analyze_camera_motion(request(
            [seg("p", "pan", 0, 10000, "right", (170, 1), (115, 1), (1, 1))]))
        warning_codes = [w["code"] for w in r["warnings"]]
        self.assertIn("amplitude_near_bound", warning_codes)
        self.assertIn("speed_near_bound", warning_codes)
        self.assertIn("speed_spike_ratio_high", warning_codes)

    def test_median_odd_exact_fractions(self):
        r = analyze_camera_motion(request([
            seg("d1", "dolly", 0, 1000, "in", (1, 10), (1, 3), (1, 1)),
            seg("d2", "dolly", 1000, 2000, "in", (1, 10), (1, 2), (1, 1)),
            seg("d3", "dolly", 2000, 3000, "out", (1, 10), (1, 6), (1, 1)),
        ], duration=3000))
        self.assertEqual(r["speed_by_type"]["dolly"]["median"], "1/3")
        self.assertEqual(r["speed_by_type"]["dolly"]["max"], "1/2")
        self.assertEqual(r["direction_changes"]["count"], 1)
        self.assertEqual(r["amplitude_net_by_type"]["dolly"], "1/10")

    def test_direction_changes_only_same_type_opposite(self):
        r = analyze_camera_motion(request([
            seg("a", "pan", 0, 1000, "right", (5, 1), (10, 1), (1, 1)),
            seg("b", "tilt", 1000, 2000, "up", (5, 1), (10, 1), (1, 1)),
            seg("c", "tilt", 3000, 4000, "down", (5, 1), (10, 1), (1, 1)),
            seg("d", "zoom", 4000, 5000, "in", (1, 4), (1, 2), (1, 1)),
            seg("e", "zoom", 5000, 6000, "in", (1, 4), (1, 2), (1, 1)),
            seg("f", "shake", 6000, 7000, "multi", (1, 1), (5, 1), (1, 1)),
            seg("g", "shake", 7000, 8000, "multi", (1, 1), (5, 1), (1, 1)),
        ], duration=8000))
        self.assertEqual(r["direction_changes"]["count"], 1)
        item = r["direction_changes"]["items"][0]
        self.assertEqual((item["type"], item["gap_ms"]), ("tilt", 1000))
        self.assertNotIn("rapid_direction_reversal",
                         [w["code"] for w in r["warnings"]])

    def test_roll_net_sign(self):
        r = analyze_camera_motion(request([
            seg("r1", "roll", 0, 1000, "clockwise", (10, 1), (20, 1),
                (1, 1)),
            seg("r2", "roll", 1000, 2000, "counterclockwise", (4, 1),
                (20, 1), (1, 1)),
        ], duration=2000))
        self.assertEqual(r["amplitude_net_by_type"]["roll"], "6/1")
        self.assertEqual(r["amplitude_gross_by_type"]["roll"], "14/1")

    def test_bounds_inclusive_accepted(self):
        r = analyze_camera_motion(request(
            [seg("p", "pan", 0, 2000, "right", (180, 1), (120, 1), (1, 1))],
            duration=2000))
        self.assertEqual(r["segments"][0]["amplitude"], "180/1")
        r = analyze_camera_motion(request(
            [seg("p", "pan", 0, 3600000, "right", (1, 1), (1, 1), (0, 1))],
            duration=3600000))
        self.assertEqual(r["duration_ms"], 3600000)

    def test_speed_exactly_mean_accepted(self):
        r = analyze_camera_motion(request(
            [seg("p", "pan", 0, 2000, "right", (30, 1), (15, 1), (1, 1))],
            duration=2000))
        self.assertEqual(r["segments"][0]["mean_speed"], "15/1")

    def test_adjacent_segments_accepted(self):
        report = validate_request(request([
            seg("a", "pan", 0, 1000, "right", (5, 1), (10, 1), (1, 1)),
            seg("b", "pan", 1000, 2000, "right", (5, 1), (10, 1), (1, 1)),
        ], duration=2000))
        self.assertTrue(report["ok"], report)


class Truncation(unittest.TestCase):
    def test_warnings_actions_ids_truncated_and_signaled(self):
        segments = [
            seg(f"sh{i}", "shake", i * 10, i * 10 + 10, "multi",
                (1, 1), (25, 1), (1, 1)) for i in range(200)]
        r = analyze_camera_motion(request(segments, duration=2000))
        self.assertEqual(r["warnings_total"], 200)
        self.assertEqual(len(r["warnings"]), 64)
        self.assertTrue(r["warnings_truncated"])
        self.assertEqual(r["proposal"]["actions_total"], 200)
        self.assertEqual(len(r["proposal"]["actions"]), 64)
        self.assertTrue(r["proposal"]["actions_truncated"])
        self.assertEqual(r["shake"]["above_count"], 200)
        self.assertEqual(len(r["shake"]["above_segment_ids"]), 128)
        self.assertTrue(r["shake"]["above_segment_ids_truncated"])
        self.assertEqual(r["verdict"], "excessive_shake_review")

    def test_errors_truncated_and_signaled(self):
        req = nominal()
        for i in range(100):
            req[f"extra_{i}"] = i
        report = validate_request(req)
        self.assertFalse(report["ok"])
        self.assertGreaterEqual(report["errors_total"], 100)
        self.assertEqual(len(report["errors"]), 64)
        self.assertTrue(report["errors_truncated"])


class Refusals(unittest.TestCase):
    def assert_refused(self, req, code):
        report = validate_request(req)
        self.assertFalse(report["ok"], report)
        self.assertIn(code, codes(req), report)
        with self.assertRaises(ContractError):
            analyze_camera_motion(req)

    def test_hostile_top_level_no_crash(self):
        for hostile in (None, [], "pan", 42, 1.5, True):
            report = validate_request(hostile)
            self.assertFalse(report["ok"])
        self.assert_refused(None, "null_not_allowed")
        self.assert_refused([], "request_not_object")

    def test_schema_and_duration(self):
        req = nominal(); req["schema"] = "other/1"
        self.assert_refused(req, "schema_invalid")
        req = nominal(); del req["schema"]
        self.assert_refused(req, "schema_invalid")
        for bad in (0, -1, 3600001, "10000", None):
            req = nominal(); req["duration_ms"] = bad
            self.assert_refused(req, "duration_out_of_bounds")

    def test_unknown_fields_everywhere(self):
        req = nominal(); req["comment"] = "x"
        self.assert_refused(req, "unknown_field")
        req = nominal(); req["segments"][0]["note"] = "x"
        self.assert_refused(req, "unknown_field")
        req = nominal(); req["segments"][0]["amplitude"]["unit"] = "deg"
        self.assert_refused(req, "unknown_field")
        req = nominal(); del req["segments"][0]["speed"]
        self.assert_refused(req, "segment_field_missing")

    def test_path_auto_secret_fields_named(self):
        for key, code in (("path", "path_field_forbidden"),
                          ("file_path", "path_field_forbidden"),
                          ("url", "path_field_forbidden"),
                          ("auto_correct", "auto_correction_forbidden"),
                          ("autoStabilize", "auto_correction_forbidden"),
                          ("apply", "auto_correction_forbidden"),
                          ("token", "secret_field_forbidden"),
                          ("api_key", "secret_field_forbidden")):
            req = nominal(); req[key] = "x"
            self.assert_refused(req, code)
            req = nominal(); req["segments"][0][key] = "x"
            self.assert_refused(req, code)

    def test_path_like_values_refused(self):
        for bad_id in ("a/b", "..", "~/x", "C:\\x", "a\\b"):
            req = nominal(); req["segments"][0]["id"] = bad_id
            self.assert_refused(req, "path_value_forbidden")

    def test_floats_and_booleans_disguised(self):
        req = nominal(); req["duration_ms"] = 10000.0
        self.assert_refused(req, "float_not_allowed")
        req = nominal(); req["segments"][0]["confidence"] = 0.9
        self.assert_refused(req, "float_not_allowed")
        req = nominal(); req["segments"][0]["amplitude"]["num"] = 30.0
        self.assert_refused(req, "float_not_allowed")
        req = nominal(); req["duration_ms"] = True
        self.assert_refused(req, "boolean_not_allowed")
        req = nominal(); req["segments"][0]["start_ms"] = False
        self.assert_refused(req, "boolean_not_allowed")
        req = nominal(); req["segments"][0]["confidence"]["num"] = True
        self.assert_refused(req, "boolean_not_allowed")
        req = nominal(); req["segments"][0]["amplitude"]["num"] = float("nan")
        self.assert_refused(req, "float_not_allowed")

    def test_non_plain_types(self):
        req = nominal(); req["segments"] = tuple(req["segments"])
        self.assert_refused(req, "non_plain_type")
        req = nominal(); req["segments"][0]["amplitude"] = {30, 1}
        self.assert_refused(req, "non_plain_type")
        req = nominal(); req["segments"][0]["id"] = b"s1"
        self.assert_refused(req, "non_plain_type")

    def test_segments_bounds(self):
        self.assert_refused(request([]), "segments_empty")
        many = [seg(f"s{i}", "shake", i, i + 1, "multi", (1, 1), (5, 1),
                    (1, 1)) for i in range(513)]
        self.assert_refused(request(many, duration=10000),
                            "segments_too_many")
        self.assert_refused(request("nope"), "segments_invalid")
        req = nominal(); req["segments"][0] = "pan"
        self.assert_refused(req, "segment_not_object")

    def test_id_type_direction_closed(self):
        for bad_id in ("", "a b", "-lead", "é", "x" * 65, 7):
            req = nominal(); req["segments"][0]["id"] = bad_id
            self.assert_refused(req, "segment_id_invalid")
        req = nominal(); req["segments"][0]["type"] = "static"
        self.assert_refused(req, "motion_type_unknown")
        req = nominal(); req["segments"][0]["type"] = "PAN"
        self.assert_refused(req, "motion_type_unknown")
        req = nominal(); req["segments"][0]["direction"] = "up"
        self.assert_refused(req, "direction_invalid_for_type")
        req = nominal(); req["segments"][2]["direction"] = "left"
        self.assert_refused(req, "direction_invalid_for_type")

    def test_times_overlap_order_duplicate_out_of_duration(self):
        req = request([seg("a", "pan", 0, 2000), seg("b", "tilt", 1000,
                       3000, "up", (5, 1), (10, 1), (1, 1))])
        self.assert_refused(req, "segment_overlap")
        req = request([seg("b", "pan", 2000, 4000, "left", (5, 1), (10, 1),
                       (1, 1)),
                       seg("a", "pan", 0, 1000, "right", (5, 1), (10, 1),
                           (1, 1))])
        self.assert_refused(req, "segments_not_ordered")
        req = request([seg("a", "pan", 0, 1000, "right", (5, 1), (10, 1),
                       (1, 1)),
                       seg("a", "pan", 1000, 2000, "right", (5, 1), (10, 1),
                           (1, 1))])
        self.assert_refused(req, "duplicate_segment_id")
        req = request([seg("a", "pan", 0, 1000, "right", (5, 1), (10, 1),
                       (1, 1)),
                       seg("b", "pan", 0, 1000, "right", (6, 1), (10, 1),
                           (1, 1))])
        self.assert_refused(req, "duplicate_segment")
        req = request([seg("a", "pan", 9000, 10001, "right", (5, 1),
                       (10, 1), (1, 1))])
        self.assert_refused(req, "segment_out_of_duration")
        req = request([seg("a", "pan", -1, 1000, "right", (5, 1), (10, 1),
                       (1, 1))])
        self.assert_refused(req, "segment_out_of_duration")
        req = request([seg("a", "pan", 1000, 1000, "right", (5, 1),
                       (10, 1), (1, 1))])
        self.assert_refused(req, "segment_duration_invalid")
        req = request([seg("a", "pan", "0", 1000, "right", (5, 1), (10, 1),
                       (1, 1))])
        self.assert_refused(req, "segment_time_invalid")

    def test_rational_and_bounds(self):
        cases = [
            ({"num": 1, "den": 0}, "rational_out_of_bounds"),
            ({"num": 1, "den": -2}, "rational_out_of_bounds"),
            ({"num": 10 ** 10, "den": 1}, "rational_out_of_bounds"),
            ({"num": 1, "den": 10 ** 7}, "rational_out_of_bounds"),
            ({"num": "30", "den": 1}, "rational_invalid"),
            ({"num": 30}, "rational_invalid"),
            ("30/1", "rational_invalid"),
        ]
        for bad, code in cases:
            req = nominal(); req["segments"][0]["amplitude"] = bad
            self.assert_refused(req, code)
        req = nominal(); req["segments"][0]["amplitude"] = {"num": 0,
                                                            "den": 1}
        self.assert_refused(req, "amplitude_out_of_bounds")
        req = nominal(); req["segments"][0]["amplitude"] = {"num": -5,
                                                            "den": 1}
        self.assert_refused(req, "amplitude_out_of_bounds")
        req = nominal(); req["segments"][0]["amplitude"] = {"num": 181,
                                                            "den": 1}
        self.assert_refused(req, "amplitude_out_of_bounds")
        # Borne par type : roll 91 > 90, zoom 9 > 8, shake 16 > 15.
        for motion, direction, amp in (("roll", "clockwise", (91, 1)),
                                       ("zoom", "in", (9, 1)),
                                       ("shake", "multi", (16, 1)),
                                       ("dolly", "in", (101, 1))):
            req = request([seg("a", motion, 0, 10000, direction, amp,
                           (1, 1), (1, 1))])
            self.assert_refused(req, "amplitude_out_of_bounds")
        req = nominal(); req["segments"][0]["speed"] = {"num": 0, "den": 1}
        self.assert_refused(req, "speed_out_of_bounds")
        req = nominal(); req["segments"][0]["speed"] = {"num": 121, "den": 1}
        self.assert_refused(req, "speed_out_of_bounds")
        req = nominal(); req["segments"][0]["confidence"] = {"num": 11,
                                                             "den": 10}
        self.assert_refused(req, "confidence_out_of_bounds")
        req = nominal(); req["segments"][0]["confidence"] = {"num": -1,
                                                             "den": 10}
        self.assert_refused(req, "confidence_out_of_bounds")

    def test_declared_speed_below_mean_refused(self):
        # Moyenne 30 deg / 2 s = 15 ; pic déclaré 14 : impossible.
        req = request([seg("a", "pan", 0, 2000, "right", (30, 1), (14, 1),
                       (1, 1))], duration=2000)
        self.assert_refused(req, "declared_speed_below_mean")
        # Shake : amplitude = pic, pas de moyenne, pas de refus.
        report = validate_request(request(
            [seg("a", "shake", 0, 100, "multi", (15, 1), (1, 1), (1, 1))],
            duration=100))
        self.assertTrue(report["ok"], report)

    def test_threshold_bounds(self):
        req = nominal()
        req["shake_speed_threshold"] = {"num": 0, "den": 1}
        self.assert_refused(req, "shake_threshold_out_of_bounds")
        req = nominal()
        req["shake_speed_threshold"] = {"num": 61, "den": 1}
        self.assert_refused(req, "shake_threshold_out_of_bounds")
        req = nominal()
        req["low_confidence_threshold"] = {"num": 3, "den": 2}
        self.assert_refused(req, "low_confidence_threshold_out_of_bounds")

    def test_huge_int_and_cycle_and_depth(self):
        req = nominal(); req["duration_ms"] = 10 ** 100
        self.assert_refused(req, "integer_out_of_bounds")
        req = nominal(); req["segments"][0]["amplitude"]["num"] = 10 ** 100
        self.assertIn("integer_out_of_bounds", codes(req))
        cyclic = nominal(); cyclic["segments"].append(cyclic)
        self.assert_refused(cyclic, "cyclic_input")
        deep = current = {}
        for _ in range(50):
            current["x"] = {}
            current = current["x"]
        req = nominal(); req["segments"][0]["note"] = deep
        self.assertIn("input_too_deep", codes(req))

    def test_non_string_key_no_crash_no_echo(self):
        req = nominal(); req[("/etc/passwd",)] = 1
        report = validate_request(req)
        self.assertFalse(report["ok"])
        self.assertIn("field_name_invalid", codes(req))
        self.assertNotIn("/etc/passwd", str(report))

    def test_error_where_never_echoes_path_key(self):
        req = nominal(); req["/etc/passwd"] = 1
        report = validate_request(req)
        self.assertFalse(report["ok"])
        self.assertNotIn("/etc/passwd", str(report))

    def test_unhashable_type_and_direction_no_crash(self):
        # Régression critic-loop : type liste/dict crashait (TypeError).
        for bad in (["pan"], {"t": "pan"}, 7, None):
            req = nominal(); req["segments"][0]["type"] = bad
            self.assert_refused(req, "motion_type_unknown")
        req = nominal(); req["segments"][0]["direction"] = ["right"]
        self.assert_refused(req, "direction_invalid_for_type")

    def test_key_order_permutation_same_hash(self):
        req = nominal()
        permuted = {k: req[k] for k in reversed(list(req.keys()))}
        permuted["segments"] = [
            {k: s[k] for k in reversed(list(s.keys()))}
            for s in req["segments"]]
        self.assertEqual(analyze_camera_motion(req)["proposal_hash"],
                         analyze_camera_motion(permuted)["proposal_hash"])

    def test_shared_subobject_not_a_cycle(self):
        req = nominal()
        shared = {"num": 1, "den": 1}
        req["segments"][0]["confidence"] = shared
        req["segments"][1]["confidence"] = shared
        self.assertTrue(validate_request(req)["ok"])

    def test_analyze_raises_named_code(self):
        req = nominal(); req["auto_correct"] = True
        with self.assertRaises(ContractError) as ctx:
            analyze_camera_motion(req)
        self.assertIn(ctx.exception.code,
                      ("auto_correction_forbidden", "boolean_not_allowed"))


if __name__ == "__main__":
    unittest.main()
