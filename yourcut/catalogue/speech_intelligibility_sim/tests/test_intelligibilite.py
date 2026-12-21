"""Tests du contrat QC intelligibilité déclarée (logique pure)."""
from __future__ import annotations

import json
import unittest
from copy import deepcopy
from fractions import Fraction

from yourcut.catalogue.speech_intelligibility_sim import (
    RefusQC, demande_podcast, demande_seuils_exacts,
    evaluer_intelligibilite_declaree, hote_exemple,
)
from yourcut.catalogue.speech_intelligibility_sim.intelligibilite import (
    MAX_SEGMENTS,
)


def seg(**kw):
    base = {"id": "s1", "debut_s": "0", "fin_s": "2", "snr_db": "20",
            "reverberation_s": "0.4", "debit_mots_min": "150",
            "musique_presente": False, "effets_presents": False,
            "confiance_transcription": "0.95"}
    base.update(kw)
    return base


class TestRapport(unittest.TestCase):
    def test_fixture_podcast_exacte(self):
        r = evaluer_intelligibilite_declaree(hote_exemple(),
                                             demande_podcast())
        self.assertEqual(r["confiance"], "declare_non_verifie")
        self.assertFalse(r["audio_reel_analyse"])
        self.assertFalse(r["correction_appliquee"])
        self.assertEqual(r["verdict_global"], "critique")
        t = r["totaux"]
        self.assertEqual(t["nb_segments"], 3)
        self.assertEqual(t["duree_parole_totale_s"], "13")
        self.assertEqual(t["duree_hors_seuils_s"], "6")
        self.assertEqual(t["proportion_hors_seuils"], "6/13")
        self.assertEqual(t["nb_segments_hors_seuils"], 1)
        self.assertEqual(t["nb_segments_critiques"], 1)
        self.assertEqual(t["chevauchements_musique_declares"],
                         {"nb_segments": 1, "duree_s": "6"})
        self.assertEqual(t["chevauchements_effets_declares"],
                         {"nb_segments": 2, "duree_s": "9"})
        self.assertEqual(r["pire_segment_hors_seuils"], "seg-002")
        verdicts = {s["id"]: s["verdict"] for s in r["segments"]}
        # seg-003 est exactement sur chaque seuil : conforme (bornes incluses).
        self.assertEqual(verdicts, {
            "seg-001": "dans_les_seuils_declares",
            "seg-002": "critique",
            "seg-003": "dans_les_seuils_declares",
        })
        self.assertEqual(r["alertes_total"], 5)
        self.assertFalse(r["alertes_tronquees"])
        self.assertTrue(all(a["segment_id"] == "seg-002"
                            for a in r["alertes"]))
        snr = [a for a in r["alertes"] if a["code"] == "SNR_SOUS_SEUIL"][0]
        self.assertEqual((snr["valeur_declaree"], snr["seuil"]), ("2", "12"))

    def test_seuils_exacts_sans_confiance(self):
        r = evaluer_intelligibilite_declaree(hote_exemple(),
                                             demande_seuils_exacts())
        self.assertEqual(r["demande"]["type"], "seuils_exacts")
        self.assertIsNone(
            r["demande"]["seuils_appliques"]["confiance_transcription_min"])
        codes = r["segments"][1]["violations"]
        self.assertEqual(codes, ["SNR_SOUS_SEUIL",
                                 "REVERBERATION_AU_DESSUS_SEUIL"])
        self.assertEqual(r["totaux"]["proportion_hors_seuils"], "6/13")

    def test_tout_conforme_jamais_safe(self):
        r = evaluer_intelligibilite_declaree(
            {"segments": [seg()]}, demande_podcast())
        self.assertEqual(r["verdict_global"], "dans_les_seuils_declares")
        self.assertIsNone(r["pire_segment_hors_seuils"])
        self.assertEqual(r["alertes"], [])
        self.assertEqual(r["recommandations"], [])
        brut = json.dumps(r).lower()
        for interdit in ("safe", "garanti_intelligible", "supprim",
                         "locuteur", "speaker"):
            self.assertNotIn(interdit, brut)

    def test_une_violation_a_revoir_pas_critique(self):
        r = evaluer_intelligibilite_declaree(
            {"segments": [seg(snr_db="11")]}, demande_podcast())
        self.assertEqual(r["segments"][0]["verdict"], "a_revoir")
        # 100 % de la durée hors seuils -> global critique (proportion > 1/2).
        self.assertEqual(r["verdict_global"], "critique")

    def test_deficit_snr_massif_critique_seul(self):
        r = evaluer_intelligibilite_declaree(
            {"segments": [seg(snr_db="2")]}, demande_podcast())
        self.assertEqual(r["segments"][0]["violations"], ["SNR_SOUS_SEUIL"])
        self.assertEqual(r["segments"][0]["verdict"], "critique")

    def test_confiance_non_declaree_fail_closed(self):
        s = seg()
        del s["confiance_transcription"]
        r = evaluer_intelligibilite_declaree({"segments": [s]},
                                             demande_podcast())
        self.assertEqual(r["segments"][0]["violations"],
                         ["CONFIANCE_TRANSCRIPTION_NON_DECLAREE"])
        self.assertIn("confiance_transcription_non_declaree_sur_1_segments",
                      r["avertissements"])
        # Sans seuil de confiance en vigueur : pas de violation.
        r2 = evaluer_intelligibilite_declaree({"segments": [s]},
                                              demande_seuils_exacts())
        self.assertEqual(r2["segments"][0]["violations"], [])

    def test_musique_autorisee_comptee_sans_violation(self):
        r = evaluer_intelligibilite_declaree(
            {"segments": [seg(musique_presente=True)]},
            demande_seuils_exacts())
        self.assertEqual(r["segments"][0]["violations"], [])
        self.assertEqual(
            r["totaux"]["chevauchements_musique_declares"]["nb_segments"], 1)

    def test_recommandations_jamais_appliquees(self):
        r = evaluer_intelligibilite_declaree(hote_exemple(),
                                             demande_podcast())
        self.assertTrue(r["recommandations"])
        for rec in r["recommandations"]:
            self.assertFalse(rec["appliquee"])
            self.assertEqual(rec["condition_correction_future"],
                             "plan_exact_apercu_approbation_humaine")
            self.assertNotIn("supprim", rec["code"] + rec["texte"].lower())

    def test_troncature_alertes_signalee_avec_total(self):
        demande = demande_podcast()
        demande["max_alertes"] = 2
        r = evaluer_intelligibilite_declaree(hote_exemple(), demande)
        self.assertEqual(len(r["alertes"]), 2)
        self.assertEqual(r["alertes_total"], 5)
        self.assertTrue(r["alertes_tronquees"])
        self.assertIn("alertes_tronquees_voir_total", r["avertissements"])

    def test_alertes_triees_critique_d_abord(self):
        segments = [
            seg(id="a", debut_s="0", fin_s="2", snr_db="11"),
            seg(id="b", debut_s="2", fin_s="4", snr_db="0",
                reverberation_s="3"),
        ]
        r = evaluer_intelligibilite_declaree({"segments": segments},
                                             demande_podcast())
        self.assertEqual(r["alertes"][0]["segment_id"], "b")
        self.assertEqual(r["alertes"][-1]["segment_id"], "a")

    def test_pire_segment_tri_deterministe(self):
        segments = [
            seg(id="z", debut_s="0", fin_s="2", snr_db="10"),
            seg(id="a", debut_s="2", fin_s="4", snr_db="10"),
            seg(id="m", debut_s="4", fin_s="6", snr_db="5"),
        ]
        r = evaluer_intelligibilite_declaree({"segments": segments},
                                             demande_podcast())
        self.assertEqual(r["pire_segment_hors_seuils"], "m")
        r2 = evaluer_intelligibilite_declaree(
            {"segments": segments[:2]}, demande_podcast())
        self.assertEqual(r2["pire_segment_hors_seuils"], "z")  # début d'abord

    def test_rationnels_exacts_int_fraction_chaine(self):
        s = seg(debut_s=0, fin_s=Fraction(5, 2), snr_db="25/2")
        r = evaluer_intelligibilite_declaree({"segments": [s]},
                                             demande_podcast())
        self.assertEqual(r["totaux"]["duree_parole_totale_s"], "5/2")
        self.assertEqual(r["segments"][0]["valeurs_declarees"]["snr_db"],
                         "25/2")

    def test_proportion_exactement_moitie_pas_critique(self):
        segments = [seg(id="a", debut_s="0", fin_s="2", snr_db="11"),
                    seg(id="b", debut_s="2", fin_s="4")]
        r = evaluer_intelligibilite_declaree({"segments": segments},
                                             demande_podcast())
        self.assertEqual(r["totaux"]["proportion_hors_seuils"], "1/2")
        self.assertEqual(r["verdict_global"], "a_revoir")

    def test_recommandation_debit_dedupliquee(self):
        segments = [seg(id="a", debut_s="0", fin_s="2",
                        debit_mots_min="300"),
                    seg(id="b", debut_s="2", fin_s="4",
                        debit_mots_min="50")]
        r = evaluer_intelligibilite_declaree({"segments": segments},
                                             demande_podcast())
        codes = [rec["code"] for rec in r["recommandations"]]
        self.assertEqual(codes, ["revoir_debit_parole"])

    def test_confiance_neuf_decimales_exacte(self):
        r = evaluer_intelligibilite_declaree(
            {"segments": [seg(confiance_transcription="0.123456789")]},
            demande_podcast())
        self.assertEqual(
            r["segments"][0]["valeurs_declarees"]
            ["confiance_transcription"], "123456789/1000000000")

    def test_idempotence_et_non_mutation(self):
        hote, demande = hote_exemple(), demande_podcast()
        hote_copie, demande_copie = deepcopy(hote), deepcopy(demande)
        r1 = evaluer_intelligibilite_declaree(hote, demande)
        r2 = evaluer_intelligibilite_declaree(hote, demande)
        self.assertEqual(r1, r2)
        self.assertEqual(hote, hote_copie)
        self.assertEqual(demande, demande_copie)
        json.dumps(r1)  # sérialisable, aucun Fraction résiduel


