"""Tests du prototype QC artefacts temporels (logique pure)."""
from __future__ import annotations

import copy
import unittest

from yourcut.catalogue.temporal_artifact_qc_sim.fixtures import (
    alert_request, calm_request, claimed_clean_but_alert_request, rat,
    review_request,
)
from yourcut.catalogue.temporal_artifact_qc_sim.qc import (
    MAX_REVIEW_RETURNED, MAX_SEGMENTS, TemporalArtifactQcRefusal,
    evaluate_temporal_artifact_qc,
)


def seg(debut, fin, type_="ghosting", score=None):
    return {"debut": debut, "fin": fin, "type": type_,
            "score": rat(9, 10) if score is None else score}


class TestCalculsExact(unittest.TestCase):
    def test_calme_aucun_depassement(self):
        result = evaluate_temporal_artifact_qc(calm_request())
        self.assertEqual(result["verdict"],
                         "aucun_depassement_des_seuils_declares")
        self.assertEqual(result["duree_affectee_totale"], rat(5))
        self.assertEqual(result["proportion_affectee"], rat(1, 12))
        self.assertEqual(result["segments_a_revoir"], [])
        self.assertTrue(result["proposal_only"])
        self.assertFalse(result["applied"])
        self.assertFalse(result["auto_correction"])
        self.assertEqual(result["confidence"], "declare_non_verifie")

    def test_par_type_toujours_trois_types(self):
        result = evaluate_temporal_artifact_qc(calm_request())
        self.assertEqual(sorted(result["par_type"]),
                         ["ghosting", "saccades", "scintillement"])
        self.assertEqual(result["par_type"]["saccades"]["nombre_segments"], 0)
        self.assertIsNone(result["par_type"]["saccades"]["pire_score"])
        self.assertEqual(
            result["par_type"]["scintillement"]["duree_affectee"], rat(2))
        self.assertEqual(
            result["par_type"]["ghosting"]["pire_score"], rat(3, 10))

    def test_revue_recommandee(self):
        result = evaluate_temporal_artifact_qc(review_request())
        self.assertEqual(result["verdict"], "revue_recommandee")
        self.assertEqual(result["proportion_attention"], rat(1, 20))
        self.assertEqual(result["proportion_critique"], rat(0))
        self.assertEqual(result["segments_a_revoir"][0]["niveau"],
                         "attention")

    def test_alerte_proportion_critique(self):
        result = evaluate_temporal_artifact_qc(alert_request())
        self.assertEqual(result["verdict"], "alerte_a_revoir")
        self.assertEqual(result["duree_critique"], rat(6))
        self.assertEqual(result["proportion_critique"], rat(1, 10))
        self.assertEqual(result["proportion_attention"], rat(3, 20))
        self.assertEqual(result["pire_segment"]["type"], "scintillement")
        self.assertEqual(result["pire_segment"]["score"], rat(9, 10))

    def test_contact_fin_debut_admis(self):
        # alert_request : fin 6 puis debut 6, aucun chevauchement.
        result = evaluate_temporal_artifact_qc(alert_request())
        self.assertEqual(result["segments_total"], 2)
        self.assertEqual(result["duree_affectee_totale"], rat(9))

    def test_score_egal_seuil_compte(self):
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(3), score=rat(1, 2))]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["segments_attention_total"], 1)
        self.assertEqual(result["verdict"], "revue_recommandee")
        request["segments"] = [seg(rat(0), rat(1), score=rat(4, 5))]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["segments_critique_total"], 1)

    def test_proportion_egale_max_ne_depasse_pas(self):
        request = calm_request()
        # Durée critique 6/5 s sur 60 s = 1/50 = proportion_critique_max.
        request["segments"] = [seg(rat(0), rat(6, 5), score=rat(9, 10))]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["proportion_critique"], rat(1, 50))
        self.assertEqual(result["verdict"], "revue_recommandee")

    def test_pire_segment_egalite_plus_precoce(self):
        request = calm_request()
        request["segments"] = [
            seg(rat(0), rat(2), "saccades", rat(3, 5)),
            seg(rat(5), rat(7), "ghosting", rat(3, 5)),
        ]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["pire_segment"]["debut"], rat(0))
        self.assertEqual(result["pire_segment"]["type"], "saccades")

    def test_segments_vides_ne_prouve_rien(self):
        request = calm_request()
        request["segments"] = []
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["verdict"],
                         "aucun_depassement_des_seuils_declares")
        self.assertIn("aucun_segment_declare_ne_prouve_rien",
                      result["warnings"])
        self.assertIsNone(result["pire_segment"])
        self.assertEqual(result["proportion_affectee"], rat(0))

    def test_bornes_duree_incluses(self):
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(60), score=rat(1, 10))]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["proportion_affectee"], rat(1))

    def test_verdict_revandique_ignore(self):
        result = evaluate_temporal_artifact_qc(
            claimed_clean_but_alert_request())
        self.assertEqual(result["verdict"], "alerte_a_revoir")
        self.assertIn("verdict_revandique_ignore", result["warnings"])

    def test_tri_revue_pire_score_dabord(self):
        request = calm_request()
        request["segments"] = [
            seg(rat(0), rat(1), "ghosting", rat(3, 5)),
            seg(rat(2), rat(3), "saccades", rat(9, 10)),
        ]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual([s["type"] for s in result["segments_a_revoir"]],
                         ["saccades", "ghosting"])

    def test_troncature_signalee_totaux_exacts(self):
        request = calm_request()
        request["duration_seconds"] = rat(10000)
        request["segments"] = [
            seg(rat(i * 2), rat(i * 2 + 1), score=rat(3, 5))
            for i in range(MAX_REVIEW_RETURNED + 5)
        ]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(len(result["segments_a_revoir"]),
                         MAX_REVIEW_RETURNED)
        self.assertEqual(result["segments_a_revoir_total"],
                         MAX_REVIEW_RETURNED + 5)
        self.assertTrue(result["segments_a_revoir_tronques"])
        self.assertIn("segments_a_revoir_tronques", result["warnings"])

    def test_idempotence_et_non_mutation(self):
        request = alert_request()
        snapshot = copy.deepcopy(request)
        first = evaluate_temporal_artifact_qc(request)
        second = evaluate_temporal_artifact_qc(request)
        self.assertEqual(first, second)
        self.assertEqual(request, snapshot)
        self.assertEqual(first["warnings"], sorted(first["warnings"]))


