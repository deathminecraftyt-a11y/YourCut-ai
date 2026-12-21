"""Tests du validateur matrice v2 : synthétiques + réel optionnel.

Lancement : ``python3 -m unittest
yourcut.catalogue.validateur_matrice_v2.test_validateur_matrice_v2``
Lecture du vrai catalogue (inventaire total, lecture seule) seulement
si ``YOURCUT_CATALOGUE_REEL=1``. Le test réel est ancré sur l'état
pré-clôture (20 noms non paddés) : après le renommage coordonné, il
doit être mis à jour dans le même geste (audit-queue-manager.md).
"""

import hashlib
import json
import os
import unittest
from pathlib import Path

from .validateur import (
    EntreeInventaire,
    ValidationCatalogueError,
    valider_catalogue_v2,
)

PETIT = dict(nb_agents_attendu=2, id_min=1, id_max=4)
NON_PADDES_REELS = (
    18, 22, 43, 44, 45, 51, 55, 63, 86, 87, 88, 89, 90, 91, 92, 93, 95, 97, 98, 99
)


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


def tranches():
    return [
        {
            "agent": agent,
            "skill": "evidence-based-completion",
            "skill2": "browser-qa-audit",
            "features": [
                {
                    "id": identifiant,
                    "name": f"Fonction {identifiant}.",
                    "domain": "1. Domaine",
                }
                for identifiant in range((agent - 1) * 2 + 1, agent * 2 + 1)
            ],
        }
        for agent in (1, 2)
    ]


def catalogue_valide():
    fichiers = {
        "agent-001.json": json.dumps([ligne(1), ligne(2)], ensure_ascii=False),
        "agent-002.json": json.dumps([ligne(3), ligne(4)], ensure_ascii=False),
    }
    return fichiers, json.dumps(tranches(), ensure_ascii=False)


def valider(fichiers, texte_tranches, **params):
    return valider_catalogue_v2(fichiers, texte_tranches, **{**PETIT, **params})


def codes(rapport):
    return {e.code for e in rapport.erreurs}


def codes_avert(rapport):
    return {e.code for e in rapport.avertissements}


