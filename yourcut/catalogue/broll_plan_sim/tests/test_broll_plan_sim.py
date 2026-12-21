import copy
import unittest

from yourcut.catalogue.broll_plan_sim.contract import plan_broll
from yourcut.catalogue.broll_plan_sim.fixtures import fresh


def codes(result):
    return [e["code"] for e in result["errors"]]


class TestProposal(unittest.TestCase):
    def test_demo_proposal_exact_coverage(self):
        host, req = fresh()
        r = plan_broll(host, req)
        self.assertEqual(r["status"], "proposal_only")
        self.assertFalse(r["rendered"])
        self.assertFalse(r["timeline_modified"])
        self.assertFalse(r["yourcut_credit_required"])
        self.assertEqual(r["insertion_requires"],
                         ["exact_plan", "preview", "human_approval"])
        self.assertEqual(
            [(a["segment_id"], a["asset_id"], a["cover_ms"])
             for a in r["assignments"]],
            [("seg_intro", "asset_ville", 4000),
             ("seg_detail", "asset_main", 3000)])
        self.assertEqual(r["coverage"], {
            "covered_ms": 7000, "total_ms": 9000,
            "coverage_permille": 777, "target_permille": 700,
            "target_met": True})
        self.assertEqual(r["uncovered"], [{
            "segment_id": "seg_sans_candidat", "uncovered_ms": 2000,
            "reason": "no_admissible_candidate"}])
        # cc_by exige un crédit asset ; cc0 non. Aucun crédit YourCut.
        self.assertEqual([c["asset_id"] for c in r["credits"]], ["asset_ville"])
        warn = [w["code"] for w in r["warnings"]]
        self.assertIn("unverified_license_declared", warn)
        self.assertIn("some_segments_uncovered", warn)
        self.assertNotIn("coverage_below_target", warn)

    def test_idempotent_and_non_mutating(self):
        host, req = fresh()
        h0, r0 = copy.deepcopy(host), copy.deepcopy(req)
        a, b = plan_broll(host, req), plan_broll(host, req)
        self.assertEqual(a, b)
        self.assertEqual((host, req), (h0, r0))

    def test_tie_break_stable_by_asset_id(self):
        host, req = fresh()
        twin = copy.deepcopy(host["assets"][0])
        twin["asset_id"] = "asset_aaa"
        host["assets"].append(twin)  # même pertinence 900
        r = plan_broll(host, req)
        self.assertEqual(r["assignments"][0]["asset_id"], "asset_aaa")

    def test_reuse_limit_and_multiple_policy(self):
        host, req = fresh()
        # asset_ville aussi candidat du segment détail (mauvais kind) -> non.
        host["segments"][1]["need_kind"] = "establishing_shot"
        host["assets"][0]["matches"].append(
            {"segment_id": "seg_detail", "relevance_permille": 950})
        host["assets"] = host["assets"][:1]
        r = plan_broll(host, req)  # max_reuse=1
        self.assertEqual(len(r["assignments"]), 1)
        self.assertIn("reuse_limit_reached",
                      [x["reason"] for x in r["rejections"]])
        req["max_reuse_per_asset"] = 2
        r = plan_broll(host, req)
        self.assertEqual(len(r["assignments"]), 2)
        self.assertIn("asset_reused", [w["code"] for w in r["warnings"]])

    def test_multiple_per_segment_fills_exactly(self):
        host, req = fresh()
        host["assets"][0]["duration_ms"] = 2500
        second = copy.deepcopy(host["assets"][0])
        second["asset_id"] = "asset_ville_b"
        second["matches"] = [{"segment_id": "seg_intro",
                              "relevance_permille": 850}]
        host["assets"].append(second)
        r = plan_broll(host, req)  # un seul par besoin par défaut
        self.assertEqual(r["assignments"][0]["cover_ms"], 2500)
        req["allow_multiple_per_segment"] = True
        r = plan_broll(host, req)
        intro = [a for a in r["assignments"]
                 if a["segment_id"] == "seg_intro"]
        self.assertEqual([(a["start_ms"], a["cover_ms"]) for a in intro],
                         [(0, 2500), (2500, 1500)])

    def test_same_asset_not_repeated_within_segment(self):
        host, req = fresh()
        host["assets"][0]["duration_ms"] = 2000
        req["allow_multiple_per_segment"] = True
        req["max_reuse_per_asset"] = 5
        r = plan_broll(host, req)
        intro = [a for a in r["assignments"]
                 if a["segment_id"] == "seg_intro"]
        self.assertEqual(len(intro), 1)

    def test_relevance_zero_never_assigned(self):
        host, req = fresh()
        host["assets"][0]["matches"][0]["relevance_permille"] = 0
        r = plan_broll(host, req)
        self.assertNotIn("asset_ville",
                         [a["asset_id"] for a in r["assignments"]])
        self.assertIn("relevance_zero", [x["reason"] for x in r["rejections"]])

    def test_orientation_and_kind_mismatch_named(self):
        host, req = fresh()
        host["segments"][0]["orientation"] = "portrait"
        r = plan_broll(host, req)
        self.assertIn("orientation_mismatch",
                      [x["reason"] for x in r["rejections"]])

    def test_max_broll_caps_cover(self):
        host, req = fresh()
        req["max_broll_ms"] = 2000
        r = plan_broll(host, req)
        self.assertTrue(all(a["cover_ms"] <= 2000 for a in r["assignments"]))
        self.assertIn("partial_coverage_only",
                      [u["reason"] for u in r["uncovered"]])

    def test_coverage_below_target_warned_not_hidden(self):
        host, req = fresh()
        req["target_coverage_permille"] = 1000
        r = plan_broll(host, req)
        self.assertFalse(r["coverage"]["target_met"])
        self.assertIn("coverage_below_target",
                      [w["code"] for w in r["warnings"]])

    def test_target_met_exact_not_floored(self):
        # 2/3 couvert = 666 permille tronqué, cible 666 : exact >= vrai.
        host, req = fresh()
        host["segments"] = host["segments"][:1]
        host["segments"][0]["duration_ms"] = 3000
        host["assets"] = host["assets"][:1]
        host["assets"][0]["duration_ms"] = 2000
        req["target_coverage_permille"] = 666
        r = plan_broll(host, req)
        self.assertEqual(r["coverage"]["coverage_permille"], 666)
        self.assertTrue(r["coverage"]["target_met"])


