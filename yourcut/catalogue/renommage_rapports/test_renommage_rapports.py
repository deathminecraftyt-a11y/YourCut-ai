"""Tests du plan dry-run de renommage des rapports catalogue.

Fixtures synthétiques en mémoire (aucune E/S), plus un test réel optionnel
en lecture seule : ``YOURCUT_CATALOGUE_REEL=1``. Aucun test ne renomme
quoi que ce soit ; le test réel vérifie même que la liste des noms du
dossier est identique avant et après la planification.
"""

import hashlib
import os
import re
import unittest
from collections import Counter
from pathlib import Path

from yourcut.catalogue.renommage_rapports import (
    RenommageRefuseError,
    nom_canonique,
    planifier_renommage,
    simuler_renommage,
    verifier_apres,
)

# Les 20 noms non paddés réels (validateur-matrice.md, mesure 2026-12-21).
NON_PADDES_REELS = [
    18, 22, 43, 44, 45, 51, 55, 63, 86, 87,
    88, 89, 90, 91, 92, 93, 95, 97, 98, 99,
]


def inventaire_catalogue(non_paddes=NON_PADDES_REELS):
    """150 rapports synthétiques, contenus déterministes distincts."""
    inventaire = {}
    for numero in range(1, 151):
        nom = (
            f"agent-{numero}.json"
            if numero in non_paddes
            else nom_canonique(numero)
        )
        inventaire[nom] = f'{{"agent": {numero}}}'.encode()
    return inventaire


def codes(plan):
    return [e.code for e in plan.erreurs]


class TestPlanCatalogueComplet(unittest.TestCase):
    def test_20_renommages_exacts(self):
        plan = planifier_renommage(inventaire_catalogue())
        self.assertTrue(plan.ok, plan.resume()["erreurs"])
        self.assertEqual(len(plan.renommages), 20)
        self.assertEqual(len(plan.inchanges), 130)
        self.assertEqual(
            [(r.source, r.cible) for r in plan.renommages],
            [
                (f"agent-{n}.json", f"agent-{n:03d}.json")
                for n in NON_PADDES_REELS
            ],
        )

    def test_hash_avant_apres_identiques(self):
        inventaire = inventaire_catalogue()
        plan = planifier_renommage(inventaire)
        resume = plan.resume()
        self.assertTrue(resume["hashes_identiques"])
        self.assertEqual(
            Counter(resume["hashes_avant"].values()),
            Counter(resume["hashes_apres_simules"].values()),
        )
        for r in plan.renommages:
            self.assertEqual(
                r.sha256, hashlib.sha256(inventaire[r.source]).hexdigest()
            )
            self.assertEqual(resume["hashes_avant"][r.source], r.sha256)
            self.assertEqual(
                resume["hashes_apres_simules"][r.cible], r.sha256
            )

    def test_simulation_pure_et_verifiable(self):
        inventaire = inventaire_catalogue()
        copie = dict(inventaire)
        plan = planifier_renommage(inventaire)
        apres = simuler_renommage(inventaire, plan)
        self.assertEqual(inventaire, copie)  # entrée non mutée
        self.assertEqual(len(apres), 150)
        self.assertTrue(
            all(re.fullmatch(r"agent-\d{3}\.json", nom) for nom in apres)
        )
        # Replanifier l'état simulé : plus rien à renommer.
        plan2 = planifier_renommage(apres)
        self.assertTrue(plan2.ok)
        self.assertEqual(plan2.renommages, ())
        self.assertTrue(verifier_apres(inventaire, apres, plan).ok)

    def test_deja_canonique_aucun_renommage(self):
        plan = planifier_renommage(inventaire_catalogue(non_paddes=[]))
        self.assertTrue(plan.ok)
        self.assertEqual(plan.renommages, ())
        self.assertEqual(len(plan.inchanges), 150)

    def test_un_chiffre_padde_sur_trois(self):
        plan = planifier_renommage(
            {"agent-5.json": b"x", "agent-100.json": b"y"},
            numeros_attendus=[5, 100],
        )
        self.assertTrue(plan.ok, plan.resume()["erreurs"])
        self.assertEqual(
            [(r.source, r.cible) for r in plan.renommages],
            [("agent-5.json", "agent-005.json")],
        )


