import copy
import unittest

from yourcut.catalogue.script_redundancy_sim import analyze
from yourcut.catalogue.script_redundancy_sim.__main__ import DEMO


def seg(sid, order, words=40, role="body", sentence=15, units=10, fp=None):
    s = {"id": sid, "order": order, "word_count": words, "role": role,
         "longest_sentence_words": sentence, "information_units": units}
    if fp is not None:
        s["fingerprint"] = fp
    return s


def request(segments, similarities=(), **policy_over):
    policy = {"similarity_threshold_permille": 850, "comparison_window": 5,
              "max_segment_words": 80, "max_sentence_words": 25,
              "max_information_density_permille": 600, "exempt_roles": []}
    policy.update(policy_over)
    return {"segments": segments, "similarities": list(similarities),
            "policy": policy}


class DetectionTests(unittest.TestCase):
    def test_demo_exact_near_long_density_and_exempt_recap(self):
        r = analyze(copy.deepcopy(DEMO))
        self.assertEqual(r["status"], "proposal_only")
        self.assertEqual(r["verdict"], "review_required")
        self.assertEqual(r["confidence"], "declared_unverified")
        self.assertFalse(r["applied"])
        self.assertEqual(r["segments_designated_for_deletion"], [])
        types = [a["type"] for a in r["alerts"]]
        # intro=repete (empreinte), intro~corps 860 ; recap exempté.
        self.assertEqual(types.count("redundancy_pair"), 2)
        self.assertIn("long_segment", types)
        self.assertIn("long_sentence", types)
        self.assertIn("high_information_density", types)
        self.assertEqual(r["coverage"]["exempt_pairs_skipped"], 2)
        exact = [a for a in r["alerts"]
                 if a["type"] == "redundancy_pair" and a["exact"]]
        self.assertEqual(exact[0]["segment_ids"], ["seg-intro", "seg-repete"])
        self.assertEqual(exact[0]["severity"], "high")

    def test_threshold_boundary_included_below_excluded(self):
        segs = [seg("a", 0), seg("b", 1), seg("c", 2)]
        sims = [{"a": "a", "b": "b", "similarity_permille": 850},
                {"a": "a", "b": "c", "similarity_permille": 849}]
        r = analyze(request(segs, sims))
        self.assertEqual(r["counters"]["redundancy_pairs"], 1)

    def test_complete_linkage_no_chaining(self):
        # A-B et B-C au seuil, A-C sous le seuil : pas de groupe A,B,C,
        # mais les deux arêtes restent des alertes de paire.
        segs = [seg("a", 0), seg("b", 1), seg("c", 2)]
        sims = [{"a": "a", "b": "b", "similarity_permille": 900},
                {"a": "b", "b": "c", "similarity_permille": 900},
                {"a": "a", "b": "c", "similarity_permille": 500}]
        r = analyze(request(segs, sims))
        self.assertEqual(r["counters"]["redundancy_pairs"], 2)
        for group in r["groups"]:
            self.assertNotEqual(group["segment_ids"], ["a", "b", "c"])
        self.assertEqual(r["groups"][0]["segment_ids"], ["a", "b"])

    def test_complete_group_of_three(self):
        segs = [seg(x, i, fp="c" * 32) for i, x in enumerate("abc")]
        r = analyze(request(segs))
        self.assertEqual(r["groups_total"], 1)
        self.assertEqual(r["groups"][0]["segment_ids"], ["a", "b", "c"])
        self.assertTrue(r["groups"][0]["exact_fingerprint"])
        self.assertEqual(r["counters"]["redundancy_pairs"], 3)

    def test_no_alert_is_never_safe_and_coverage_shown(self):
        r = analyze(request([seg("a", 0), seg("b", 1)]))
        self.assertEqual(r["verdict"], "no_alert_on_declared_data")
        self.assertNotIn("safe", str(r).lower())
        self.assertEqual(r["coverage"]["segments_without_fingerprint"], 2)
        self.assertEqual(r["coverage"]["compared_pairs"], 0)
        self.assertEqual(r["coverage"]["possible_pairs_in_window"], 1)

    def test_exempt_role_still_checked_for_length(self):
        segs = [seg("r", 0, words=200, role="recap", sentence=20, units=10)]
        r = analyze(request(segs, exempt_roles=["recap"]))
        self.assertEqual(r["counters"]["long_segments"], 1)

    def test_density_exact_cross_product_not_floor(self):
        # 61/100 = 610 permille > 600 ; et cas limite 3/5 = 600 non alerté.
        segs = [seg("a", 0, words=100, sentence=10, units=61),
                seg("b", 1, words=50, sentence=10, units=30)]
        r = analyze(request(segs, max_segment_words=200))
        self.assertEqual(r["counters"]["high_density_segments"], 1)

    def test_truncation_signalled_with_totals(self):
        segs = [seg(f"s{i}", i, words=200, sentence=20, units=10)
                for i in range(150)]
        r = analyze(request(segs))
        self.assertEqual(r["alerts_total"], 150)
        self.assertEqual(len(r["alerts"]), 100)
        self.assertTrue(r["alerts_truncated"])
        self.assertEqual(r["alerts_omitted"], 50)
        self.assertEqual(r["counters"]["long_segments"], 150)

    def test_groups_truncation_signalled(self):
        segs = []
        for i in range(60):
            fp = f"{i:032x}"
            segs.append(seg(f"a{i}", 2 * i, fp=fp))
            segs.append(seg(f"b{i}", 2 * i + 1, fp=fp))
        r = analyze(request(segs, comparison_window=1))
        self.assertEqual(r["groups_total"], 60)
        self.assertEqual(len(r["groups"]), 50)
        self.assertTrue(r["groups_truncated"])
        self.assertEqual(r["groups_omitted"], 10)

    def test_exact_repeat_outside_window_not_alerted(self):
        # La fenêtre gouverne aussi l'exact : un rappel lointain déclaré
        # hors fenêtre n'est pas signalé (choix de politique documenté).
        segs = [seg("a", 0, fp="e" * 32), seg("x", 1), seg("y", 2),
                seg("b", 3, fp="e" * 32)]
        r = analyze(request(segs, comparison_window=2))
        self.assertEqual(r["counters"]["redundancy_pairs"], 0)
        self.assertEqual(r["verdict"], "no_alert_on_declared_data")

    def test_idempotent_and_non_mutating(self):
        req = copy.deepcopy(DEMO)
        snapshot = copy.deepcopy(req)
        self.assertEqual(analyze(req), analyze(req))
        self.assertEqual(req, snapshot)


