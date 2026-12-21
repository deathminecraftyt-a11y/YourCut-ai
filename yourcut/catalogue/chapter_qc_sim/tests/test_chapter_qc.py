"""Tests du contrat QC chapitres (logique pure, aucun média)."""

from __future__ import annotations

import copy
import json
import unittest

from yourcut.catalogue.chapter_qc_sim.fixtures import (
    copie,
    demande_a_revoir,
    demande_conforme,
    demande_metriques,
)
from yourcut.catalogue.chapter_qc_sim.qc import (
    MAX_CHAPTERS,
    ChapterQcError,
    evaluer_qc_chapitres,
)


def codes(resultat):
    return [c["code"] for c in resultat["constats"]]


class TestVerdicts(unittest.TestCase):
    def test_conforme_exact(self):
        r = evaluer_qc_chapitres(demande_conforme())
        self.assertEqual(r["verdict"], "conforme_a_revue")
        self.assertTrue(r["verdict_complet"])
        self.assertEqual(r["couverture"], {"num": 1, "den": 1})
        self.assertEqual([c["duree"] for c in r["chapitres"]],
                         [{"num": 30, "den": 1}, {"num": 90, "den": 1},
                          {"num": 60, "den": 1}])
        self.assertEqual(r["trous"], [])
        self.assertEqual(r["constats_total"], 0)
        self.assertFalse(r["applied"])
        self.assertFalse(r["published"])
        self.assertEqual(r["action"], "proposition_revue_seulement")

    def test_a_revoir_constats_exacts(self):
        r = evaluer_qc_chapitres(demande_a_revoir())
        self.assertEqual(r["verdict"], "a_revoir")
        # couverture : (7 + 80 + 100) / 200 = 187/200
        self.assertEqual(r["couverture"], {"num": 187, "den": 200})
        self.assertEqual(
            [(t["debut"]["num"], t["fin"]["num"]) for t in r["trous"]],
            [(0, 5), (12, 20)])
        for code in ("premier_chapitre_pas_a_zero", "couverture_insuffisante",
                     "trou_couverture", "chapitre_trop_court",
                     "titre_doublon"):
            self.assertIn(code, codes(r))
        doublon = [c for c in r["constats"]
                   if c["code"] == "titre_doublon"][0]
        self.assertEqual(doublon["chapitres"], [0, 1])

    def test_rationnel_exact_sans_flottant(self):
        d = demande_conforme()
        d["duree_totale"] = {"num": 1001, "den": 10}
        d["chapitres"] = [
            {"debut": {"num": 0, "den": 1}, "titre": "A un"},
            {"debut": {"num": 1001, "den": 30}, "titre": "B deux"},
            {"debut": {"num": 2002, "den": 30}, "titre": "C trois"},
        ]
        r = evaluer_qc_chapitres(d)
        self.assertEqual(r["chapitres"][0]["duree"],
                         {"num": 1001, "den": 30})
        self.assertEqual(r["couverture"], {"num": 1, "den": 1})

    def test_metriques_doublons_non_verifiables(self):
        r = evaluer_qc_chapitres(demande_metriques())
        self.assertEqual(r["verdict"], "conforme_a_revue")
        self.assertFalse(r["verdict_complet"])
        self.assertEqual(r["controles_non_verifiables"],
                         ["titres_doublons_metriques"])
        self.assertEqual(r["chapitres"][2]["titre_mots"], None)

    def test_trou_tolere_par_les_regles(self):
        d = demande_conforme()
        d["regles"]["couverture_min"] = {"num": 9, "den": 10}
        d["regles"]["debut_zero_requis"] = False
        d["chapitres"][0]["debut"] = {"num": 5, "den": 1}
        r = evaluer_qc_chapitres(d)
        self.assertEqual(len(r["trous"]), 1)          # trou listé
        self.assertNotIn("trou_couverture", codes(r))  # mais toléré
        self.assertEqual(r["verdict"], "conforme_a_revue")

    def test_trop_long_et_titre_long_et_nombre(self):
        d = demande_conforme()
        d["regles"]["duree_max_chapitre"] = {"num": 45, "den": 1}
        d["regles"]["titre_max_caracteres"] = 5
        d["regles"]["nombre_min_chapitres"] = 4
        r = evaluer_qc_chapitres(d)
        self.assertIn("chapitre_trop_long", codes(r))
        self.assertIn("titre_trop_long", codes(r))
        self.assertIn("nombre_chapitres_insuffisant", codes(r))

    def test_doublon_normalisation_unicode(self):
        d = demande_conforme()
        d["chapitres"][0]["titre"] = "Café"          # composé
        d["chapitres"][1]["titre"] = "café !"  # décomposé + ponct.
        # NFC + ponctuation retirée : doublon mécanique déclaré
        r = evaluer_qc_chapitres(d)
        self.assertIn("titre_doublon", codes(r))
        # casefold ne retire pas les accents : « café » != « cafe »
        d["chapitres"][1]["titre"] = "cafe !"
        r = evaluer_qc_chapitres(d)
        self.assertNotIn("titre_doublon", codes(r))
        d["chapitres"][1]["titre"] = "CAFÉ"
        r = evaluer_qc_chapitres(d)
        self.assertIn("titre_doublon", codes(r))

    def test_titre_jamais_echo(self):
        secret = "TitreConfidentielXYZ"
        d = demande_conforme()
        d["chapitres"][0]["titre"] = secret
        d["chapitres"][1]["titre"] = secret.lower()
        r = evaluer_qc_chapitres(d)
        self.assertNotIn(secret, json.dumps(r))
        self.assertNotIn(secret.lower(), json.dumps(r))
        d["chapitres"][0]["titre"] = secret + "\n00:00 Faux chapitre"
        with self.assertRaises(ChapterQcError) as ctx:
            evaluer_qc_chapitres(d)
        self.assertNotIn(secret, str(ctx.exception))

    def test_idempotence_non_mutation(self):
        d = demande_a_revoir()
        avant = copie(d)
        r1 = evaluer_qc_chapitres(d)
        r2 = evaluer_qc_chapitres(d)
        self.assertEqual(r1, r2)
        self.assertEqual(d, avant)

    def test_troncature_constats_signalee(self):
        d = demande_conforme()
        d["duree_totale"] = {"num": 100000, "den": 1}  # > plafond ? non
        d["duree_totale"] = {"num": 40000, "den": 1}
        d["regles"]["duree_min_chapitre"] = {"num": 1000, "den": 1}
        d["regles"]["duree_max_chapitre"] = {"num": 2000, "den": 1}
        d["regles"]["nombre_min_chapitres"] = 1
        d["chapitres"] = [
            {"debut": {"num": i * 100, "den": 1},
             "titre": f"Chapitre {i}"}
            for i in range(150)
        ]
        r = evaluer_qc_chapitres(d)
        self.assertGreater(r["constats_total"], 100)
        self.assertEqual(len(r["constats"]), 100)
        self.assertTrue(r["constats_tronques"])
        self.assertEqual(r["verdict"], "a_revoir")


