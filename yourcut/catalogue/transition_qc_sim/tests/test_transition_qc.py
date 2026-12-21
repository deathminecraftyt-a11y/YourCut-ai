"""Tests du contrat QC transitions (logique pure, aucun média)."""
import copy
import unittest

from yourcut.catalogue.transition_qc_sim import (
    MAX_TRANSITIONS, MAX_WARNINGS, TransitionQcError, evaluate_transition_qc,
)


def transition(**over):
    base = {
        "id": "t1", "type": "dissolve", "start_frame": 500,
        "duration_frames": 24, "handle_before_frames": 20,
        "handle_after_frames": 20, "clip_before_id": "plan_a",
        "clip_after_id": "plan_b",
    }
    base.update(over)
    return base


def payload(transitions=None, **over):
    base = {
        "timeline_duration_frames": 3000,  # 2 min à 25 fps
        "fps": {"numerator": 25, "denominator": 1},
        "policy": {
            "min_duration_frames": 6, "max_duration_frames": 50,
            "min_gap_frames": 25, "max_density_per_minute": 30,
            "max_same_type_permille": 1000, "handle_policy": "warn",
        },
        "transitions": [transition()] if transitions is None else transitions,
    }
    base.update(over)
    return base


def codes(result):
    return [a["code"] for a in result["alerts"]]


