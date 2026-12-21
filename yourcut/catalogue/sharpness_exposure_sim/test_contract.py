"""Tests du contrat netteté/exposition (logique pure, aucun média)."""

import copy
import json
import unittest

from yourcut.catalogue.sharpness_exposure_sim import (
    SCHEMA,
    SharpnessExposureError,
    analyze_sharpness_exposure,
)


def sample(index=0, **overrides):
    base = {
        "index": index,
        "sharpness": "4/5",
        "mean_luminance": "1/2",
        "luminance_p05": "1/10",
        "luminance_p50": "1/2",
        "luminance_p95": "9/10",
        "clip_black_fraction": "1/100",
        "clip_white_fraction": "1/100",
        "noise_level": "1/10",
    }
    base.update(overrides)
    return base


def request(samples=None, asset=None, **overrides):
    base = {
        "schema": SCHEMA,
        "asset": {
            "asset_id": "asset-001",
            "kind": "video",
            "width": 1920,
            "height": 1080,
            "color_space": "rec709",
            "gamma": "gamma24",
            "frame_count": 240,
        },
        "profile": "standard_review",
        "samples": samples if samples is not None else [
            sample(0), sample(120), sample(239)],
    }
    if asset:
        base["asset"].update(asset)
    base.update(overrides)
    return base


def image_request(one_sample=None, **overrides):
    req = request(samples=[one_sample or sample(0)],
                  asset={"kind": "image", "frame_count": 1})
    req.update(overrides)
    return req


