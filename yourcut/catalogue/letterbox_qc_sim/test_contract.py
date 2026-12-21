"""Tests du contrat QC letterbox/pillarbox/ratios — logique pure, aucun média."""

import copy
import json
import unittest

from yourcut.catalogue.letterbox_qc_sim.contract import (
    MAX_SEGMENTS,
    LetterboxQcError,
    evaluate,
)


def r(num, den=1):
    return {"num": num, "den": den}


def segment(start, end, kind="letterbox", frame=(1920, 1080),
            content=(1920, 800), margins=(140, 140, 0, 0),
            intention="artistique"):
    top, bottom, left, right = margins
    return {"start": start, "end": end, "kind": kind,
            "frame": {"width": frame[0], "height": frame[1]},
            "content": {"width": content[0], "height": content[1]},
            "margins": {"top": top, "bottom": bottom,
                        "left": left, "right": right},
            "intention": intention}


def aucune(start, end, intention="format_source"):
    return segment(start, end, kind="aucune", content=(1920, 1080),
                   margins=(0, 0, 0, 0), intention=intention)


def pillarbox(start, end, intention="format_source"):
    return segment(start, end, kind="pillarbox", content=(1440, 1080),
                   margins=(0, 0, 240, 240), intention=intention)


def request(segments=(), **overrides):
    req = {
        "schema": "yourcut.letterbox-qc/1",
        "asset_id": "asset-1",
        "duration": r(60),
        "thresholds": {"artistique": r(1, 4), "format_source": r(1, 3),
                       "inconnu": r(1, 10)},
        "max_output_items": 10,
        "review_only": True,
        "segments": list(segments),
    }
    req.update(overrides)
    return req


