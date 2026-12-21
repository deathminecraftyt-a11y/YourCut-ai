"""Tests du validateur catalogue : fixtures synthétiques + réel optionnel.

Lancement : ``python3 -m unittest
yourcut.catalogue.validateur_matrice.test_validateur_matrice``
Lecture du vrai catalogue (légère, lecture seule) seulement si
``YOURCUT_CATALOGUE_REEL=1``.
"""

import json
import os
import unittest
from pathlib import Path

from .validateur import (
    STATUTS_AUTORISES,
    ValidationCatalogueError,
    valider_catalogue,
)

PETIT = dict(nb_agents_attendu=2, id_min=1, id_max=4)


def ligne(identifiant, **remplacements):
    base = {
        "id": identifiant,
        "name": f"Fonction {identifiant}.",
        "domain": "1. Domaine",
        "status": "a_creer",
        "evidence": "preuve synthétique",
        "ai_tool": "yourcut.exemple",
        "next_action": "brancher et prouver",
        "created_files": [],
    }
    base.update(remplacements)
    return base


def tranches(nb_agents=2, par_agent=2):
    return [
        {
            "agent": agent,
            "skill": "evidence-based-completion",
            "features": [
                {
                    "id": identifiant,
                    "name": f"Fonction {identifiant}.",
                    "domain": "1. Domaine",
                }
                for identifiant in range(
                    (agent - 1) * par_agent + 1, agent * par_agent + 1
                )
            ],
        }
        for agent in range(1, nb_agents + 1)
    ]


def catalogue_valide():
    """2 agents, ids 1..4, noms paddés : le témoin sain des mutations."""
    fichiers = {
        "agent-001.json": json.dumps([ligne(1), ligne(2)], ensure_ascii=False),
        "agent-002.json": json.dumps([ligne(3), ligne(4)], ensure_ascii=False),
    }
    return fichiers, json.dumps(tranches(), ensure_ascii=False)


def valider(fichiers, texte_tranches, **params):
    return valider_catalogue(fichiers, texte_tranches, **{**PETIT, **params})


def codes(rapport):
    return {e.code for e in rapport.erreurs}


def muter_fichier(fichiers, nom, fonction):
    donnees = json.loads(fichiers[nom])
    fonction(donnees)
    fichiers[nom] = json.dumps(donnees, ensure_ascii=False)
    return fichiers


class TestValide(unittest.TestCase):
    def test_petit_catalogue_valide(self):
        fichiers, texte = catalogue_valide()
        rapport = valider(fichiers, texte)
        self.assertTrue(rapport.ok, rapport.resume())
        self.assertEqual(rapport.nb_fichiers, 2)
        self.assertEqual(rapport.nb_lignes, 4)
        self.assertEqual(rapport.statuts, {"a_creer": 4})
        self.assertIs(rapport.exiger_valide(), rapport)
        json.dumps(rapport.resume())  # résumé sérialisable

    def test_pleine_taille_par_defaut_150_1320(self):
        # 150 agents ; tranches de 9 puis 8 ids pour totaliser 1320.
        tailles = [9] * 120 + [8] * 30
        assert sum(tailles) == 1320
        slices, fichiers, prochain = [], {}, 1
        for agent, taille in enumerate(tailles, start=1):
            ids = list(range(prochain, prochain + taille))
            prochain += taille
            slices.append(
                {
                    "agent": agent,
                    "features": [
                        {
                            "id": i,
                            "name": f"Fonction {i}.",
                            "domain": "1. Domaine",
                        }
                        for i in ids
                    ],
                }
            )
            statuts = sorted(STATUTS_AUTORISES)
            fichiers[f"agent-{agent:03d}.json"] = json.dumps(
                [ligne(i, status=statuts[i % len(statuts)]) for i in ids]
            )
        rapport = valider_catalogue(fichiers, json.dumps(slices))
        self.assertTrue(rapport.ok, rapport.resume()["erreurs"][:3])
        self.assertEqual((rapport.nb_fichiers, rapport.nb_lignes), (150, 1320))
        self.assertEqual(set(rapport.statuts), STATUTS_AUTORISES)
        self.assertEqual(sum(rapport.statuts.values()), 1320)