class HappyPathTests(unittest.TestCase):
    def test_safe_video(self):
        result = analyze_sharpness_exposure(request())
        self.assertEqual(result["verdict"], "safe")
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["recommendations"], [])
        self.assertEqual(result["trust"], "declared_unverified")
        self.assertEqual(result["trust_label_fr"], "déclaré non vérifié")
        self.assertEqual(result["measurement"],
                         "none_declared_metrics_only")
        self.assertTrue(result["proposal_only"])
        self.assertEqual(result["automatic_actions"], [])
        self.assertFalse(result["asset_designated_for_deletion"])
        self.assertEqual(result["future_correction_requirements"],
                         ["exact_plan", "preview", "human_approval"])

    def test_safe_image_single_sample(self):
        result = analyze_sharpness_exposure(image_request())
        self.assertEqual(result["verdict"], "safe")

    def test_aggregates_exact_rationals(self):
        req = request(samples=[
            sample(0, sharpness="1/3"),
            sample(1, sharpness="1/2"),
            sample(2, sharpness="2/3"),
            sample(3, sharpness="1"),
        ])
        agg = analyze_sharpness_exposure(req)["aggregates"]["sharpness"]
        self.assertEqual(agg["min"], "1/3")
        self.assertEqual(agg["max"], "1/1")
        # médiane paire : (1/2 + 2/3) / 2 = 7/12, exacte.
        self.assertEqual(agg["median"], "7/12")
        # Pas de moyenne émise (dénominateur exact non borné).
        self.assertNotIn("mean", agg)

    def test_no_float_anywhere_in_output(self):
        result = analyze_sharpness_exposure(request(
            samples=[sample(0, sharpness="1/10"), sample(1),
                     sample(2, noise_level="9/10")]))
        json.dumps(result)  # sérialisable tel quel

        def walk(node):
            self.assertNotIsInstance(node, float)
            if isinstance(node, dict):
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(result)

    def test_mild_single_image_is_uncertain_not_unsafe(self):
        result = analyze_sharpness_exposure(
            image_request(sample(0, sharpness="3/10")))
        self.assertEqual(result["verdict"], "uncertain")
        codes = [w["code"] for w in result["warnings"]]
        self.assertEqual(codes, ["blurry_samples"])
        recs = [r["code"] for r in result["recommendations"]]
        self.assertIn("verify_focus", recs)
        self.assertIn("human_review_required", recs)
        self.assertTrue(all(r["applied"] is False
                            for r in result["recommendations"]))

    def test_hard_blur_is_unsafe(self):
        result = analyze_sharpness_exposure(
            image_request(sample(0, sharpness="1/10")))
        self.assertEqual(result["verdict"], "unsafe")
        self.assertTrue(result["worst_sample"]["hard_failure"])
        recs = [r["code"] for r in result["recommendations"]]
        self.assertIn("consider_alternative_source", recs)

    def test_flagged_fraction_exceeded_video(self):
        req = request(samples=[
            sample(0, sharpness="3/10"), sample(1, sharpness="3/10"),
            sample(2), sample(3)])
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["flagged_fraction"], "1/2")
        self.assertEqual(result["verdict"], "unsafe")
        codes = [w["code"] for w in result["warnings"]]
        self.assertIn("flagged_fraction_exceeded", codes)

    def test_insufficient_video_coverage_is_uncertain(self):
        result = analyze_sharpness_exposure(
            request(samples=[sample(0), sample(10)]))
        self.assertEqual(result["verdict"], "uncertain")
        codes = [w["code"] for w in result["warnings"]]
        self.assertEqual(codes, ["insufficient_sample_coverage"])

    def test_exposure_and_clipping_criteria(self):
        req = request(samples=[
            sample(0, mean_luminance="1/20", luminance_p05="0",
                   luminance_p50="1/20", luminance_p95="1/5",
                   clip_black_fraction="3/10"),
            sample(1), sample(2)])
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["criteria"]["underexposed"]
                         ["flagged_count"], 1)
        self.assertEqual(result["criteria"]["black_clipping"]
                         ["flagged_fraction"], "1/3")
        self.assertEqual(result["worst_sample"]["index"], 0)
        self.assertEqual(result["worst_sample"]["flags"],
                         ["black_clipping", "underexposed"])

    def test_overexposed_white_clipping_noisy(self):
        req = image_request(sample(
            0, mean_luminance="9/10", luminance_p05="1/2",
            luminance_p50="9/10", luminance_p95="1",
            clip_white_fraction="1/5", noise_level="1/2"))
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["worst_sample"]["flags"],
                         ["noisy", "overexposed", "white_clipping"])
        recs = [r["code"] for r in result["recommendations"]]
        self.assertIn("check_source_clipping", recs)
        self.assertIn("check_source_noise", recs)
        self.assertIn("verify_exposure", recs)

    def test_low_dynamic_range_soft_warning(self):
        req = image_request(sample(
            0, luminance_p05="12/25", luminance_p50="1/2",
            luminance_p95="13/25"))
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["verdict"], "uncertain")
        self.assertEqual([w["code"] for w in result["warnings"]],
                         ["low_dynamic_range"])

    def test_explicit_thresholds(self):
        req = image_request(sample(0, sharpness="3/10"))
        del req["profile"]
        req["thresholds"] = {
            "sharpness_min": "1/5", "luminance_min": "1/10",
            "luminance_max": "9/10", "clip_black_max": "1/10",
            "clip_white_max": "1/10", "noise_max": "1/2",
            "max_flagged_fraction": "1/2",
        }
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["verdict"], "safe")
        self.assertIsNone(result["profile"])
        self.assertEqual(result["thresholds"]["sharpness_min"], "1/5")

    def test_claimed_verdict_matching_is_recomputed(self):
        req = request()
        req["claimed_verdict"] = "safe"
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["verdict"], "safe")
        self.assertEqual(result["verdict_source"],
                         "computed_from_declared_metrics")

    def test_idempotent_and_non_mutating(self):
        req = request(samples=[sample(0, sharpness="1/10"), sample(1),
                               sample(2)])
        snapshot = copy.deepcopy(req)
        first = analyze_sharpness_exposure(req)
        second = analyze_sharpness_exposure(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)
        first["warnings"].append({"code": "tampered"})
        first["worst_sample"]["flags"].append("tampered")
        third = analyze_sharpness_exposure(req)
        self.assertEqual(third, second)

    def test_warning_indices_truncated_with_total(self):
        samples = [sample(i, sharpness="3/10") for i in range(30)]
        req = request(samples=samples, asset={"frame_count": 100})
        result = analyze_sharpness_exposure(req)
        blurry = [w for w in result["warnings"]
                  if w["code"] == "blurry_samples"][0]
        self.assertEqual(blurry["sample_count"], 30)
        self.assertEqual(blurry["sample_indices_total"], 30)
        self.assertEqual(len(blurry["sample_indices"]), 20)
        self.assertTrue(blurry["truncated"])
        self.assertFalse(result["warnings_truncated"])

    def test_warnings_sorted(self):
        req = request(samples=[
            sample(0, sharpness="3/10", noise_level="1/2"),
            sample(1), sample(2)])
        codes = [w["code"] for w in
                 analyze_sharpness_exposure(req)["warnings"]]
        self.assertEqual(codes, sorted(codes))


    def test_exact_threshold_equality_does_not_flag(self):
        # Égalité exacte au seuil : pas de drapeau (comparaisons
        # strictes documentées), y compris fraction signalée == max.
        req = image_request(sample(
            0, sharpness="2/5", mean_luminance="3/20",
            luminance_p05="0", luminance_p50="3/20",
            luminance_p95="1/2", clip_black_fraction="1/20",
            clip_white_fraction="1/20", noise_level="3/10"))
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["verdict"], "safe")
        req = request(samples=[sample(0, sharpness="3/10"), sample(1),
                               sample(2), sample(3)])
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["flagged_fraction"], "1/4")
        self.assertEqual(result["verdict"], "uncertain")

    def test_worst_sample_tie_picks_lowest_index(self):
        req = request(samples=[sample(10, sharpness="3/10"),
                               sample(20, sharpness="3/10"),
                               sample(30)])
        result = analyze_sharpness_exposure(req)
        self.assertEqual(result["worst_sample"]["index"], 10)

    def test_strict_and_lenient_profiles(self):
        one = sample(0, sharpness="1/2")
        strict = analyze_sharpness_exposure(
            image_request(one, profile="strict_review"))
        lenient = analyze_sharpness_exposure(
            image_request(one, profile="lenient_review"))
        self.assertEqual(strict["verdict"], "uncertain")  # 1/2 < 3/5
        self.assertEqual(lenient["verdict"], "safe")      # 1/2 >= 1/4


