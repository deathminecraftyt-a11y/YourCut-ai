"""Tests du contrat QC lisibilité sous-titres (logique pure, fail-closed)."""
from __future__ import annotations

import copy
import json
import unittest

from yourcut.catalogue.subtitle_qc_sim import (
    MAX_ALERTES_SORTIE, MAX_CUES, RefusQc, demande_avec_alertes,
    demande_conforme, evaluer_qc,
)


def cue(**surcharge):
    base = {"id": "cue-1", "debut_ms": 0, "fin_ms": 2000, "langue": "fr",
            "nb_caracteres": 20, "nb_lignes": 1, "max_caracteres_ligne": 20}
    base.update(surcharge)
    return base


def demande(cues, **extra):
    payload = {"profil": "lecture_standard", "cues": cues}
    payload.update(extra)
    return payload


SEUILS = {"max_caracteres_par_seconde": 20, "duree_min_ms": 1000,
          "duree_max_ms": 7000, "max_caracteres_par_ligne": 42,
          "max_lignes": 2, "ecart_min_ms": 80}


class TestVerdicts(unittest.TestCase):
    def test_conforme_declare_jamais_safe(self):
        r = evaluer_qc(demande_conforme())
        self.assertEqual(r["verdict"], "conforme_declare")
        self.assertNotIn("safe", json.dumps(r).lower())
        self.assertEqual(r["confiance_rendu"], "declare_non_verifie")
        self.assertFalse(r["rendu_mesure_sur_image"])
        self.assertTrue(r["proposition_seulement"])
        self.assertFalse(r["applique"])
        self.assertEqual(r["total_alertes"], 0)
        self.assertEqual(r["recommandations_revue"], [])
        self.assertEqual(r["resume"]["sources_metriques"],
                         {"metriques_declarees": 2, "texte_recalcule": 1})

    def test_alertes_compteurs_et_pire_cue(self):
        r = evaluer_qc(demande_avec_alertes())
        self.assertEqual(r["verdict"], "alertes_a_relire")
        self.assertEqual(r["compteurs_par_motif"], {
            "duree_trop_courte": 1, "duree_trop_longue": 1,
            "ecart_trop_court": 1, "ligne_trop_longue": 1,
            "trop_de_lignes": 1, "vitesse_lecture": 2})
        self.assertEqual(r["total_alertes"], 7)
        self.assertFalse(r["alertes_tronquees"])
        pire = r["resume"]["pire_cue_vitesse"]
        self.assertEqual(pire["cue_id"], "cue-rapide")
        self.assertEqual(pire["caracteres_par_seconde"],
                         {"numerateur": 50, "denominateur": 1})
        ecart = [a for a in r["alertes"]
                 if a["motif"] == "ecart_trop_court"][0]
        self.assertEqual(ecart["cue_id"], "cue-courte")
        self.assertEqual(ecart["cue_precedente_id"], "cue-rapide")
        self.assertEqual((ecart["valeur"], ecart["seuil"],
                          ecart["depassement"]), (0, 80, 80))
        # Recommandations bornées par motif, jamais appliquées.
        self.assertEqual(len(r["recommandations_revue"]), 6)
        for reco in r["recommandations_revue"]:
            self.assertTrue(reco["necessite_approbation_humaine"])
            self.assertFalse(reco["appliquee"])

    def test_bornes_exactes_sans_alerte(self):
        # cps exactement 20, durée exactement min puis max, écart exact.
        cues = [cue(id="a", debut_ms=0, fin_ms=1000, nb_caracteres=20,
                    max_caracteres_ligne=20),
                cue(id="b", debut_ms=1080, fin_ms=8080, nb_caracteres=42,
                    nb_lignes=2, max_caracteres_ligne=42)]
        r = evaluer_qc(demande(cues))
        self.assertEqual(r["total_alertes"], 0)

    def test_rationnel_exact(self):
        # 35 caractères / 2 s = 35/2 car/s ; seuil 35/2 -> pas d'alerte,
        # seuil 17 -> dépassement exact 1/2.
        seuils = dict(SEUILS, max_caracteres_par_seconde={
            "numerateur": 35, "denominateur": 2})
        c = cue(nb_caracteres=35, max_caracteres_ligne=35)
        r = evaluer_qc({"seuils": seuils, "cues": [c]})
        self.assertEqual(r["total_alertes"], 0)
        self.assertEqual(r["seuils"]["max_caracteres_par_seconde"],
                         {"numerateur": 35, "denominateur": 2})
        seuils2 = dict(SEUILS, max_caracteres_par_seconde=17)
        r2 = evaluer_qc({"seuils": seuils2, "cues": [dict(c)]})
        alerte = r2["alertes"][0]
        self.assertEqual(alerte["valeur"],
                         {"numerateur": 35, "denominateur": 2})
        self.assertEqual(alerte["depassement"],
                         {"numerateur": 1, "denominateur": 2})

    def test_egalite_pire_cue_premiere(self):
        cues = [cue(id="premier"),
                cue(id="second", debut_ms=3000, fin_ms=5000)]
        r = evaluer_qc(demande(cues))
        self.assertEqual(r["resume"]["pire_cue_vitesse"]["cue_id"],
                         "premier")

    def test_troncature_signalee_avec_total(self):
        cues = []
        for i in range(MAX_ALERTES_SORTIE + 50):
            debut = i * 2000
            cues.append(cue(id=f"c{i}", debut_ms=debut, fin_ms=debut + 1000,
                            nb_caracteres=50, max_caracteres_ligne=50))
        r = evaluer_qc(demande(cues))
        # Chaque cue : vitesse + ligne trop longue = 2 alertes.
        self.assertEqual(r["total_alertes"], 2 * (MAX_ALERTES_SORTIE + 50))
        self.assertEqual(len(r["alertes"]), MAX_ALERTES_SORTIE)
        self.assertTrue(r["alertes_tronquees"])
        self.assertEqual(r["compteurs_par_motif"]["vitesse_lecture"],
                         MAX_ALERTES_SORTIE + 50)

    def test_idempotence_non_mutation_json(self):
        payload = demande_avec_alertes()
        copie = copy.deepcopy(payload)
        r1 = evaluer_qc(payload)
        r2 = evaluer_qc(payload)
        self.assertEqual(r1, r2)
        self.assertEqual(payload, copie)
        json.dumps(r1)  # sortie sérialisable, rationnels en objets

    def test_moyenne_ponderee_par_duree(self):
        # 29 caractères sur 10 s d'affichage au total = 29/10, pas la
        # moyenne simple des vitesses par cue ((20 + 1) / 2).
        cues = [cue(id="a", debut_ms=0, fin_ms=1000),
                cue(id="b", debut_ms=2000, fin_ms=11000, nb_caracteres=9,
                    max_caracteres_ligne=9)]
        r = evaluer_qc(demande(cues))
        self.assertEqual(
            r["resume"]["vitesse_moyenne_ponderee_caracteres_par_seconde"],
            {"numerateur": 29, "denominateur": 10})

    def test_zwj_zwnj_acceptes(self):
        for texte in ("a\u200db", "a\u200cb"):
            r = evaluer_qc(demande([{"id": "x", "debut_ms": 0,
                                     "fin_ms": 2000, "langue": "fr",
                                     "texte": texte}]))
            self.assertEqual(r["resume"]["total_caracteres"], 3)

    def test_texte_jamais_renvoye(self):
        marqueur = "MARQUEURSECRETXYZ"
        payload = demande([{"id": "x", "debut_ms": 0, "fin_ms": 1000,
                            "langue": "fr", "texte": marqueur}])
        r = evaluer_qc(payload)
        self.assertNotIn(marqueur, json.dumps(r))