class LetterboxQcTest(unittest.TestCase):
    def assertRefused(self, code, req):
        with self.assertRaises(LetterboxQcError) as ctx:
            evaluate(req)
        self.assertEqual(ctx.exception.code, code)

    # --- calculs exacts / verdicts -------------------------------------
    def test_empty_is_a_revoir_not_conforme(self):
        report = evaluate(request())
        self.assertEqual(report["verdict"], "a_revoir")
        self.assertEqual(report["warnings"], ["aucun_segment_declare"])
        self.assertIsNone(report["worst_segment"])
        self.assertEqual(report["weighted_bar_share"], r(0))
        self.assertEqual(report["affected_ratio"], r(0))
        self.assertEqual(report["by_kind"]["windowbox"],
                         {"count": 0, "duration": r(0)})

    def test_letterbox_exact_shares_and_ratios(self):
        # 1920x800 dans 1920x1080 : part = 1 - 800/1080 = 7/27 > 1/4.
        report = evaluate(request([segment(r(0), r(60))]))
        summary = report["segment_summaries"][0]
        self.assertEqual(summary["frame_ratio"], r(16, 9))
        self.assertEqual(summary["content_ratio"], r(12, 5))
        self.assertEqual(summary["bar_share"], r(7, 27))
        self.assertEqual(summary["vertical_bar_share"], r(7, 27))
        self.assertEqual(summary["horizontal_bar_share"], r(0))
        self.assertEqual(report["affected_duration"], r(60))
        self.assertEqual(report["affected_ratio"], r(1))
        self.assertEqual(report["weighted_bar_share"], r(7, 27))
        self.assertEqual(report["verdict"], "a_revoir")
        item = report["review_proposal"]["items"][0]
        self.assertEqual(item["excess"], r(1, 108))  # 7/27 - 1/4
        self.assertEqual(item["raison"],
                         "part_barres_au_dela_du_seuil")

    def test_threshold_equality_is_conforme(self):
        # Pillarbox 1440/1920 : part = 1/4, seuil format_source = 1/3,
        # et seuil artistique abaissé à exactement 1/4 pour l'égalité.
        req = request([pillarbox(r(0), r(60), intention="artistique")])
        report = evaluate(req)
        self.assertEqual(report["segment_summaries"][0]["bar_share"],
                         r(1, 4))
        self.assertEqual(report["verdict"], "conforme")
        self.assertEqual(report["over_threshold_count"], 0)

    def test_unknown_intention_over_threshold_is_non_conforme(self):
        report = evaluate(request(
            [pillarbox(r(0), r(60), intention="inconnu")]))
        self.assertEqual(report["verdict"], "non_conforme")
        self.assertIn("intention_inconnue_presente", report["warnings"])

    def test_windowbox_corners_counted_once(self):
        # Cadre 100x100, contenu 50x40 : part = 1 - 2000/10000 = 4/5,
        # pas 3/5 + 1/2 (coins comptés deux fois).
        seg = segment(r(0), r(60), kind="windowbox", frame=(100, 100),
                      content=(50, 40), margins=(30, 30, 25, 25))
        report = evaluate(request([seg]))
        summary = report["segment_summaries"][0]
        self.assertEqual(summary["bar_share"], r(4, 5))
        self.assertEqual(summary["vertical_bar_share"], r(3, 5))
        self.assertEqual(summary["horizontal_bar_share"], r(1, 2))
        self.assertIn("windowbox_present", report["warnings"])
        self.assertIn("part_barres_elevee", report["warnings"])

    def test_asymmetry_exact_and_warning_threshold(self):
        # Haut 200 / bas 80 sur 1080 : asymétrie 120/1080 = 1/9 > 1/50.
        seg = segment(r(0), r(60), margins=(200, 80, 0, 0))
        report = evaluate(request([seg]))
        summary = report["segment_summaries"][0]
        self.assertEqual(summary["vertical_asymmetry"], r(1, 9))
        self.assertEqual(report["max_asymmetry"], r(1, 9))
        self.assertEqual(report["asymmetric_segments"], 1)
        self.assertIn("barres_asymetriques", report["warnings"])
        # 1 px d'écart de centrage : compté, mais pas d'avertissement.
        seg2 = segment(r(0), r(60), content=(1920, 801),
                       margins=(140, 139, 0, 0))
        report2 = evaluate(request([seg2]))
        self.assertEqual(report2["asymmetric_segments"], 1)
        self.assertNotIn("barres_asymetriques", report2["warnings"])

    def test_weighted_share_and_partial_coverage(self):
        # 20 s letterbox (7/27) + 10 s aucune, sur 60 s : couverture
        # 1/2, pondérée = (20*7/27)/30 = 14/81, affectée = 20/60.
        report = evaluate(request([segment(r(0), r(20)),
                                   aucune(r(20), r(30))]))
        self.assertEqual(report["declared_ratio"], r(1, 2))
        self.assertEqual(report["affected_ratio"], r(1, 3))
        self.assertEqual(report["weighted_bar_share"], r(14, 81))
        self.assertIn("couverture_partielle", report["warnings"])
        self.assertEqual(report["by_kind"]["aucune"]["duration"], r(10))
        self.assertEqual(report["by_kind"]["letterbox"]["count"], 1)

    def test_ratio_changes_adjacent_and_gap(self):
        report = evaluate(request([
            segment(r(0), r(10)),                 # contenu 12/5
            pillarbox(r(10), r(20)),              # contenu 4/3, adjacent
            aucune(r(30), r(40)),                 # contenu 16/9, trou
        ]))
        self.assertEqual(report["content_ratio_changes"], 2)
        self.assertEqual(report["frame_ratio_changes"], 0)
        self.assertEqual(report["kind_changes"], 2)
        self.assertEqual(report["distinct_content_ratios"], 3)
        self.assertEqual(report["distinct_frame_ratios"], 1)
        first, second = report["ratio_changes"]
        self.assertTrue(first["adjacent"])
        self.assertEqual(first["from_content_ratio"], r(12, 5))
        self.assertEqual(first["to_content_ratio"], r(4, 3))
        self.assertFalse(second["adjacent"])
        self.assertEqual(second["at"], r(30))

    def test_worst_segment_tie_first_wins(self):
        report = evaluate(request([segment(r(0), r(10)),
                                   segment(r(10), r(20))]))
        self.assertEqual(report["worst_segment"]["index"], 0)
        self.assertEqual(report["content_ratio_changes"], 0)

    # --- bornes de sortie / troncatures signalées -----------------------
    def test_output_lists_truncated_and_signalled(self):
        segments = [segment(r(i * 10), r(i * 10 + 10))
                    for i in range(5)]  # tous au-delà du seuil 1/4
        report = evaluate(request(segments, duration=r(50),
                                  max_output_items=2))
        self.assertEqual(report["over_threshold_count"], 5)
        proposal = report["review_proposal"]
        self.assertEqual(len(proposal["items"]), 2)
        self.assertTrue(proposal["truncated"])
        self.assertEqual(proposal["omitted_count"], 3)
        self.assertEqual(proposal["items_total"], 5)
        self.assertTrue(report["segment_summaries_truncated"])
        self.assertEqual(report["segment_summaries_omitted_count"], 3)
        self.assertFalse(proposal["recadrage_designe"])
        self.assertFalse(proposal["recadrage_automatique"])
        self.assertFalse(report["pixels_analyzed"])
        self.assertFalse(report["media_read"])

    def test_ratio_changes_truncated_and_signalled(self):
        segments = []
        for i in range(6):
            builder = segment if i % 2 == 0 else pillarbox
            segments.append(builder(r(i * 10), r(i * 10 + 10)))
        report = evaluate(request(segments, max_output_items=2))
        self.assertEqual(report["content_ratio_changes"], 5)
        self.assertEqual(len(report["ratio_changes"]), 2)
        self.assertTrue(report["ratio_changes_truncated"])
        self.assertEqual(report["ratio_changes_omitted_count"], 3)
        self.assertIn("changements_de_ratio_multiples",
                      report["warnings"])

    def test_warnings_bounded_and_signalled(self):
        # 512 segments windowbox asymétriques inconnus, ratios
        # alternés, couverture partielle, part élevée : 7
        # avertissements possibles, plafond 6.
        segments = []
        for i in range(MAX_SEGMENTS):
            if i % 2 == 0:
                seg = segment(r(i), r(i + 1), kind="windowbox",
                              frame=(100, 100), content=(50, 40),
                              margins=(40, 20, 40, 10),
                              intention="inconnu")
            else:
                seg = segment(r(i), r(i + 1), kind="windowbox",
                              frame=(100, 100), content=(40, 50),
                              margins=(40, 10, 40, 20),
                              intention="inconnu")
            segments.append(seg)
        report = evaluate(request(segments, duration=r(1000)))
        self.assertEqual(len(report["warnings"]), 6)
        self.assertTrue(report["warnings_truncated"])
        self.assertEqual(report["warnings_omitted_count"], 1)
        self.assertEqual(report["verdict"], "non_conforme")

    def test_idempotent_and_non_mutating(self):
        req = request([segment(r(0), r(30)),
                       pillarbox(r(30), r(60), intention="inconnu")])
        snapshot = copy.deepcopy(req)
        first = evaluate(req)
        second = evaluate(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)
        json.dumps(first)  # rapport entièrement JSON-sérialisable

    def test_threshold_zero_and_one_edges(self):
        # Seuil 0 : toute barre dépasse, « aucune » (part 0) non.
        req = request([segment(r(0), r(30)), aucune(r(30), r(60))])
        req["thresholds"] = {"artistique": r(0), "format_source": r(0),
                             "inconnu": r(0)}
        report = evaluate(req)
        self.assertEqual(report["over_threshold_count"], 1)
        # Seuil 1 : jamais dépassé, le contenu occupe au moins 1 px.
        req["thresholds"] = {"artistique": r(1), "format_source": r(1),
                             "inconnu": r(1)}
        self.assertEqual(evaluate(req)["verdict"], "conforme")

    # --- refus nommés ----------------------------------------------------
    def test_forbidden_path_and_crop_keys_anywhere(self):
        req = request([segment(r(0), r(10))])
        req["segments"][0]["path"] = "film.mp4"
        self.assertRefused("chemin_interdit", req)
        req = request([segment(r(0), r(10))])
        req["auto_crop"] = False  # présente = refus, même à false
        self.assertRefused("recadrage_automatique_interdit", req)
        req = request([segment(r(0), r(10))])
        req["segments"][0]["margins"]["crop"] = 0
        self.assertRefused("recadrage_automatique_interdit", req)

    def test_unknown_and_missing_keys(self):
        req = request()
        req["commentaire"] = "libre"
        self.assertRefused("unknown_keys", req)
        req = request()
        del req["duration"]
        self.assertRefused("missing_keys", req)
        req = request([segment(r(0), r(10))])
        req["segments"][0]["frame"]["depth"] = 8
        self.assertRefused("unknown_keys", req)

    def test_bool_disguised_and_floats_refused(self):
        req = request([segment(r(0), r(10))])
        req["segments"][0]["frame"]["width"] = True
        self.assertRefused("booleen_deguise", req)
        req = request([segment(r(0), r(10))])
        req["segments"][0]["start"] = {"num": True, "den": 1}
        self.assertRefused("booleen_deguise", req)
        self.assertRefused("flottant_ambigu",
                           request(duration=60.0))
        req = request([segment(r(0), r(10))])
        req["segments"][0]["frame"]["width"] = 1920.0
        self.assertRefused("flottant_ambigu", req)
        req = request()
        req["inconnu_flottant"] = 0.5  # flottant même sous clé inconnue
        self.assertRefused("flottant_ambigu", req)

    def test_non_canonical_and_out_of_bounds_rationals(self):
        self.assertRefused("rationnel_non_canonique",
                           request(duration=r(120, 2)))
        self.assertRefused("rationnel_non_canonique",
                           request(duration=r(0, 5)))
        self.assertRefused("rationnel_non_canonique",
                           request(duration={"num": 60, "den": -1}))
        self.assertRefused("rationnel_hors_bornes",
                           request(duration=r(10 ** 16)))

    def test_geometry_incoherent_refused_not_corrected(self):
        # 140 + 801 + 140 != 1080
        req = request([segment(r(0), r(10), content=(1920, 801))])
        self.assertRefused("geometrie_incoherente", req)
        # Contenu plus large que le cadre, marges nulles.
        req = request([segment(r(0), r(10), kind="aucune",
                               content=(2000, 1080), margins=(0, 0, 0, 0))])
        self.assertRefused("geometrie_incoherente", req)

    def test_kind_mismatch_with_margins_refused(self):
        req = request([segment(r(0), r(10), kind="pillarbox")])
        self.assertRefused("type_incoherent_avec_geometrie", req)
        req = request([aucune(r(0), r(10))])
        req["segments"][0]["kind"] = "letterbox"
        self.assertRefused("type_incoherent_avec_geometrie", req)

    def test_dimensions_and_margins_bounds(self):
        req = request([segment(r(0), r(10), frame=(0, 1080))])
        self.assertRefused("dimensions_hors_bornes", req)
        req = request([segment(r(0), r(10), frame=(16385, 1080))])
        self.assertRefused("dimensions_hors_bornes", req)
        req = request([segment(r(0), r(10), margins=(-1, 281, 0, 0))])
        self.assertRefused("marges_hors_bornes", req)

    def test_segment_ordering_overlap_duplicate_bounds(self):
        self.assertRefused("chevauchement_segments", request(
            [segment(r(0), r(20)), segment(r(10), r(30))]))
        self.assertRefused("segments_non_ordonnes", request(
            [segment(r(20), r(30)), segment(r(0), r(10))]))
        self.assertRefused("segment_duplique", request(
            [segment(r(0), r(10)), aucune(r(0), r(10))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(50), r(61))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(10), r(10))]))
        self.assertRefused("segment_hors_duree", request(
            [segment(r(-1), r(10))]))

    def test_closed_vocabularies_and_review_only(self):
        req = request([segment(r(0), r(10), kind="barres")])
        self.assertRefused("invalid_kind", req)
        req = request([segment(r(0), r(10), intention="peut_etre")])
        self.assertRefused("invalid_intention", req)
        self.assertRefused("revue_seulement_requise",
                           request(review_only=False))
        self.assertRefused("revue_seulement_requise",
                           request(review_only=1))
        self.assertRefused("invalid_schema", request(schema="autre/1"))
        self.assertRefused("invalid_asset_id",
                           request(asset_id="../film.mp4"))
        self.assertRefused("invalid_asset_id",
                           request(asset_id="https://exemple.test/x"))
        # Un saut de ligne final ne doit pas passer le regex.
        self.assertRefused("invalid_asset_id",
                           request(asset_id="asset-1\n"))

    def test_threshold_and_param_bounds(self):
        req = request()
        req["thresholds"]["inconnu"] = r(3, 2)
        self.assertRefused("seuil_hors_bornes", req)
        req = request()
        req["thresholds"]["inconnu"] = r(-1, 10)
        self.assertRefused("seuil_hors_bornes", req)
        self.assertRefused("param_out_of_bounds",
                           request(max_output_items=0))
        self.assertRefused("param_out_of_bounds",
                           request(max_output_items=129))
        self.assertRefused("invalid_duration", request(duration=r(0)))
        self.assertRefused("invalid_duration",
                           request(duration=r(43201)))

    def test_too_many_segments_and_types(self):
        segments = [aucune(r(i), r(i + 1))
                    for i in range(MAX_SEGMENTS + 1)]
        self.assertRefused("too_many_segments",
                           request(segments, duration=r(1000)))
        req = request()
        req["segments"] = "aucun"
        self.assertRefused("invalid_type", req)
        self.assertRefused("invalid_request", request(segments=[42]))
        self.assertRefused("invalid_request", ["pas", "un", "objet"])


if __name__ == "__main__":
    unittest.main()
