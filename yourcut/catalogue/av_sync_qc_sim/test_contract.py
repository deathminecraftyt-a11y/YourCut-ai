"""Tests du contrat QC déclaratif synchronisation audio-vidéo.

Fixtures calculées à la main, rationnels exacts uniquement.
"""

import copy
import json
import unittest

from .contract import (
    HOST_SCHEMA,
    REQUEST_SCHEMA,
    AvSyncQcError,
    evaluate_av_sync_qc,
)


def r(num, den=1):
    return {"num": num, "den": den}


def marker(mid, video, offset=None, audio=None, kind="mouth_closure",
           confidence=None):
    m = {
        "marker_id": mid,
        "kind": kind,
        "video_time_seconds": video,
        "confidence": confidence if confidence is not None else r(19, 20),
    }
    if offset is not None:
        m["offset_seconds"] = offset
    if audio is not None:
        m["audio_time_seconds"] = audio
    return m


def host(markers, duration=None, asset_id="asset-1"):
    return {
        "schema": HOST_SCHEMA,
        "asset_id": asset_id,
        "duration_seconds": duration if duration is not None else r(120),
        "markers": markers,
    }


def request(tolerance=None, max_drift=None, policy="propose_constant_shift",
            **extra):
    req = {
        "schema": REQUEST_SCHEMA,
        "tolerance_seconds": tolerance if tolerance is not None else r(1, 25),
        "max_drift_seconds": max_drift if max_drift is not None else r(1, 20),
        "correction_policy": policy,
    }
    req.update(extra)
    return req


def constant_host():
    # Offsets tous 1/4 s : médiane 1/4, dérive 0, span 80.
    return host([
        marker("m1", r(10), offset=r(1, 4)),
        marker("m2", r(40), audio=r(161, 4), kind="sound_onset"),
        marker("m3", r(90), offset=r(2, 8), kind="clap", confidence=r(1)),
    ])