class TestRefusFailClosed(unittest.TestCase):
    def assert_refusal(self, request, code):
        with self.assertRaises(TemporalArtifactQcRefusal) as ctx:
            evaluate_temporal_artifact_qc(request)
        self.assertEqual(ctx.exception.code, code)

    def test_champ_inconnu_et_manquant(self):
        request = calm_request()
        request["extra"] = 1
        self.assert_refusal(request, "CHAMP_INCONNU")
        request = calm_request()
        del request["segments"]
        self.assert_refusal(request, "CHAMP_MANQUANT")
        request = calm_request()
        request["segments"][0]["note"] = "x"
        self.assert_refusal(request, "CHAMP_INCONNU")

    def test_chemin_interdit_partout(self):
        for mutate in (
            lambda r: r.update({"path": "/tmp/x.mp4"}),
            lambda r: r["segments"][0].update({"url": "https://x"}),
            lambda r: r["thresholds"].update({"file": "x"}),
        ):
            request = calm_request()
            mutate(request)
            self.assert_refusal(request, "CHEMIN_INTERDIT")

    def test_correction_automatique_interdite(self):
        for field in ("auto_correct", "apply", "delete_segments",
                      "deflicker", "corriger"):
            request = calm_request()
            request[field] = True
            self.assert_refusal(request,
                                "CORRECTION_AUTOMATIQUE_INTERDITE")
        request = calm_request()
        request["segments"][0]["fix"] = True
        self.assert_refusal(request, "CORRECTION_AUTOMATIQUE_INTERDITE")

    def test_flottants_et_booleens_refuses(self):
        request = calm_request()
        request["segments"][0]["score"] = 0.5
        self.assert_refusal(request, "FLOTTANT_AMBIGU_INTERDIT")
        request = calm_request()
        request["duration_seconds"] = 60.0
        self.assert_refusal(request, "FLOTTANT_AMBIGU_INTERDIT")
        request = calm_request()
        request["segments"][0]["score"] = {"num": True, "den": 2}
        self.assert_refusal(request, "TYPE_INVALIDE")
        request = calm_request()
        request["segments"] = True
        self.assert_refusal(request, "TYPE_INVALIDE")

    def test_rationnel_invalide(self):
        for bad in ({"num": 1, "den": 0}, {"num": 1, "den": -2},
                    {"num": 1, "den": 10 ** 7}, {"num": 1},
                    {"num": 1, "den": 2, "extra": 3}):
            request = calm_request()
            request["segments"][0]["score"] = bad
            with self.assertRaises(TemporalArtifactQcRefusal):
                evaluate_temporal_artifact_qc(request)

    def test_score_hors_bornes(self):
        for score in (rat(3, 2), rat(-1, 2)):
            request = calm_request()
            request["segments"][0]["score"] = score
            self.assert_refusal(request, "VALEUR_HORS_BORNES")

    def test_type_artefact_inconnu(self):
        request = calm_request()
        request["segments"][0]["type"] = "compression"
        self.assert_refusal(request, "TYPE_ARTEFACT_INCONNU")
        request = calm_request()
        request["segments"][0]["type"] = 3
        self.assert_refusal(request, "TYPE_ARTEFACT_INCONNU")

    def test_chevauchement_doublon_non_ordonne(self):
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(5)), seg(rat(4), rat(8))]
        self.assert_refusal(request, "SEGMENTS_CHEVAUCHANTS")
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(5)), seg(rat(0), rat(5))]
        self.assert_refusal(request, "SEGMENT_DUPLIQUE")
        # Même plage, type différent : chevauchement, pas doublon.
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(5), "ghosting"),
                               seg(rat(0), rat(5), "saccades")]
        self.assert_refusal(request, "SEGMENTS_CHEVAUCHANTS")
        request = calm_request()
        request["segments"] = [seg(rat(10), rat(12)), seg(rat(0), rat(2))]
        self.assert_refusal(request, "SEGMENTS_NON_ORDONNES")

    def test_hors_duree_et_duree_invalide(self):
        request = calm_request()
        request["segments"] = [seg(rat(59), rat(61))]
        self.assert_refusal(request, "SEGMENT_HORS_DUREE")
        request = calm_request()
        request["segments"] = [seg(rat(-1), rat(2))]
        self.assert_refusal(request, "SEGMENT_HORS_DUREE")
        request = calm_request()
        request["segments"] = [seg(rat(5), rat(5))]
        self.assert_refusal(request, "SEGMENT_DUREE_INVALIDE")
        request = calm_request()
        request["segments"] = [seg(rat(6), rat(5))]
        self.assert_refusal(request, "SEGMENT_DUREE_INVALIDE")
        request = calm_request()
        request["duration_seconds"] = rat(0)
        self.assert_refusal(request, "VALEUR_HORS_BORNES")

    def test_seuils_incoherents(self):
        request = calm_request()
        request["thresholds"]["score_critique_min"] = rat(1, 2)
        self.assert_refusal(request, "SEUILS_INCOHERENTS")
        request = calm_request()
        request["thresholds"]["proportion_critique_max"] = rat(1, 5)
        self.assert_refusal(request, "SEUILS_INCOHERENTS")
        request = calm_request()
        request["thresholds"]["score_attention_min"] = rat(0)
        self.assert_refusal(request, "VALEUR_HORS_BORNES")

    def test_asset_profil_verdict_revandique(self):
        for bad in ("../x", "a/b", "a\n", "", "a..b", 42):
            request = calm_request()
            request["asset_id"] = bad
            self.assert_refusal(request, "ASSET_ID_INVALIDE")
        request = calm_request()
        request["profile"] = "broadcast_v2"
        self.assert_refusal(request, "PROFIL_INCONNU")
        request = calm_request()
        request["claimed_verdict"] = "parfait"
        self.assert_refusal(request, "VERDICT_REVANDIQUE_INVALIDE")

    def test_trop_segments(self):
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(1))] * (MAX_SEGMENTS + 1)
        self.assert_refusal(request, "TROP_SEGMENTS")

    def test_critic_casse_nan_rationnel_non_reduit(self):
        # Champs interdits insensibles à la casse.
        request = calm_request()
        request["Path"] = "/tmp/x.mp4"
        self.assert_refusal(request, "CHEMIN_INTERDIT")
        request = calm_request()
        request["AUTO_CORRECT"] = True
        self.assert_refusal(request, "CORRECTION_AUTOMATIQUE_INTERDITE")
        # NaN/infini sont des flottants : refusés comme ambigus.
        for bad in (float("nan"), float("inf")):
            request = calm_request()
            request["segments"][0]["score"] = bad
            self.assert_refusal(request, "FLOTTANT_AMBIGU_INTERDIT")
        # Rationnel non réduit 2/4 == seuil 1/2 : compte, sortie réduite.
        request = calm_request()
        request["segments"] = [seg(rat(0), rat(3), score=rat(2, 4))]
        result = evaluate_temporal_artifact_qc(request)
        self.assertEqual(result["segments_attention_total"], 1)
        self.assertEqual(result["pire_segment"]["score"], rat(1, 2))

    def test_demande_non_objet(self):
        for bad in (None, [], "x", True, 3.5):
            with self.assertRaises(TemporalArtifactQcRefusal):
                evaluate_temporal_artifact_qc(bad)


if __name__ == "__main__":
    unittest.main()
