"""Tests du contrat palette : calculs connus, refus nommés, critic-loop."""

from __future__ import annotations

import copy
import unittest
from fractions import Fraction

from yourcut.catalogue.color_palette_sim.fixtures import (
    exemple_alertes,
    exemple_valide,
)
from yourcut.catalogue.color_palette_sim.palette import (
    PaletteContractError,
    analyser_palette,
    contraste_arrondi,
    famille_teinte,
    luminance_relative,
    teinte_exacte,
)


def code_refus(entree) -> str:
    try:
        analyser_palette(entree)
    except PaletteContractError as erreur:
        return erreur.code
    raise AssertionError("aucun refus levé")


class TestCalculsConnus(unittest.TestCase):
    def test_contraste_noir_blanc_21(self):
        self.assertEqual(contraste_arrondi((0, 0, 0), (255, 255, 255)),
                         Fraction(21, 1))

    def test_contraste_identique_1(self):
        self.assertEqual(contraste_arrondi((255, 255, 255), (255, 255, 255)),
                         Fraction(1, 1))

    def test_contraste_gris_frontiere_aa(self):
        # Valeurs WCAG connues : #767676 sur blanc ≈ 4.54 (passe AA),
        # #777777 sur blanc ≈ 4.48 (échoue AA).
        self.assertEqual(contraste_arrondi((118, 118, 118), (255, 255, 255)),
                         Fraction("4.5422"))
        self.assertEqual(contraste_arrondi((119, 119, 119), (255, 255, 255)),
                         Fraction("4.4781"))

    def test_luminance_bornes(self):
        self.assertEqual(luminance_relative(0, 0, 0), 0.0)
        self.assertAlmostEqual(luminance_relative(255, 255, 255), 1.0,
                               places=9)

    def test_teintes_primaires_exactes(self):
        cas = [((255, 0, 0), 0, "rouge"), ((255, 255, 0), 60, "jaune"),
               ((0, 255, 0), 120, "vert"), ((0, 255, 255), 180, "cyan"),
               ((0, 0, 255), 240, "bleu"), ((255, 0, 255), 300, "magenta")]
        for rgb, degres, famille in cas:
            with self.subTest(rgb=rgb):
                self.assertEqual(teinte_exacte(*rgb), Fraction(degres))
                self.assertEqual(famille_teinte(teinte_exacte(*rgb)), famille)

    def test_achromatique_frontiere(self):
        self.assertIsNone(teinte_exacte(100, 112, 100))   # delta = 12
        self.assertIsNotNone(teinte_exacte(100, 113, 100))  # delta = 13