class VerdictsAndStatistics(unittest.TestCase):
    def test_constant_offset_candidate_never_applied(self):
        report = evaluate_av_sync_qc(constant_host(), request())
        self.assertEqual(report["verdict"], "constant_offset_declared")
        self.assertEqual(report["measurement_status"], "declared_unverified")
        self.assertIs(report["applied"], False)
        self.assertIs(report["auto_correction"], False)
        self.assertIs(report["deletion_proposed"], False)
        stats = report["statistics"]
        self.assertEqual(stats["offset_median_seconds"], r(1, 4))
        self.assertEqual(stats["offset_min_seconds"], r(1, 4))
        self.assertEqual(stats["offset_max_seconds"], r(1, 4))
        self.assertEqual(stats["drift_first_to_last_seconds"], r(0))
        self.assertEqual(stats["drift_span_seconds"], r(80))
        self.assertEqual(stats["drift_slope_ppm"], r(0))
        self.assertEqual(stats["proportion_within_tolerance"], r(0))
        self.assertEqual(
            stats["proportion_within_tolerance_of_median"], r(1))
        candidate = report["candidate"]
        self.assertEqual(candidate["kind"], "constant_shift_candidate")
        self.assertEqual(candidate["shift_seconds"], r(-1, 4))
        self.assertIs(candidate["applied"], False)
        self.assertEqual(candidate["requires"],
                         ["exact_plan", "preview", "human_approval"])

    def test_in_sync_declared_no_candidate(self):
        h = host([
            marker("a", r(0), offset=r(0)),
            marker("b", r(50), offset=r(1, 50)),
            marker("c", r(100), offset=r(-1, 50)),
        ])
        report = evaluate_av_sync_qc(h, request())
        self.assertEqual(report["verdict"], "in_sync_declared")
        self.assertIsNone(report["candidate"])
        self.assertEqual(
            report["statistics"]["proportion_within_tolerance"], r(1))
        self.assertEqual(
            report["statistics"]["drift_first_to_last_seconds"], r(-1, 50))

    def test_tolerance_boundary_inclusive(self):
        h = host([marker("a", r(10), offset=r(1, 25)),
                  marker("b", r(20), offset=r(-1, 25))])
        report = evaluate_av_sync_qc(h, request(max_drift=r(1)))
        self.assertEqual(report["verdict"], "in_sync_declared")

    def test_drift_exact_slope_and_review_only(self):
        # Offset 0 à t=0, 1/2 à t=100 : dérive 1/2, pente 1/200 = 5000 ppm.
        h = host([marker("a", r(0), offset=r(0)),
                  marker("b", r(100), offset=r(1, 2))])
        report = evaluate_av_sync_qc(h, request())
        self.assertEqual(report["verdict"], "drift_to_review_declared")
        stats = report["statistics"]
        self.assertEqual(stats["drift_first_to_last_seconds"], r(1, 2))
        self.assertEqual(stats["drift_slope_seconds_per_second"], r(1, 200))
        self.assertEqual(stats["drift_slope_ppm"], r(5000))
        self.assertEqual(report["candidate"]["kind"], "review_only")
        self.assertIn("drift_exceeds_max_declared", report["warnings"])

    def test_drift_exactly_at_max_not_drift_verdict(self):
        h = host([marker("a", r(10), offset=r(1, 4)),
                  marker("b", r(20), offset=r(3, 10))])  # dérive 1/20 = max
        report = evaluate_av_sync_qc(h, request(tolerance=r(1, 10)))
        self.assertEqual(report["verdict"], "constant_offset_declared")

    def test_even_median_exact(self):
        h = host([
            marker("a", r(0), offset=r(0)),
            marker("b", r(10), offset=r(1, 10)),
            marker("c", r(20), offset=r(1, 5)),
            marker("d", r(30), offset=r(3, 10)),
        ])
        report = evaluate_av_sync_qc(
            h, request(tolerance=r(1), max_drift=r(1)))
        self.assertEqual(
            report["statistics"]["offset_median_seconds"], r(3, 20))

    def test_worst_marker_tie_breaks_to_latest(self):
        h = host([marker("a", r(10), offset=r(1, 2)),
                  marker("b", r(20), offset=r(-1, 2))])
        report = evaluate_av_sync_qc(h, request(max_drift=r(2)))
        self.assertEqual(report["worst_marker"]["marker_id"], "b")
        self.assertEqual(report["worst_marker"]["offset_seconds"], r(-1, 2))

    def test_low_declared_confidence_forces_inconclusive(self):
        h = host([marker("a", r(10), offset=r(0), confidence=r(1, 5)),
                  marker("b", r(20), offset=r(0))])
        report = evaluate_av_sync_qc(h, request())
        self.assertEqual(report["verdict"], "inconclusive_declared")
        self.assertEqual(report["candidate"]["kind"], "review_only")

    def test_confidence_floor_boundary_not_inconclusive(self):
        h = host([marker("a", r(10), offset=r(0), confidence=r(3, 10)),
                  marker("b", r(20), offset=r(0), confidence=r(3, 10))])
        report = evaluate_av_sync_qc(h, request())
        self.assertEqual(report["verdict"], "in_sync_declared")
        self.assertIn("low_declared_confidence:a", report["warnings"])

    def test_dispersed_middle_marker_is_inconclusive_not_drift(self):
        # Dérive premier->dernier nulle, repère médian à 1 s : dispersé,
        # pas une dérive. Aucun candidat de décalage constant.
        h = host([marker("a", r(10), offset=r(0)),
                  marker("b", r(20), offset=r(1)),
                  marker("c", r(30), offset=r(0))])
        report = evaluate_av_sync_qc(h, request())
        self.assertEqual(report["verdict"], "inconclusive_declared")
        self.assertEqual(report["candidate"]["kind"], "review_only")
        self.assertEqual(
            report["statistics"]["offset_spread_seconds"], r(1))

    def test_short_drift_span_warned(self):
        h = host([marker("a", r(10), offset=r(0)),
                  marker("b", r(21, 2), offset=r(0))])  # span 1/2 s
        report = evaluate_av_sync_qc(h, request())
        self.assertIn("short_drift_span_declared", report["warnings"])

    def test_policy_none_and_review_only(self):
        report = evaluate_av_sync_qc(constant_host(), request(policy="none"))
        self.assertIsNone(report["candidate"])
        report = evaluate_av_sync_qc(
            constant_host(), request(policy="propose_review_only"))
        self.assertEqual(report["candidate"]["kind"], "review_only")

    def test_audio_time_and_offset_forms_same_report_id(self):
        by_offset = host([marker("a", r(10), offset=r(1, 4)),
                          marker("b", r(20), offset=r(1, 4))])
        by_audio = host([marker("a", r(10), audio=r(41, 4)),
                         marker("b", r(20), audio=r(81, 4))])
        self.assertEqual(
            evaluate_av_sync_qc(by_offset, request())["report_id"],
            evaluate_av_sync_qc(by_audio, request())["report_id"])

    def test_idempotent_non_mutating_no_floats(self):
        h, req = constant_host(), request()
        h_copy, req_copy = copy.deepcopy(h), copy.deepcopy(req)
        first = evaluate_av_sync_qc(h, req)
        second = evaluate_av_sync_qc(h, req)
        self.assertEqual(first, second)
        self.assertEqual(h, h_copy)
        self.assertEqual(req, req_copy)

        def no_floats(obj):
            if isinstance(obj, float):
                return False
            if isinstance(obj, dict):
                return all(no_floats(v) for v in obj.values())
            if isinstance(obj, list):
                return all(no_floats(v) for v in obj)
            return True

        self.assertTrue(no_floats(first))
        json.dumps(first)  # sérialisable tel quel

    def test_warnings_bounded_sorted_truncation_signalled(self):
        markers = [marker(f"m{i:02d}", r(i * 5), offset=r(1),
                          confidence=r(1, 2)) for i in range(20)]
        report = evaluate_av_sync_qc(host(markers, duration=r(200)),
                                     request())
        # 20 hors tolérance + 20 confiance basse = 40, 16 montrés triés.
        self.assertEqual(report["warnings_total"], 40)
        self.assertEqual(len(report["warnings"]), 16)
        self.assertTrue(report["warnings_truncated"])
        self.assertEqual(report["warnings"], sorted(report["warnings"]))

    def test_markers_truncation_signalled_with_total(self):
        markers = [marker(f"m{i:02d}", r(i), offset=r(0), confidence=r(1))
                   for i in range(70)]
        report = evaluate_av_sync_qc(host(markers), request())
        self.assertEqual(report["markers_total"], 70)
        self.assertEqual(len(report["markers"]), 64)
        self.assertTrue(report["markers_truncated"])
        self.assertEqual(report["verdict"], "in_sync_declared")