class TestRefus(unittest.TestCase):
    def assertRefus(self, payload, code):
        with self.assertRaises(RefusQc) as ctx:
            evaluer_qc(payload)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def test_forme_demande(self):
        self.assertRefus([], "type_invalide")
        self.assertRefus({"cues": [cue()]}, "profil_ou_seuils")
        self.assertRefus(demande([cue()], seuils=SEUILS),
                         "profil_ou_seuils")
        self.assertRefus(demande([cue()], profil="inconnu"),
                         "profil_inconnu")
        self.assertRefus(demande([]), "cues_vides")
        self.assertRefus({"profil": "lecture_standard", "cues": "x"},
                         "type_invalide")
        self.assertRefus(demande([cue()], extra=1), "champ_inconnu")
        self.assertRefus(demande([cue()], path="/tmp/x.srt"),
                         "chemin_interdit")
        self.assertRefus(demande([cue(auto_rewrite=True)]),
                         "action_interdite")
        self.assertRefus(demande([cue(delete=True)]), "action_interdite")
        self.assertRefus({1: "x", "cues": [cue()],
                          "profil": "lecture_standard"}, "cle_invalide")

    def test_entier_geant_refus_nomme_sans_crash(self):
        exc = self.assertRefus(demande([cue(debut_ms=10**5000)]),
                               "valeur_hors_bornes")
        self.assertLess(len(str(exc)), 200)

    def test_trop_de_cues(self):
        cues = [cue(id=f"c{i}", debut_ms=i * 2000, fin_ms=i * 2000 + 1000)
                for i in range(MAX_CUES + 1)]
        self.assertRefus(demande(cues), "trop_de_cues")

    def test_types_exactes(self):
        self.assertRefus(demande([cue(debut_ms=True)]),
                         "entier_exact_requis")
        self.assertRefus(demande([cue(fin_ms=2000.0)]),
                         "entier_exact_requis")
        self.assertRefus(demande([cue(nb_caracteres="20")]),
                         "entier_exact_requis")
        seuils = dict(SEUILS, max_caracteres_par_seconde=17.5)
        self.assertRefus({"seuils": seuils, "cues": [cue()]},
                         "seuil_ambigu")
        seuils = dict(SEUILS, max_caracteres_par_seconde=True)
        self.assertRefus({"seuils": seuils, "cues": [cue()]},
                         "seuil_ambigu")
        seuils = dict(SEUILS, max_caracteres_par_seconde={
            "numerateur": 35, "denominateur": 0})
        self.assertRefus({"seuils": seuils, "cues": [cue()]},
                         "valeur_hors_bornes")
        seuils = dict(SEUILS, duree_min_ms=8000)
        self.assertRefus({"seuils": seuils, "cues": [cue()]},
                         "seuils_incoherents")
        seuils = dict(SEUILS)
        del seuils["ecart_min_ms"]
        self.assertRefus({"seuils": seuils, "cues": [cue()]},
                         "seuils_incomplets")

    def test_cues_invalides(self):
        self.assertRefus(demande([cue(fin_ms=0)]),
                         "duree_nulle_ou_negative")
        self.assertRefus(demande([cue(debut_ms=-1)]), "valeur_hors_bornes")
        self.assertRefus(demande([cue(id="../etc")]),
                         "identifiant_invalide")
        self.assertRefus(demande([cue(langue="xx")]), "langue_inconnue")
        self.assertRefus(demande([cue(style="neon")]), "style_inconnu")
        self.assertRefus(demande([cue(), cue(debut_ms=3000, fin_ms=5000)]),
                         "identifiant_duplique")
        chevauche = [cue(id="a"), cue(id="b", debut_ms=1000, fin_ms=3000)]
        self.assertRefus(demande(chevauche), "cues_chevauchantes")
        non_mono = [cue(id="a", debut_ms=3000, fin_ms=5000),
                    cue(id="b", debut_ms=0, fin_ms=1000)]
        self.assertRefus(demande(non_mono), "cues_non_monotones")
        sans_langue = cue()
        del sans_langue["langue"]
        self.assertRefus(demande([sans_langue]), "champ_requis_absent")

    def test_metriques(self):
        partiel = cue()
        del partiel["nb_lignes"]
        self.assertRefus(demande([partiel]), "metriques_partielles")
        aucune = {"id": "x", "debut_ms": 0, "fin_ms": 2000, "langue": "fr"}
        self.assertRefus(demande([aucune]), "metriques_absentes")
        # 100 caractères annoncés mais 1 ligne de 20 max : impossible.
        self.assertRefus(demande([cue(nb_caracteres=100)]),
                         "metriques_implausibles")
        # Texte et métriques contradictoires : refus sans écho du texte.
        marqueur = "MARQUEURSECRETXYZ"
        conflit = cue(texte=marqueur)
        exc = self.assertRefus(demande([conflit]),
                               "metriques_incoherentes_avec_texte")
        self.assertNotIn(marqueur, str(exc))
        accord = {"id": "x", "debut_ms": 0, "fin_ms": 2000, "langue": "fr",
                  "texte": "Bonjour\nmonde", "nb_caracteres": 12,
                  "nb_lignes": 2, "max_caracteres_ligne": 7}
        r = evaluer_qc(demande([accord]))
        self.assertEqual(r["resume"]["sources_metriques"]
                         ["metriques_declarees"], 1)

    def test_texte_refuse_sans_echo(self):
        def avec_texte(texte):
            return demande([{"id": "x", "debut_ms": 0, "fin_ms": 2000,
                             "langue": "fr", "texte": texte}])
        marqueur = "MARQUEURSECRETXYZ"
        for texte, code in [
                (marqueur + "\u202eabc", "texte_bidi_ou_separateur"),
                (marqueur + "\x07", "texte_controle"),
                (marqueur + "\t", "texte_controle"),
                ("e\u0301" + marqueur, "texte_non_nfc"),
                (" ligne", "ligne_vide_ou_espaces_bords"),
                ("a\n\nb", "ligne_vide_ou_espaces_bords"),
                ("", "texte_hors_bornes"),
                ("x" * 2001, "texte_hors_bornes")]:
            exc = self.assertRefus(avec_texte(texte), code)
            self.assertNotIn(marqueur, str(exc))


if __name__ == "__main__":
    unittest.main()