class TestProposition(unittest.TestCase):
    def test_exemple_valide_conforme_sans_safe(self):
        resultat = analyser_palette(exemple_valide())
        self.assertEqual(resultat["verdict"], "conforme_aux_seuils_declares")
        self.assertNotIn("safe", str(resultat).lower())
        self.assertEqual(resultat["confiance"], "declare_non_verifie")
        self.assertTrue(resultat["proposition_seulement"])
        self.assertFalse(resultat["grade_applique"])
        self.assertEqual(resultat["etape_suivante_grade"]["requis"],
                         ["plan_exact", "apercu", "approbation_humaine"])
        self.assertTrue(all(c["passe"] for c in resultat["contrastes"]))
        self.assertTrue(all(c["passe"] for c in resultat["coherence"]))
        self.assertEqual(resultat["alertes_totaux"],
                         {"total": 0, "affiches": 0, "tronque": False})

    def test_exemple_alertes(self):
        resultat = analyser_palette(exemple_alertes())
        self.assertEqual(resultat["verdict"], "alertes_a_revoir")
        codes = {a["code"] for a in resultat["alertes"]}
        self.assertIn("CONTRAST_BELOW_THRESHOLD", codes)
        self.assertIn("COHERENCE_ECART", codes)
        self.assertTrue(resultat["recommandations_revue"])
        self.assertTrue(all(r.startswith("revue_humaine")
                            for r in resultat["recommandations_revue"]))

    def test_manifeste_trie_et_normalise(self):
        entree = exemple_valide()
        entree["shots"][0]["colors"].reverse()
        entree["shots"][0]["colors"][0]["proportion"] = {
            "numerator": 2, "denominator": 20}  # 1/10 non réduit
        resultat = analyser_palette(entree)
        couleurs = resultat["plans"][0]["couleurs"]
        self.assertEqual(couleurs[0]["color_id"], "fond-nuit")
        proportions = {c["color_id"]: c["proportion"] for c in couleurs}
        self.assertIn("1/10", proportions.values())
        self.assertNotIn("2/20", proportions.values())

    def test_sans_paire_verdict_incomplet(self):
        entree = exemple_valide()
        entree["request"]["contrast_pairs"] = []
        resultat = analyser_palette(entree)
        self.assertEqual(resultat["verdict"],
                         "incomplet_sans_paire_contraste")

    def test_un_seul_plan_coherence_non_evaluable(self):
        entree = exemple_valide()
        entree["shots"] = entree["shots"][:1]
        entree["request"]["contrast_pairs"] = \
            entree["request"]["contrast_pairs"][:1]
        resultat = analyser_palette(entree)
        codes = {a["code"] for a in resultat["alertes"]}
        self.assertIn("COHERENCE_NON_EVALUABLE_UN_SEUL_PLAN", codes)
        self.assertEqual(resultat["coherence"], [])

    def test_seuils_exacts_frontiere(self):
        # Seuil exact égal au ratio arrondi connu 4.5422 : passe (>=).
        entree = exemple_valide()
        entree["shots"] = entree["shots"][:1]
        entree["shots"][0]["colors"][2]["components"] = {
            "r": 118, "g": 118, "b": 118}
        entree["shots"][0]["colors"][3]["components"] = {
            "r": 255, "g": 255, "b": 255}
        # fond blanc duplique le texte ? non : texte gris, fond blanc,
        # mais aucune autre couleur blanche dans le plan 1 après ce change
        # sauf... texte-blanc devient gris, fond-carte devient blanc : ok.
        entree["request"] = {
            "profile": "seuils_exacts",
            "seuils": {"contraste_min": {"numerator": 45422,
                                         "denominator": 10000}},
            "contrast_pairs": [{"shot_id": "plan-001",
                                "texte_color_id": "texte-blanc",
                                "fond_color_id": "fond-carte"}],
            "coherence_tolerance": {"numerator": 0, "denominator": 1},
        }
        # dénominateur seuil borné à 1000 : 10000 refusé, on réduit.
        entree["request"]["seuils"]["contraste_min"] = {
            "numerator": 22711, "denominator": 5000}
        self.assertEqual(code_refus(entree), "RATIONAL_OUT_OF_RANGE")
        entree["request"]["seuils"]["contraste_min"] = {
            "numerator": 454, "denominator": 100}  # 4.54 <= 4.5422 passe
        resultat = analyser_palette(entree)
        self.assertTrue(resultat["contrastes"][0]["passe"])
        entree["request"]["seuils"]["contraste_min"] = {
            "numerator": 455, "denominator": 100}  # 4.55 > 4.5422 échoue
        resultat = analyser_palette(entree)
        self.assertFalse(resultat["contrastes"][0]["passe"])

    def test_idempotence_et_non_mutation(self):
        entree = exemple_valide()
        copie = copy.deepcopy(entree)
        premier = analyser_palette(entree)
        second = analyser_palette(entree)
        self.assertEqual(premier, second)
        self.assertEqual(entree, copie)

    def test_troncature_alertes_signalee(self):
        # 32 plans x paires en échec -> plus de 50 alertes, total signalé.
        entree = exemple_valide()
        plans, paires = [], []
        for i in range(32):
            plan = copy.deepcopy(entree["shots"][0])
            plan["shot_id"] = f"plan-{i:03d}"
            plan["colors"][0]["proportion"] = {"numerator": 2,
                                               "denominator": 5}
            plan["colors"][2]["components"] = {"r": 128, "g": 128, "b": 128}
            plan["colors"][3]["components"] = {"r": 140, "g": 140, "b": 140}
            plan["colors"].append(
                {"color_id": "texte-2", "role": "texte",
                 "components": {"r": 120, "g": 120, "b": 120},
                 "proportion": {"numerator": 1, "denominator": 10}})
            plan["colors"].append(
                {"color_id": "fond-2", "role": "fond",
                 "components": {"r": 135, "g": 135, "b": 135},
                 "proportion": {"numerator": 1, "denominator": 10}})
            plans.append(plan)
            paires.append({"shot_id": plan["shot_id"],
                           "texte_color_id": "texte-blanc",
                           "fond_color_id": "fond-carte"})
            paires.append({"shot_id": plan["shot_id"],
                           "texte_color_id": "texte-2",
                           "fond_color_id": "fond-2"})
        entree["shots"] = plans
        entree["request"]["contrast_pairs"] = paires
        resultat = analyser_palette(entree)
        self.assertGreater(resultat["alertes_totaux"]["total"], 50)
        self.assertEqual(resultat["alertes_totaux"]["affiches"], 50)
        self.assertTrue(resultat["alertes_totaux"]["tronque"])
        self.assertEqual(len(resultat["alertes"]), 50)