class Refusals(unittest.TestCase):
    def assert_refused(self, code, h, req=None):
        with self.assertRaises(AvSyncQcError) as ctx:
            evaluate_av_sync_qc(h, req if req is not None else request())
        self.assertEqual(ctx.exception.code, code)

    def test_unknown_keys_everywhere(self):
        h = constant_host(); h["extra"] = 1
        self.assert_refused("unknown_key", h)
        h = constant_host(); h["markers"][0]["note"] = "x"
        self.assert_refused("unknown_key", h)
        self.assert_refused("unknown_key", constant_host(),
                            request(extra=1))

    def test_identity_path_auto_fields_named(self):
        h = constant_host(); h["markers"][0]["speaker_id"] = "x"
        self.assert_refused("identity_field_forbidden", h)
        h = constant_host(); h["file_path"] = "/tmp/a.mp4"
        self.assert_refused("path_field_forbidden", h)
        self.assert_refused("auto_correction_forbidden", constant_host(),
                            request(auto_apply=True))
        self.assert_refused("auto_correction_forbidden", constant_host(),
                            request(policy="auto_apply"))
        self.assert_refused("auto_correction_forbidden", constant_host(),
                            request(policy="AUTO"))

    def test_asset_id_must_be_opaque_not_path(self):
        self.assert_refused("invalid_opaque_id",
                            host(constant_host()["markers"],
                                 asset_id="../etc/passwd"))
        self.assert_refused("invalid_opaque_id",
                            host(constant_host()["markers"], asset_id="a/b"))

    def test_floats_bools_strings_refused(self):
        for bad in (0.25, True, "1/4", None):
            h = host([marker("a", r(10), offset=bad),
                      marker("b", r(20), offset=r(0))])
            with self.assertRaises(AvSyncQcError):
                evaluate_av_sync_qc(h, request())
        h = host([marker("a", r(10), offset={"num": True, "den": 4}),
                  marker("b", r(20), offset=r(0))])
        self.assert_refused("not_exact_rational", h)
        h = host([marker("a", r(10), offset={"num": 1, "den": 0}),
                  marker("b", r(20), offset=r(0))])
        self.assert_refused("not_exact_rational", h)
        self.assert_refused("not_an_object", constant_host(),
                            request(tolerance=0.04))

    def test_marker_audio_xor_offset(self):
        h = host([marker("a", r(10), offset=r(0), audio=r(10)),
                  marker("b", r(20), offset=r(0))])
        self.assert_refused("marker_audio_xor_offset", h)
        h = host([marker("a", r(10)), marker("b", r(20), offset=r(0))])
        self.assert_refused("marker_audio_xor_offset", h)

    def test_non_monotonic_duplicate_out_of_duration(self):
        h = host([marker("a", r(20), offset=r(0)),
                  marker("b", r(10), offset=r(0))])
        self.assert_refused("markers_not_monotonic", h)
        h = host([marker("a", r(10), offset=r(0)),
                  marker("b", r(10), offset=r(0))])
        self.assert_refused("duplicate_marker_time", h)
        h = host([marker("a", r(10), offset=r(0)),
                  marker("a", r(20), offset=r(0))])
        self.assert_refused("duplicate_marker", h)
        h = host([marker("a", r(10), offset=r(0)),
                  marker("b", r(121), offset=r(0))])
        self.assert_refused("marker_out_of_duration", h)
        # Instant audio dérivé hors durée (119 + 2 > 120).
        h = host([marker("a", r(10), offset=r(0)),
                  marker("b", r(119), offset=r(2))])
        self.assert_refused("marker_out_of_duration", h)
        # Audio qui recule alors que la vidéo avance.
        h = host([marker("a", r(10), offset=r(5)),
                  marker("b", r(11), offset=r(0))])
        self.assert_refused("audio_not_monotonic", h)

    def test_confidence_and_bounds(self):
        h = host([marker("a", r(10), offset=r(0), confidence=r(3, 2)),
                  marker("b", r(20), offset=r(0))])
        self.assert_refused("confidence_out_of_bounds", h)
        h = host([marker("a", r(10), offset=r(31)),
                  marker("b", r(60), offset=r(0))])
        self.assert_refused("offset_out_of_bounds", h)
        self.assert_refused("tolerance_out_of_bounds", constant_host(),
                            request(tolerance=r(0)))
        self.assert_refused("tolerance_out_of_bounds", constant_host(),
                            request(tolerance=r(3)))
        self.assert_refused("max_drift_out_of_bounds", constant_host(),
                            request(max_drift=r(-1, 10)))
        self.assert_refused("marker_count_out_of_bounds",
                            host([marker("a", r(10), offset=r(0))]))
        many = [marker(f"m{i}", r(i), offset=r(0)) for i in range(257)]
        self.assert_refused("marker_count_out_of_bounds",
                            host(many, duration=r(1000)))

    def test_closed_enums_and_schemas(self):
        h = host([marker("a", r(10), offset=r(0), kind="face_match"),
                  marker("b", r(20), offset=r(0))])
        self.assert_refused("unknown_marker_kind", h)
        self.assert_refused("unknown_correction_policy", constant_host(),
                            request(policy="shift"))
        self.assert_refused("unknown_verdict", constant_host(),
                            request(claimed_verdict="safe"))
        h = constant_host(); h["schema"] = "yourcut.other/1"
        self.assert_refused("unknown_schema", h)

    def test_optimistic_claimed_verdict_refused(self):
        self.assert_refused(
            "claimed_verdict_not_supported", constant_host(),
            request(claimed_verdict="in_sync_declared"))
        # Revendiquer plus prudent que le calcul est accepté, jamais cru :
        # le verdict émis reste le verdict calculé.
        report = evaluate_av_sync_qc(
            constant_host(), request(claimed_verdict="inconclusive_declared"))
        self.assertEqual(report["verdict"], "constant_offset_declared")

    def test_exotic_types_refused_cleanly(self):
        # Passe critique : types exotiques, pas d'exception non nommée.
        self.assert_refused("not_an_object", ["pas", "un", "objet"])
        self.assert_refused("not_an_object", constant_host(), req="x")
        h = constant_host(); h["markers"] = {"a": 1}
        self.assert_refused("not_a_list", h)
        h = host([marker("a", r(10), offset=r(0), kind=["clap"]),
                  marker("b", r(20), offset=r(0))])
        self.assert_refused("unknown_marker_kind", h)
        self.assert_refused("unknown_correction_policy", constant_host(),
                            request(policy=True))
        self.assert_refused("unknown_verdict", constant_host(),
                            request(claimed_verdict=True))
        h = constant_host(); h[1] = "clé entière"
        self.assert_refused("non_string_key", h)

    def test_deep_nesting_and_huge_list_refused_named(self):
        nested = current = {}
        for _ in range(30):
            current["x"] = {}
            current = current["x"]
        h = constant_host(); h["markers"][0]["confidence"] = nested
        self.assert_refused("structure_too_deep", h)
        h = constant_host(); h["markers"] = [{}] * 5000
        self.assert_refused("structure_too_large", h)


if __name__ == "__main__":
    unittest.main()
