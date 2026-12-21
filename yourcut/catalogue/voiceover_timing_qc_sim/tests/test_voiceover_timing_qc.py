"""Tests du prototype QC timing voix off (logique pure, fail-closed)."""
from __future__ import annotations

import copy
import math
import unittest

from yourcut.catalogue.voiceover_timing_qc_sim import (
    VoiceoverTimingQcRefusal, broken_voiceover, clean_voiceover,
    evaluate_voiceover_timing,
)


def base() -> dict:
    return {
        "duration_ms": 10_000,
        "segments": [
            {"segment_id": "a", "start_ms": 0, "end_ms": 4000,
             "word_count": 10},
            {"segment_id": "b", "start_ms": 4500, "end_ms": 8500,
             "word_count": 10},
        ],
    }


class RefusalCase(unittest.TestCase):
    def assert_refusal(self, payload, code):
        with self.assertRaises(VoiceoverTimingQcRefusal) as ctx:
            evaluate_voiceover_timing(payload)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class TestVerdicts(RefusalCase):
    def test_clean_fixture_passes(self):
        report = evaluate_voiceover_timing(clean_voiceover())
        self.assertEqual(report["verdict"], "pass")
        self.assertFalse(report["applied"])
        self.assertTrue(report["proposal_only"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["total_words"], 40)
        self.assertEqual(report["speech_ms"], 16_000)
        # Couverture exacte : 16000/20000 = 800 pour mille.
        self.assertEqual(report["coverage_permille"],
                         {"numerator": 800, "denominator": 1, "milli": 800_000})
        self.assertEqual(report["overall_speech_wpm"]["numerator"], 150)
        self.assertEqual(report["declared_wpm_deviation_permille"]["milli"], 0)
        self.assertEqual([p["pause_ms"] for p in report["pauses"]],
                         [500, 1500, 500])

    def test_broken_fixture_fails_with_named_codes(self):
        report = evaluate_voiceover_timing(broken_voiceover())
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(
            [v["code"] for v in report["violations"]],
            ["RATE_TOO_FAST", "SHOT_BOUNDS_EXCEEDED", "RATE_TOO_SLOW",
             "PAUSE_TOO_LONG", "COVERAGE_TOO_LOW", "DECLARED_WPM_DEVIATION"])
        self.assertEqual(report["worst_segment_id"], "seg-rapide")
        self.assertFalse(report["applied"])

    def test_warnings_only_gives_review(self):
        payload = base()
        payload["segments"][1]["start_ms"] = 4050  # pause de 50 ms
        payload["segments"][1]["end_ms"] = 8050
        report = evaluate_voiceover_timing(payload)
        self.assertEqual(report["verdict"], "review")
        self.assertIn("PAUSE_VERY_SHORT",
                      [w["code"] for w in report["warnings"]])

    def test_exact_fraction_wpm(self):
        payload = base()
        payload["segments"] = [{"segment_id": "a", "start_ms": 0,
                                "end_ms": 7000, "word_count": 17}]
        payload["duration_ms"] = 7000
        report = evaluate_voiceover_timing(payload)
        # 17*60000/7000 = 1020/7 mots/min, milli arrondi demi-supérieur.
        self.assertEqual(report["segments"][0]["wpm"],
                         {"numerator": 1020, "denominator": 7,
                          "milli": 145_714})

    def test_shot_offsets_and_outside(self):
        payload = base()
        payload["shots"] = [{"shot_id": "p1", "start_ms": 1000,
                             "end_ms": 8000}]
        payload["segments"][0]["shot_id"] = "p1"
        payload["segments"][1]["shot_id"] = "p1"
        report = evaluate_voiceover_timing(payload)
        first, second = report["segments"]
        self.assertEqual(first["shot_start_offset_ms"], -1000)
        self.assertEqual(first["shot_outside_ms"], 1000)
        self.assertEqual(second["shot_end_offset_ms"], 500)
        codes = [v["code"] for v in report["violations"]]
        self.assertEqual(codes.count("SHOT_BOUNDS_EXCEEDED"), 2)

    def test_suggested_duration_range_is_proposal_only(self):
        payload = base()
        payload["segments"][0]["word_count"] = 30  # 450 mots/min
        report = evaluate_voiceover_timing(payload)
        action = report["review_actions"][0]
        self.assertEqual(action["code"], "REVIEW_SEGMENT_RATE")
        # 30 mots entre 110 et 190 mots/min : [9474, 16363] ms.
        self.assertEqual(action["suggested_duration_ms_range"], [9474, 16363])
        self.assertFalse(report["applied"])

    def test_worst_segment_nearest_bound_when_all_pass(self):
        payload = base()
        payload["segments"][0]["word_count"] = 12  # 180 mots/min, près de 190
        report = evaluate_voiceover_timing(payload)
        self.assertEqual(report["worst_segment_id"], "a")

    def test_text_counted_then_forgotten(self):
        payload = base()
        payload["segments"][0] = {"segment_id": "a", "start_ms": 0,
                                  "end_ms": 4000,
                                  "text": "un deux trois quatre cinq six "
                                          "sept huit neuf dix"}
        report = evaluate_voiceover_timing(payload)
        self.assertEqual(report["segments"][0]["word_count"], 10)
        self.assertNotIn("text", report["segments"][0])

    def test_truncation_signalled(self):
        payload = {"duration_ms": 1000 * 4000,
                   "segments": [
                       {"segment_id": f"s{i}", "start_ms": i * 4000,
                        "end_ms": i * 4000 + 4000, "word_count": 1}
                       for i in range(150)]}
        report = evaluate_voiceover_timing(payload)
        self.assertEqual(report["violations_total"], 150)
        self.assertEqual(len(report["violations"]), 100)
        self.assertTrue(report["violations_truncated"])
        self.assertTrue(report["review_actions_truncated"])

    def test_idempotent_and_non_mutating(self):
        payload = broken_voiceover()
        snapshot = copy.deepcopy(payload)
        first = evaluate_voiceover_timing(payload)
        second = evaluate_voiceover_timing(payload)
        self.assertEqual(first, second)
        self.assertEqual(payload, snapshot)


class TestRefusals(RefusalCase):
    def test_payload_not_object(self):
        self.assert_refusal([], "PAYLOAD_MUST_BE_OBJECT")
        self.assert_refusal(None, "PAYLOAD_MUST_BE_OBJECT")

    def test_unknown_and_missing_fields(self):
        payload = base(); payload["extra"] = 1
        self.assert_refusal(payload, "UNKNOWN_FIELD")
        payload = base(); del payload["duration_ms"]
        self.assert_refusal(payload, "MISSING_FIELD")
        payload = base(); payload["segments"][0]["langue"] = "fr"
        self.assert_refusal(payload, "UNKNOWN_FIELD")
        payload = base(); payload["thresholds"] = {"vitesse": 1}
        self.assert_refusal(payload, "UNKNOWN_FIELD")

    def test_path_and_auto_fields_anywhere(self):
        for key, code in (("audio_path", "FORBIDDEN_PATH_FIELD"),
                          ("url", "FORBIDDEN_PATH_FIELD"),
                          ("synthesize", "FORBIDDEN_AUTO_ACTION_FIELD"),
                          ("auto_correct", "FORBIDDEN_AUTO_ACTION_FIELD"),
                          ("apply_corrections",
                           "FORBIDDEN_AUTO_ACTION_FIELD")):
            payload = base(); payload["segments"][0][key] = "x"
            self.assert_refusal(payload, code)
        payload = base(); payload["thresholds"] = {"render": True}
        self.assert_refusal(payload, "FORBIDDEN_AUTO_ACTION_FIELD")

    def test_boolean_disguised_as_number(self):
        for mutate in (
                lambda p: p.update(duration_ms=True),
                lambda p: p["segments"][0].update(start_ms=False),
                lambda p: p["segments"][0].update(word_count=True),
                lambda p: p.update(declared_wpm=True),
                lambda p: p.update(thresholds={"min_wpm": True})):
            payload = base(); mutate(payload)
            self.assert_refusal(payload, "BOOLEAN_AS_NUMBER")

    def test_floats_refused_even_integral_and_nan(self):
        for value in (10_000.0, 1.5, math.nan, math.inf):
            payload = base(); payload["duration_ms"] = value
            self.assert_refusal(payload, "FLOAT_NOT_ALLOWED")
        payload = base(); payload["segments"][0]["end_ms"] = 4000.0
        self.assert_refusal(payload, "FLOAT_NOT_ALLOWED")

    def test_numeric_string_refused(self):
        payload = base(); payload["duration_ms"] = "10000"
        self.assert_refusal(payload, "INTEGER_REQUIRED")

    def test_overlap_order_duplicate_out_of_duration(self):
        payload = base(); payload["segments"][1]["start_ms"] = 3000
        self.assert_refusal(payload, "SEGMENT_OVERLAP")
        payload = base()
        payload["segments"] = list(reversed(payload["segments"]))
        self.assert_refusal(payload, "SEGMENTS_OUT_OF_ORDER")
        payload = base(); payload["segments"][1]["segment_id"] = "a"
        self.assert_refusal(payload, "DUPLICATE_SEGMENT_ID")
        payload = base(); payload["segments"][1]["end_ms"] = 10_001
        self.assert_refusal(payload, "SEGMENT_OUT_OF_DURATION")
        payload = base(); payload["segments"][0]["start_ms"] = -1
        self.assert_refusal(payload, "SEGMENT_OUT_OF_DURATION")
        payload = base(); payload["segments"][0]["end_ms"] = 0
        self.assert_refusal(payload, "SEGMENT_EMPTY_RANGE")

    def test_word_count_text_exclusivity_and_bounds(self):
        payload = base(); payload["segments"][0]["text"] = "bonjour monde"
        self.assert_refusal(payload, "WORD_COUNT_AND_TEXT_BOTH_PRESENT")
        payload = base(); del payload["segments"][0]["word_count"]
        self.assert_refusal(payload, "WORD_COUNT_OR_TEXT_REQUIRED")
        payload = base(); payload["segments"][0]["word_count"] = 0
        self.assert_refusal(payload, "VALUE_OUT_OF_BOUNDS")
        payload = base()
        payload["segments"][0] = {"segment_id": "a", "start_ms": 0,
                                  "end_ms": 4000, "text": "mot " * 600}
        self.assert_refusal(payload, "TEXT_OUT_OF_BOUNDS")

    def test_text_never_echoed_in_error(self):
        secret = "phrase-secrete-unique /home/utilisateur/fichier.wav suite"
        payload = base()
        payload["segments"][0] = {"segment_id": "a", "start_ms": 0,
                                  "end_ms": 4000, "text": secret}
        error = self.assert_refusal(payload, "FORBIDDEN_PATH_VALUE")
        self.assertNotIn("phrase-secrete", str(error))
        self.assertNotIn("fichier", str(error))

    def test_id_must_be_opaque(self):
        for bad in ("/tmp/voix.wav", "a b", "", "x" * 65, 42):
            payload = base(); payload["segments"][0]["segment_id"] = bad
            code = "ID_MUST_BE_STRING" if isinstance(bad, int) \
                else "ID_NOT_OPAQUE"
            self.assert_refusal(payload, code)

    def test_shot_refusals(self):
        payload = base(); payload["segments"][0]["shot_id"] = "absent"
        self.assert_refusal(payload, "UNKNOWN_SHOT_REFERENCE")
        payload = base()
        payload["shots"] = [{"shot_id": "p", "start_ms": 0, "end_ms": 5000},
                            {"shot_id": "p", "start_ms": 5000,
                             "end_ms": 9000}]
        self.assert_refusal(payload, "DUPLICATE_SHOT_ID")
        payload = base()
        payload["shots"] = [{"shot_id": "p1", "start_ms": 0, "end_ms": 6000},
                            {"shot_id": "p2", "start_ms": 5000,
                             "end_ms": 9000}]
        self.assert_refusal(payload, "SHOT_OVERLAP")
        payload = base()
        payload["shots"] = [{"shot_id": "p", "start_ms": 0,
                             "end_ms": 99_999}]
        self.assert_refusal(payload, "SHOT_OUT_OF_DURATION")

    def test_threshold_ranges(self):
        payload = base()
        payload["thresholds"] = {"min_wpm": 200, "max_wpm": 100}
        self.assert_refusal(payload, "WPM_RANGE_INVERTED")
        payload = base(); payload["thresholds"] = {"min_wpm": 5}
        self.assert_refusal(payload, "VALUE_OUT_OF_BOUNDS")
        payload = base()
        payload["thresholds"] = {"min_pause_ms": 5000, "max_pause_ms": 100}
        self.assert_refusal(payload, "PAUSE_RANGE_INVERTED")

    def test_bounds_segments_and_duration(self):
        payload = base(); payload["segments"] = []
        self.assert_refusal(payload, "SEGMENTS_EMPTY")
        payload = base(); payload["duration_ms"] = 0
        self.assert_refusal(payload, "VALUE_OUT_OF_BOUNDS")
        payload = base(); payload["duration_ms"] = 10 ** 12
        self.assert_refusal(payload, "VALUE_OUT_OF_BOUNDS")
        payload = {"duration_ms": 1001 * 1000, "segments": [
            {"segment_id": f"s{i}", "start_ms": i * 1000,
             "end_ms": i * 1000 + 1000, "word_count": 3}
            for i in range(1001)]}
        self.assert_refusal(payload, "TOO_MANY_SEGMENTS")

    def test_tuple_is_not_a_list(self):
        payload = base(); payload["segments"] = tuple(payload["segments"])
        self.assert_refusal(payload, "SEGMENTS_MUST_BE_LIST")




class TestCriticLoop(RefusalCase):
    """Failles trouvées en relecture adversariale, corrigées et testées."""

    def test_unknown_field_name_never_echoed(self):
        payload = base()
        payload["cle-secrete-unique"] = 1
        error = self.assert_refusal(payload, "UNKNOWN_FIELD")
        self.assertNotIn("secrete", str(error))

    def test_deep_nesting_named_refusal_not_recursion_error(self):
        payload = base()
        nested: dict = {}
        cursor = nested
        for _ in range(50):
            cursor["x"] = {}
            cursor = cursor["x"]
        payload["segments"][0]["text"] = nested  # type: ignore[assignment]
        self.assert_refusal(payload, "PAYLOAD_TOO_DEEP")

    def test_narrow_thresholds_suggested_range_ordered(self):
        payload = base()
        payload["thresholds"] = {"min_wpm": 399, "max_wpm": 400}
        payload["segments"] = [{"segment_id": "a", "start_ms": 0,
                                "end_ms": 1000, "word_count": 1}]
        payload["duration_ms"] = 1000
        report = evaluate_voiceover_timing(payload)
        low, high = report["review_actions"][0][
            "suggested_duration_ms_range"]
        self.assertLessEqual(low, high)

    def test_warnings_truncation_signalled(self):
        payload = {"duration_ms": 200 * 4100,
                   "shots": [{"shot_id": "p", "start_ms": 0,
                              "end_ms": 200 * 4100}],
                   "segments": [
                       {"segment_id": f"s{i}", "start_ms": i * 4100,
                        "end_ms": i * 4100 + 4000, "word_count": 10}
                       for i in range(80)]}  # 80 segments sans plan
        report = evaluate_voiceover_timing(payload)
        self.assertGreaterEqual(report["warnings_total"], 80)
        self.assertEqual(len(report["warnings"]), 50)
        self.assertTrue(report["warnings_truncated"])

if __name__ == "__main__":
    unittest.main()