class TestRefusNommes(unittest.TestCase):
    def setUp(self):
        self.base = exemple_valide()

    def refuse(self, mutation, code):
        entree = copy.deepcopy(self.base)
        mutation(entree)
        self.assertEqual(code_refus(entree), code)

    def test_champ_inconnu(self):
        self.refuse(lambda e: e.update({"extra": 1}), "UNKNOWN_FIELD")
        self.refuse(lambda e: e["shots"][0].update({"note": "x"}),
                    "UNKNOWN_FIELD")
        self.refuse(lambda e: e["request"].update({"seuils": {}}),
                    "UNKNOWN_FIELD")  # seuils interdit hors seuils_exacts

    def test_champ_manquant(self):
        self.refuse(lambda e: e.pop("request"), "MISSING_FIELD")
        self.refuse(lambda e: e["shots"][0]["colors"][0].pop("role"),
                    "MISSING_FIELD")

    def test_champs_interdits(self):
        self.refuse(lambda e: e.update({"path": "/tmp/x"}), "FORBIDDEN_FIELD")
        self.refuse(lambda e: e["request"].update({"auto_grade": True}),
                    "FORBIDDEN_FIELD")
        self.refuse(lambda e: e["shots"][0].update({"lut": "x"}),
                    "FORBIDDEN_FIELD")

    def test_booleens_et_flottants(self):
        self.refuse(lambda e: e["shots"][0]["colors"][0]["components"]
                    .update({"r": True}), "BOOLEAN_NOT_ALLOWED")
        self.refuse(lambda e: e["shots"][0]["colors"][0]["components"]
                    .update({"r": 255.0}), "FLOAT_NOT_ALLOWED")
        self.refuse(lambda e: e["shots"][0]["colors"][0]
                    .update({"proportion": 0.6}), "TYPE_INVALID")
        self.refuse(lambda e: e["request"]
                    .update({"coherence_tolerance": 0.1}), "TYPE_INVALID")
        self.refuse(lambda e: e["shots"][0]["colors"][0]["proportion"]
                    .update({"numerator": float("nan")}),
                    "FLOAT_NOT_ALLOWED")

    def test_composantes_hors_bornes(self):
        for valeur in (-1, 256, 10 ** 30):
            with self.subTest(valeur=valeur):
                self.refuse(lambda e, v=valeur: e["shots"][0]["colors"][0]
                            ["components"].update({"r": v}),
                            "COMPONENT_OUT_OF_RANGE")

    def test_proportions_incoherentes(self):
        self.refuse(lambda e: e["shots"][0]["colors"][0]["proportion"]
                    .update({"numerator": 1, "denominator": 2}),
                    "PROPORTION_SUM_MISMATCH")  # somme 9/10
        self.refuse(lambda e: e["shots"][0]["colors"][0]["proportion"]
                    .update({"numerator": 0}), "RATIONAL_OUT_OF_RANGE")
        self.refuse(lambda e: e["shots"][0]["colors"][0]["proportion"]
                    .update({"denominator": 0}), "RATIONAL_OUT_OF_RANGE")
        self.refuse(lambda e: e["shots"][0]["colors"][0]["proportion"]
                    .update({"numerator": 10 ** 30}),
                    "RATIONAL_OUT_OF_RANGE")

    def test_doublons(self):
        self.refuse(lambda e: e["shots"].append(
            copy.deepcopy(e["shots"][0])), "DUPLICATE_SHOT_ID")
        self.refuse(lambda e: e["shots"][0]["colors"][1]
                    .update({"color_id": "fond-nuit"}),
                    "DUPLICATE_COLOR_ID")
        self.refuse(lambda e: e["shots"][0]["colors"][1]
                    .update({"components": {"r": 16, "g": 32, "b": 96}}),
                    "DUPLICATE_COLOR_COMPONENTS")
        self.refuse(lambda e: e["request"]["contrast_pairs"].append(
            dict(e["request"]["contrast_pairs"][0])),
            "DUPLICATE_CONTRAST_PAIR")

    def test_ids_chemins_et_unicode(self):
        for mauvais in ("../etc/passwd", "a/b", "a\\b", "..", "plán-1", ""):
            with self.subTest(mauvais=mauvais):
                self.refuse(lambda e, v=mauvais: e["shots"][0]
                            .update({"shot_id": v}),
                            "PATH_LIKE_ID" if "/" in mauvais
                            or "\\" in mauvais or mauvais == ".."
                            else "ID_INVALID")

    def test_espace_role_profil_fermes(self):
        self.refuse(lambda e: e["shots"][0]
                    .update({"color_space": "rec2020"}),
                    "UNSUPPORTED_COLOR_SPACE")
        self.refuse(lambda e: e["shots"][0]["colors"][0]
                    .update({"role": "principal"}), "ROLE_INVALID")
        self.refuse(lambda e: e["request"].update({"profile": "strict"}),
                    "PROFILE_INVALID")
        self.refuse(lambda e: e.update({"schema_version": "v2"}),
                    "SCHEMA_VERSION_INVALID")

    def test_sans_dominante(self):
        self.refuse(lambda e: e["shots"][0]["colors"][0]
                    .update({"role": "accent"}), "NO_DOMINANTE")

    def test_paires_references_et_roles(self):
        self.refuse(lambda e: e["request"]["contrast_pairs"][0]
                    .update({"shot_id": "plan-999"}),
                    "UNKNOWN_SHOT_REFERENCE")
        self.refuse(lambda e: e["request"]["contrast_pairs"][0]
                    .update({"texte_color_id": "inconnue"}),
                    "UNKNOWN_COLOR_REFERENCE")
        self.refuse(lambda e: e["request"]["contrast_pairs"][0]
                    .update({"texte_color_id": "accent-royal"}),
                    "ROLE_MISMATCH")
        # Couleur d'un autre plan : référence inconnue dans ce plan.
        self.refuse(lambda e: e["request"]["contrast_pairs"][0]
                    .update({"fond_color_id": "fond-carte-2"}),
                    "UNKNOWN_COLOR_REFERENCE")

    def test_seuils_hors_bornes(self):
        def avec_seuil(num, den):
            def mutation(e):
                e["request"] = {
                    "profile": "seuils_exacts",
                    "seuils": {"contraste_min": {"numerator": num,
                                                 "denominator": den}},
                    "contrast_pairs": e["request"]["contrast_pairs"],
                    "coherence_tolerance": {"numerator": 1,
                                            "denominator": 10},
                }
            return mutation
        self.refuse(avec_seuil(22, 1), "RATIONAL_OUT_OF_RANGE")   # > 21
        self.refuse(avec_seuil(1, 2), "RATIONAL_OUT_OF_RANGE")    # < 1
        self.refuse(lambda e: e["request"].update(
            {"coherence_tolerance": {"numerator": 3, "denominator": 2}}),
            "RATIONAL_OUT_OF_RANGE")  # tolérance > 1

    def test_bornes_anti_abus(self):
        self.refuse(lambda e: e.update({"shots": []}), "EMPTY_LIST")
        self.refuse(lambda e: e.update(
            {"shots": [copy.deepcopy(e["shots"][0])] * 33}),
            "LIMIT_EXCEEDED")
        self.refuse(lambda e: e["shots"][0].update({"colors": []}),
                    "EMPTY_LIST")

    def test_types_racine(self):
        for mauvaise in (None, [], "palette", 42, True):
            with self.subTest(mauvaise=mauvaise):
                self.assertIn(code_refus(mauvaise),
                              ("TYPE_INVALID", "MISSING_FIELD",
                               "UNKNOWN_FIELD"))

    def test_imbrication_profonde_refusee_sans_crash(self):
        profond: dict = {}
        courant = profond
        for _ in range(200):
            courant["x"] = {}
            courant = courant["x"]
        self.assertEqual(code_refus(profond), "LIMIT_EXCEEDED")

    def test_critic_loop_durcissements(self):
        # Clé interdite en casse mixte, profil manquant nommé, liste géante
        # refusée au balayage, identifiant géant refusé sans balayage coûteux.
        self.refuse(lambda e: e.update({"Path": "x"}), "FORBIDDEN_FIELD")
        self.refuse(lambda e: e["request"].pop("profile"), "MISSING_FIELD")
        self.refuse(lambda e: e.update({"shots": [0] * 100_000}),
                    "LIMIT_EXCEEDED")
        self.refuse(lambda e: e["shots"][0].update(
            {"shot_id": "a" * 100_000}), "ID_INVALID")
        self.refuse(lambda e: e["shots"][0]["colors"][0]["proportion"]
                    .update({"numerator": -1}), "RATIONAL_OUT_OF_RANGE")

    def test_ordre_paires_sans_effet(self):
        entree = exemple_valide()
        entree["request"]["contrast_pairs"].reverse()
        self.assertEqual(analyser_palette(entree),
                         analyser_palette(exemple_valide()))

    def test_dominante_pas_la_plus_grande_avertissement(self):
        entree = exemple_valide()
        entree["shots"][0]["colors"][0]["proportion"] = {
            "numerator": 1, "denominator": 10}
        entree["shots"][0]["colors"][1]["proportion"] = {
            "numerator": 7, "denominator": 10}
        resultat = analyser_palette(entree)
        codes = {a["code"] for a in resultat["alertes"]}
        self.assertIn("DOMINANTE_NOT_LARGEST", codes)

    def test_teinte_enroulement_rouge(self):
        teinte = teinte_exacte(255, 0, 10)
        self.assertGreater(teinte, Fraction(345))
        self.assertEqual(famille_teinte(teinte), "rouge")

    def test_tuple_refuse(self):
        entree = copy.deepcopy(self.base)
        entree["shots"] = tuple(entree["shots"])
        self.assertEqual(code_refus(entree), "TYPE_INVALID")


if __name__ == "__main__":
    unittest.main()
