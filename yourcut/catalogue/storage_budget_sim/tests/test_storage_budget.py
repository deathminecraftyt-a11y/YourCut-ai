"""Tests du contrat budget stockage déclaré (logique pure, aucun disque)."""

import copy
import unittest
from enum import IntEnum

from yourcut.catalogue.storage_budget_sim import (
    StorageBudgetRefusal,
    evaluer_budget_stockage,
)
from yourcut.catalogue.storage_budget_sim.budget import MAX_OCTETS, _borner
from yourcut.catalogue.storage_budget_sim.fixtures import DEMANDE_DEMO, HOTE_DEMO


def hote(elements=None, budget=1000, marge=100):
    return {
        "budget_total_octets": budget,
        "marge_securite_octets": marge,
        "elements": elements if elements is not None else [],
    }


def element(id="e1", categorie="asset", nombre=2, taille=100, retention=365):
    return {
        "id": id,
        "categorie": categorie,
        "nombre_elements": nombre,
        "taille_unitaire_octets": taille,
        "retention_jours": retention,
    }


DEMANDE = {"horizon": "90j", "politique_alerte": "standard"}


class TestCalculsExacts(unittest.TestCase):
    def test_demo_totaux_et_rationnels(self):
        r = evaluer_budget_stockage(HOTE_DEMO, DEMANDE_DEMO)
        # 30e9 + 2.4e9 + 12e9 + 2e9 + 3e9 = 49.4e9 sur budget 100e9
        self.assertEqual(r["total_projet_octets"], 49_400_000_000)
        self.assertEqual(r["part_budget_rationnel"], "247/500")
        self.assertEqual(r["budget_utile_octets"], 90_000_000_000)
        self.assertEqual(r["solde_budget_octets"], 50_600_000_000)
        self.assertEqual(r["depassement_budget_octets"], 0)
        self.assertEqual(r["categories"]["asset"]["taille_octets"], 30_000_000_000)
        self.assertEqual(r["categories"]["autre_declare"]["taille_octets"], 0)
        self.assertEqual(r["verdict"], "dans_budget_declare_non_verifie")
        self.assertEqual(r["confiance"], "declare_non_verifie")
        self.assertTrue(r["proposition_seulement"])
        self.assertTrue(r["aucune_action_appliquee"])

    def test_projection_sans_croissance_ni_soustraction(self):
        r = evaluer_budget_stockage(HOTE_DEMO, DEMANDE_DEMO)
        # horizon 90j : proxy (90j, 2.4e9) + cache (30j, 2e9) échus, non soustraits
        self.assertEqual(r["projection"]["taille_projetee_octets"], 49_400_000_000)
        self.assertEqual(
            r["projection"]["octets_retention_echue_a_horizon"], 4_400_000_000
        )
        self.assertEqual(
            r["projection"]["nombre_elements_retention_echue_a_horizon"], 4120
        )

    def test_depassement_exact(self):
        r = evaluer_budget_stockage(hote([element(nombre=11, taille=100)]), DEMANDE)
        self.assertEqual(r["total_projet_octets"], 1100)
        self.assertEqual(r["depassement_budget_octets"], 100)
        self.assertEqual(r["depassement_budget_utile_octets"], 200)
        self.assertEqual(r["solde_budget_octets"], -100)
        self.assertEqual(r["part_budget_rationnel"], "11/10")
        self.assertEqual(r["verdict"], "depasse_budget_declare")

    def test_entame_marge_seule(self):
        r = evaluer_budget_stockage(hote([element(nombre=19, taille=50)]), DEMANDE)
        self.assertEqual(r["total_projet_octets"], 950)  # utile = 900
        self.assertEqual(r["depassement_budget_octets"], 0)
        self.assertEqual(r["depassement_budget_utile_octets"], 50)
        self.assertEqual(r["verdict"], "depasse_budget_utile_declare")

    def test_seuil_strict_exact_sans_flottant(self):
        # utile=900, strict=7/10 -> seuil à 630 exactement
        demande = {"horizon_jours": 0, "politique_alerte": "strict"}
        r = evaluer_budget_stockage(hote([element(nombre=63, taille=10)]), demande)
        self.assertEqual(r["verdict"], "alerte_seuil_declare")
        r2 = evaluer_budget_stockage(hote([element(nombre=629, taille=1)]), demande)
        self.assertEqual(r2["verdict"], "dans_budget_declare_non_verifie")

    def test_jamais_de_verdict_safe(self):
        r = evaluer_budget_stockage(hote([]), DEMANDE)
        self.assertNotIn("safe", str(r).lower())
        codes = [a["code"] for a in r["avertissements"]]
        self.assertIn("AUCUN_ELEMENT_DECLARE", codes)
        self.assertIn("AUCUNE_SAUVEGARDE_DECLAREE", codes)

    def test_avertissements_tries_et_recommandations_sans_suppression(self):
        r = evaluer_budget_stockage(HOTE_DEMO, DEMANDE_DEMO)
        cles = [(a["code"], a.get("categorie", "")) for a in r["avertissements"]]
        self.assertEqual(cles, sorted(cles))
        texte = " ".join(r["recommandations_revue_humaine"]).lower()
        self.assertIn("revue humaine", texte)
        for interdit in ("supprimer", "nettoyer", "effacer", "purger"):
            self.assertNotIn(interdit, texte)
        self.assertFalse(r["avertissements_tronques"])
        self.assertEqual(r["avertissements_total"], len(r["avertissements"]))

    def test_idempotence_et_non_mutation(self):
        h, d = copy.deepcopy(HOTE_DEMO), copy.deepcopy(DEMANDE_DEMO)
        h0, d0 = copy.deepcopy(h), copy.deepcopy(d)
        r1 = evaluer_budget_stockage(h, d)
        r2 = evaluer_budget_stockage(h, d)
        self.assertEqual(r1, r2)
        self.assertEqual(h, h0)
        self.assertEqual(d, d0)

    def test_borner_signale_troncature_avec_total(self):
        borne, total, tronque = _borner(list(range(60)), 50)
        self.assertEqual((len(borne), total, tronque), (50, 60, True))
        borne, total, tronque = _borner([1], 50)
        self.assertEqual((borne, total, tronque), ([1], 1, False))

    def test_budget_utile_nul(self):
        r = evaluer_budget_stockage(hote([], budget=100, marge=100), DEMANDE)
        self.assertEqual(r["budget_utile_octets"], 0)
        self.assertIn(
            "BUDGET_UTILE_NUL", [a["code"] for a in r["avertissements"]]
        )


