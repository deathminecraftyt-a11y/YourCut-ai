"""Tests du compteur cœur 72 — lancer depuis la racine du dépôt :

    python3 -m unittest yourcut.catalogue.compteur_outils_sim.test_compteur_outils_sim
"""
import copy
import unittest

from yourcut.catalogue.compteur_outils_sim.compteur import (
    compter_noms, evaluer, evaluer_formule_texte, formule_canonique,
)


class TestCanonique(unittest.TestCase):
    def test_formule_canonique_ok(self):
        r = evaluer(formule_canonique())
        self.assertTrue(r.ok, r.erreurs)
        self.assertEqual((r.coeur, r.hors_coeur, r.total_local), (72, 0, 72))

    def test_hors_coeur_max_sans_collab_78(self):
        # Plan §3.1 : 72 + I 4 + K 2 = 78 (collab ui_only, système 0).
        r = evaluer(formule_canonique({"i": 4, "k": 2}))
        self.assertTrue(r.ok, r.erreurs)
        self.assertEqual((r.coeur, r.total_local), (72, 78))

    def test_hors_coeur_tout_max(self):
        r = evaluer(formule_canonique(
            {"i": 4, "k": 2, "collab": 13, "systeme": 2}))
        self.assertTrue(r.ok, r.erreurs)
        self.assertEqual(r.total_local, 93)  # arithmétique, pas un gel
        self.assertLessEqual(r.total_local, 120)

    def test_texte_canonique_deux_sens(self):
        for texte in ("72=38+12+19+1+2", "38 + 12 + 19 + 1 + 2 = 72"):
            r = evaluer_formule_texte(texte)
            self.assertTrue(r.ok, (texte, r.erreurs))
            self.assertEqual(r.coeur, 72)


class TestRefusFormules(unittest.TestCase):
    def assertRefus(self, rapport, code):
        self.assertFalse(rapport.ok)
        self.assertIn(code, rapport.codes)

    def test_somme_juste_composition_fausse(self):
        # 38+13+19+1+1 = 72 mais ce n'est pas la formule.
        f = formule_canonique()
        f.update(ad=13, h=1)
        self.assertRefus(evaluer(f), "composante_coeur_deviante")
        self.assertRefus(evaluer_formule_texte("72=38+13+19+1+1"),
                         "composition_deviante")

    def test_definitions_concurrentes_refusees(self):
        # decisions-v2 : 38+9+7+13+3 = 70, collab dans le compte.
        self.assertRefus(evaluer_formule_texte("72=38+9+7+13+3"),
                         "somme_incoherente")
        self.assertRefus(evaluer_formule_texte("70=38+9+7+13+3"),
                         "composition_deviante")
        # Ancienne v2 ≈69-72 : approximation refusée.
        self.assertRefus(evaluer_formule_texte("72≈38+12+12+7+3"),
                         "formule_illisible")

    def test_hors_coeur_glisse_dans_somme(self):
        # 72+4 (I) annoncé comme cœur.
        self.assertRefus(evaluer_formule_texte("76=38+12+19+1+2+4"),
                         "composition_deviante")
        f = formule_canonique({"i": 4, "total_annonce": 76})
        self.assertRefus(evaluer(f), "somme_incoherente")

    def test_caps_hors_coeur(self):
        for hors, code in (({"i": 5}, "hors_coeur_hors_cap"),
                           ({"k": 3}, "hors_coeur_hors_cap"),
                           ({"systeme": 3}, "hors_coeur_hors_cap"),
                           ({"collab": 14}, "hors_coeur_hors_cap"),
                           ({"collab": 5}, "collab_partielle"),
                           ({"i": -1}, "hors_coeur_hors_cap")):
            self.assertRefus(evaluer(formule_canonique(hors)), code)

    def test_detail_deviant_lut_probe(self):
        # Retrait lut_probe : B=4 => cœur 71, annoncer 72 est incohérent.
        f = formule_canonique()
        f["detail_ad"]["b"] = 4
        r = evaluer(f)
        self.assertRefus(r, "detail_deviant")
        self.assertRefus(r, "detail_incoherent")

    def test_types_refuses_sans_exception(self):
        for mauvais in (True, 38.0, "38", None, [38]):
            f = formule_canonique()
            f["base"] = mauvais
            self.assertRefus(evaluer(f), "valeur_non_entiere")
        for mauvais in (None, 72, "72=38+12+19+1+2", []):
            self.assertRefus(evaluer(mauvais), "formule_illisible")

    def test_cle_inconnue_et_manquante(self):
        f = formule_canonique()
        f["i_dans_coeur"] = 4  # typo/tentative d'absorption
        self.assertRefus(evaluer(f), "cle_inconnue")
        f = formule_canonique()
        del f["h"]
        self.assertRefus(evaluer(f), "composante_manquante")

    def test_texte_injections_et_formes(self):
        for texte in ("72=38+12+19+1+2;import os", "72=(38+12)+19+1+2",
                      "72=38*2-4", "72=38+12+19+1+2=72", "72",
                      "72=38+12+19+1+-2", "72.0=38+12+19+1+2",
                      "72=12+38+19+1+2", "", None, 72):
            r = evaluer_formule_texte(texte)
            self.assertFalse(r.ok, texte)

    def test_entree_non_mutee(self):
        f = formule_canonique({"i": 4})
        avant = copy.deepcopy(f)
        evaluer(f)
        self.assertEqual(f, avant)


class TestCompterNoms(unittest.TestCase):
    def test_noms_coeur_et_hors(self):
        r = compter_noms({
            "yourcut.qa_check": "coeur:e",
            "captions_generate": "coeur:h",
            "media_ai_plan_create": "hors:i",
            "plugin_list": "hors:k",
            "system_encoder_list": "hors:systeme",
        })
        self.assertTrue(r.ok, r.erreurs)
        self.assertEqual((r.coeur, r.hors_coeur, r.total_local), (2, 3, 5))

    def test_hors_dans_coeur_refuse(self):
        for vague in ("i", "k", "collab", "systeme", "f", "j"):
            r = compter_noms([("outil_x", f"coeur:{vague}")])
            self.assertFalse(r.ok, vague)
            self.assertIn("hors_coeur_dans_coeur", r.codes)

    def test_double_compte_refuse(self):
        r = compter_noms([("system_encoder_list", "coeur:e"),
                          ("yourcut.system_encoder_list", "hors:systeme")])
        self.assertFalse(r.ok)
        self.assertIn("double_compte", r.codes)

    def test_texte_geant_et_zero_de_tete(self):
        # Critic-loop : int() sur 5000 chiffres lève ValueError.
        self.assertFalse(
            evaluer_formule_texte("72=" + "9" * 5000 + "+1").ok)
        self.assertFalse(evaluer_formule_texte("072=038+12+19+1+2").ok)

    def test_doublon_meme_zone_refuse(self):
        r = compter_noms([("qa_check", "coeur:e"),
                          ("yourcut.qa_check", "coeur:e")])
        self.assertFalse(r.ok)
        self.assertIn("double_compte", r.codes)

    def test_zone_inconnue_et_illisible(self):
        for entrees in ({"x": "maturite"}, [("x",)], None, {"": "coeur"}):
            self.assertFalse(compter_noms(entrees).ok, entrees)


if __name__ == "__main__":
    unittest.main()
