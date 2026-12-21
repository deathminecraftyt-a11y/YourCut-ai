"""Tests du prototype QC stéréo/phase déclaré (logique pure, fail-closed)."""
from __future__ import annotations

import copy
import json
import unittest
from fractions import Fraction

from yourcut.catalogue.stereo_phase_qc_sim import (
    RefusQC,
    evaluer_stereo_phase_declare,
)
from yourcut.catalogue.stereo_phase_qc_sim.fixtures import (
    demande_exemple,
    hote_exemple,
)


def seg(ident="s1", debut=0, fin=10, gauche=-12, droit=-12, correlation="1/2"):
    return {"id": ident, "debut_s": debut, "fin_s": fin,
            "niveau_gauche_db": gauche, "niveau_droit_db": droit,
            "correlation": correlation}


def hote(segments, canaux="stereo", duree=10):
    return {"canaux": canaux, "duree_totale_s": duree, "segments": segments}


class TestCalculsExacts(unittest.TestCase):
    def test_fixture_diffusion(self):
        r = evaluer_stereo_phase_declare(hote_exemple(), demande_exemple())
        self.assertEqual(r["verdict_global"], "critique")
        self.assertEqual(r["confiance"], "declare_non_verifie")
        self.assertFalse(r["audio_reel_analyse"])
        self.assertFalse(r["correction_appliquee"])
        t = r["totaux"]
        self.assertEqual(t["duree_couverte_s"], "20")
        self.assertEqual(t["duree_non_couverte_s"], "0")
        self.assertEqual(t["proportion_couverture"], "1")
        self.assertEqual(t["duree_hors_seuils_s"], "10")
        self.assertEqual(t["proportion_hors_seuils"], "1/2")
        self.assertEqual(t["nb_segments_critiques"], 1)
        self.assertEqual(t["ecart_absolu_max_db"], "6")
        self.assertEqual(t["segment_ecart_absolu_max"], "voix-decalee")
        self.assertEqual(t["ecart_absolu_moyen_pondere_duree_db"], "13/8")
        self.assertEqual(t["correlation_min_declaree"], "-3/4")
        self.assertEqual(t["segment_correlation_min"], "nappe-hors-phase")
        self.assertEqual(t["correlation_moyenne_ponderee_duree"], "11/60")
        self.assertEqual(t["duree_correlation_negative_s"], "5")
        self.assertEqual(t["duree_correlation_faible_s"], "0")
        self.assertEqual(t["duree_correlation_sous_seuil_s"], "5")
        self.assertEqual(t["duree_silence_total_declare_s"], "5")
        self.assertEqual(r["pire_segment_hors_seuils"], "nappe-hors-phase")
        par_id = {s["id"]: s for s in r["segments"]}
        self.assertEqual(par_id["intro"]["ecart_equilibre_db"], "1/2")
        self.assertEqual(par_id["intro"]["direction"], "gauche_plus_fort")
        self.assertEqual(par_id["voix-decalee"]["direction"],
                         "gauche_plus_fort")
        self.assertEqual(par_id["nappe-hors-phase"]["verdict"], "critique")
        self.assertEqual(par_id["pause"]["verdict"],
                         "dans_les_seuils_declares")
        self.assertTrue(par_id["pause"]["silence_total_declare"])
        json.dumps(r)  # JSON-sérialisable, rationnels en chaînes

    def test_direction_droit_et_equilibre_exact(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=-15, droit=-12)], duree=10),
            {"profil": "musique_large"})
        self.assertEqual(r["segments"][0]["ecart_equilibre_db"], "-3")
        self.assertEqual(r["segments"][0]["direction"], "droit_plus_fort")
        r2 = evaluer_stereo_phase_declare(hote([seg()]),
                                          {"profil": "diffusion"})
        self.assertEqual(r2["segments"][0]["direction"], "equilibre_exact")
        self.assertEqual(r2["verdict_global"], "dans_les_seuils_declares")
        self.assertIsNone(r2["pire_segment_hors_seuils"])
        self.assertEqual(r2["alertes"], [])
        self.assertEqual(r2["recommandations"], [])

    def test_bornes_de_seuil_incluses(self):
        # Écart exactement au max et corrélation exactement au min : conforme.
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche="-10.5", droit=-12, correlation=0)]),
            {"profil": "diffusion"})  # écart max 3/2, corrélation min 0
        self.assertEqual(r["segments"][0]["violations"], [])
        self.assertEqual(r["totaux"]["duree_correlation_faible_s"], "10")

    def test_correlation_faible_et_negative_avec_seuil_permissif(self):
        # Profil musique_large (min -1/4) : -1/10 est négative mais dans
        # les seuils ; avertissement présent, verdict non « garanti ».
        r = evaluer_stereo_phase_declare(
            hote([seg(correlation="-1/10")]), {"profil": "musique_large"})
        self.assertEqual(r["verdict_global"], "dans_les_seuils_declares")
        self.assertEqual(r["totaux"]["duree_correlation_negative_s"], "10")
        self.assertEqual(r["totaux"]["duree_correlation_sous_seuil_s"], "0")
        self.assertIn("correlation_negative_declaree", r["avertissements"])

    def test_proportion_exactement_un_demi_non_critique(self):
        r = evaluer_stereo_phase_declare(
            hote([seg("a", 0, 5, gauche=-9, droit=-15),
                  seg("b", 5, 10)], duree=10),
            {"profil": "diffusion"})
        self.assertEqual(r["totaux"]["proportion_hors_seuils"], "1/2")
        self.assertEqual(r["verdict_global"], "a_revoir")

    def test_proportion_superieure_un_demi_critique(self):
        r = evaluer_stereo_phase_declare(
            hote([seg("a", 0, 6, gauche=-9, droit=-15),
                  seg("b", 6, 10)], duree=10),
            {"profil": "diffusion"})
        self.assertEqual(r["verdict_global"], "critique")
        self.assertEqual(r["totaux"]["nb_segments_critiques"], 0)

    def test_deux_violations_critique_et_pire_tri(self):
        r = evaluer_stereo_phase_declare(
            hote([seg("a", 0, 5, gauche=-6, droit=-12, correlation="-1/10"),
                  seg("b", 5, 10, gauche=-6, droit=-12,
                      correlation="-1/5")], duree=10),
            {"profil": "diffusion"})
        self.assertTrue(all(s["verdict"] == "critique"
                            for s in r["segments"]))
        # Même nombre de violations : corrélation la plus basse d'abord.
        self.assertEqual(r["pire_segment_hors_seuils"], "b")

    def test_exces_ecart_12_critique(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=0, droit="-13.5")]),
            {"seuils": {"ecart_equilibre_max_db": "3/2",
                        "correlation_min": 0}})
        self.assertEqual(r["segments"][0]["verdict"], "critique")

    def test_couverture_partielle_avertie(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(fin=4)], duree=10), {"profil": "diffusion"})
        self.assertEqual(r["totaux"]["duree_non_couverte_s"], "6")
        self.assertEqual(r["totaux"]["proportion_couverture"], "2/5")
        self.assertIn("couverture_partielle_de_la_duree_totale",
                      r["avertissements"])

    def test_adjacence_autorisee(self):
        r = evaluer_stereo_phase_declare(
            hote([seg("a", 0, 5), seg("b", 5, 10)], duree=10),
            {"profil": "diffusion"})
        self.assertEqual(r["totaux"]["nb_segments"], 2)

    def test_alertes_tronquees_signalees(self):
        segments = [seg(f"s{i}", i, i + 1, gauche=-6, droit=-12,
                        correlation="-1/10") for i in range(10)]
        r = evaluer_stereo_phase_declare(
            hote(segments, duree=10),
            {"profil": "diffusion", "max_alertes": 3})
        self.assertEqual(r["alertes_total"], 20)
        self.assertEqual(len(r["alertes"]), 3)
        self.assertTrue(r["alertes_tronquees"])
        self.assertIn("alertes_tronquees_voir_total", r["avertissements"])
        self.assertTrue(all(not rec["appliquee"]
                            for rec in r["recommandations"]))

    def test_idempotence_non_mutation(self):
        h, d = hote_exemple(), demande_exemple()
        h_copie, d_copie = copy.deepcopy(h), copy.deepcopy(d)
        r1 = evaluer_stereo_phase_declare(h, d)
        r1["segments"][0]["id"] = "modifie"
        r2 = evaluer_stereo_phase_declare(h, d)
        self.assertEqual(h, h_copie)
        self.assertEqual(d, d_copie)
        self.assertEqual(r2["segments"][0]["id"], "intro")
        self.assertEqual(r2, evaluer_stereo_phase_declare(h, d))