class TestRefusCollisions(unittest.TestCase):
    def assert_refus_vide(self, plan, code):
        self.assertFalse(plan.ok)
        self.assertIn(code, codes(plan))
        # Fail-closed : aucun plan partiel applicable.
        self.assertEqual(plan.renommages, ())
        self.assertEqual(plan.hashes_apres_simules, ())
        with self.assertRaises(RenommageRefuseError):
            plan.exiger_valide()

    def test_collision_cible_existante(self):
        # agent-18 et agent-018 coexistent : renommer écraserait.
        inventaire = inventaire_catalogue()
        inventaire["agent-018.json"] = b"autre contenu"
        plan = planifier_renommage(inventaire)
        self.assert_refus_vide(plan, "collision_cible_existante")
        self.assertIn("collision_numero", codes(plan))
        erreur = next(
            e for e in plan.erreurs
            if e.code == "collision_cible_existante"
        )
        self.assertEqual(erreur.fichier, "agent-18.json")
        self.assertEqual(erreur.cible, "agent-018.json")

    def test_meme_numero_deux_formes_petite_fixture(self):
        plan = planifier_renommage(
            {"agent-18.json": b"a", "agent-018.json": b"b"},
            numeros_attendus=[18],
        )
        self.assert_refus_vide(plan, "collision_numero")

    def test_nom_en_double_paires(self):
        plan = planifier_renommage(
            [("agent-18.json", b"a"), ("agent-18.json", b"a")],
            numeros_attendus=[18],
        )
        self.assert_refus_vide(plan, "nom_en_double")

    def test_collision_casse(self):
        plan = planifier_renommage(
            {"agent-018.json": b"a", "AGENT-018.json": b"b"},
            numeros_attendus=[18],
        )
        self.assert_refus_vide(plan, "collision_casse")

    def test_simulation_refusee_si_plan_refuse(self):
        inventaire = {"agent-18.json": b"a", "agent-018.json": b"b"}
        plan = planifier_renommage(inventaire, numeros_attendus=[18])
        with self.assertRaises(RenommageRefuseError):
            simuler_renommage(inventaire, plan)

    def test_plan_perime_refuse(self):
        inventaire = inventaire_catalogue()
        plan = planifier_renommage(inventaire)
        inventaire["agent-18.json"] = b"contenu modifie entre-temps"
        with self.assertRaises(RenommageRefuseError):
            simuler_renommage(inventaire, plan)


class TestRefusInventaire(unittest.TestCase):
    def test_manquant_et_inattendu(self):
        inventaire = inventaire_catalogue()
        del inventaire["agent-18.json"]
        plan = planifier_renommage(inventaire)
        self.assertFalse(plan.ok)
        self.assertIn("numero_manquant", codes(plan))
        manquant = next(
            e for e in plan.erreurs if e.code == "numero_manquant"
        )
        self.assertEqual(manquant.numero, 18)

    def test_noms_non_conformes(self):
        cas = {
            "agent-x.json": "nom_non_conforme",
            "agent-18.JSON": "nom_non_conforme",
            "Agent-18.json": "nom_non_conforme",
            "rapport-18.json": "nom_non_conforme",
            "agent-0018.json": "nom_sur_padde",
            "agent-0.json": "numero_hors_plage",
            "agent-000.json": "numero_hors_plage",
            "agent-151.json": "numero_hors_plage",
            "agents/agent-18.json": "chemin_interdit",
            "../agent-18.json": "chemin_interdit",
        }
        for nom, code in cas.items():
            with self.subTest(nom=nom):
                plan = planifier_renommage(
                    {nom: b"x"}, numeros_attendus=None
                )
                self.assertFalse(plan.ok)
                self.assertIn(code, codes(plan))
                self.assertEqual(plan.renommages, ())

    def test_toutes_erreurs_collectees(self):
        plan = planifier_renommage(
            {
                "agent-x.json": b"a",
                "agent-151.json": b"b",
                "agent-18.json": b"c",
                "agent-018.json": b"d",
            },
            numeros_attendus=[18, 22],
        )
        self.assertFalse(plan.ok)
        for code in (
            "nom_non_conforme",
            "numero_hors_plage",
            "collision_cible_existante",
            "numero_manquant",
        ):
            self.assertIn(code, codes(plan))

    def test_entrees_absurdes_sans_crash(self):
        for inventaire in (None, "agent-18.json", 42, [("agent-18.json",)],
                           [("agent-18.json", "texte")], {18: b"x"}):
            with self.subTest(inventaire=repr(inventaire)[:40]):
                plan = planifier_renommage(
                    inventaire, numeros_attendus=None
                )
                self.assertFalse(plan.ok)
                self.assertEqual(plan.renommages, ())

    def test_parametre_invalide(self):
        for attendus in ([], [18, 18], [True], [0], [151], ["18"]):
            with self.subTest(attendus=attendus):
                plan = planifier_renommage(
                    {"agent-18.json": b"x"}, numeros_attendus=attendus
                )
                self.assertFalse(plan.ok)
                self.assertIn("parametre_invalide", codes(plan))