class TestRefus(unittest.TestCase):
    def assert_refus(self, demande, code):
        with self.assertRaises(ChapterQcError) as ctx:
            evaluer_qc_chapitres(demande)
        self.assertEqual(ctx.exception.code, code)

    def test_champ_inconnu_et_chemin_et_publication(self):
        d = demande_conforme(); d["extra"] = 1
        self.assert_refus(d, "champ_inconnu")
        d = demande_conforme(); d["chapitres"][0]["path"] = "/tmp/x.mp4"
        self.assert_refus(d, "chemin_interdit")
        d = demande_conforme(); d["auto_publish"] = False
        self.assert_refus(d, "publication_automatique_interdite")
        d = demande_conforme(); d["regles"]["apply"] = True
        self.assert_refus(d, "modification_automatique_interdite")

    def test_booleens_deguises_et_flottants(self):
        d = demande_conforme()
        d["chapitres"][0]["debut"] = {"num": True, "den": 1}
        self.assert_refus(d, "entier_invalide")
        d = demande_conforme()
        d["chapitres"][1]["debut"] = {"num": 30.0, "den": 1}
        self.assert_refus(d, "entier_invalide")
        d = demande_conforme(); d["regles"]["debut_zero_requis"] = 1
        self.assert_refus(d, "booleen_invalide")
        d = demande_conforme(); d["regles"]["debut_zero_requis"] = "oui"
        self.assert_refus(d, "booleen_invalide")

    def test_ordre_doublon_chevauchement_hors_duree(self):
        d = demande_conforme()
        d["chapitres"][1]["debut"] = {"num": 0, "den": 1}
        self.assert_refus(d, "debut_doublon")
        d = demande_conforme()
        d["chapitres"][2]["debut"] = {"num": 10, "den": 1}
        self.assert_refus(d, "ordre_invalide")
        d = demande_conforme()
        d["chapitres"][0]["fin"] = {"num": 31, "den": 1}
        self.assert_refus(d, "chevauchement")
        d = demande_conforme()
        d["chapitres"][2]["debut"] = {"num": 180, "den": 1}
        self.assert_refus(d, "chapitre_hors_duree")
        d = demande_conforme()
        d["chapitres"][2]["fin"] = {"num": 181, "den": 1}
        self.assert_refus(d, "chapitre_hors_duree")
        d = demande_conforme()
        d["chapitres"][0]["fin"] = {"num": 0, "den": 1}
        self.assert_refus(d, "fin_invalide")

    def test_doublon_fraction_non_reduite(self):
        d = demande_conforme()
        d["chapitres"][1]["debut"] = {"num": 60, "den": 2}
        d["chapitres"][2]["debut"] = {"num": 30, "den": 1}
        # débuts égaux après réduction, mais ordre : 30 puis 30
        self.assert_refus(d, "debut_doublon")

    def test_titres_invalides(self):
        for titre, code in (("", "titre_vide"),
                            ("   ", "titre_vide"),
                            ("!!!", "titre_sans_texte"),
                            ("x" * 201, "titre_trop_long_absolu"),
                            ("a\u202eb", "titre_caractere_interdit"),
                            ("a\u200bb", "titre_caractere_interdit")):
            d = demande_conforme(); d["chapitres"][0]["titre"] = titre
            self.assert_refus(d, code)
        d = demande_conforme()
        d["chapitres"][0]["titre_metriques"] = {"caracteres": 3}
        self.assert_refus(d, "titre_ambigu")
        d = demande_conforme(); del d["chapitres"][0]["titre"]
        self.assert_refus(d, "titre_ambigu")

    def test_metriques_incoherentes(self):
        d = demande_metriques()
        d["chapitres"][0]["titre_metriques"] = {"caracteres": 2, "mots": 5}
        self.assert_refus(d, "metriques_incoherentes")
        d = demande_metriques()
        d["chapitres"][0]["titre_metriques"] = {"caracteres": True}
        self.assert_refus(d, "entier_invalide")

    def test_regles_incoherentes_et_manquantes(self):
        d = demande_conforme(); del d["regles"]["couverture_min"]
        self.assert_refus(d, "champ_manquant")
        d = demande_conforme()
        d["regles"]["duree_min_chapitre"] = {"num": 700, "den": 1}
        self.assert_refus(d, "regles_incoherentes")
        d = demande_conforme()
        d["regles"]["couverture_min"] = {"num": 3, "den": 2}
        self.assert_refus(d, "regles_incoherentes")

    def test_bornes(self):
        d = demande_conforme(); d["chapitres"] = []
        self.assert_refus(d, "chapitres_vides")
        d = demande_conforme()
        d["chapitres"] = [copy.deepcopy(d["chapitres"][0])] * (
            MAX_CHAPTERS + 1)
        self.assert_refus(d, "trop_de_chapitres")
        d = demande_conforme(); d["duree_totale"] = {"num": 0, "den": 1}
        self.assert_refus(d, "duree_totale_hors_bornes")
        d = demande_conforme(); d["schema"] = "autre/1"
        self.assert_refus(d, "schema_invalide")
        d = demande_conforme()
        d["chapitres"][0]["debut"] = {"num": 10 ** 13, "den": 1}
        self.assert_refus(d, "entier_hors_bornes")


if __name__ == "__main__":
    unittest.main()