class RefusalTests(unittest.TestCase):
    def assertRefused(self, req, code):
        r = analyze(req)
        self.assertEqual(r["status"], "refused", r)
        self.assertEqual(r["code"], code, r)
        self.assertNotIn("alerts", r)  # aucun résultat partiel

    def test_raw_text_refused_without_echo(self):
        req = request([seg("a", 0)])
        req["segments"][0]["text"] = "SECRET-TEXT-XYZ"
        r = analyze(req)
        self.assertEqual(r["code"], "raw_text_not_accepted")
        self.assertNotIn("SECRET-TEXT-XYZ", str(r))

    def test_rewrite_delete_path_unknown_fields(self):
        for key, code in [("auto_rewrite", "auto_rewrite_forbidden"),
                          ("segments_to_delete", "auto_delete_forbidden"),
                          ("output_path", "path_forbidden"),
                          ("whatever", "unknown_field")]:
            req = request([seg("a", 0)])
            req[key] = True
            self.assertRefused(req, code)

    def test_unknown_field_name_not_echoed(self):
        req = request([seg("a", 0)])
        req["/etc/secret-name"] = 1
        r = analyze(req)
        self.assertEqual(r["code"], "unknown_field")
        self.assertNotIn("secret-name", str(r))

    def test_bool_and_float_disguised_integers(self):
        for bad in (True, 850.0, "850"):
            req = request([seg("a", 0), seg("b", 1)],
                          [{"a": "a", "b": "b", "similarity_permille": bad}])
            self.assertRefused(req, "expected_exact_integer")

    def test_similarity_out_of_bounds(self):
        req = request([seg("a", 0), seg("b", 1)],
                      [{"a": "a", "b": "b", "similarity_permille": 1001}])
        self.assertRefused(req, "integer_out_of_bounds")

    def test_duplicate_and_conflicting_pairs_asymmetry(self):
        base = [seg("a", 0), seg("b", 1)]
        dup = [{"a": "a", "b": "b", "similarity_permille": 900}] * 2
        self.assertRefused(request(base, dup), "duplicate_similarity_pair")
        conflict = [{"a": "a", "b": "b", "similarity_permille": 900},
                    {"a": "a", "b": "b", "similarity_permille": 800}]
        self.assertRefused(request(base, conflict),
                           "conflicting_similarity_pair")
        reversed_pair = [{"a": "b", "b": "a", "similarity_permille": 900}]
        self.assertRefused(request(base, reversed_pair),
                           "non_canonical_pair_order")

    def test_fingerprint_similarity_conflict(self):
        segs = [seg("a", 0, fp="d" * 32), seg("b", 1, fp="d" * 32)]
        sims = [{"a": "a", "b": "b", "similarity_permille": 900}]
        self.assertRefused(request(segs, sims),
                           "fingerprint_similarity_conflict")

    def test_duplicate_id_and_non_monotone_order(self):
        self.assertRefused(request([seg("a", 0), seg("a", 1)]),
                           "duplicate_segment_id")
        self.assertRefused(request([seg("a", 5), seg("b", 5)]),
                           "order_not_monotone")
        self.assertRefused(request([seg("a", 5), seg("b", 2)]),
                           "order_not_monotone")

    def test_path_like_id_and_unnormalized_fingerprint(self):
        self.assertRefused(request([seg("../a", 0)]),
                           "path_like_value_refused")
        self.assertRefused(request([seg("a", 0, fp="A" * 32)]),
                           "fingerprint_not_normalized")
        self.assertRefused(request([seg("a", 0, fp="abc def")]),
                           "fingerprint_not_normalized")

    def test_outside_window_unknown_segment_self_pair(self):
        segs = [seg(x, i) for i, x in enumerate("abcd")]
        self.assertRefused(
            request(segs, [{"a": "a", "b": "d",
                            "similarity_permille": 900}],
                    comparison_window=2),
            "similarity_outside_window")
        self.assertRefused(
            request(segs, [{"a": "a", "b": "zz",
                            "similarity_permille": 900}]),
            "unknown_segment_in_pair")
        self.assertRefused(
            request(segs, [{"a": "a", "b": "a",
                            "similarity_permille": 900}]),
            "self_similarity_pair")

    def test_incoherent_segment_and_policy(self):
        self.assertRefused(request([seg("a", 0, words=10, sentence=11)]),
                           "sentence_longer_than_segment")
        self.assertRefused(request([seg("a", 0, words=10, sentence=5,
                                        units=11)]),
                           "information_units_exceed_words")
        self.assertRefused(
            request([seg("a", 0)], max_segment_words=20,
                    max_sentence_words=25),
            "policy_incoherent")
        self.assertRefused(request([seg("a", 0, role="hook")]),
                           "invalid_role")
        self.assertRefused(request([seg("a", 0)],
                                   exempt_roles=["recap", "recap"]),
                           "invalid_exempt_roles")

    def test_bounds_and_shapes(self):
        self.assertRefused(request([]), "empty_segments")
        self.assertRefused(request([seg(f"s{i}", i) for i in range(201)]),
                           "too_many_segments")
        self.assertRefused("not-a-dict", "expected_object")
        req = request([seg("a", 0)])
        del req["policy"]["comparison_window"]
        self.assertRefused(req, "missing_field")
        req = request([seg("a", 0)])
        req["segments"] = (seg("a", 0),)  # tuple : forme JSON seulement
        self.assertRefused(req, "expected_segment_list")
        self.assertRefused(request([seg("x" * 100_000, 0)]),
                           "invalid_opaque_id")
        self.assertRefused(request([seg("a", 0, fp="a" * 100_000)]),
                           "invalid_fingerprint")


if __name__ == "__main__":
    unittest.main()
