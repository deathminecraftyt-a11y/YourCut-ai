"""Tests du contrat QC bruit/grain image — logique pure, aucun média."""

import copy
import unittest

from .contract import ImageNoiseQcError, evaluate


def r(num, den=1):
    return {"num": num, "den": den}


def seg(start, end, noise_type="luminance", level=None,
        intention="propre_attendu"):
    return {"start": start, "end": end, "noise_type": noise_type,
            "level": r(1, 20) if level is None else level,
            "intention": intention}


def request(segments=None, **overrides):
    req = {
        "schema": "yourcut.image-noise-qc/1",
        "asset_id": "asset-1",
        "duration": r(60),
        "thresholds": {"propre_attendu": r(1, 10), "inconnu": r(1, 5),
                       "grain_creatif": r(2, 5)},
        "max_review_items": 10,
        "review_only": True,
        "segments": [seg(r(0), r(60))] if segments is None else segments,
    }
    req.update(overrides)
    return req


class ImageNoiseQcTest(unittest.TestCase):
    def refuse(self, req, code):
        with self.assertRaises(ImageNoiseQcError) as ctx:
            evaluate(req)
        self.assertEqual(ctx.exception.code, code)

    # --- calculs exacts -------------------------------------------------
    def test_conforme_full_coverage(self):
        rep = evaluate(request())
        self.assertEqual(rep["verdict"], "conforme")
        self.assertEqual(rep["affected_duration"], r(60))
        self.assertEqual(rep["coverage_ratio"], r(1))
        self.assertEqual(rep["uncovered_duration"], r(0))
        self.assertEqual(rep["beyond"]["count"], 0)
        self.assertEqual(rep["review_items"], [])
        self.assertFalse(rep["applied"])
        self.assertTrue(rep["review_only"])
        self.assertEqual(rep["adjacent"]["pair_count"], 0)
        self.assertIsNone(rep["adjacent"]["max_abs_level_delta"])

    def test_demo_scenario_exact_numbers(self):
        rep = evaluate(request(segments=[
            seg(r(0), r(20), "grain_argentique", r(3, 10), "grain_creatif"),
            seg(r(20), r(25), "chrominance", r(1, 2), "inconnu"),
            seg(r(30), r(60), "luminance", r(1, 20), "propre_attendu"),
        ]))
        # excès 1/2-1/5=3/10 > 1/10 -> non_conforme malgré 5/60=1/12
        self.assertEqual(rep["verdict"], "non_conforme")
        self.assertEqual(rep["affected_duration"], r(55))
        self.assertEqual(rep["coverage_ratio"], r(11, 12))
        self.assertEqual(rep["uncovered_duration"], r(5))
        self.assertEqual(rep["worst_segment"]["segment_index"], 1)
        self.assertEqual(rep["worst_segment"]["excess"], r(3, 10))
        self.assertEqual(rep["beyond"]["proportion_of_total"], r(1, 12))
        inconnu = rep["by_intention"]["inconnu"]
        self.assertEqual(inconnu["beyond_proportion_of_total"], r(1, 12))
        self.assertEqual(inconnu["beyond_proportion_of_intention"], r(1))
        propre = rep["by_intention"]["propre_attendu"]
        self.assertEqual(propre["beyond_proportion_of_intention"], r(0))
        # écarts adjacents : |1/2-3/10|=1/5, |1/20-1/2|=9/20 (saut)
        self.assertEqual(rep["adjacent"]["max_abs_level_delta"], r(9, 20))
        self.assertEqual(rep["adjacent"]["max_delta_pair"], [1, 2])
        self.assertEqual(rep["adjacent"]["max_gap"], r(5))
        self.assertEqual(rep["adjacent"]["jump_count"], 1)
        self.assertIn("saut_niveau_adjacent", rep["warnings"])
        self.assertIn("intention_inconnue_presente", rep["warnings"])
        self.assertEqual(len(rep["review_items"]), 1)
        self.assertFalse(rep["review_items"][0]["applied"])

    def test_a_revoir_moderate_excess(self):
        # excès 3/20-1/10=1/20 <= 1/10 ; durée au-delà 2/60=1/30 <= 1/20
        rep = evaluate(request(segments=[
            seg(r(0), r(2), "luminance", r(3, 20), "propre_attendu"),
            seg(r(2), r(60)),
        ]))
        self.assertEqual(rep["verdict"], "a_revoir")

    def test_at_threshold_is_not_beyond(self):
        rep = evaluate(request(segments=[
            seg(r(0), r(60), "luminance", r(1, 10), "propre_attendu")]))
        self.assertEqual(rep["verdict"], "conforme")
        self.assertFalse(rep["worst_segment"]["beyond_threshold"])

    def test_creative_grain_tolerated_but_same_level_unknown_flagged(self):
        creative = evaluate(request(segments=[
            seg(r(0), r(60), "grain_argentique", r(3, 10),
                "grain_creatif")]))
        self.assertEqual(creative["verdict"], "conforme")
        unknown = evaluate(request(segments=[
            seg(r(0), r(60), "grain_argentique", r(3, 10), "inconnu")]))
        self.assertEqual(unknown["verdict"], "non_conforme")
        self.assertEqual(unknown["by_intention"]["grain_creatif"]
                         ["beyond_proportion_of_intention"], None)

    def test_worst_tie_first_segment_and_review_ranking_truncation(self):
        segments = [
            seg(r(0), r(10), "luminance", r(1, 2), "propre_attendu"),
            seg(r(10), r(20), "chrominance", r(1, 2), "propre_attendu"),
            seg(r(20), r(30), "luminance", r(3, 10), "propre_attendu"),
        ]
        rep = evaluate(request(segments=segments, max_review_items=2))
        self.assertEqual(rep["worst_segment"]["segment_index"], 0)
        self.assertEqual([i["segment_index"] for i in rep["review_items"]],
                         [0, 1])  # excès égaux : début croissant
        self.assertTrue(rep["review_truncated"])
        self.assertEqual(rep["review_omitted_count"], 1)

    def test_idempotent_and_non_mutating(self):
        req = request(segments=[
            seg(r(0), r(20), "grain_argentique", r(3, 10), "grain_creatif"),
            seg(r(25), r(60), "motif_fixe", r(1, 20), "inconnu"),
        ])
        snapshot = copy.deepcopy(req)
        first, second = evaluate(req), evaluate(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)
        self.assertIn("type_defaut_present", first["warnings"])

    def test_near_threshold_creative_warning(self):
        rep = evaluate(request(segments=[
            seg(r(0), r(60), "grain_argentique", r(3, 8), "grain_creatif")]))
        self.assertIn("grain_creatif_proche_du_seuil", rep["warnings"])

    # --- refus nommés -----------------------------------------------------
    def test_unknown_and_missing_fields(self):
        req = request()
        req["extra"] = 1
        self.refuse(req, "champ_inconnu")
        req = request()
        del req["duration"]
        self.refuse(req, "champ_manquant")
        bad = seg(r(0), r(60))
        bad["score"] = r(1, 2)
        self.refuse(request(segments=[bad]), "champ_inconnu")

    def test_path_and_auto_fix_keys_anywhere(self):
        req = request()
        req["segments"][0]["path"] = "x.mp4"
        self.refuse(req, "chemin_interdit")
        for key in ("auto_denoise", "denoise", "correction", "apply"):
            req = request()
            req[key] = False  # présente = refus, même à false
            self.refuse(req, "correction_automatique_interdite")

    def test_review_only_and_asset_id(self):
        self.refuse(request(review_only=False),
                    "revue_seulement_requise")
        self.refuse(request(review_only=1), "revue_seulement_requise")
        for asset in ("../secret", "a/b", "", "a b", 42):
            self.refuse(request(asset_id=asset), "asset_id_invalide")

    def test_bool_disguised_and_floats(self):
        self.refuse(request(max_review_items=True), "entier_invalide")
        bad = seg(r(0), r(60), level={"num": True, "den": 2})
        self.refuse(request(segments=[bad]), "entier_invalide")
        bad = seg(r(0), r(60), level=0.5)
        self.refuse(request(segments=[bad]), "flottant_ambigu")
        self.refuse(request(duration=60.0), "flottant_ambigu")

    def test_rational_canonical_and_bounds(self):
        bad = seg(r(0), r(60), level=r(2, 4))       # non réduite
        self.refuse(request(segments=[bad]), "rationnel_non_canonique")
        bad = seg(r(0), r(60), level={"num": 0, "den": 5})
        self.refuse(request(segments=[bad]), "rationnel_non_canonique")
        bad = seg(r(0), r(60), level=r(3, 2))       # niveau > 1
        self.refuse(request(segments=[bad]), "valeur_hors_bornes")
        bad = seg(r(0), r(60), level={"num": 1, "den": -2})
        self.refuse(request(segments=[bad]), "rationnel_non_canonique")
        self.refuse(request(duration=r(0)), "valeur_hors_bornes")
        self.refuse(request(max_review_items=0), "valeur_hors_bornes")
        self.refuse(request(max_review_items=129), "valeur_hors_bornes")

    def test_threshold_coherence(self):
        req = request(thresholds={"propre_attendu": r(2, 5),
                                  "inconnu": r(1, 5),
                                  "grain_creatif": r(1, 10)})
        self.refuse(req, "seuils_incoherents")
        req = request(thresholds={"propre_attendu": r(1, 10),
                                  "inconnu": r(1, 5)})
        self.refuse(req, "champ_manquant")

    def test_closed_sets_and_intention_coherence(self):
        bad = seg(r(0), r(60), noise_type="bruit_rose")
        self.refuse(request(segments=[bad]), "type_bruit_inconnu")
        bad = seg(r(0), r(60), intention="artistique")
        self.refuse(request(segments=[bad]), "intention_inconnue")
        for noise_type in ("impulsionnel", "motif_fixe"):
            bad = seg(r(0), r(60), noise_type, r(3, 10), "grain_creatif")
            self.refuse(request(segments=[bad]), "intention_incoherente")

    def test_segment_geometry(self):
        self.refuse(request(segments=[]), "segments_vides")
        self.refuse(request(segments=[seg(r(10), r(10))]),
                    "segment_invalide")
        self.refuse(request(segments=[seg(r(0), r(61))]),
                    "segment_hors_duree")
        self.refuse(request(segments=[seg(r(10), r(20)),
                                      seg(r(0), r(5))]),
                    "segments_non_ordonnes")
        self.refuse(request(segments=[seg(r(0), r(20)),
                                      seg(r(10), r(30))]),
                    "segments_chevauchants")
        self.refuse(request(segments=[seg(r(0), r(20)),
                                      seg(r(0), r(20))]),
                    "segment_duplique")
        # adjacence exacte end == start suivant : autorisée
        rep = evaluate(request(segments=[seg(r(0), r(30)),
                                         seg(r(30), r(60))]))
        self.assertEqual(rep["adjacent"]["max_gap"], r(0))

    def test_critic_loop_edges(self):
        # NaN/inf sont des flottants : refusés comme les autres.
        bad = seg(r(0), r(60), level=float("nan"))
        self.refuse(request(segments=[bad]), "flottant_ambigu")
        # type non hachable / non textuel : refus nommé, pas de crash.
        bad = seg(r(0), r(60), noise_type=["luminance"])
        self.refuse(request(segments=[bad]), "type_bruit_inconnu")
        # demande auto-référente : la borne de profondeur coupe.
        req = request()
        req["segments"][0]["start"] = req
        self.refuse(req, "request_too_deep")
        # bornes exactes du verdict modéré : excès 1/10 et proportion
        # 1/20 pile -> a_revoir ; un cran au-delà -> non_conforme.
        rep = evaluate(request(duration=r(40), segments=[
            seg(r(0), r(2), "luminance", r(1, 5), "propre_attendu"),
            seg(r(2), r(40))]))
        self.assertEqual(rep["verdict"], "a_revoir")
        rep = evaluate(request(duration=r(40), segments=[
            seg(r(0), r(2), "luminance", r(21, 100), "propre_attendu"),
            seg(r(2), r(40))]))
        self.assertEqual(rep["verdict"], "non_conforme")

    def test_schema_and_types(self):
        self.refuse(request(schema="yourcut.autre/1"), "schema_inconnu")
        self.refuse("pas un objet", "type_invalide")
        self.refuse(request(segments={"0": seg(r(0), r(60))}),
                    "type_invalide")
        self.refuse(request(segments=[seg(r(0), r(60))] * 513),
                    "too_many_segments")


if __name__ == "__main__":
    unittest.main()