class TestMonoSilence(unittest.TestCase):
    def test_mono_conforme_averti(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=-12, droit=-12, correlation=1)],
                 canaux="mono"),
            {"profil": "podcast"})
        self.assertEqual(r["verdict_global"], "dans_les_seuils_declares")
        self.assertIn("mono_declare_aucun_equilibre_gauche_droit_a_evaluer",
                      r["avertissements"])

    def test_mono_silence_convention_0(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=-120, droit=-120, correlation=0)],
                 canaux="mono"),
            {"profil": "podcast"})  # corrélation min 1/5 : silence exempté
        self.assertEqual(r["segments"][0]["violations"], [])
        self.assertIsNone(r["totaux"]["correlation_min_declaree"])
        self.assertIsNone(r["totaux"]["correlation_moyenne_ponderee_duree"])

    def test_canal_silencieux_violation_sans_double_correlation(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=-12, droit=-120, correlation=0)]),
            {"profil": "podcast"})
        codes = r["segments"][0]["violations"]
        self.assertEqual(codes, ["CANAL_SILENCIEUX_DECLARE",
                                 "ECART_EQUILIBRE_EXCESSIF"])
        self.assertEqual(r["totaux"]["duree_canal_silencieux_declare_s"],
                         "10")
        # La corrélation convention 0 ne pollue ni faible ni moyenne/min.
        self.assertEqual(r["totaux"]["duree_correlation_faible_s"], "0")
        self.assertIsNone(r["totaux"]["correlation_min_declaree"])

    def test_stereo_sans_difference_averti(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(correlation=1)]), {"profil": "diffusion"})
        self.assertIn("stereo_declare_sans_difference_gauche_droit",
                      r["avertissements"])

    def test_niveau_au_dessus_0_averti_sans_violation(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=3, droit=3, correlation="1/2")]),
            {"profil": "diffusion"})
        self.assertEqual(r["segments"][0]["violations"], [])
        self.assertEqual(r["totaux"]["nb_segments_niveau_au_dessus_0_db"], 1)
        self.assertIn(
            "niveaux_declares_au_dessus_de_0_db_hors_perimetre_distorsion",
            r["avertissements"])


