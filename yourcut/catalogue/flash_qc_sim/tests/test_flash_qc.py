"""Tests du contrat QC clignotements déclaratif (logique pure)."""
from __future__ import annotations

import copy
import unittest

from yourcut.catalogue.flash_qc_sim import (
    FlashQcRefusal, calm_request, claimed_safe_but_flashing_request,
    evaluate_flash_qc, flashing_request, rat, red_flash_request,
)
from yourcut.catalogue.flash_qc_sim.qc import MAX_SAMPLES


def sample(t, lum, area=(1, 1), saturated="aucune"):
    return {"t": rat(*t), "luminance": rat(*lum),
            "area_fraction": rat(*area), "saturated_color": saturated}


def request(samples, delta=(1, 5), area=(1, 4), window=(1, 1), max_allowed=3,
            **extra):
    req = {
        "asset_id": "asset-test-1", "profile": "provisoire_v1",
        "thresholds": {
            "delta_luminance_min": rat(*delta),
            "area_fraction_min": rat(*area),
            "window_seconds": rat(*window),
            "max_transitions_per_window": max_allowed,
        },
        "samples": samples,
    }
    req.update(extra)
    return req


class FlashQcTest(unittest.TestCase):
    def assertRefusal(self, req, code):
        with self.assertRaises(FlashQcRefusal) as ctx:
            evaluate_flash_qc(req)
        self.assertEqual(ctx.exception.code, code)

    # --- verdicts prudents -------------------------------------------------
    def test_calm_no_exceedance_never_safe(self):
        result = evaluate_flash_qc(calm_request())
        self.assertEqual(result["verdict"],
                         "aucun_depassement_des_seuils_declares")
        self.assertNotIn("sûr pour tous", result["verdict_wording_fr"]
                         .replace("pas une garantie", ""))
        self.assertIn("pas une garantie", result["verdict_wording_fr"])
        self.assertEqual(result["confidence"], "declare_non_verifie")
        self.assertTrue(result["proposal_only"])
        self.assertFalse(result["applied"])
        self.assertFalse(result["auto_correction"])
        self.assertIn("aucune_conformite_medicale_ou_reglementaire",
                      result["warnings"])
        self.assertEqual(result["warnings"], sorted(result["warnings"]))

    def test_flashing_alerts_with_worst_window_and_segment(self):
        result = evaluate_flash_qc(flashing_request())
        self.assertEqual(result["verdict"], "alerte_a_revoir")
        self.assertEqual(result["transitions_qualifiees_total"], 10)
        # Fenêtre [1/10, 11/10) : transitions à 1/10..1 -> 10.
        self.assertEqual(result["max_transitions_dans_fenetre"], 10)
        self.assertEqual(result["pire_fenetre"]["debut"], rat(1, 10))
        self.assertEqual(result["pire_fenetre"]["fin_exclue"], rat(11, 10))
        self.assertEqual(len(result["segments_a_risque"]), 1)
        seg = result["segments_a_risque"][0]
        self.assertEqual(seg["debut"], rat(1, 10))
        self.assertEqual(seg["fin"], rat(1))
        self.assertEqual(seg["transitions_qualifiees"], 10)
        self.assertEqual(result["alertes"][0]["direction"], "hausse")
        self.assertEqual(result["alertes"][1]["direction"], "baisse")

    def test_claimed_safe_never_believed(self):
        result = evaluate_flash_qc(claimed_safe_but_flashing_request())
        self.assertEqual(result["verdict"], "alerte_a_revoir")
        self.assertIn("verdict_revandique_ignore", result["warnings"])
        calm = calm_request()
        calm["claimed_verdict"] = "safe"
        result = evaluate_flash_qc(calm)
        self.assertEqual(result["verdict"],
                         "aucun_depassement_des_seuils_declares")

    def test_red_saturated_qualifies_at_constant_luminance(self):
        result = evaluate_flash_qc(red_flash_request())
        self.assertEqual(result["verdict"], "alerte_a_revoir")
        self.assertTrue(all(a["raisons"] == ["rouge_sature"]
                            for a in result["alertes"]))
        self.assertIn("transition_rouge_sature_qualifiee", result["warnings"])

    def test_insufficient_samples_prudent_verdict(self):
        for samples in ([], [sample((0, 1), (1, 2))]):
            result = evaluate_flash_qc(request(samples))
            self.assertEqual(result["verdict"],
                             "revue_requise_donnees_insuffisantes")
            self.assertIsNone(result["pire_fenetre"])
            self.assertEqual(result["max_transitions_dans_fenetre"], 0)

    # --- exactitude des seuils et fenêtres --------------------------------
    def test_delta_exactly_at_threshold_counts_just_below_does_not(self):
        at = request([sample((0, 1), (0, 1)), sample((1, 10), (1, 5))],
                     max_allowed=0)
        self.assertEqual(evaluate_flash_qc(at)["alertes_total"], 1)
        below = request(
            [sample((0, 1), (0, 1)), sample((1, 10), (199_999, 1_000_000))],
            max_allowed=0)
        self.assertEqual(evaluate_flash_qc(below)["alertes_total"], 0)

    def test_exact_rational_not_float_rounded(self):
        # delta = 1/3 >= 333333/1000000 exactement ; un flottant pourrait
        # inverser la comparaison selon l'arrondi.
        req = request([sample((0, 1), (0, 1)), sample((1, 10), (1, 3))],
                      delta=(333_333, 1_000_000), max_allowed=0)
        self.assertEqual(evaluate_flash_qc(req)["alertes_total"], 1)

    def test_area_threshold_uses_max_endpoint(self):
        req = request([
            sample((0, 1), (0, 1), area=(1, 10)),
            sample((1, 10), (1, 1), area=(1, 4)),  # max = seuil exact
        ], max_allowed=0)
        self.assertEqual(evaluate_flash_qc(req)["alertes_total"], 1)
        req["samples"][1]["area_fraction"] = rat(6, 25)  # 0,24 < 1/4
        req["samples"][0]["area_fraction"] = rat(6, 25)
        self.assertEqual(evaluate_flash_qc(req)["alertes_total"], 0)

    def test_window_half_open_and_max_allowed_equality(self):
        # Transitions qualifiées à t=1/10, 1/5, 11/10 : fenêtre [1/10,11/10)
        # en contient 2 (11/10 exclu), pas 3.
        samples = [sample((0, 1), (0, 1)), sample((1, 10), (1, 1)),
                   sample((1, 5), (0, 1)), sample((1, 1), (0, 1)),
                   sample((11, 10), (1, 1))]
        result = evaluate_flash_qc(request(samples, max_allowed=2))
        self.assertEqual(result["max_transitions_dans_fenetre"], 2)
        self.assertEqual(result["verdict"],
                         "aucun_depassement_des_seuils_declares")
        result = evaluate_flash_qc(request(samples, max_allowed=1))
        self.assertEqual(result["verdict"], "alerte_a_revoir")

    def test_two_separate_risk_segments_not_merged(self):
        burst = lambda base: [  # noqa: E731
            sample((base * 10 + i, 10), (i % 2, 1)) for i in range(6)]
        samples = burst(0) + burst(10)
        result = evaluate_flash_qc(request(samples, max_allowed=3))
        self.assertEqual(result["segments_total"], 2)

    def test_gap_and_unknown_saturation_warnings(self):
        req = request([
            sample((0, 1), (1, 2), saturated="inconnue"),
            sample((5, 1), (1, 2)),
        ])
        result = evaluate_flash_qc(req)
        self.assertIn("trou_temporel_superieur_a_la_fenetre",
                      result["warnings"])
        self.assertIn("couleur_saturee_inconnue_presente", result["warnings"])

    # --- refus nommés fail-closed ------------------------------------------
    def test_unknown_missing_path_and_auto_fields_refused(self):
        req = calm_request(); req["surprise"] = 1
        self.assertRefusal(req, "CHAMP_INCONNU")
        req = calm_request(); del req["samples"]
        self.assertRefusal(req, "CHAMP_MANQUANT")
        for field in ("path", "url", "chemin"):
            req = calm_request(); req[field] = "/tmp/x.mp4"
            self.assertRefusal(req, "CHEMIN_INTERDIT")
        for field in ("auto_correct", "apply", "delete_segments"):
            req = calm_request(); req[field] = False  # même à False
            self.assertRefusal(req, "CORRECTION_AUTOMATIQUE_INTERDITE")
        req = calm_request(); req["samples"][0]["path"] = "x"
        self.assertRefusal(req, "CHEMIN_INTERDIT")
        req = calm_request(); req["thresholds"]["fix"] = True
        self.assertRefusal(req, "CORRECTION_AUTOMATIQUE_INTERDITE")

    def test_floats_and_disguised_booleans_refused(self):
        req = calm_request(); req["samples"][0]["luminance"] = 0.5
        self.assertRefusal(req, "FLOTTANT_AMBIGU_INTERDIT")
        req = calm_request(); req["samples"][0]["luminance"] = True
        self.assertRefusal(req, "TYPE_INVALIDE")
        req = calm_request()
        req["thresholds"]["max_transitions_per_window"] = True
        self.assertRefusal(req, "TYPE_INVALIDE")
        req = calm_request()
        req["thresholds"]["max_transitions_per_window"] = 3.0
        self.assertRefusal(req, "FLOTTANT_AMBIGU_INTERDIT")
        req = calm_request(); req["samples"][0]["t"] = {"num": 0.0, "den": 1}
        self.assertRefusal(req, "FLOTTANT_AMBIGU_INTERDIT")

    def test_rational_and_bounds_refused(self):
        for bad, code in [
            ({"num": 1, "den": 0}, "RATIONNEL_INVALIDE"),
            ({"num": 1, "den": -2}, "RATIONNEL_INVALIDE"),
            ({"num": 1, "den": 10 ** 7}, "RATIONNEL_INVALIDE"),
            ({"num": 1}, "CHAMP_MANQUANT"),
            ({"num": 1, "den": 2, "extra": 3}, "CHAMP_INCONNU"),
        ]:
            req = calm_request(); req["samples"][0]["luminance"] = bad
            self.assertRefusal(req, code)
        req = calm_request(); req["samples"][0]["luminance"] = rat(3, 2)
        self.assertRefusal(req, "VALEUR_HORS_BORNES")
        req = calm_request(); req["samples"][0]["area_fraction"] = rat(-1, 2)
        self.assertRefusal(req, "VALEUR_HORS_BORNES")
        req = request([sample((0, 1), (0, 1))], delta=(0, 1))
        self.assertRefusal(req, "VALEUR_HORS_BORNES")
        req = request([sample((0, 1), (0, 1))], window=(61, 1))
        self.assertRefusal(req, "VALEUR_HORS_BORNES")
        req = request([sample((0, 1), (0, 1))], max_allowed=-1)
        self.assertRefusal(req, "VALEUR_HORS_BORNES")
        req = request([sample((90_000, 1), (0, 1))])
        self.assertRefusal(req, "VALEUR_HORS_BORNES")

    def test_non_monotone_and_duplicate_instants_refused(self):
        req = request([sample((1, 1), (0, 1)), sample((1, 2), (1, 1))])
        self.assertRefusal(req, "INSTANTS_NON_MONOTONES")
        req = request([sample((1, 2), (0, 1)), sample((2, 4), (1, 1))])
        self.assertRefusal(req, "INSTANT_DUPLIQUE")

    def test_closed_enums_and_asset_id(self):
        req = calm_request(); req["profile"] = "wcag_officiel"
        self.assertRefusal(req, "PROFIL_INCONNU")
        req = calm_request(); req["samples"][0]["saturated_color"] = "rouge"
        self.assertRefusal(req, "COULEUR_SATUREE_INCONNUE")
        req = calm_request(); req["claimed_verdict"] = "garanti_sur"
        self.assertRefusal(req, "VERDICT_REVANDIQUE_INVALIDE")
        for bad_id in ("../etc/passwd", "a/b", "a..b", "", "avec espace",
                       "/absolu", "back\\slash", "abc\n", "abc\r\n"):
            req = calm_request(); req["asset_id"] = bad_id
            self.assertRefusal(req, "ASSET_ID_INVALIDE")

    def test_too_many_samples_refused(self):
        samples = [sample((i, 100), (1, 2)) for i in range(MAX_SAMPLES + 1)]
        self.assertRefusal(request(samples), "TROP_ECHANTILLONS")

    def test_non_dict_and_non_list_refused(self):
        self.assertRefusal([], "TYPE_INVALIDE")
        self.assertRefusal(None, "TYPE_INVALIDE")
        req = calm_request(); req["samples"] = tuple(req["samples"])
        self.assertRefusal(req, "TYPE_INVALIDE")

    # --- bornes de sortie, idempotence, non-mutation -----------------------
    def test_alert_truncation_signalled_with_total(self):
        samples = [sample((i, 100), (i % 2, 1)) for i in range(501)]
        result = evaluate_flash_qc(request(samples, max_allowed=3))
        self.assertEqual(result["alertes_total"], 500)
        self.assertEqual(len(result["alertes"]), 200)
        self.assertTrue(result["alertes_tronquees"])
        self.assertIn("alertes_tronquees", result["warnings"])

    def test_segment_truncation_and_worst_window_tie_earliest(self):
        samples = []
        for burst in range(101):
            # 7 échantillons : la rafale commence et finit à luminance 0,
            # aucune transition parasite entre rafales.
            samples += [sample((burst * 100 + i, 10), (i % 2, 1))
                        for i in range(7)]
        result = evaluate_flash_qc(request(samples, max_allowed=3))
        self.assertEqual(result["segments_total"], 101)
        self.assertEqual(len(result["segments_a_risque"]), 100)
        self.assertTrue(result["segments_tronques"])
        self.assertIn("segments_tronques", result["warnings"])
        # Égalité entre fenêtres : la plus précoce est rapportée.
        self.assertEqual(result["pire_fenetre"]["debut"], rat(1, 10))

    def test_always_warns_unobservable_between_samples_and_json(self):
        import json
        result = evaluate_flash_qc(calm_request())
        self.assertIn("clignotements_entre_echantillons_non_observables",
                      result["warnings"])
        json.dumps(result)  # sortie sérialisable telle quelle
        req = request([sample((0, 1), (1, 2), saturated="autre_saturee"),
                       sample((1, 2), (1, 2))])
        self.assertIn("couleur_saturee_autre_non_evaluee_hors_delta",
                      evaluate_flash_qc(req)["warnings"])

    def test_idempotent_and_non_mutating(self):
        req = flashing_request()
        snapshot = copy.deepcopy(req)
        first = evaluate_flash_qc(req)
        second = evaluate_flash_qc(req)
        self.assertEqual(first, second)
        self.assertEqual(req, snapshot)

    def test_recommendations_proposal_only(self):
        result = evaluate_flash_qc(flashing_request())
        joined = " ".join(result["recommendations"])
        self.assertIn("revue_humaine", joined)
        self.assertIn("outil_specialise_valide", joined)
        self.assertIn("approbation_humaine", joined)
        self.assertNotIn("suppression", joined)


if __name__ == "__main__":
    unittest.main()