class TestInventaire(unittest.TestCase):
    def test_nom_non_padde_signale(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-2.json"] = fichiers.pop("agent-002.json")
        rapport = valider(fichiers, texte)
        self.assertFalse(rapport.ok)
        erreurs = rapport.erreurs_par_code("nom_non_padde")
        self.assertEqual(len(erreurs), 1)
        self.assertEqual(erreurs[0].fichier, "agent-2.json")
        self.assertIn("agent-002.json", erreurs[0].message)

    def test_agent_en_trop_manquant_et_nom_invalide(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-003.json"] = "[]"
        rapport = valider(fichiers, texte)
        self.assertIn("inventaire_taille", codes(rapport))
        self.assertIn("agent_hors_plage", codes(rapport))

        fichiers, texte = catalogue_valide()
        del fichiers["agent-002.json"]
        rapport = valider(fichiers, texte)
        self.assertIn("agents_manquants", codes(rapport))
        self.assertEqual(rapport.ids_manquants, (3, 4))

        fichiers, texte = catalogue_valide()
        fichiers["agent-x.json"] = fichiers.pop("agent-002.json")
        rapport = valider(fichiers, texte)
        self.assertIn("nom_invalide", codes(rapport))

    def test_deux_fichiers_meme_agent(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-2.json"] = fichiers["agent-002.json"]
        rapport = valider(fichiers, texte)
        erreurs = rapport.erreurs_par_code("agent_duplique")
        self.assertEqual(len(erreurs), 1)
        self.assertEqual(
            set(erreurs[0].provenance), {"agent-002.json", "agent-2.json"}
        )
        self.assertIn("nom_non_padde", codes(rapport))


class TestDoublonsProvenance(unittest.TestCase):
    def test_doublon_inter_fichiers_provenance_complete(self):
        fichiers, texte = catalogue_valide()
        muter_fichier(fichiers, "agent-002.json", lambda d: d.append(ligne(1)))
        rapport = valider(fichiers, texte)
        self.assertFalse(rapport.ok)
        self.assertEqual(
            rapport.doublons[1], ("agent-001.json[0]", "agent-002.json[2]")
        )
        erreur = rapport.erreurs_par_code("id_duplique")[0]
        self.assertEqual(erreur.provenance, rapport.doublons[1])

    def test_doublon_intra_fichier(self):
        fichiers, texte = catalogue_valide()
        muter_fichier(fichiers, "agent-001.json", lambda d: d.append(ligne(2)))
        rapport = valider(fichiers, texte)
        self.assertEqual(
            rapport.doublons[2], ("agent-001.json[1]", "agent-001.json[2]")
        )

    def test_doublon_dans_les_tranches(self):
        fichiers, texte = catalogue_valide()
        slices = json.loads(texte)
        slices[1]["features"][0]["id"] = 1
        rapport = valider(fichiers, json.dumps(slices))
        self.assertIn("feature_dupliquee", codes(rapport))
        self.assertIn("tranches_ids_manquants", codes(rapport))


class TestIdsStricts(unittest.TestCase):
    def test_coercitions_refusees(self):
        for valeur in (True, 1.9, "1", " 1 ", None, [1]):
            with self.subTest(valeur=valeur):
                fichiers, texte = catalogue_valide()
                muter_fichier(
                    fichiers,
                    "agent-001.json",
                    lambda d, v=valeur: d[0].update(id=v),
                )
                rapport = valider(fichiers, texte)
                self.assertIn("id_non_entier", codes(rapport))
                self.assertIn(1, rapport.ids_manquants)  # aucun vol de ligne

    def test_hors_plage_et_absent(self):
        for valeur in (0, -5, 5):
            with self.subTest(valeur=valeur):
                fichiers, texte = catalogue_valide()
                muter_fichier(
                    fichiers,
                    "agent-001.json",
                    lambda d, v=valeur: d[0].update(id=v),
                )
                self.assertIn(
                    "id_hors_plage", codes(valider(fichiers, texte))
                )
        fichiers, texte = catalogue_valide()
        muter_fichier(fichiers, "agent-001.json", lambda d: d[0].pop("id"))
        self.assertIn("champ_manquant", codes(valider(fichiers, texte)))

    def test_affectation_tranche_exacte(self):
        # Id d'un autre agent + id de sa tranche manquant.
        fichiers, texte = catalogue_valide()
        muter_fichier(
            fichiers, "agent-001.json", lambda d: d.__setitem__(1, ligne(3))
        )
        rapport = valider(fichiers, texte)
        self.assertIn("affectation_id_inattendu", codes(rapport))
        self.assertIn("affectation_id_manquant", codes(rapport))


class TestStatutsEtChamps(unittest.TestCase):
    def test_statuts_hors_vocabulaire(self):
        for valeur, code in (
            ("STATUT_INVENTE", "statut_inconnu"),
            ("a_creer ", "champ_espaces_bord"),
            ("en_attente_agent", "statut_reserve"),
            ("", "champ_vide"),
            (None, "champ_non_texte"),
            (42, "champ_non_texte"),
        ):
            with self.subTest(valeur=valeur):
                fichiers, texte = catalogue_valide()
                muter_fichier(
                    fichiers,
                    "agent-001.json",
                    lambda d, v=valeur: d[0].update(status=v),
                )
                rapport = valider(fichiers, texte)  # jamais de crash sorted()
                self.assertIn(code, codes(rapport))
        fichiers, texte = catalogue_valide()
        muter_fichier(fichiers, "agent-001.json", lambda d: d[0].pop("status"))
        self.assertIn("champ_manquant", codes(valider(fichiers, texte)))

    def test_les_cinq_statuts_acceptes(self):
        for statut in sorted(STATUTS_AUTORISES):
            fichiers, texte = catalogue_valide()
            muter_fichier(
                fichiers,
                "agent-001.json",
                lambda d, s=statut: d[0].update(status=s),
            )
            self.assertTrue(valider(fichiers, texte).ok, statut)

    def test_champs_textes_non_vides(self):
        for champ in ("name", "domain", "evidence", "ai_tool", "next_action"):
            for valeur, code in (
                ("", "champ_vide"),
                ("   ", "champ_vide"),
                (None, "champ_non_texte"),
                (["x"], "champ_non_texte"),
                (" texte ", "champ_espaces_bord"),
            ):
                with self.subTest(champ=champ, valeur=valeur):
                    fichiers, texte = catalogue_valide()
                    muter_fichier(
                        fichiers,
                        "agent-001.json",
                        lambda d, c=champ, v=valeur: d[0].update({c: v}),
                    )
                    self.assertIn(code, codes(valider(fichiers, texte)))

    def test_schema_ferme_et_created_files(self):
        fichiers, texte = catalogue_valide()
        muter_fichier(fichiers, "agent-001.json", lambda d: d[0].update(extra=1))
        self.assertIn("champ_inconnu", codes(valider(fichiers, texte)))

        for valeur, code in (
            ("chemin.py", "created_files_non_liste"),
            ([""], "created_files_entree_invalide"),
            ([42], "created_files_entree_invalide"),
            ([" chemin.py"], "created_files_entree_invalide"),
        ):
            fichiers, texte = catalogue_valide()
            muter_fichier(
                fichiers,
                "agent-001.json",
                lambda d, v=valeur: d[0].update(created_files=v),
            )
            self.assertIn(code, codes(valider(fichiers, texte)))
        fichiers, texte = catalogue_valide()
        muter_fichier(
            fichiers,
            "agent-001.json",
            lambda d: d[0].update(created_files=["yourcut/x.py"]),
        )
        self.assertTrue(valider(fichiers, texte).ok)

    def test_divergence_nom_domaine_tranches(self):
        for champ in ("name", "domain"):
            fichiers, texte = catalogue_valide()
            muter_fichier(
                fichiers,
                "agent-001.json",
                lambda d, c=champ: d[0].update({c: "1. Autre" if c == "domain" else "Autre."}),
            )
            rapport = valider(fichiers, texte)
            erreurs = rapport.erreurs_par_code("divergence_tranche")
            self.assertEqual([e.champ for e in erreurs], [champ])


class TestFormesEtJson(unittest.TestCase):
    def test_formes_alternatives_refusees_explicitement(self):
        for contenu in (
            json.dumps({"features": [ligne(1), ligne(2)]}),
            json.dumps({"entries": [ligne(1), ligne(2)]}),
            "{}",
            '"texte"',
            "42",
            "null",
        ):
            with self.subTest(contenu=contenu[:30]):
                fichiers, texte = catalogue_valide()
                fichiers["agent-001.json"] = contenu
                rapport = valider(fichiers, texte)
                self.assertIn("forme_fichier_invalide", codes(rapport))
                self.assertEqual(rapport.ids_manquants, (1, 2))

    def test_lignes_non_objets(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-001.json"] = "[1, 2]"
        self.assertIn("ligne_non_objet", codes(valider(fichiers, texte)))

    def test_json_casse_cle_dupliquee_bom(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-001.json"] = '[{"id": 1},'
        rapport = valider(fichiers, texte)
        self.assertIn("json_invalide", codes(rapport))
        # Rejet en bloc : aucune ingestion partielle du fichier fautif.
        self.assertEqual(rapport.ids_manquants, (1, 2))

        fichiers, texte = catalogue_valide()
        fichiers["agent-001.json"] = '[{"id": 1, "id": 2}]'
        self.assertIn("cle_json_dupliquee", codes(valider(fichiers, texte)))

        fichiers, texte = catalogue_valide()
        fichiers["agent-001.json"] = "\ufeff" + fichiers["agent-001.json"]
        self.assertIn("bom_interdit", codes(valider(fichiers, texte)))

    def test_toutes_les_erreurs_collectees(self):
        fichiers, texte = catalogue_valide()
        muter_fichier(
            fichiers, "agent-001.json", lambda d: d[0].update(status="???")
        )
        muter_fichier(
            fichiers, "agent-002.json", lambda d: d[1].update(evidence="")
        )
        rapport = valider(fichiers, texte)
        self.assertEqual(
            {e.fichier for e in rapport.erreurs},
            {"agent-001.json", "agent-002.json"},
        )
        with self.assertRaises(ValidationCatalogueError) as ctx:
            rapport.exiger_valide()
        self.assertIs(ctx.exception.rapport, rapport)

    def test_entrees_absurdes_sans_crash(self):
        for fichiers, texte in (
            (None, None),
            ({"agent-001.json": 42}, "pas du json"),
            ({"agent-001.json": None}, "[1]"),
            ({}, "{}"),
        ):
            with self.subTest(fichiers=repr(fichiers)[:40]):
                rapport = valider(fichiers, texte)
                self.assertFalse(rapport.ok)


class TestTranches(unittest.TestCase):
    def test_agent_duplique_feature_manquante_domaine(self):
        fichiers, texte = catalogue_valide()
        slices = json.loads(texte)
        slices[1]["agent"] = 1
        rapport = valider(fichiers, json.dumps(slices))
        self.assertIn("tranche_agent_duplique", codes(rapport))
        self.assertIn("tranches_agents_manquants", codes(rapport))

        slices = json.loads(texte)
        slices[0]["features"] = slices[0]["features"][:1]
        rapport = valider(fichiers, json.dumps(slices))
        self.assertIn("tranches_ids_manquants", codes(rapport))

        slices = json.loads(texte)
        slices[0]["features"][0]["domain"] = "Domaine sans numéro"
        # Aligner la ligne agent pour isoler l'erreur de format.
        muter_fichier(
            fichiers,
            "agent-001.json",
            lambda d: d[0].update(domain="Domaine sans numéro"),
        )
        rapport = valider(fichiers, json.dumps(slices))
        self.assertIn("domaine_sans_prefixe", codes(rapport))


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "lecture réelle optionnelle : YOURCUT_CATALOGUE_REEL=1",
)
class TestCatalogueReel(unittest.TestCase):
    """Lecture seule du vrai catalogue ; écart connu = 20 noms non paddés.

    Le validateur reste fail-closed (``ok`` faux tant que le renommage
    plan §0.4 n'a pas eu lieu) ; ce test prouve qu'il n'y a **aucun autre**
    écart : 150 fichiers, ids 1..1320 uniques, totaux de statuts du plan.
    """

    def test_catalogue_reel(self):
        racine = Path(__file__).resolve().parents[3] / "docs" / "catalogue"
        fichiers = {
            chemin.name: chemin.read_text(encoding="utf-8")
            for chemin in sorted((racine / "agents").glob("agent-*.json"))
        }
        tranches_texte = (racine / "slices-150.json").read_text(
            encoding="utf-8"
        )
        rapport = valider_catalogue(fichiers, tranches_texte)
        self.assertEqual(rapport.nb_fichiers, 150)
        self.assertEqual(rapport.nb_agents_tranches, 150)
        self.assertEqual(rapport.nb_lignes, 1320)
        self.assertEqual(rapport.ids_manquants, ())
        self.assertEqual(rapport.doublons, {})
        self.assertEqual(
            rapport.statuts,
            {
                "a_creer": 316,
                "codee_non_prouvee": 850,
                "disponible_prouvee_ia": 23,
                "materiel_cloud_licence": 52,
                "moteur_separe": 79,
            },
        )
        self.assertEqual(
            {e.code for e in rapport.erreurs} - {"nom_non_padde"}, set()
        )
        self.assertLessEqual(len(rapport.erreurs), 20)


if __name__ == "__main__":
    unittest.main()