class TestLicensePolicies(unittest.TestCase):
    def test_strict_refuses_unknown_unverified_and_nc_by_name(self):
        host, req = fresh()
        req["license_policy"] = "strict_verified"
        host["assets"][0]["license"] = "unknown"
        # asset_main : cc0 mais non vérifiée
        r = plan_broll(host, req)
        reasons = [x["reason"] for x in r["rejections"]]
        self.assertIn("license_unknown_strict_policy", reasons)
        self.assertIn("license_unverified_strict_policy", reasons)
        self.assertEqual(r["assignments"], [])
        host["assets"][0]["license"] = "cc_by_nc"
        r = plan_broll(host, req)
        self.assertIn("license_not_admitted_strict_policy",
                      [x["reason"] for x in r["rejections"]])

    def test_declared_only_refuses_unknown(self):
        host, req = fresh()
        host["assets"][0]["license"] = "unknown"
        r = plan_broll(host, req)
        self.assertIn("license_unknown_declared_only_policy",
                      [x["reason"] for x in r["rejections"]])

    def test_allow_unknown_warns_and_no_credit_claimed(self):
        host, req = fresh()
        req["license_policy"] = "allow_unknown_declared"
        host["assets"][0]["license"] = "unknown"
        r = plan_broll(host, req)
        self.assertIn("asset_ville",
                      [a["asset_id"] for a in r["assignments"]])
        self.assertIn("unknown_license_declared",
                      [w["code"] for w in r["warnings"]])
        self.assertEqual(r["credits"], [])