class TestVerifierApres(unittest.TestCase):
    def setUp(self):
        self.inventaire = inventaire_catalogue()
        self.plan = planifier_renommage(self.inventaire)
        self.apres = simuler_renommage(self.inventaire, self.plan)

    def test_contenu_modifie_detecte(self):
        apres = dict(self.apres)
        apres["agent-018.json"] = b"contenu altere"
        rapport = verifier_apres(self.inventaire, apres, self.plan)
        self.assertFalse(rapport.ok)
        self.assertIn("hash_different", [e.code for e in rapport.erreurs])

    def test_manquant_et_en_trop_detectes(self):
        apres = dict(self.apres)
        del apres["agent-018.json"]
        apres["agent-18.json"] = self.inventaire["agent-18.json"]
        rapport = verifier_apres(self.inventaire, apres, self.plan)
        codes_rapport = [e.code for e in rapport.erreurs]
        self.assertIn("fichier_manquant_apres", codes_rapport)
        self.assertIn("fichier_en_trop_apres", codes_rapport)

    def test_echange_de_contenus_detecte(self):
        # Même multiset de hash, mais contenus permutés : refus quand même.
        apres = dict(self.apres)
        apres["agent-018.json"], apres["agent-022.json"] = (
            apres["agent-022.json"],
            apres["agent-018.json"],
        )
        rapport = verifier_apres(self.inventaire, apres, self.plan)
        self.assertFalse(rapport.ok)
        self.assertEqual(
            [e.code for e in rapport.erreurs].count("hash_different"), 2
        )


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "test réel optionnel : YOURCUT_CATALOGUE_REEL=1",
)
class TestCatalogueReelLectureSeule(unittest.TestCase):
    def test_plan_reel_20_renommages_sans_toucher_au_disque(self):
        dossier = (
            Path(__file__).resolve().parents[3]
            / "docs" / "catalogue" / "agents"
        )
        noms_avant = sorted(p.name for p in dossier.iterdir())
        inventaire = {
            nom: (dossier / nom).read_bytes() for nom in noms_avant
        }
        plan = planifier_renommage(inventaire)
        self.assertTrue(plan.ok, plan.resume()["erreurs"])
        self.assertEqual(len(noms_avant), 150)
        self.assertEqual(len(plan.inchanges), 130)
        self.assertEqual(
            [(r.source, r.cible) for r in plan.renommages],
            [
                (f"agent-{n}.json", f"agent-{n:03d}.json")
                for n in NON_PADDES_REELS
            ],
        )
        for r in plan.renommages:
            self.assertNotIn(r.cible, inventaire)
            self.assertEqual(
                r.sha256, hashlib.sha256(inventaire[r.source]).hexdigest()
            )
        apres = simuler_renommage(inventaire, plan)
        self.assertTrue(verifier_apres(inventaire, apres, plan).ok)
        # Aucun renommage réel : le dossier est inchangé.
        self.assertEqual(
            sorted(p.name for p in dossier.iterdir()), noms_avant
        )


if __name__ == "__main__":
    unittest.main()