class TestConformeEtCalculs(unittest.TestCase):
    def test_conforme_proposition_non_appliquee(self):
        r = evaluate_transition_qc(payload())
        self.assertEqual(r["verdict"], "conforme")
        self.assertIs(r["applied"], False)
        self.assertIs(r["auto_correction"], False)
        self.assertEqual(r["alerts"], [])
        self.assertEqual(r["review_proposals"], [])

    def test_calculs_exacts_par_type(self):
        r = evaluate_transition_qc(payload([
            transition(),
            transition(id="t2", type="cut", start_frame=1000,
                       duration_frames=0, handle_before_frames=0,
                       handle_after_frames=0, clip_before_id="plan_b",
                       clip_after_id="plan_c"),
            transition(id="t3", type="dissolve", start_frame=2000,
                       duration_frames=26, clip_before_id="plan_c",
                       clip_after_id="plan_d"),
        ]))
        self.assertEqual(r["transition_count"], 3)
        self.assertEqual(r["counts_by_type"]["dissolve"], 2)
        self.assertEqual(r["counts_by_type"]["cut"], 1)
        self.assertEqual(r["counts_by_type"]["wipe"], 0)  # types fermés tous présents
        self.assertEqual(r["duration_frames_by_type"]["dissolve"], 50)
        self.assertEqual(r["duration_seconds_by_type"]["dissolve"], "2/1")
        self.assertEqual(r["total_transition_frames"], 50)
        self.assertEqual(r["timeline_share_permille"], 50 * 1000 // 3000)
        self.assertEqual(r["density_per_minute"], "3/2")  # 3 transitions / 2 min
        self.assertEqual(r["fps"], "25/1")

    def test_cadence_fractionnaire_exacte(self):
        # Cadence NTSC exacte acceptée, jamais arrondie en flottant.
        p = payload(fps={"numerator": 30000, "denominator": 1001})
        self.assertEqual(evaluate_transition_qc(p)["fps"], "30000/1001")
        p = payload(fps={"numerator": 240, "denominator": 10})  # 24 fps réduit
        self.assertEqual(evaluate_transition_qc(p)["fps"], "24/1")

    def test_zero_transition(self):
        r = evaluate_transition_qc(payload([]))
        self.assertEqual(r["verdict"], "conforme")
        self.assertEqual(r["density_per_minute"], "0/1")
        self.assertEqual(r["transition_count"], 0)

    def test_non_mutation_et_idempotence(self):
        p = payload()
        snapshot = copy.deepcopy(p)
        r1 = evaluate_transition_qc(p)
        r2 = evaluate_transition_qc(p)
        self.assertEqual(p, snapshot)
        self.assertEqual(r1, r2)


class TestAlertes(unittest.TestCase):
    def test_duree_trop_courte_et_longue(self):
        r = evaluate_transition_qc(payload([transition(duration_frames=4)]))
        self.assertIn("duree_trop_courte", codes(r))
        self.assertEqual(r["verdict"], "a_revoir")
        r = evaluate_transition_qc(payload([
            transition(duration_frames=80, handle_before_frames=50,
                       handle_after_frames=50)]))
        self.assertIn("duree_trop_longue", codes(r))
        self.assertEqual(r["verdict"], "a_revoir")  # <= 2*max : warn

    def test_duree_tres_longue_non_conforme(self):
        r = evaluate_transition_qc(payload([
            transition(duration_frames=101, handle_before_frames=60,
                       handle_after_frames=60)]))
        self.assertEqual(r["verdict"], "non_conforme")

    def test_cut_duree_et_transition_sans_duree(self):
        r = evaluate_transition_qc(payload([
            transition(type="cut", duration_frames=10)]))
        self.assertIn("cut_duree_non_nulle", codes(r))
        r = evaluate_transition_qc(payload([transition(duration_frames=0)]))
        self.assertIn("transition_sans_duree", codes(r))

    def test_poignees_arrondi_superieur(self):
        # durée 25 -> requise 13 de chaque côté
        r = evaluate_transition_qc(payload([
            transition(duration_frames=25, handle_before_frames=12,
                       handle_after_frames=13)]))
        self.assertEqual(codes(r), ["poignee_avant_insuffisante"])
        self.assertIn("requise=13", r["alerts"][0]["detail"])

    def test_politique_poignees_fail(self):
        p = payload([transition(handle_before_frames=0)])
        p["policy"]["handle_policy"] = "fail"
        self.assertEqual(evaluate_transition_qc(p)["verdict"], "non_conforme")
        self.assertEqual(evaluate_transition_qc(payload(
            [transition(handle_before_frames=0)]))["verdict"], "a_revoir")

    def test_ecart_et_bord(self):
        r = evaluate_transition_qc(payload([
            transition(start_frame=0),
            transition(id="t2", start_frame=30, clip_before_id="plan_b",
                       clip_after_id="plan_c"),
        ]))
        self.assertIn("transition_en_bord", codes(r))
        self.assertIn("ecart_trop_faible", codes(r))  # écart 6 < 25

    def test_densite_et_type_dominant(self):
        many = [transition(id=f"t{i}", start_frame=100 + i * 100,
                           clip_before_id=f"p{i}", clip_after_id=f"p{i+1}")
                for i in range(10)]
        p = payload(many)
        p["policy"]["max_density_per_minute"] = 4  # densité réelle 5/min
        p["policy"]["max_same_type_permille"] = 500
        r = evaluate_transition_qc(p)
        self.assertIn("densite_trop_elevee", codes(r))
        self.assertIn("type_dominant", codes(r))
        p["policy"]["max_density_per_minute"] = 2  # 5 > 2*2 : fail
        self.assertEqual(evaluate_transition_qc(p)["verdict"], "non_conforme")

    def test_propositions_bornees_et_troncature_signalee(self):
        many = [transition(id=f"t{i}", type="cut", duration_frames=10,
                           start_frame=100 + i * 50,
                           clip_before_id=f"p{i}", clip_after_id=f"p{i+1}")
                for i in range(150)]
        p = payload(many, timeline_duration_frames=10000)
        r = evaluate_transition_qc(p)
        self.assertEqual(len(r["alerts"]), MAX_WARNINGS)
        self.assertEqual(len(r["review_proposals"]), MAX_WARNINGS)
        self.assertGreater(r["alerts_total"], MAX_WARNINGS)
        self.assertIs(r["alerts_truncated"], True)
        self.assertTrue(all(x["applied"] is False
                            for x in r["review_proposals"]))


class TestRefusFailClosed(unittest.TestCase):
    def assert_refus(self, p, code):
        with self.assertRaises(TransitionQcError) as cm:
            evaluate_transition_qc(p)
        self.assertEqual(cm.exception.code, code)

    def test_champs_inconnus_et_manquants(self):
        p = payload(); p["extra"] = 1
        self.assert_refus(p, "champ_inconnu")
        p = payload(); del p["fps"]
        self.assert_refus(p, "champ_manquant")
        p = payload([transition(couleur="rouge")])
        self.assert_refus(p, "champ_inconnu")
        p = payload(); p["policy"]["extra"] = 1
        self.assert_refus(p, "champ_inconnu")

    def test_correction_auto_et_chemins_refuses_nommes(self):
        p = payload(); p["auto_fix"] = True
        self.assert_refus(p, "correction_automatique_interdite")
        p = payload([transition(path="/tmp/x.mp4")])
        self.assert_refus(p, "chemin_ou_secret_interdit")
        p = payload(); p["policy"]["apply"] = True
        self.assert_refus(p, "correction_automatique_interdite")

    def test_booleens_deguises_et_flottants(self):
        self.assert_refus(payload([transition(duration_frames=True)]),
                          "entier_exact_attendu")
        self.assert_refus(payload(timeline_duration_frames=False),
                          "entier_exact_attendu")
        self.assert_refus(payload([transition(start_frame=500.0)]),
                          "flottant_ambigu")
        self.assert_refus(payload([transition(duration_frames=float("nan"))]),
                          "flottant_ambigu")

    def test_type_inconnu_et_identifiants(self):
        self.assert_refus(payload([transition(type="glitch")]),
                          "type_transition_inconnu")
        self.assert_refus(payload([transition(id="../t1")]),
                          "identifiant_opaque_invalide")
        self.assert_refus(payload([transition(clip_before_id="/a/b")]),
                          "identifiant_opaque_invalide")
        self.assert_refus(payload([transition(clip_after_id="plan_a")]),
                          "plans_adjacents_identiques")
        self.assert_refus(payload([transition(), transition(
            start_frame=1000, clip_before_id="plan_b",
            clip_after_id="plan_c")]), "identifiant_duplique")

    def test_ordre_chevauchement_hors_duree(self):
        self.assert_refus(payload([
            transition(start_frame=1000),
            transition(id="t2", start_frame=500, clip_before_id="plan_b",
                       clip_after_id="plan_c")]),
            "transitions_non_ordonnees")
        self.assert_refus(payload([
            transition(), transition(id="t2", start_frame=500,
                                     clip_before_id="plan_b",
                                     clip_after_id="plan_c")]),
            "transitions_non_ordonnees")  # même instant
        self.assert_refus(payload([
            transition(), transition(id="t2", start_frame=510,
                                     clip_before_id="plan_b",
                                     clip_after_id="plan_c")]),
            "transitions_chevauchantes")
        self.assert_refus(payload([transition(start_frame=2990)]),
                          "transition_hors_duree")
        self.assert_refus(payload([transition(start_frame=3000,
                                              duration_frames=0)]),
                          "transition_hors_duree")
        self.assert_refus(payload([transition(start_frame=-1)]),
                          "valeur_hors_bornes")

    def test_politique_invalide_et_bornes(self):
        p = payload(); p["policy"]["handle_policy"] = "ignore"
        self.assert_refus(p, "politique_poignees_inconnue")
        p = payload(); p["policy"]["min_duration_frames"] = 60
        self.assert_refus(p, "politique_durees_incoherente")
        p = payload(); p["policy"]["max_same_type_permille"] = 1001
        self.assert_refus(p, "valeur_hors_bornes")
        self.assert_refus(payload(fps={"numerator": 0, "denominator": 1}),
                          "valeur_hors_bornes")
        self.assert_refus(payload(fps={"numerator": 241, "denominator": 1}),
                          "cadence_hors_bornes")
        many = [transition(id=f"t{i}", start_frame=i * 10, duration_frames=0,
                           type="cut", clip_before_id=f"p{i}",
                           clip_after_id=f"p{i+1}")
                for i in range(MAX_TRANSITIONS + 1)]
        self.assert_refus(payload(many, timeline_duration_frames=100000),
                          "trop_de_transitions")

    def test_detail_erreur_borne_et_imbrication(self):
        # Critic-loop : une valeur énorme n'est pas recopiée dans l'erreur.
        with self.assertRaises(TransitionQcError) as cm:
            evaluate_transition_qc(payload([transition(type="x" * 100_000)]))
        self.assertLess(len(str(cm.exception)), 200)
        deep = cur = {}
        for _ in range(30):
            cur["a"] = {}
            cur = cur["a"]
        self.assert_refus(deep, "imbrication_trop_profonde")

    def test_racine_non_objet(self):
        self.assert_refus([], "objet_attendu")
        self.assert_refus(None, "objet_attendu")
        self.assert_refus(payload(transitions={}), "liste_attendue")


if __name__ == "__main__":
    unittest.main()