class TestRefus(unittest.TestCase):
    def refus(self, code, hote=None, demande=None):
        with self.assertRaises(RefusQC) as ctx:
            evaluer_intelligibilite_declaree(
                {"segments": [seg()]} if hote is None else hote,
                demande_podcast() if demande is None else demande)
        self.assertEqual(ctx.exception.code, code)

    def test_champs_inconnus_et_manquants(self):
        self.refus("CHAMP_INCONNU", hote={"segments": [seg()], "extra": 1})
        s = seg()
        s["volume"] = "3"
        self.refus("CHAMP_INCONNU", hote={"segments": [s]})
        s = seg()
        del s["snr_db"]
        self.refus("CHAMP_MANQUANT", hote={"segments": [s]})
        d = demande_podcast()
        d["extra"] = 1
        self.refus("CHAMP_INCONNU", demande=d)

    def test_chemin_correction_identite_nommes(self):
        self.refus("CHEMIN_INTERDIT",
                   hote={"segments": [seg()], "chemin": "/tmp/a.wav"})
        s = seg()
        s["audio_path"] = "a.wav"
        self.refus("CHEMIN_INTERDIT", hote={"segments": [s]})
        d = demande_podcast()
        d["auto_fix"] = True
        self.refus("CORRECTION_AUTO_INTERDITE", demande=d)
        s = seg()
        s["locuteur"] = "quelqu-un"
        self.refus("IDENTITE_INTERDITE", hote={"segments": [s]})
        seuils = demande_seuils_exacts()
        seuils["seuils"]["supprimer"] = True
        self.refus("CORRECTION_AUTO_INTERDITE", demande=seuils)

    def test_booleens_deguises_et_flottants(self):
        self.refus("BOOLEEN_DEGUISE",
                   hote={"segments": [seg(musique_presente=1)]})
        self.refus("BOOLEEN_DEGUISE",
                   hote={"segments": [seg(effets_presents="oui")]})
        self.refus("BOOLEEN_DEGUISE", hote={"segments": [seg(snr_db=True)]})
        self.refus("FLOTTANT_AMBIGU", hote={"segments": [seg(snr_db=12.0)]})
        self.refus("FLOTTANT_AMBIGU",
                   hote={"segments": [seg(debut_s=0.5)]})
        d = demande_podcast()
        d["max_alertes"] = True
        self.refus("BOOLEEN_DEGUISE", demande=d)

    def test_nombres_mal_formes(self):
        for mauvais in ("1e3", "12,5", " 12", "+12", "12 ", "1/0", "",
                        "douze", "1/2/3", ".5"):
            with self.subTest(mauvais=mauvais):
                self.refus("NOMBRE_MAL_FORME",
                           hote={"segments": [seg(snr_db=mauvais)]})

    def test_segments_invalides(self):
        self.refus("AUCUN_SEGMENT", hote={"segments": []})
        self.refus("TYPE_INVALIDE", hote={"segments": (seg(),)})
        self.refus("ID_DUPLIQUE", hote={"segments": [
            seg(), seg(debut_s="2", fin_s="4")]})
        self.refus("SEGMENTS_CHEVAUCHANTS", hote={"segments": [
            seg(), seg(id="s2", debut_s="1", fin_s="3")]})
        self.refus("SEGMENTS_NON_MONOTONES", hote={"segments": [
            seg(debut_s="4", fin_s="6"),
            seg(id="s2", debut_s="2", fin_s="3")]})
        self.refus("SEGMENT_VIDE_OU_INVERSE",
                   hote={"segments": [seg(fin_s="0")]})
        self.refus("SEGMENT_TROP_LONG",
                   hote={"segments": [seg(fin_s="3601")]})
        for mauvais_id in ("../etc", "a b", "a/b", "", "é", "x" * 65):
            with self.subTest(mauvais_id=mauvais_id):
                self.refus("ID_INVALIDE",
                           hote={"segments": [seg(id=mauvais_id)]})

    def test_mesures_hors_bornes(self):
        self.refus("MESURE_HORS_BORNES",
                   hote={"segments": [seg(snr_db="61")]})
        self.refus("MESURE_HORS_BORNES",
                   hote={"segments": [seg(snr_db="-31")]})
        self.refus("MESURE_HORS_BORNES",
                   hote={"segments": [seg(reverberation_s="11")]})
        self.refus("MESURE_HORS_BORNES",
                   hote={"segments": [seg(debit_mots_min="401")]})
        self.refus("MESURE_HORS_BORNES",
                   hote={"segments": [seg(confiance_transcription="1.5")]})
        self.refus("MESURE_HORS_BORNES",
                   hote={"segments": [seg(debut_s="-1")]})

    def test_demande_invalide(self):
        self.refus("DEMANDE_AMBIGUE", demande={})
        d = demande_podcast()
        d.update(demande_seuils_exacts())
        self.refus("DEMANDE_AMBIGUE", demande=d)
        self.refus("PROFIL_INCONNU", demande={"profil": "cinema"})
        self.refus("PROFIL_INCONNU", demande={"profil": 3})
        seuils = demande_seuils_exacts()
        seuils["seuils"]["debit_min_mots_min"] = "220"
        self.refus("SEUILS_DEBIT_INCOHERENTS", demande=seuils)
        seuils = demande_seuils_exacts()
        del seuils["seuils"]["snr_min_db"]
        self.refus("CHAMP_MANQUANT", demande=seuils)
        for mauvais in (0, 501, -1):
            d = demande_podcast()
            d["max_alertes"] = mauvais
            self.refus("MAX_ALERTES_HORS_BORNES", demande=d)

    def test_trop_de_segments(self):
        segments = [
            seg(id=f"s{i}", debut_s=str(2 * i), fin_s=str(2 * i + 1))
            for i in range(MAX_SEGMENTS + 1)
        ]
        self.refus("TROP_DE_SEGMENTS", hote={"segments": segments})

    def test_types_racine(self):
        self.refus("TYPE_INVALIDE", hote=[seg()])
        self.refus("TYPE_INVALIDE", demande="podcast")
        self.refus("CLE_NON_TEXTE", hote={1: []})


if __name__ == "__main__":
    unittest.main()