class RefusalTests(unittest.TestCase):
    def assert_refused(self, req, code):
        with self.assertRaises(SharpnessExposureError) as ctx:
            analyze_sharpness_exposure(req)
        self.assertEqual(ctx.exception.code, code)

    def test_claimed_safe_contradicted_refused(self):
        req = image_request(sample(0, sharpness="1/10"))
        req["claimed_verdict"] = "safe"
        self.assert_refused(req, "claimed_verdict_mismatch")

    def test_claimed_unsafe_contradicted_refused(self):
        req = request()
        req["claimed_verdict"] = "unsafe"
        self.assert_refused(req, "claimed_verdict_mismatch")

    def test_unknown_keys_everywhere(self):
        req = request()
        req["surprise"] = 1
        self.assert_refused(req, "unknown_keys")
        req = request(asset={"surprise": 1})
        self.assert_refused(req, "unknown_keys")
        req = request(samples=[sample(0, surprise=1), sample(1),
                               sample(2)])
        self.assert_refused(req, "unknown_keys")

    def test_paths_and_automatic_actions_refused(self):
        for key, code in (("path", "path_not_allowed"),
                          ("file_path", "path_not_allowed"),
                          ("url", "path_not_allowed"),
                          ("auto_correct", "forbidden_action"),
                          ("delete_asset", "forbidden_action"),
                          ("applyCorrection", "forbidden_action"),
                          ("publish", "forbidden_action")):
            req = request()
            req[key] = "x"
            self.assert_refused(req, code)

    def test_path_like_asset_id_and_label(self):
        self.assert_refused(request(asset={"asset_id": "/tmp/x.png"}),
                            "asset_id_invalid")
        self.assert_refused(request(asset={"asset_id": "../secret"}),
                            "asset_id_invalid")
        self.assert_refused(request(asset={"label": "a/b"}),
                            "label_invalid")
        self.assert_refused(request(asset={"label": "x" * 81}),
                            "label_invalid")

    def test_floats_and_booleans_refused(self):
        req = request(samples=[sample(0, sharpness=0.8), sample(1),
                               sample(2)])
        self.assert_refused(req, "float_not_allowed")
        req = request(samples=[sample(0, sharpness=True), sample(1),
                               sample(2)])
        self.assert_refused(req, "boolean_not_allowed")
        req = request(asset={"width": True})
        self.assert_refused(req, "boolean_not_allowed")

    def test_metric_forms_refused(self):
        for bad, code in (("0.8", "metric_invalid"),
                          ("4/0", "metric_invalid"),
                          ("-1/2", "metric_invalid"),
                          (" 1/2", "metric_invalid"),
                          ("3/2", "metric_out_of_range"),
                          (2, "metric_out_of_range"),
                          ("1000001/1000001", "metric_invalid"),
                          (None, "metric_invalid")):
            req = request(samples=[sample(0, sharpness=bad), sample(1),
                                   sample(2)])
            self.assert_refused(req, code)

    def test_percentiles_incoherent(self):
        req = request(samples=[
            sample(0, luminance_p05="3/5", luminance_p50="1/2"),
            sample(1), sample(2)])
        self.assert_refused(req, "percentiles_incoherent")

    def test_clipping_sum_over_one(self):
        req = request(samples=[
            sample(0, clip_black_fraction="3/5",
                   clip_white_fraction="3/5"),
            sample(1), sample(2)])
        self.assert_refused(req, "clipping_incoherent")

    def test_endpoint_incoherence(self):
        req = image_request(sample(
            0, mean_luminance="0", luminance_p05="0",
            luminance_p50="0", luminance_p95="0",
            clip_black_fraction="1/2"))
        self.assert_refused(req, "metrics_incoherent")
        req = image_request(sample(0, clip_black_fraction="1",
                                   clip_white_fraction="0"))
        self.assert_refused(req, "metrics_incoherent")

    def test_duplicate_and_non_monotonic_indices(self):
        req = request(samples=[sample(0), sample(0), sample(2)])
        self.assert_refused(req, "duplicate_sample_index")
        req = request(samples=[sample(5), sample(3), sample(9)])
        self.assert_refused(req, "sample_index_not_monotonic")

    def test_sample_index_beyond_frame_count(self):
        req = request(samples=[sample(0), sample(1), sample(240)])
        self.assert_refused(req, "sample_index_out_of_range")

    def test_image_requires_exactly_one_sample(self):
        req = request(samples=[sample(0), sample(1)],
                      asset={"kind": "image", "frame_count": 1})
        self.assert_refused(req, "sample_count_invalid")

    def test_dimensions_incoherent(self):
        self.assert_refused(request(asset={"width": 8}),
                            "dimensions_invalid")
        self.assert_refused(request(asset={"width": 16384,
                                           "height": 16384}),
                            "dimensions_invalid")
        self.assert_refused(request(asset={"width": 16384,
                                           "height": 16}),
                            "dimensions_invalid")
        self.assert_refused(request(asset={"width": "1920"}),
                            "dimensions_invalid")

    def test_color_gamma_coherence(self):
        self.assert_refused(request(asset={"color_space": "rec2020_pq"}),
                            "color_gamma_incoherent")
        self.assert_refused(request(asset={"color_space": "cmyk"}),
                            "unknown_color_space")
        self.assert_refused(request(asset={"gamma": "gamma18"}),
                            "unknown_gamma")

    def test_profile_thresholds_exactly_one(self):
        req = request()
        del req["profile"]
        self.assert_refused(req, "profile_or_thresholds_required")
        req = request()
        req["thresholds"] = {}
        self.assert_refused(req, "profile_or_thresholds_required")
        self.assert_refused(request(profile="cinema"),
                            "unknown_profile")

    def test_threshold_bounds_and_order(self):
        base = {
            "sharpness_min": "1/5", "luminance_min": "1/10",
            "luminance_max": "9/10", "clip_black_max": "1/10",
            "clip_white_max": "1/10", "noise_max": "1/2",
            "max_flagged_fraction": "1/2",
        }
        for patch, code in (
                ({"luminance_min": "9/10"}, "thresholds_incoherent"),
                ({"sharpness_min": "0"}, "threshold_out_of_range"),
                ({"noise_max": "1"}, "threshold_out_of_range"),
                ({"clip_black_max": "1"}, "threshold_out_of_range"),
                ({"max_flagged_fraction": "1"},
                 "threshold_out_of_range")):
            req = image_request()
            del req["profile"]
            req["thresholds"] = {**base, **patch}
            self.assert_refused(req, code)

    def test_too_many_samples(self):
        req = request(samples=[sample(i) for i in range(513)],
                      asset={"frame_count": 1000})
        self.assert_refused(req, "too_many_samples")

    def test_schema_and_kind(self):
        self.assert_refused(request(schema="autre/1"), "schema_invalid")
        self.assert_refused(request(asset={"kind": "audio"}),
                            "kind_invalid")
        self.assert_refused("pas un objet", "request_invalid")
        self.assert_refused(request(samples=[]), "samples_invalid")

    def test_missing_keys(self):
        req = request()
        del req["samples"]
        self.assert_refused(req, "missing_keys")
        bad = sample(0)
        del bad["noise_level"]
        self.assert_refused(request(samples=[bad, sample(1), sample(2)]),
                            "missing_keys")

    def test_non_json_types_refused(self):
        req = request(samples=(sample(0), sample(1), sample(2)))
        self.assert_refused(req, "type_not_allowed")

    def test_giant_integer_and_surrogate_refused_named(self):
        # Critic-loop : ne doit pas fuiter en ValueError/UnicodeError.
        self.assert_refused(request(asset={"width": 10 ** 5000}),
                            "integer_out_of_range")
        self.assert_refused(request(asset={"label": "bad\ud800"}),
                            "string_invalid")

    def test_clipping_mean_bounds_coherence(self):
        # clip_white=3/10 force mean >= 3/10.
        req = image_request(sample(0, mean_luminance="1/10",
                                   luminance_p05="0",
                                   luminance_p50="1/10",
                                   luminance_p95="1/5",
                                   clip_white_fraction="3/10",
                                   clip_black_fraction="0"))
        self.assert_refused(req, "metrics_incoherent")
        # Écrêtage noir majoritaire mais médiane non nulle.
        req = image_request(sample(0, clip_black_fraction="3/5",
                                   clip_white_fraction="0",
                                   mean_luminance="1/5",
                                   luminance_p05="0",
                                   luminance_p50="1/5",
                                   luminance_p95="2/5"))
        self.assert_refused(req, "metrics_incoherent")

    def test_image_sample_index_must_be_zero(self):
        req = request(samples=[sample(5)],
                      asset={"kind": "image"})
        del req["asset"]["frame_count"]
        self.assert_refused(req, "sample_index_invalid")

    def test_prime_denominators_output_stays_bounded(self):
        # Critic-loop : 512 dénominateurs premiers distincts ne
        # doivent pas faire exploser la sortie (pas de moyenne).
        primes = []
        candidate = 999983
        while len(primes) < 64:
            if all(candidate % p for p in range(2, int(candidate ** .5) + 1)):
                primes.append(candidate)
            candidate -= 2
        samples = [sample(i, sharpness=f"1/{p}")
                   for i, p in enumerate(primes)]
        req = request(samples=samples, asset={"frame_count": 1000})
        result = analyze_sharpness_exposure(req)
        self.assertLess(len(json.dumps(result)), 20000)


if __name__ == "__main__":
    unittest.main()