class TestRefusFailClosed(unittest.TestCase):
    def refus(self, code, h, d=DEMANDE):
        with self.assertRaises(StorageBudgetRefusal) as ctx:
            evaluer_budget_stockage(h, d)
        self.assertEqual(ctx.exception.code, code)

    def test_champs_inconnus_et_manquants(self):
        h = hote()
        h["surprise"] = 1
        self.refus("CHAMP_INCONNU", h)
        h = hote()
        del h["elements"]
        self.refus("CHAMP_MANQUANT", h)
        e = element()
        e["chemin"] = "x"
        self.refus("CHAMP_INCONNU", hote([e]))
        self.refus(
            "CHAMP_INCONNU", hote(), {**DEMANDE, "extra": 1}
        )

    def test_chemins_interdits(self):
        self.refus("CHEMIN_INTERDIT", hote([element(id="/tmp/x")]))
        self.refus("CHEMIN_INTERDIT", hote([element(id="../x")]))
        self.refus(
            "CHEMIN_INTERDIT",
            hote([element(categorie="asset/proxy")]),
        )

    def test_actions_suppression_nettoyage_interdites(self):
        h = hote()
        h["supprimer_caches"] = True
        self.refus("ACTION_INTERDITE", h)
        self.refus(
            "ACTION_INTERDITE",
            hote(),
            {"horizon": "90j", "politique_alerte": "nettoyer"},
        )
        e = element()
        e["delete"] = True
        self.refus("ACTION_INTERDITE", hote([e]))

    def test_booleens_flottants_et_types_deguises(self):
        self.refus("ENTIER_STRICT_REQUIS", hote(budget=True))
        self.refus("ENTIER_STRICT_REQUIS", hote(budget=1000.0))
        self.refus("ENTIER_STRICT_REQUIS", hote([element(nombre="2")]))
        self.refus("ENTIER_STRICT_REQUIS", hote([element(taille=None)]))

        class FauxInt(IntEnum):
            X = 100

        self.refus("ENTIER_STRICT_REQUIS", hote([element(taille=FauxInt.X)]))
        self.refus("TYPE_INVALIDE", hote(elements=()))
        self.refus("TYPE_INVALIDE", [], DEMANDE)

    def test_negatifs_et_bornes(self):
        self.refus("TAILLE_NEGATIVE", hote([element(taille=-1)]))
        self.refus("TAILLE_NEGATIVE", hote(marge=-1))
        self.refus("BUDGET_NON_POSITIF", hote(budget=0))
        self.refus("MARGE_SUPERIEURE_BUDGET", hote(budget=100, marge=101))
        self.refus("NOMBRE_NON_POSITIF", hote([element(nombre=0)]))
        self.refus("RETENTION_HORS_BORNES", hote([element(retention=-1)]))
        self.refus("RETENTION_HORS_BORNES", hote([element(retention=36501)]))
        self.refus(
            "HORIZON_HORS_BORNES",
            hote(),
            {"horizon_jours": 3651, "politique_alerte": "standard"},
        )

    def test_categories_doublons_identifiants(self):
        self.refus("CATEGORIE_INCONNUE", hote([element(categorie="video")]))
        # homoglyphe cyrillique : refusé, pas normalisé en silence
        self.refus("CATEGORIE_INCONNUE", hote([element(categorie="аsset")]))
        self.refus(
            "IDENTIFIANT_DUPLIQUE",
            hote([element(id="a"), element(id="a", categorie="cache")]),
        )
        self.refus("IDENTIFIANT_INVALIDE", hote([element(id="a b")]))
        self.refus("IDENTIFIANT_INVALIDE", hote([element(id="")]))
        self.refus("IDENTIFIANT_INVALIDE", hote([element(id="x" * 65)]))

    def test_demande_fermee(self):
        self.refus(
            "HORIZON_AMBIGU",
            hote(),
            {"horizon": "90j", "horizon_jours": 90, "politique_alerte": "standard"},
        )
        self.refus("HORIZON_AMBIGU", hote(), {"politique_alerte": "standard"})
        self.refus(
            "HORIZON_INCONNU",
            hote(),
            {"horizon": "45j", "politique_alerte": "standard"},
        )
        self.refus(
            "POLITIQUE_INCONNUE",
            hote(),
            {"horizon": "90j", "politique_alerte": "silencieuse"},
        )

    def test_depasse_arithmetique_borne(self):
        self.refus(
            "DEPASSEMENT_ARITHMETIQUE",
            hote([element(nombre=2, taille=MAX_OCTETS)]),
        )
        self.refus(
            "DEPASSEMENT_ARITHMETIQUE",
            hote(
                [
                    element(id="a", nombre=1, taille=MAX_OCTETS),
                    element(id="b", categorie="cache", nombre=1, taille=1),
                ]
            ),
        )
        self.refus("DEPASSEMENT_ARITHMETIQUE", hote(budget=MAX_OCTETS + 1))

    def test_trop_entrees(self):
        elements = [element(id=f"e{i}") for i in range(2001)]
        self.refus("TROP_ENTREES", hote(elements))

    def test_critic_sous_classes_nan_et_bool_horizon(self):
        class FauxDict(dict):
            pass

        self.refus("TYPE_INVALIDE", FauxDict(hote()))
        self.refus("ENTIER_STRICT_REQUIS", hote(budget=float("nan")))
        self.refus("ENTIER_STRICT_REQUIS", hote(budget=float("inf")))
        self.refus(
            "ENTIER_STRICT_REQUIS",
            hote(),
            {"horizon_jours": True, "politique_alerte": "standard"},
        )

    def test_critic_seuil_depasse_uniquement_a_egalite(self):
        # total == budget utile : alerte (seuil 1/1 atteint), pas dépassement
        r = evaluer_budget_stockage(
            hote([element(nombre=9, taille=100)]),
            {"horizon_jours": 0, "politique_alerte": "depasse_uniquement"},
        )
        self.assertEqual(r["depassement_budget_utile_octets"], 0)
        self.assertEqual(r["verdict"], "alerte_seuil_declare")

    def test_critic_ids_casse_sensible_jamais_cites(self):
        r = evaluer_budget_stockage(
            hote(
                [
                    element(id="Cache-A", categorie="cache"),
                    element(id="cache-a", categorie="cache"),
                    element(id="delete-me", categorie="sauvegarde"),
                ]
            ),
            DEMANDE,
        )
        texte = str(r["recommandations_revue_humaine"])
        self.assertNotIn("delete-me", texte)
        self.assertNotIn("Cache-A", texte)

    def test_aucun_resultat_partiel(self):
        # une entrée valide puis une invalide : refus global, pas de total partiel
        with self.assertRaises(StorageBudgetRefusal):
            evaluer_budget_stockage(
                hote([element(id="ok"), element(id="ko", categorie="???")]),
                DEMANDE,
            )


if __name__ == "__main__":
    unittest.main()