class TestToleranceEtOkStrict(unittest.TestCase):
    def test_canonique_ok_strict(self):
        fichiers, texte = catalogue_valide()
        rapport = valider(fichiers, texte)
        self.assertTrue(rapport.ok)
        self.assertTrue(rapport.ok_strict)
        self.assertTrue(rapport.ok_contenu)
        self.assertEqual(rapport.erreurs, ())
        self.assertEqual(rapport.avertissements, ())
        self.assertEqual(rapport.classifications, {"canonique": 2})
        self.assertIs(rapport.exiger_valide(), rapport)

    def test_non_padde_sans_tolerance_erreur(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-1.json"] = fichiers.pop("agent-001.json")
        rapport = valider(fichiers, texte)
        self.assertFalse(rapport.ok)
        self.assertFalse(rapport.ok_contenu)
        self.assertEqual(codes(rapport), {"nom_non_padde"})
        erreur = rapport.erreurs[0]
        self.assertEqual(erreur.agent, 1)
        self.assertIn("agent-001.json", erreur.message)
        # Contenu quand même diagnosé : 4 lignes, aucun id manquant.
        self.assertEqual(rapport.nb_lignes, 4)
        self.assertEqual(rapport.ids_manquants, ())

    def test_non_padde_tolere_avertissement_ok_reste_strict(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-1.json"] = fichiers.pop("agent-001.json")
        rapport = valider(fichiers, texte, noms_non_paddes_toleres={1})
        self.assertFalse(rapport.ok)  # strict : jamais vert en transition
        self.assertFalse(rapport.ok_strict)
        self.assertTrue(rapport.ok_contenu)  # contenu prouvé séparément
        self.assertEqual(rapport.erreurs, ())
        self.assertEqual(codes_avert(rapport), {"nom_non_padde_tolere"})
        self.assertEqual(rapport.tolerance_configuree, (1,))
        self.assertEqual(rapport.tolerance_appliquee, (1,))
        self.assertEqual(
            rapport.classifications, {"canonique": 1, "non_padde_tolere": 1}
        )
        with self.assertRaises(ValidationCatalogueError):
            rapport.exiger_valide()
        self.assertIs(rapport.exiger_contenu_valide(), rapport)

    def test_tolerance_exacte_pas_de_couverture_globale(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-1.json"] = fichiers.pop("agent-001.json")
        fichiers["agent-2.json"] = fichiers.pop("agent-002.json")
        rapport = valider(fichiers, texte, noms_non_paddes_toleres=[1])
        self.assertFalse(rapport.ok_contenu)
        self.assertEqual(
            [e.agent for e in rapport.erreurs_par_code("nom_non_padde")], [2]
        )
        self.assertEqual(len(rapport.avertissements), 1)

    def test_tolerance_sur_autre_agent_ne_couvre_pas(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-1.json"] = fichiers.pop("agent-001.json")
        rapport = valider(fichiers, texte, noms_non_paddes_toleres={2})
        self.assertEqual(codes(rapport), {"nom_non_padde"})
        self.assertEqual(rapport.tolerance_appliquee, ())

    def test_sur_padde_jamais_tolerable_non_ingere(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-0001.json"] = fichiers.pop("agent-001.json")
        rapport = valider(fichiers, texte, noms_non_paddes_toleres={1})
        self.assertFalse(rapport.ok_contenu)
        self.assertIn("nom_sur_padde", codes(rapport))
        self.assertEqual(rapport.avertissements, ())
        self.assertEqual(rapport.classifications["sur_padde"], 1)
        self.assertEqual(rapport.ids_manquants, (1, 2))  # contenu non ingéré

    def test_configuration_tolerance_invalide(self):
        fichiers, texte = catalogue_valide()
        for tolerance in ({True}, {"1"}, {1.0}, {0}, {3}, [1, 1], 1, "1", None):
            with self.subTest(tolerance=tolerance):
                with self.assertRaises(ValueError):
                    valider(fichiers, texte, noms_non_paddes_toleres=tolerance)

    def test_parametres_non_stricts_refuses(self):
        fichiers, texte = catalogue_valide()
        for params in (
            dict(nb_agents_attendu=True),
            dict(nb_agents_attendu="2"),
            dict(id_max=4.0),
            dict(id_min=5, id_max=4),
        ):
            with self.subTest(params=params):
                with self.assertRaises(ValueError):
                    valider(fichiers, texte, **params)


class TestInventaireTotal(unittest.TestCase):
    def test_parasites_classifies_contenu_jamais_parse(self):
        fichiers, texte = catalogue_valide()
        entrees = [EntreeInventaire(nom, t) for nom, t in fichiers.items()]
        entrees += [
            EntreeInventaire("README.md", "{json cassé"),
            EntreeInventaire(".DS_Store", None),
            EntreeInventaire("agent-001.json.bak", "{cassé"),
            EntreeInventaire("Agent-002.json", "{cassé"),  # casse = parasite
            EntreeInventaire("notes.txt", "x"),
        ]
        rapport = valider(entrees, texte)
        self.assertFalse(rapport.ok_contenu)
        self.assertEqual(codes(rapport), {"fichier_parasite"})
        self.assertEqual(len(rapport.erreurs), 5)
        self.assertEqual(rapport.nb_entrees, 7)
        self.assertEqual(rapport.nb_fichiers_agents, 2)
        self.assertEqual(
            rapport.classifications, {"canonique": 2, "parasite": 5}
        )
        # Aucune erreur JSON : le contenu parasite n'a pas été parsé.
        self.assertNotIn("json_invalide", codes(rapport))
        self.assertEqual(rapport.nb_lignes, 4)

    def test_dossier_symlink_autre_refuses_meme_nom_canonique(self):
        fichiers, texte = catalogue_valide()
        entrees = [
            EntreeInventaire("agent-001.json", fichiers["agent-001.json"]),
            EntreeInventaire("agent-002.json", None, type_entree="symlink"),
            EntreeInventaire("sous-dossier", None, type_entree="dossier"),
            EntreeInventaire("mystere", None, type_entree="fifo"),
        ]
        rapport = valider(entrees, texte)
        self.assertIn("entree_non_fichier", codes(rapport))
        self.assertIn("type_entree_inconnu", codes(rapport))
        self.assertIn("agents_manquants", codes(rapport))  # symlink != agent 2
        self.assertEqual(rapport.classifications["type_non_fichier"], 3)
        self.assertEqual(rapport.ids_manquants, (3, 4))

    def test_doublon_numero_padde_et_non_padde(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-1.json"] = fichiers["agent-001.json"]
        rapport = valider(fichiers, texte, noms_non_paddes_toleres={1})
        self.assertFalse(rapport.ok_contenu)
        self.assertIn("doublon_numero", codes(rapport))
        self.assertIn("inventaire_taille", codes(rapport))
        self.assertEqual(
            rapport.doublons_numeros, {1: ("agent-001.json", "agent-1.json")}
        )
        erreur = rapport.erreurs_par_code("doublon_numero")[0]
        self.assertEqual(erreur.provenance, ("agent-001.json", "agent-1.json"))
        # Les deux contenus sont diagnosés : ids 1,2 en double, provenance.
        self.assertEqual(set(rapport.doublons_ids), {1, 2})
        self.assertTrue(
            all(c.doublon_numero for c in rapport.inventaire if c.agent == 1)
        )

    def test_doublon_nom_exact_via_sequence(self):
        fichiers, texte = catalogue_valide()
        entrees = [
            EntreeInventaire("agent-001.json", fichiers["agent-001.json"]),
            EntreeInventaire("agent-001.json", fichiers["agent-001.json"]),
            EntreeInventaire("agent-002.json", fichiers["agent-002.json"]),
        ]
        rapport = valider(entrees, texte)
        self.assertIn("doublon_nom_exact", codes(rapport))
        self.assertIn("doublon_numero", codes(rapport))
        self.assertEqual(
            rapport.doublons_ids[1],
            ("agent-001.json#1[0]", "agent-001.json#2[0]"),
        )
        occurrences = [c.occurrence for c in rapport.inventaire if c.agent == 1]
        self.assertEqual(occurrences, [1, 2])

    def test_agent_hors_plage_et_zero(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-003.json"] = json.dumps([ligne(1)])
        fichiers["agent-0.json"] = json.dumps([])
        rapport = valider(fichiers, texte)
        self.assertEqual(
            len(rapport.erreurs_par_code("agent_hors_plage")), 2
        )
        self.assertIn("nom_non_padde", codes(rapport))  # agent-0, non tolérable
        self.assertEqual(rapport.classifications["hors_plage"], 2)

    def test_agent_manquant_nomme(self):
        fichiers, texte = catalogue_valide()
        del fichiers["agent-002.json"]
        rapport = valider(fichiers, texte)
        self.assertIn("agents_manquants", codes(rapport))
        self.assertIn("inventaire_taille", codes(rapport))
        self.assertEqual(rapport.ids_manquants, (3, 4))

    def test_mapping_et_sequence_equivalents(self):
        fichiers, texte = catalogue_valide()
        par_mapping = valider(fichiers, texte)
        par_sequence = valider(
            [EntreeInventaire(n, t) for n, t in reversed(list(fichiers.items()))],
            texte,
        )
        self.assertEqual(par_mapping.resume(), par_sequence.resume())

    def test_entrees_absurdes_sans_crash(self):
        _fichiers, texte = catalogue_valide()
        for inventaire in (None, "agent-001.json", 42, [42, None], {1: "x"}):
            with self.subTest(inventaire=repr(inventaire)):
                rapport = valider(inventaire, texte)
                self.assertFalse(rapport.ok)
                json.dumps(rapport.resume())  # sérialisable malgré tout


class TestIdsStricts(unittest.TestCase):
    def test_ids_ligne_coerces_rejetes(self):
        for valeur in (True, 1.0, 1.9, "1", " 1 ", None, [1]):
            with self.subTest(valeur=valeur):
                fichiers, texte = catalogue_valide()
                donnees = json.loads(fichiers["agent-001.json"])
                donnees[0]["id"] = valeur
                fichiers["agent-001.json"] = json.dumps(donnees)
                rapport = valider(fichiers, texte)
                self.assertIn("id_non_entier", codes(rapport))
                self.assertIn(1, rapport.ids_manquants)

    def test_id_hors_plage(self):
        fichiers, texte = catalogue_valide()
        donnees = json.loads(fichiers["agent-001.json"])
        donnees[0]["id"] = 99
        fichiers["agent-001.json"] = json.dumps(donnees)
        rapport = valider(fichiers, texte)
        self.assertIn("id_hors_plage", codes(rapport))

    def test_ids_tranches_stricts_agent_et_feature(self):
        fichiers, _texte = catalogue_valide()
        for mutation in ("agent_bool", "agent_str", "feature_float", "feature_str"):
            with self.subTest(mutation=mutation):
                donnees = tranches()
                if mutation == "agent_bool":
                    donnees[0]["agent"] = True
                elif mutation == "agent_str":
                    donnees[0]["agent"] = "1"
                elif mutation == "feature_float":
                    donnees[0]["features"][0]["id"] = 1.0
                else:
                    donnees[0]["features"][0]["id"] = "1"
                rapport = valider(fichiers, json.dumps(donnees))
                attendu = (
                    "tranche_agent_invalide"
                    if mutation.startswith("agent")
                    else "id_non_entier"
                )
                self.assertIn(attendu, codes(rapport))

    def test_doublon_id_inter_fichiers_provenance(self):
        fichiers, texte = catalogue_valide()
        donnees = json.loads(fichiers["agent-002.json"])
        donnees[0] = ligne(2)
        fichiers["agent-002.json"] = json.dumps(donnees)
        rapport = valider(fichiers, texte)
        self.assertIn("id_duplique", codes(rapport))
        self.assertEqual(
            rapport.doublons_ids[2], ("agent-001.json[1]", "agent-002.json[0]")
        )
        self.assertIn("affectation_id_inattendu", codes(rapport))
        self.assertIn("affectation_id_manquant", codes(rapport))


class TestContratContenu(unittest.TestCase):
    def test_statuts_vocabulaire_ferme_et_reserve(self):
        for statut, code in (
            ("en_attente_agent", "statut_reserve"),
            ("presque", "statut_inconnu"),
        ):
            with self.subTest(statut=statut):
                fichiers, texte = catalogue_valide()
                donnees = json.loads(fichiers["agent-001.json"])
                donnees[0]["status"] = statut
                fichiers["agent-001.json"] = json.dumps(donnees)
                self.assertIn(code, codes(valider(fichiers, texte)))

    def test_schema_ferme_ligne_et_created_files_doublon(self):
        fichiers, texte = catalogue_valide()
        donnees = json.loads(fichiers["agent-001.json"])
        donnees[0]["champ_surprise"] = 1
        del donnees[1]["evidence"]
        donnees[1]["created_files"] = ["a.py", "a.py"]
        fichiers["agent-001.json"] = json.dumps(donnees)
        rapport = valider(fichiers, texte)
        self.assertTrue(
            {"champ_inconnu", "champ_manquant", "created_files_doublon"}
            <= codes(rapport)
        )

    def test_formes_json_alternatives_bom_cle_dupliquee(self):
        for contenu, code in (
            ('{"features": []}', "forme_fichier_invalide"),
            ('{"entries": []}', "forme_fichier_invalide"),
            ("null", "forme_fichier_invalide"),
            ("{cassé", "json_invalide"),
            ("\ufeff[]", "bom_interdit"),
            ('[{"id": 1, "id": 1}]', "cle_json_dupliquee"),
        ):
            with self.subTest(contenu=contenu):
                fichiers, texte = catalogue_valide()
                fichiers["agent-001.json"] = contenu
                self.assertIn(code, codes(valider(fichiers, texte)))

    def test_tranches_schema_ferme_et_ordre(self):
        fichiers, _texte = catalogue_valide()
        donnees = tranches()
        donnees[0]["surprise"] = True
        del donnees[1]["skill2"]
        rapport = valider(fichiers, json.dumps(donnees))
        self.assertEqual(
            len(rapport.erreurs_par_code("tranche_champs_invalides")), 2
        )
        melangees = list(reversed(tranches()))
        rapport = valider(fichiers, json.dumps(melangees))
        self.assertEqual(codes(rapport), {"tranches_ordre"})
        self.assertEqual(rapport.nb_lignes, 4)  # contenu toujours diagnosé

    def test_divergence_nom_domaine_tranche(self):
        fichiers, texte = catalogue_valide()
        donnees = json.loads(fichiers["agent-001.json"])
        donnees[0]["name"] = "Autre fonction."
        fichiers["agent-001.json"] = json.dumps(donnees)
        self.assertIn("divergence_tranche", codes(valider(fichiers, texte)))

    def test_resume_json_deterministe(self):
        fichiers, texte = catalogue_valide()
        fichiers["agent-1.json"] = fichiers.pop("agent-001.json")
        fichiers["README.md"] = "parasite"
        rapport = valider(fichiers, texte, noms_non_paddes_toleres={1})
        resume = rapport.resume()
        self.assertEqual(json.loads(json.dumps(resume)), resume)
        self.assertFalse(resume["ok"])
        self.assertTrue(resume["ok_contenu"] is False)  # parasite = erreur
        inverse = dict(reversed(list(fichiers.items())))
        self.assertEqual(
            valider(inverse, texte, noms_non_paddes_toleres={1}).resume(), resume
        )


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "lecture réelle optionnelle : YOURCUT_CATALOGUE_REEL=1",
)
class TestCatalogueReel(unittest.TestCase):
    """État pré-clôture ancré : strict échoue, tolérance exacte prouve
    le contenu sans jamais rendre ok vrai, renommage simulé = ok."""

    @classmethod
    def setUpClass(cls):
        racine = Path(__file__).resolve().parents[3] / "docs" / "catalogue"
        cls.racine = racine
        cls.hash_avant = cls._hash()
        entrees = []
        for chemin in sorted((racine / "agents").iterdir()):
            if chemin.is_symlink():
                type_entree = "symlink"
            elif chemin.is_dir():
                type_entree = "dossier"
            elif chemin.is_file():
                type_entree = "fichier"
            else:
                type_entree = "autre"
            texte = (
                chemin.read_text(encoding="utf-8")
                if type_entree == "fichier"
                else None
            )
            entrees.append(EntreeInventaire(chemin.name, texte, type_entree))
        cls.entrees = entrees
        cls.tranches = (racine / "slices-150.json").read_text(encoding="utf-8")

    @classmethod
    def _hash(cls):
        empreinte = hashlib.sha256()
        for chemin in sorted((cls.racine / "agents").iterdir()):
            empreinte.update(chemin.name.encode())
            if chemin.is_file() and not chemin.is_symlink():
                empreinte.update(chemin.read_bytes())
        empreinte.update((cls.racine / "slices-150.json").read_bytes())
        return empreinte.hexdigest()

    def test_reel_strict_tolere_puis_renomme_simule(self):
        strict = valider_catalogue_v2(self.entrees, self.tranches)
        self.assertFalse(strict.ok)
        self.assertFalse(strict.ok_contenu)
        self.assertEqual(len(strict.erreurs), 20)
        self.assertEqual(codes(strict), {"nom_non_padde"})
        self.assertEqual(
            sorted(e.agent for e in strict.erreurs), list(NON_PADDES_REELS)
        )
        self.assertEqual(strict.nb_entrees, 150)
        self.assertEqual(strict.nb_fichiers_agents, 150)
        self.assertEqual(
            strict.classifications, {"canonique": 130, "non_padde": 20}
        )
        self.assertEqual(strict.doublons_numeros, {})
        self.assertEqual(strict.nb_lignes, 1320)
        self.assertEqual(strict.ids_manquants, ())
        self.assertEqual(
            strict.statuts,
            {
                "a_creer": 316,
                "codee_non_prouvee": 850,
                "disponible_prouvee_ia": 23,
                "materiel_cloud_licence": 52,
                "moteur_separe": 79,
            },
        )

        tolere = valider_catalogue_v2(
            self.entrees,
            self.tranches,
            noms_non_paddes_toleres=NON_PADDES_REELS,
        )
        self.assertFalse(tolere.ok)  # strict même toléré : pas de vert aveugle
        self.assertTrue(tolere.ok_contenu)
        self.assertEqual(tolere.erreurs, ())
        self.assertEqual(len(tolere.avertissements), 20)
        self.assertEqual(tolere.tolerance_appliquee, NON_PADDES_REELS)

        renommees = [
            EntreeInventaire(
                f"agent-{int(e.nom[6:-5]):03d}.json", e.texte, e.type_entree
            )
            for e in self.entrees
        ]
        simule = valider_catalogue_v2(renommees, self.tranches)
        self.assertTrue(simule.ok)
        self.assertEqual(simule.classifications, {"canonique": 150})

        self.assertEqual(self._hash(), self.hash_avant)  # aucun JSON touché


if __name__ == "__main__":
    unittest.main()
