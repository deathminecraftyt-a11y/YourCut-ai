"""Tests du contrat QC artefacts de compression — logique pure, aucun média."""

import copy
import unittest

from yourcut.catalogue.compression_artifact_qc_sim.contract import (
    MAX_SEGMENTS,
    CompressionArtifactQcError,
    evaluate,
)


def r(num, den=1):
    return {"num": num, "den": den}


def segment(start, end, kind="blocage", severity=None, confidence=None):
    return {
        "start": start, "end": end, "kind": kind,
        "severity": r(4, 5) if severity is None else severity,
        "confidence": r(9, 10) if confidence is None else confidence,
    }


def request(segments=(), **overrides):
    req = {
        "schema": "yourcut.compression-artifact-qc/1",
        "asset_id": "asset-1",
        "duration": r(60),
        "encoding": {"codec": "h264", "bitrate_kbps": 2500},
        "severity_thresholds": {
            "blocage": r(3, 5), "banding": r(1, 2),
            "ringing": r(1, 2), "perte_detail": r(7, 10),
        },
        "max_over_ratio": r(1, 20),
        "max_review_items": 10,
        "review_only": True,
        "segments": list(segments),
    }
    req.update(overrides)
    return req


class CompressionArtifactQcTest(unittest.TestCase):
    def assertRefused(self, code, req):
        with self.assertRaises(CompressionArtifactQcError) as ctx:
            evaluate(req)
        self.assertEqual(ctx.exception.code, code)

    # --- calculs exacts / verdicts -------------------------------------
    def test_empty_is_conforme_with_warning(self):
        report = evaluate(request())
        self.assertEqual(report["verdict"], "conforme")
        self.assertEqual(report["warnings"], ["aucun_segment_declare"])
        self.assertIsNone(report["worst_segment"])
        self.assertEqual(report["total_declared_duration"], r(0))
        self.assertEqual(report["declared_ratio"], r(0))
        self.assertEqual(report["over_threshold_ratio"], r(0))
        self.assertEqual(report["by_kind"]["ringing"], {
            "count": 0, "duration": r(0), "over_count": 0,
            "over_duration": r(0), "max_severity": None,
        })
        self.assertFalse(report["pixels_analyzed"])
        self.assertFalse(report["media_read"])
        self.assertFalse(
            report["review_proposal"]["reencodage_applique"])
        self.assertFalse(
            report["review_proposal"]["correction_appliquee"])

    def test_exact_totals_by_kind_and_over_ratio(self):
        report = evaluate(request([
            segment(r(0), r(3, 2), "blocage", r(4, 5)),       # dépasse
            segment(r(2), r(5, 2), "banding", r(1, 4)),       # sous seuil
            segment(r(3), r(9, 2), "blocage", r(3, 5)),       # = seuil
            segment(r(5), r(6), "perte_detail", r(1)),        # dépasse
        ]))
        self.assertEqual(report["total_declared_duration"], r(9, 2))
        self.assertEqual(report["declared_ratio"], r(3, 40))
        self.assertEqual(report["by_kind"]["blocage"], {
            "count": 2, "duration": r(3), "over_count": 1,
            "over_duration": r(3, 2), "max_severity": r(4, 5),
        })
        self.assertEqual(report["by_kind"]["banding"]["over_count"], 0)
        self.assertEqual(report["over_threshold_count"], 2)
        self.assertEqual(report["over_threshold_duration"], r(5, 2))
        self.assertEqual(report["over_threshold_ratio"], r(1, 24))
        # 1/24 <= 1/20 : dépassements dans la tolérance -> a_revoir.
        self.assertEqual(report["verdict"], "a_revoir")
        self.assertIn("severite_maximale_presente", report["warnings"])
        items = report["review_proposal"]["items"]
        self.assertEqual([i["index"] for i in items], [0, 3])
        self.assertEqual(items[0]["severity_excess"], r(1, 5))
        self.assertEqual(items[1]["severity_excess"], r(3, 10))
        self.assertFalse(report["review_proposal"]["truncated"])

    def test_equality_to_threshold_is_conforme(self):
        report = evaluate(request([
            segment(r(0), r(30), "ringing", r(1, 2)),
        ]))
        self.assertEqual(report["verdict"], "conforme")
        self.assertEqual(report["over_threshold_count"], 0)
        self.assertFalse(report["worst_segment"]["over_threshold"])

    def test_over_ratio_strictly_above_tolerance_is_non_conforme(self):
        # Dépassement de 3 s / 60 s = 1/20, tolérance 1/20 : égalité,
        # donc encore a_revoir ; 7/2 s -> 7/120 > 1/20 : non_conforme.
        at = evaluate(request([segment(r(0), r(3), "blocage", r(4, 5))]))
        self.assertEqual(at["over_threshold_ratio"], r(1, 20))
        self.assertEqual(at["verdict"], "a_revoir")
        above = evaluate(request(
            [segment(r(0), r(7, 2), "blocage", r(4, 5))]))
        self.assertEqual(above["over_threshold_ratio"], r(7, 120))
        self.assertEqual(above["verdict"], "non_conforme")

    def test_zero_tolerance_any_over_is_non_conforme(self):
        report = evaluate(request(
            [segment(r(0), r(1, 100), "banding", r(3, 4))],
            max_over_ratio=r(0)))
        self.assertEqual(report["verdict"], "non_conforme")

    def test_worst_segment_severity_then_duration_then_first(self):
        report = evaluate(request([
            segment(r(0), r(2), "blocage", r(4, 5)),
            segment(r(3), r(8), "banding", r(4, 5)),   # même sévérité, +long
            segment(r(9), r(14), "ringing", r(4, 5)),  # égalité totale
            segment(r(15), r(16), "perte_detail", r(1, 2)),
        ]))
        self.assertEqual(report["worst_segment"]["index"], 1)
        self.assertEqual(report["worst_segment"]["kind"], "banding")

    def test_adjacent_segments_allowed(self):
        report = evaluate(request([
            segment(r(0), r(2), "blocage", r(1, 4)),
            segment(r(2), r(4), "banding", r(1, 4)),
        ]))
        self.assertEqual(report["segments_count"], 2)
        self.assertEqual(report["verdict"], "conforme")

    def test_review_items_truncation_signalled(self):
        segs = [segment(r(i * 2), r(i * 2 + 1), "blocage", r(4, 5))
                for i in range(5)]
        report = evaluate(request(segs, max_review_items=2))
        proposal = report["review_proposal"]
        self.assertEqual(len(proposal["items"]), 2)
        self.assertEqual(proposal["items_total"], 5)
        self.assertTrue(proposal["truncated"])
        self.assertEqual(proposal["omitted_count"], 3)
        # Le verdict utilise tous les dépassements, pas la liste bornée.
        self.assertEqual(report["over_threshold_count"], 5)

    def test_warnings_codec_and_low_confidence(self):
        report = evaluate(request(
            [segment(r(0), r(1), "banding", r(1, 4), r(1, 4))],
            encoding={"codec": "inconnu", "bitrate_kbps": 800}))
        self.assertIn("codec_inconnu", report["warnings"])
        self.assertIn("confiance_faible_presente", report["warnings"])
        self.assertFalse(report["warnings_truncated"])
        self.assertEqual(report["encoding"],
                         {"codec": "inconnu", "bitrate_kbps": 800})

    def test_idempotent_and_non_mutating(self):
        req = request([segment(r(0), r(3), "blocage", r(4, 5))])
        snapshot = copy.deepcopy(req)
        first, second = evaluate(req), evaluate(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)
        first["review_proposal"]["items"][0]["kind"] = "muté"
        self.assertEqual(evaluate(req), second)

    # --- refus nommés : structure ---------------------------------------
    def test_unknown_and_missing_keys(self):
        req = request()
        req["surprise"] = 1
        self.assertRefused("unknown_keys", req)
        req = request()
        del req["segments"]
        self.assertRefused("missing_keys", req)
        req = request([segment(r(0), r(1))])
        req["segments"][0]["note"] = "x"
        self.assertRefused("unknown_keys", req)
        req = request()
        req["severity_thresholds"]["autre"] = r(1, 2)
        self.assertRefused("unknown_keys", req)
        req = request()
        del req["severity_thresholds"]["ringing"]
        self.assertRefused("missing_keys", req)
        req = request()
        req["encoding"]["profil"] = "high"
        self.assertRefused("unknown_keys", req)

    def test_path_and_fix_keys_refused_anywhere(self):
        for key, code in [("path", "chemin_interdit"),
                          ("chemin", "chemin_interdit"),
                          ("url", "chemin_interdit"),
                          ("auto_fix", "correction_automatique_interdite"),
                          ("reencode", "correction_automatique_interdite"),
                          ("deband", "correction_automatique_interdite"),
                          ("Correction", "correction_automatique_interdite")]:
            req = request([segment(r(0), r(1))])
            req["segments"][0][key] = False  # même à False : refus
            self.assertRefused(code, req)
        req = request()
        req["output"] = "x"
        self.assertRefused("chemin_interdit", req)

    def test_review_only_must_be_exact_true(self):
        for value in (False, 1, "true", None):
            self.assertRefused("revue_seulement_requise",
                               request(review_only=value))

    def test_schema_and_asset_id(self):
        self.assertRefused("invalid_schema",
                           request(schema="yourcut.autre/1"))
        for bad in ("", "../etc/passwd", "a/b", "http://x", "a b", 42, None):
            self.assertRefused("invalid_asset_id", request(asset_id=bad))

    def test_kind_and_codec_closed_vocabularies(self):
        self.assertRefused("invalid_kind", request(
            [segment(r(0), r(1), "mosquito")]))
        self.assertRefused("invalid_kind", request(
            [segment(r(0), r(1), True)]))
        self.assertRefused("invalid_codec", request(
            encoding={"codec": "prores", "bitrate_kbps": 2500}))

    # --- refus nommés : nombres -----------------------------------------
    def test_floats_and_booleans_refused(self):
        self.assertRefused("flottant_ambigu",
                           request(duration=60.0))
        self.assertRefused("flottant_ambigu", request(
            [segment(r(0), r(1), severity=0.8)]))
        self.assertRefused("booleen_deguise", request(
            [segment(r(0), r(1), severity=True)]))
        self.assertRefused("booleen_deguise", request(
            encoding={"codec": "h264", "bitrate_kbps": True}))
        self.assertRefused("flottant_ambigu", request(
            encoding={"codec": "h264", "bitrate_kbps": 2500.0}))
        self.assertRefused("booleen_deguise",
                           request(max_review_items=True))
        req = request()
        req["duration"] = {"num": True, "den": 1}
        self.assertRefused("booleen_deguise", req)
        req = request()
        req["duration"] = {"num": 60.0, "den": 1}
        self.assertRefused("flottant_ambigu", req)

    def test_non_canonical_and_out_of_bounds_rationals(self):
        for bad, code in [
                ({"num": 2, "den": 4}, "rationnel_non_canonique"),
                ({"num": 0, "den": 5}, "rationnel_non_canonique"),
                ({"num": 1, "den": -2}, "rationnel_non_canonique"),
                ({"num": 1, "den": 0}, "rationnel_non_canonique"),
                ({"num": 10 ** 16, "den": 1}, "rationnel_hors_bornes"),
                ({"num": 1, "den": 10 ** 10}, "rationnel_hors_bornes")]:
            self.assertRefused(code, request(duration=bad))

    def test_score_and_threshold_bounds(self):
        self.assertRefused("severite_hors_bornes", request(
            [segment(r(0), r(1), severity=r(3, 2))]))
        self.assertRefused("severite_nulle_incoherente", request(
            [segment(r(0), r(1), severity=r(0))]))
        self.assertRefused("confiance_hors_bornes", request(
            [segment(r(0), r(1), confidence=r(-1, 2))]))
        req = request()
        req["severity_thresholds"]["blocage"] = r(3, 2)
        self.assertRefused("seuil_hors_bornes", req)
        self.assertRefused("seuil_hors_bornes",
                           request(max_over_ratio=r(3, 2)))
        self.assertRefused("invalid_duration", request(duration=r(0)))
        self.assertRefused("invalid_duration",
                           request(duration=r(43201)))
        self.assertRefused("debit_hors_bornes", request(
            encoding={"codec": "h264", "bitrate_kbps": 0}))
        self.assertRefused("param_out_of_bounds",
                           request(max_review_items=0))
        self.assertRefused("param_out_of_bounds",
                           request(max_review_items=129))

    # --- refus nommés : segments ----------------------------------------
    def test_segment_order_overlap_duplicate_out_of_duration(self):
        self.assertRefused("segments_non_ordonnes", request([
            segment(r(10), r(12)), segment(r(5), r(6), "banding")]))
        self.assertRefused("chevauchement_segments", request([
            segment(r(0), r(5)), segment(r(4), r(6), "banding")]))
        # Même intervalle, autre type : chevauchement, pas fusion.
        self.assertRefused("chevauchement_segments", request([
            segment(r(0), r(5)), segment(r(0), r(5), "banding")]))
        self.assertRefused("segment_duplique", request([
            segment(r(0), r(5)), segment(r(5), r(6), "banding"),
            segment(r(0), r(5))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(59), r(61))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(-1), r(1))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(5), r(5))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(6), r(5))]))

    def test_too_many_segments_refused_not_truncated(self):
        segs = [segment({"num": i, "den": 10},
                        {"num": i + 1, "den": 10}, "blocage", r(1, 4))
                for i in range(MAX_SEGMENTS + 1)]
        # rationnels non réduits possibles : le refus taille passe avant
        self.assertRefused("too_many_segments", request(segs))

    def test_max_segments_boundary_accepted_with_warning(self):
        # 512 segments adjacents de 1/10 s dans 60 s, sévérité basse.
        from fractions import Fraction
        segs = []
        for i in range(MAX_SEGMENTS):
            a, b = Fraction(i, 10), Fraction(i + 1, 10)
            segs.append(segment(r(a.numerator, a.denominator),
                                r(b.numerator, b.denominator),
                                "banding", r(1, 4)))
        report = evaluate(request(segs))
        self.assertEqual(report["segments_count"], MAX_SEGMENTS)
        self.assertIn("plafond_segments_atteint", report["warnings"])

    def test_deep_or_oversized_request_refused(self):
        req = request()
        node = req
        for _ in range(40):
            node["segments"] = [{"x": {}}]
            node = node["segments"][0]["x"]
        self.assertRefused("request_too_deep", req)
        req = request()
        req["segments"] = {str(i): i for i in range(65)}
        self.assertRefused("request_too_large", req)

    def test_non_dict_request_and_segments(self):
        self.assertRefused("invalid_request", [])
        self.assertRefused("invalid_request", None)
        for bad in ({}, "segments", (segment(r(0), r(1)),), 42, None):
            req = request()
            req["segments"] = bad
            self.assertRefused("invalid_type", req)
        # Objets imbriqués non-dict : refus, pas d'exception brute.
        self.assertRefused("invalid_request",
                           request(encoding="h264"))
        self.assertRefused("invalid_request",
                           request(severity_thresholds=[r(1, 2)]))
        # Variantes de clés interdites : refusées aussi (clés fermées).
        req = request([segment(r(0), r(1))])
        req["segments"][0]["auto-fix"] = True
        self.assertRefused("unknown_keys", req)
        # Types non hachables dans les vocabulaires fermés : refus nommé.
        self.assertRefused("invalid_kind", request(
            [segment(r(0), r(1), ["blocage"])]))
        self.assertRefused("invalid_codec", request(
            encoding={"codec": ["h264"], "bitrate_kbps": 2500}))


if __name__ == "__main__":
    unittest.main()
