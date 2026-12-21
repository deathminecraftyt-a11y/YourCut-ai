"""Tests du contrat QC noir/blanc/gelé — logique pure, aucun média."""

import copy
import unittest

from yourcut.catalogue.black_freeze_qc_sim.contract import (
    MAX_SEGMENTS,
    BlackFreezeQcError,
    evaluate,
)


def r(num, den=1):
    return {"num": num, "den": den}


def segment(start, end, kind="noir", luminance=None, variation=None,
            intention="transition"):
    if luminance is None:
        luminance = r(1, 50) if kind == "noir" else (
            r(49, 50) if kind == "blanc" else r(1, 2))
    if variation is None:
        variation = r(1, 200) if kind == "gele" else r(0)
    return {"start": start, "end": end, "kind": kind,
            "luminance": luminance, "variation": variation,
            "intention": intention}


def request(segments=(), **overrides):
    req = {
        "schema": "yourcut.black-freeze-qc/1",
        "asset_id": "asset-1",
        "duration": r(60),
        "thresholds": {"transition": r(2), "effet": r(5), "inconnu": r(1)},
        "max_review_items": 10,
        "review_only": True,
        "segments": list(segments),
    }
    req.update(overrides)
    return req


class BlackFreezeQcTest(unittest.TestCase):
    def assertRefused(self, code, req):
        with self.assertRaises(BlackFreezeQcError) as ctx:
            evaluate(req)
        self.assertEqual(ctx.exception.code, code)

    # --- calculs exacts / verdicts -------------------------------------
    def test_empty_is_conforme_with_warning(self):
        report = evaluate(request())
        self.assertEqual(report["verdict"], "conforme")
        self.assertEqual(report["warnings"], ["aucun_segment_declare"])
        self.assertIsNone(report["longest_segment"])
        self.assertEqual(report["total_declared_duration"], r(0))
        self.assertEqual(report["declared_ratio"], r(0))
        self.assertEqual(report["by_kind"]["gele"],
                         {"count": 0, "duration": r(0)})

    def test_exact_totals_by_kind_and_longest_tie_first(self):
        report = evaluate(request([
            segment(r(0), r(3, 2)),                              # noir 1,5
            segment(r(3, 2), r(3), kind="blanc"),                # blanc 1,5 adjacent OK
            segment(r(10), r(23, 2), kind="gele",
                    intention="effet"),                          # gelé 1,5
        ]))
        self.assertEqual(report["total_declared_duration"], r(9, 2))
        self.assertEqual(report["declared_ratio"], r(3, 40))
        for kind in ("noir", "blanc", "gele"):
            self.assertEqual(report["by_kind"][kind],
                             {"count": 1, "duration": r(3, 2)})
        self.assertEqual(report["longest_segment"]["index"], 0)  # égalité
        self.assertEqual(report["verdict"], "conforme")

    def test_threshold_equality_is_conforme_strict_over_only(self):
        report = evaluate(request([segment(r(0), r(2))]))  # = seuil transition
        self.assertEqual(report["verdict"], "conforme")
        self.assertEqual(report["over_threshold_count"], 0)

    def test_over_known_intention_is_a_revoir_with_exact_excess(self):
        report = evaluate(request([segment(r(0), r(7, 3))]))  # 7/3 > 2
        self.assertEqual(report["verdict"], "a_revoir")
        item = report["review_proposal"]["items"][0]
        self.assertEqual(item["excess"], r(1, 3))
        self.assertEqual(item["raison"], "depassement_seuil")
        self.assertFalse(report["review_proposal"]["suppression_designee"])
        self.assertFalse(report["review_proposal"]["coupe_automatique"])
        self.assertEqual(report["review_proposal"]["action"],
                         "revue_humaine_seulement")

    def test_over_unknown_intention_is_non_conforme(self):
        report = evaluate(request([
            segment(r(0), r(3), intention="effet"),        # a_revoir seul
            segment(r(10), r(23, 2), kind="gele",
                    intention="inconnu"),                  # 1,5 > 1
        ]))
        self.assertEqual(report["verdict"], "non_conforme")
        self.assertIn("intention_inconnue_presente", report["warnings"])

    def test_review_truncation_signaled(self):
        segs = [segment(r(i * 10), r(i * 10 + 3)) for i in range(4)]
        report = evaluate(request(segs, max_review_items=2))
        proposal = report["review_proposal"]
        self.assertEqual(proposal["items_total"], 4)
        self.assertEqual(len(proposal["items"]), 2)
        self.assertTrue(proposal["truncated"])
        self.assertEqual(proposal["omitted_count"], 2)
        self.assertEqual(report["over_threshold_count"], 4)

    def test_high_coverage_warning(self):
        report = evaluate(request([
            segment(r(0), r(7), intention="effet")]))  # 7/60 > 1/10, > seuil 5
        self.assertIn("part_importante_de_la_duree", report["warnings"])
        self.assertFalse(report["warnings_truncated"])

    def test_idempotent_and_non_mutating(self):
        req = request([segment(r(0), r(3))])
        snapshot = copy.deepcopy(req)
        first, second = evaluate(req), evaluate(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)

    # --- refus nommés ----------------------------------------------------
    def test_unknown_missing_and_schema(self):
        req = request(); req["extra"] = 1
        self.assertRefused("unknown_keys", req)
        req = request(); del req["segments"]
        self.assertRefused("missing_keys", req)
        self.assertRefused("invalid_schema", request(schema="autre/1"))
        seg = segment(r(0), r(1)); seg["note"] = "libre"
        self.assertRefused("unknown_keys", request([seg]))

    def test_path_and_auto_cut_keys_refused_anywhere(self):
        req = request(); req["path"] = "/tmp/x.mp4"
        self.assertRefused("chemin_interdit", req)
        seg = segment(r(0), r(1)); seg["auto_cut"] = False
        self.assertRefused("coupe_automatique_interdite", request([seg]))
        seg = segment(r(0), r(1)); seg["delete"] = True
        self.assertRefused("coupe_automatique_interdite", request([seg]))
        self.assertRefused("invalid_asset_id",
                           request(asset_id="../etc/passwd"))
        self.assertRefused("invalid_asset_id",
                           request(asset_id="https://x/y"))

    def test_review_only_must_be_exact_true(self):
        self.assertRefused("revue_seulement_requise",
                           request(review_only=1))
        self.assertRefused("revue_seulement_requise",
                           request(review_only=False))

    def test_floats_and_disguised_booleans_refused(self):
        self.assertRefused("flottant_ambigu", request(duration=60.0))
        seg = segment(0.0, r(1))
        self.assertRefused("flottant_ambigu", request([seg]))
        self.assertRefused("flottant_ambigu",
                           request(max_review_items=2.0))
        self.assertRefused("booleen_deguise",
                           request(max_review_items=True))
        seg = segment({"num": True, "den": 1}, r(1))
        self.assertRefused("booleen_deguise", request([seg]))

    def test_non_canonical_and_huge_rationals_refused(self):
        self.assertRefused("rationnel_non_canonique",
                           request(duration=r(120, 2)))
        self.assertRefused("rationnel_non_canonique",
                           request(duration=r(0, 5)))
        self.assertRefused("rationnel_non_canonique",
                           request(duration=r(60, -1)))
        self.assertRefused("rationnel_hors_bornes",
                           request(duration=r(10 ** 16)))
        self.assertRefused("invalid_duration", request(duration=r(0)))
        self.assertRefused("invalid_duration",
                           request(duration=r(43201)))

    def test_closed_vocabularies(self):
        self.assertRefused("invalid_kind",
                           request([segment(r(0), r(1), kind="gris")]))
        self.assertRefused(
            "invalid_intention",
            request([segment(r(0), r(1), intention="artistique")]))

    def test_measure_coherence_with_kind(self):
        self.assertRefused("luminance_incoherente_avec_type", request([
            segment(r(0), r(1), luminance=r(1, 2))]))          # noir clair
        self.assertRefused("luminance_incoherente_avec_type", request([
            segment(r(0), r(1), kind="blanc", luminance=r(1, 2))]))
        self.assertRefused("variation_incoherente_avec_type", request([
            segment(r(0), r(1), kind="gele", variation=r(1, 2))]))
        self.assertRefused("luminance_hors_bornes", request([
            segment(r(0), r(1), luminance=r(3, 2))]))
        # bornes inclusives exactes acceptées
        evaluate(request([segment(r(0), r(1), luminance=r(1, 20))]))
        evaluate(request([segment(r(0), r(1), kind="blanc",
                                  luminance=r(19, 20))]))
        evaluate(request([segment(r(0), r(1), kind="gele",
                                  variation=r(1, 100))]))

    def test_order_duplicate_overlap_out_of_duration(self):
        self.assertRefused("segments_non_ordonnes", request([
            segment(r(10), r(11)), segment(r(0), r(1))]))
        self.assertRefused("segment_duplique", request([
            segment(r(0), r(1)), segment(r(0), r(1))]))
        self.assertRefused("chevauchement_segments", request([
            segment(r(0), r(2)), segment(r(1), r(3), kind="blanc")]))
        self.assertRefused("segment_hors_duree",
                           request([segment(r(-1), r(1))]))
        self.assertRefused("segment_hors_duree",
                           request([segment(r(59), r(61))]))
        self.assertRefused("segment_hors_duree",
                           request([segment(r(5), r(5))]))

    def test_bounds(self):
        self.assertRefused("param_out_of_bounds",
                           request(max_review_items=0))
        self.assertRefused("param_out_of_bounds",
                           request(max_review_items=129))
        req = request()
        req["thresholds"] = {"transition": r(61), "effet": r(5),
                             "inconnu": r(1)}
        self.assertRefused("seuil_hors_bornes", req)
        req = request()
        req["thresholds"] = {"transition": r(0), "effet": r(5),
                             "inconnu": r(1)}
        self.assertRefused("seuil_hors_bornes", req)
        many = [segment(r(i), r(i)) for i in range(MAX_SEGMENTS + 1)]
        # refus avant validation unitaire : trop de segments
        self.assertRefused("too_many_segments", request(many))
        # critic-loop : liste immense refusée avant parcours du scan
        req = request(); req["segments"] = [None] * 100000
        self.assertRefused("too_many_segments", req)
        req = request(); req["segments"] = [{f"k{i}": 1 for i in range(100)}]
        self.assertRefused("request_too_large", req)

    def test_non_dict_and_non_list(self):
        self.assertRefused("invalid_request", [])
        req = request(); req["segments"] = {}
        self.assertRefused("invalid_type", req)
        req = request(); req["segments"] = (segment(r(0), r(1)),)
        self.assertRefused("invalid_type", req)


if __name__ == "__main__":
    unittest.main()