class TestFailClosed(unittest.TestCase):
    def assert_refused(self, host, req, code):
        r = plan_broll(host, req)
        self.assertEqual(r["status"], "refused")
        self.assertEqual(r["assignments"], [])
        self.assertIn(code, codes(r))
        return r

    def test_unknown_and_forbidden_fields(self):
        host, req = fresh()
        req["surprise"] = 1
        self.assert_refused(host, req, "unknown_field")
        host, req = fresh()
        req["auto_insert"] = True
        self.assert_refused(host, req, "forbidden_field")
        host, req = fresh()
        host["assets"][0]["url"] = "https://example.invalid/x.mp4"
        self.assert_refused(host, req, "forbidden_field")
        host, req = fresh()
        req["generate"] = True
        self.assert_refused(host, req, "forbidden_field")

    def test_path_like_ids_refused(self):
        for bad in ("../secret", "a/b", "https://x", "a.mp4", "", "a b"):
            host, req = fresh()
            host["assets"][0]["asset_id"] = bad
            self.assert_refused(host, req, "invalid_opaque_id")

    def test_bool_and_float_disguises_refused(self):
        host, req = fresh()
        req["max_reuse_per_asset"] = True
        self.assert_refused(host, req, "boolean_disguised_as_int")
        host, req = fresh()
        host["segments"][0]["duration_ms"] = 4000.0
        self.assert_refused(host, req, "ambiguous_float")
        host, req = fresh()
        req["allow_multiple_per_segment"] = 1
        self.assert_refused(host, req, "not_a_boolean")

    def test_overlap_unsorted_duplicates(self):
        host, req = fresh()
        host["segments"][1]["start_ms"] = 3000
        self.assert_refused(host, req, "segments_overlap")
        host, req = fresh()
        host["segments"].reverse()
        self.assert_refused(host, req, "segments_not_sorted")
        host, req = fresh()
        host["assets"].append(copy.deepcopy(host["assets"][0]))
        self.assert_refused(host, req, "duplicate_asset_id")

    def test_incoherent_durations_and_bounds(self):
        host, req = fresh()
        req["min_broll_ms"], req["max_broll_ms"] = 5000, 1000
        self.assert_refused(host, req, "max_broll_below_min")
        host, req = fresh()
        req["target_coverage_permille"] = 1001
        self.assert_refused(host, req, "int_out_of_bounds")
        host, req = fresh()
        host["assets"][0]["license"] = "free-ish"
        self.assert_refused(host, req, "value_not_in_closed_set")

    def test_match_unknown_segment_and_duplicate(self):
        host, req = fresh()
        host["assets"][0]["matches"].append(
            {"segment_id": "seg_fantome", "relevance_permille": 10})
        self.assert_refused(host, req, "match_unknown_segment")
        host, req = fresh()
        host["assets"][0]["matches"].append(
            {"segment_id": "seg_intro", "relevance_permille": 10})
        self.assert_refused(host, req, "duplicate_match_segment")

    def test_empty_segments_and_oversize_refused(self):
        host, req = fresh()
        host["segments"] = []
        self.assert_refused(host, req, "segments_out_of_bounds")
        host, req = fresh()
        host["assets"] = [copy.deepcopy(host["assets"][0])
                          for _ in range(501)]
        self.assert_refused(host, req, "assets_out_of_bounds")

    def test_non_object_root_refused(self):
        r = plan_broll([], {})
        self.assertEqual(r["status"], "refused")
        self.assertEqual(r["assignments"], [])


class TestTruncation(unittest.TestCase):
    def test_truncation_signalled_with_totals(self):
        segments, assets = [], []
        for i in range(150):
            segments.append({
                "segment_id": f"seg_{i}", "start_ms": i * 2000,
                "duration_ms": 2000, "need_kind": "object",
                "orientation": "any"})
            assets.append({
                "asset_id": f"asset_{i}", "kind": "video",
                "visual_kind": "object", "duration_ms": 2000,
                "width_px": 1920, "height_px": 1080, "license": "cc0",
                "license_verified": True,
                "matches": [{"segment_id": f"seg_{i}",
                             "relevance_permille": 500}]})
        host = {"segments": segments, "assets": assets}
        _, req = fresh()
        r = plan_broll(host, req)
        self.assertEqual(r["assignments_total"], 150)
        self.assertEqual(len(r["assignments"]), 100)
        self.assertTrue(r["truncated"])
        self.assertFalse(r["plan_complete_for_review"])
        self.assertEqual(r["coverage"]["covered_ms"], 300000)


if __name__ == "__main__":
    unittest.main()


class TestCriticLoop(unittest.TestCase):
    def test_cyclic_and_huge_inputs_refused_not_crash(self):
        host, req = fresh()
        host["boucle"] = host  # cycle + champ inconnu
        r = plan_broll(host, req)
        self.assertEqual(r["status"], "refused")
        host, req = fresh()
        host["segments"][0]["duration_ms"] = 10 ** 5000
        r = plan_broll(host, req)
        self.assertEqual(r["status"], "refused")
        self.assertIn("int_out_of_bounds", codes(r))

    def test_attacker_key_never_echoed(self):
        host, req = fresh()
        req["../../secret-" + "x" * 500] = 1
        r = plan_broll(host, req)
        self.assertEqual(r["status"], "refused")
        self.assertNotIn("secret", str(r))
        self.assertIn("<invalid_key>", str(r))

    def test_rejections_order_independent_of_asset_order(self):
        host, req = fresh()
        req["license_policy"] = "strict_verified"
        host["assets"][0]["license"] = "unknown"
        a = plan_broll(host, req)
        host["assets"].reverse()
        b = plan_broll(host, req)
        self.assertEqual(a["rejections"], b["rejections"])
        self.assertEqual(a["assignments"], b["assignments"])