class TestRefus(unittest.TestCase):
    def assertRefus(self, code, h, d=None):
        with self.assertRaises(RefusQC) as ctx:
            evaluer_stereo_phase_declare(
                h, {"profil": "diffusion"} if d is None else d)
        self.assertEqual(ctx.exception.code, code)

    def test_champs_inconnus_manquants(self):
        h = hote([seg()]); h["extra"] = 1
        self.assertRefus("CHAMP_INCONNU", h)
        h = hote([seg()]); del h["canaux"]
        self.assertRefus("CHAMP_MANQUANT", h)
        s = seg(); s["extra"] = 1
        self.assertRefus("CHAMP_INCONNU", hote([s]))
        s = seg(); del s["correlation"]
        self.assertRefus("CHAMP_MANQUANT", hote([s]))

    def test_chemin_correction_secret_nommes(self):
        for cle, code in (("chemin_fichier", "CHEMIN_INTERDIT"),
                          ("audio_path", "CHEMIN_INTERDIT"),
                          ("url", "CHEMIN_INTERDIT"),
                          ("correction_automatique",
                           "CORRECTION_AUTO_INTERDITE"),
                          ("inverser_phase", "CORRECTION_AUTO_INTERDITE"),
                          ("recentrer_auto", "CORRECTION_AUTO_INTERDITE"),
                          ("api_key", "SECRET_INTERDIT")):
            s = seg(); s[cle] = "x"
            self.assertRefus(code, hote([s]))
        self.assertRefus("CHEMIN_INTERDIT", hote([seg()]),
                         {"profil": "diffusion", "path": "/tmp/x"})
        self.assertRefus("CORRECTION_AUTO_INTERDITE", hote([seg()]),
                         {"seuils": {"ecart_equilibre_max_db": 3,
                                     "correlation_min": 0,
                                     "auto_fix": True}})

    def test_id_chemin_refuse(self):
        self.assertRefus("ID_INVALIDE", hote([seg(ident="../etc")]))
        self.assertRefus("ID_INVALIDE", hote([seg(ident="a/b")]))
        self.assertRefus("ID_INVALIDE", hote([seg(ident="")]))

    def test_booleens_deguises_et_flottants(self):
        self.assertRefus("BOOLEEN_DEGUISE",
                         hote([seg(gauche=True)]))
        self.assertRefus("BOOLEEN_DEGUISE",
                         hote([seg(correlation=False)]))
        self.assertRefus("FLOTTANT_AMBIGU",
                         hote([seg(correlation=0.5)]))
        self.assertRefus("FLOTTANT_AMBIGU",
                         hote([seg()], duree=10.0))
        self.assertRefus("BOOLEEN_DEGUISE", hote([seg()]),
                         {"profil": "diffusion", "max_alertes": True})
        self.assertRefus("TYPE_INVALIDE", hote([seg()]),
                         {"profil": "diffusion", "max_alertes": 1.0})

    def test_nombres_mal_formes(self):
        for valeur in ("1,5", "1e3", "+1", " 1", "1 ", ".5", "12.",
                       "1/0", "-0.5/2", ""):
            self.assertRefus("NOMBRE_MAL_FORME",
                             hote([seg(correlation=valeur)]))
        self.assertRefus("NOMBRE_HORS_BORNES",
                         hote([seg(correlation=Fraction(1, 10 ** 10))]))

    def test_mesures_hors_bornes(self):
        self.assertRefus("MESURE_HORS_BORNES",
                         hote([seg(correlation="1000001/1000000")]))
        self.assertRefus("MESURE_HORS_BORNES",
                         hote([seg(correlation="-1.000000001")]))
        self.assertRefus("MESURE_HORS_BORNES",
                         hote([seg(gauche="-120.5", droit=-120,
                                   correlation=0)]))
        self.assertRefus("MESURE_HORS_BORNES",
                         hote([seg(gauche="12.5", droit=12)]))
        # Bornes exactes acceptées.
        r = evaluer_stereo_phase_declare(
            hote([seg(gauche=12, droit=12, correlation=-1)]),
            {"seuils": {"ecart_equilibre_max_db": 0,
                        "correlation_min": -1}})
        self.assertEqual(r["segments"][0]["violations"], [])

    def test_mesures_incoherentes(self):
        self.assertRefus("MESURE_INCOHERENTE",
                         hote([seg(gauche=-12, droit=-13, correlation=1)],
                              canaux="mono"))
        self.assertRefus("MESURE_INCOHERENTE",
                         hote([seg(gauche=-12, droit=-12,
                                   correlation="1/2")], canaux="mono"))
        self.assertRefus("MESURE_INCOHERENTE",
                         hote([seg(gauche=-120, droit=-12,
                                   correlation="1/2")]))
        self.assertRefus("MESURE_INCOHERENTE",
                         hote([seg(gauche=-120, droit=-120,
                                   correlation=1)]))

    def test_canaux_fermes(self):
        for canaux in ("5.1", "STEREO", 2, True, None, ["stereo"]):
            self.assertRefus("CANAUX_INVALIDES",
                             hote([seg()], canaux=canaux))

    def test_segments_ordre_chevauchement_doublon_hors_duree(self):
        self.assertRefus("SEGMENTS_CHEVAUCHANTS",
                         hote([seg("a", 0, 6), seg("b", 5, 10)], duree=10))
        self.assertRefus("SEGMENTS_CHEVAUCHANTS",
                         hote([seg("a", 0, 5), seg("b", 0, 5)], duree=10))
        self.assertRefus("SEGMENTS_NON_MONOTONES",
                         hote([seg("a", 5, 10), seg("b", 0, 5)], duree=10))
        self.assertRefus("ID_DUPLIQUE",
                         hote([seg("a", 0, 5), seg("a", 5, 10)], duree=10))
        self.assertRefus("SEGMENT_HORS_DUREE",
                         hote([seg(fin=11)], duree=10))
        self.assertRefus("SEGMENT_VIDE_OU_INVERSE",
                         hote([seg(debut=5, fin=5)], duree=10))
        self.assertRefus("SEGMENT_TROP_LONG",
                         hote([seg(fin=3601)], duree=7200))
        self.assertRefus("AUCUN_SEGMENT", hote([], duree=10))
        self.assertRefus("TYPE_INVALIDE",
                         {"canaux": "stereo", "duree_totale_s": 10,
                          "segments": (seg(),)})

    def test_duree_totale_bornes(self):
        for duree in (0, -5, 86401):
            self.assertRefus("DUREE_TOTALE_HORS_BORNES",
                             hote([seg()], duree=duree))

    def test_demande_ambigue_profil_seuils(self):
        self.assertRefus("DEMANDE_AMBIGUE", hote([seg()]), {})
        self.assertRefus("DEMANDE_AMBIGUE", hote([seg()]),
                         {"profil": "diffusion",
                          "seuils": {"ecart_equilibre_max_db": 3,
                                     "correlation_min": 0}})
        self.assertRefus("PROFIL_INCONNU", hote([seg()]),
                         {"profil": "cinema"})
        self.assertRefus("PROFIL_INCONNU", hote([seg()]),
                         {"profil": True})
        self.assertRefus("MESURE_HORS_BORNES", hote([seg()]),
                         {"seuils": {"ecart_equilibre_max_db": 25,
                                     "correlation_min": 0}})
        self.assertRefus("MESURE_HORS_BORNES", hote([seg()]),
                         {"seuils": {"ecart_equilibre_max_db": 3,
                                     "correlation_min": "-3/2"}})
        self.assertRefus("MAX_ALERTES_HORS_BORNES", hote([seg()]),
                         {"profil": "diffusion", "max_alertes": 0})
        self.assertRefus("MAX_ALERTES_HORS_BORNES", hote([seg()]),
                         {"profil": "diffusion", "max_alertes": 501})

    def test_trop_de_segments(self):
        segments = [seg(f"s{i}", i, i + 1) for i in range(2001)]
        self.assertRefus("TROP_DE_SEGMENTS", hote(segments, duree=86400))

    def test_agregat_rationnel_adversarial_refuse_nomme(self):
        # Critic-loop : des dénominateurs premiers distincts faisaient
        # exploser la somme exacte (crash ValueError non nommé).
        premiers = []
        candidat = 999999937
        while len(premiers) < 300:
            if all(candidat % p for p in range(2, 1000)):
                premiers.append(candidat)
            candidat -= 2
        segments = [seg(f"s{i}", i, i + 1,
                        correlation=Fraction(1, p))
                    for i, p in enumerate(premiers)]
        self.assertRefus("NOMBRE_HORS_BORNES",
                         hote(segments, duree=300))

    def test_bornes_exactes_acceptees(self):
        segments = [seg(f"s{i}", i, i + 1) for i in range(2000)]
        r = evaluer_stereo_phase_declare(
            hote(segments, duree=2000),
            {"profil": "diffusion", "max_alertes": 500})
        self.assertEqual(r["totaux"]["nb_segments"], 2000)
        r = evaluer_stereo_phase_declare(
            hote([seg(fin=3600)], duree=86400), {"profil": "diffusion"})
        self.assertEqual(r["totaux"]["duree_couverte_s"], "3600")

    def test_bandes_correlation_bornes(self):
        # 1/5 exactement : pas faible. 0 : faible. -1/1000 : négative.
        r = evaluer_stereo_phase_declare(
            hote([seg("a", 0, 2, correlation="1/5"),
                  seg("b", 2, 5, correlation=0),
                  seg("c", 5, 10, correlation="-1/1000")], duree=10),
            {"seuils": {"ecart_equilibre_max_db": 3,
                        "correlation_min": -1}})
        self.assertEqual(r["totaux"]["duree_correlation_faible_s"], "3")
        self.assertEqual(r["totaux"]["duree_correlation_negative_s"], "5")

    def test_alertes_critiques_dabord(self):
        r = evaluer_stereo_phase_declare(
            hote([seg("a", 0, 5, gauche=-9, droit=-15),
                  seg("b", 5, 10, correlation="-3/4")], duree=10),
            {"profil": "diffusion"})
        self.assertEqual([a["segment_id"] for a in r["alertes"]],
                         ["b", "a"])

    def test_types_exotiques_refuses(self):
        from decimal import Decimal
        self.assertRefus("TYPE_INVALIDE",
                         hote([seg(correlation=Decimal("0.5"))]))
        self.assertRefus("FLOTTANT_AMBIGU",
                         hote([seg(correlation=float("nan"))]))
        self.assertRefus("TYPE_INVALIDE",
                         hote([seg(gauche={"path": "/tmp/x"})]))
        h = hote([seg()]); h[1] = "x"
        self.assertRefus("CLE_NON_TEXTE", h)
        self.assertRefus("TYPE_INVALIDE", hote([["pas", "un", "dict"]]))
        self.assertRefus("NOMBRE_HORS_BORNES",
                         hote([seg(correlation=10 ** 100)]))

    def test_moins_zero_correlation_non_negative(self):
        r = evaluer_stereo_phase_declare(
            hote([seg(correlation="-0")]), {"profil": "diffusion"})
        self.assertEqual(r["totaux"]["duree_correlation_negative_s"], "0")
        self.assertEqual(r["segments"][0]["valeurs_declarees"]
                         ["correlation"], "0")


if __name__ == "__main__":
    unittest.main()
