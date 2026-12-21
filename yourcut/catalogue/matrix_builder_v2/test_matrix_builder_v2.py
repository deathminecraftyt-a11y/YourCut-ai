"""Tests du builder matrice v2 (logique pure, aucune écriture).

Fixtures synthétiques : petit catalogue 2 agents / 4 ids muté cas par cas.
Test réel optionnel en lecture seule : ``YOURCUT_CATALOGUE_REEL=1`` — il ne
régénère pas ``MATRICE-1320.md`` (hash vérifié avant/après) et prouve le
golden : tel quel, l'arbre réel est refusé (20 noms non paddés) ; avec les
20 noms renommés **en mémoire seulement** (plan §0.4), la construction
réussit, complète et déterministe.
"""

import hashlib
import json
import os
import pathlib
import re
import unittest

from yourcut.catalogue.matrix_builder_v2 import (
    ConstructionMatriceError,
    construire_matrice,
    decoder_cellule,
    echapper_cellule,
)

PARAMS = {"nb_agents_attendu": 2, "id_min": 1, "id_max": 4}
PREUVE_LONGUE = "preuve | avec barre\nsaut de ligne \\ antislash " + "x" * 300


def tranches_base():
    return [
        {
            "agent": 1,
            "skill": "s1",
            "skill2": "s2",
            "features": [
                {"id": 1, "domain": "2. Bêta", "name": "Fonction un."},
                {"id": 2, "domain": "2. Bêta", "name": "Fonction deux."},
            ],
        },
        {
            "agent": 2,
            "skill": "s3",
            "skill2": "s4",
            "features": [
                {"id": 3, "domain": "1. Alpha", "name": "Fonction trois."},
                {"id": 4, "domain": "1. Alpha", "name": "Fonction quatre."},
            ],
        },
    ]


def ligne(fid, domaine, nom, statut="a_creer", **kw):
    base = {
        "id": fid,
        "domain": domaine,
        "name": nom,
        "status": statut,
        "evidence": f"preuve {fid}",
        "ai_tool": f"yourcut.outil_{fid}",
        "next_action": f"action {fid}",
        "created_files": [f"yourcut/f{fid}.py"],
    }
    base.update(kw)
    return base


def fichiers_base():
    return {
        "agent-001.json": [
            ligne(1, "2. Bêta", "Fonction un.", "disponible_prouvee_ia",
                  evidence=PREUVE_LONGUE,
                  created_files=["a/b.py", "c|d.py", "e f.py"]),
            ligne(2, "2. Bêta", "Fonction deux.", "codee_non_prouvee",
                  created_files=[]),
        ],
        "agent-002.json": [
            ligne(3, "1. Alpha", "Fonction trois.", "a_creer"),
            ligne(4, "1. Alpha", "Fonction quatre.", "moteur_separe"),
        ],
    }


def construire(fichiers=None, tranches=None, **kw):
    fichiers = fichiers_base() if fichiers is None else fichiers
    tranches = tranches_base() if tranches is None else tranches
    textes = {
        nom: (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
        for nom, v in fichiers.items()
    }
    texte_tranches = (
        tranches if isinstance(tranches, str)
        else json.dumps(tranches, ensure_ascii=False)
    )
    return construire_matrice(textes, texte_tranches, **{**PARAMS, **kw})


def codes(resultat):
    return [e.code for e in resultat.erreurs]


def decouper_ligne(ligne_md):
    """Découpe une ligne de tableau en cellules (``\\|`` n'est pas un séparateur)."""
    assert ligne_md.startswith("| ") and ligne_md.endswith(" |")
    corps = ligne_md[2:-2]
    cellules, courant, i = [], [], 0
    while i < len(corps):
        if corps.startswith(" | ", i):
            # Séparateur seulement si le | n'est pas échappé (nombre pair
            # d'antislashs juste avant l'espace qui précède le |).
            antislashs = 0
            j = i - 1
            while j >= 0 and corps[j] == "\\":
                antislashs += 1
                j -= 1
            if antislashs % 2 == 0:
                cellules.append("".join(courant))
                courant = []
                i += 3
                continue
        courant.append(corps[i])
        i += 1
    cellules.append("".join(courant))
    return cellules


class TestRenduSansPerte(unittest.TestCase):
    def test_ok_complet_sans_troncature(self):
        r = construire()
        self.assertTrue(r.ok, r.resume())
        self.assertEqual(r.erreurs, ())
        md = r.exiger_valide()
        # Preuve > 160 caractères, complète et échappée réversiblement.
        self.assertGreater(len(PREUVE_LONGUE), 160)
        self.assertIn(echapper_cellule(PREUVE_LONGUE), md)
        self.assertNotIn("x" * 300 + "…", md)
        # created_files complet en JSON, liste vide explicite.
        self.assertIn(
            echapper_cellule(
                json.dumps(["a/b.py", "c|d.py", "e f.py"],
                           ensure_ascii=False, separators=(", ", ": "))
            ),
            md,
        )
        self.assertIn("| [] |", md)
        # 4 lignes de données, 8 cellules chacune, domaines triés 1. puis 2.
        donnees = [l for l in md.splitlines() if re.match(r"\| \d+ \|", l)]
        self.assertEqual(len(donnees), 4)
        for ligne_md in donnees:
            self.assertEqual(len(decouper_ligne(ligne_md)), 8)
        cellules1 = decouper_ligne(
            [l for l in donnees if l.startswith("| 1 |")][0]
        )
        self.assertEqual(decoder_cellule(cellules1[4]), PREUVE_LONGUE)
        self.assertEqual(
            json.loads(decoder_cellule(cellules1[6])),
            ["a/b.py", "c|d.py", "e f.py"],
        )
        self.assertLess(md.index("## 1. Alpha"), md.index("## 2. Bêta"))
        self.assertEqual(
            r.resume()["statuts"],
            {"a_creer": 1, "codee_non_prouvee": 1,
             "disponible_prouvee_ia": 1, "moteur_separe": 1},
        )
        self.assertEqual(r.created_files_total, 5)
        self.assertEqual(r.lignes_ingerees, 4)

    def test_echappement_reversible(self):
        for texte in ["a|b", "a\\|b", "l1\nl2\r\nl3\ttab", "\\\\", "|",
                      "sans spécial", "fin\\"]:
            self.assertEqual(decoder_cellule(echapper_cellule(texte)), texte)
            self.assertNotIn("\n", echapper_cellule(texte))

    def test_determinisme_ordre_entree(self):
        fichiers = fichiers_base()
        inverse = {
            "agent-002.json": list(reversed(fichiers["agent-002.json"])),
            "agent-001.json": list(reversed(fichiers["agent-001.json"])),
        }
        r1, r2 = construire(), construire(inverse)
        self.assertTrue(r1.ok and r2.ok)
        self.assertEqual(r1.markdown, r2.markdown)
        self.assertEqual(
            r1.resume()["markdown_sha256"], r2.resume()["markdown_sha256"]
        )
        # Répétition à l'identique.
        self.assertEqual(construire().markdown, r1.markdown)

    def test_source_sha256(self):
        sha = "a" * 64
        r = construire(source_sha256=sha)
        self.assertTrue(r.ok)
        self.assertIn(sha, r.markdown)
        for mauvais in ["A" * 64, "abc", 42, ""]:
            r = construire(source_sha256=mauvais)
            self.assertFalse(r.ok)
            self.assertIsNone(r.markdown)
            self.assertIn("source_sha256_invalide", codes(r))


class TestFailClosed(unittest.TestCase):
    def assert_refuse(self, resultat, code):
        self.assertFalse(resultat.ok, resultat.resume())
        self.assertIsNone(resultat.markdown)
        self.assertIn(code, codes(resultat))
        with self.assertRaises(ConstructionMatriceError):
            resultat.exiger_valide()

    def test_ids_stricts_sans_coercition(self):
        for mauvais in [True, 1.9, "1", " 1 ", 0, 5, -1, None, 1.0]:
            fichiers = fichiers_base()
            fichiers["agent-001.json"][0]["id"] = mauvais
            with self.subTest(id=mauvais):
                self.assert_refuse(construire(fichiers), "id_invalide")

    def test_doublons_avec_provenance(self):
        # Inter-fichiers : id 1 aussi dans agent-002.
        fichiers = fichiers_base()
        fichiers["agent-002.json"].append(
            ligne(1, "2. Bêta", "Fonction un.")
        )
        r = construire(fichiers)
        self.assert_refuse(r, "doublon_id")
        doublon = [e for e in r.erreurs if e.code == "doublon_id"][0]
        self.assertEqual(doublon.id, 1)
        self.assertEqual(
            set(doublon.provenance),
            {"agent-001.json[0]", "agent-002.json[2]"},
        )
        self.assertEqual(r.resume()["doublons"][0]["id"], 1)
        # Intra-fichier.
        fichiers = fichiers_base()
        fichiers["agent-001.json"].append(
            ligne(2, "2. Bêta", "Fonction deux.")
        )
        r = construire(fichiers)
        self.assert_refuse(r, "doublon_id")
        self.assertIn("doublon_id_fichier", codes(r))
        # Le fichier en double n'ingère rien (tout-ou-rien).
        self.assertEqual(r.lignes_ingerees, 2)
        # Dans les tranches.
        tranches = tranches_base()
        tranches[1]["features"][0]["id"] = 1
        self.assert_refuse(construire(tranches=tranches),
                           "doublon_id_tranche")

    def test_inventaire_noms(self):
        fichiers = fichiers_base()
        fichiers["agent-1.json"] = fichiers.pop("agent-001.json")
        r = construire(fichiers)
        self.assert_refuse(r, "nom_non_padde")
        self.assertIn("agent-001.json",
                      [e.message for e in r.erreurs
                       if e.code == "nom_non_padde"][0])
        self.assertEqual(r.lignes_ingerees, 2)  # seul agent-002 ingéré

        fichiers = fichiers_base()
        fichiers["agent-003.json"] = []
        self.assert_refuse(construire(fichiers), "agent_hors_plage")

        fichiers = fichiers_base()
        del fichiers["agent-002.json"]
        r = construire(fichiers)
        self.assert_refuse(r, "agents_manquants")
        self.assertEqual(r.ids_manquants, (3, 4))

        fichiers = fichiers_base()
        fichiers["agent-x.json"] = fichiers.pop("agent-002.json")
        self.assert_refuse(construire(fichiers), "nom_invalide")

    def test_affectation_tranche(self):
        # Id d'un autre agent, id manquant dans la tranche.
        fichiers = fichiers_base()
        fichiers["agent-001.json"][1] = ligne(3, "1. Alpha",
                                              "Fonction trois.")
        r = construire(fichiers)
        self.assert_refuse(r, "affectation_tranche")
        self.assertEqual(r.lignes_ingerees, 2)

    def test_schema_et_statuts(self):
        cas = []
        f = fichiers_base(); del f["agent-001.json"][0]["evidence"]
        cas.append((f, "schema_ligne"))
        f = fichiers_base(); f["agent-001.json"][0]["surprise"] = 1
        cas.append((f, "schema_ligne"))
        f = fichiers_base(); f["agent-001.json"][0]["evidence"] = ""
        cas.append((f, "champ_texte_invalide"))
        f = fichiers_base(); f["agent-001.json"][0]["evidence"] = " bord "
        cas.append((f, "champ_texte_invalide"))
        f = fichiers_base(); f["agent-001.json"][0]["evidence"] = ["x"]
        cas.append((f, "champ_texte_invalide"))
        f = fichiers_base(); f["agent-001.json"][0]["created_files"] = "a.py"
        cas.append((f, "created_files_invalide"))
        f = fichiers_base(); f["agent-001.json"][0]["created_files"] = [42]
        cas.append((f, "created_files_invalide"))
        f = fichiers_base()
        f["agent-001.json"][0]["created_files"] = ["a.py", "a.py"]
        cas.append((f, "created_files_doublon"))
        f = fichiers_base(); f["agent-001.json"][0] = 42
        cas.append((f, "ligne_non_objet"))
        for fichiers, code in cas:
            with self.subTest(code=code):
                self.assert_refuse(construire(fichiers), code)
        for statut in ["STATUT_INVENTE", "", None, 42, "a_creer "]:
            f = fichiers_base(); f["agent-001.json"][0]["status"] = statut
            with self.subTest(statut=statut):
                self.assert_refuse(construire(f), "statut_invalide")
        f = fichiers_base()
        f["agent-001.json"][0]["status"] = "en_attente_agent"
        self.assert_refuse(construire(f), "statut_reserve")

    def test_formes_json(self):
        for forme in ['{"features": []}', '{"entries": []}', "{}", '"texte"',
                      "null", "42", "{cassé", "\ufeff[]"]:
            fichiers = fichiers_base()
            fichiers["agent-001.json"] = forme
            with self.subTest(forme=forme):
                r = construire(fichiers)
                self.assertFalse(r.ok)
                self.assertIsNone(r.markdown)
                # Jamais de rows=[] silencieux : erreur nommée + ids manquants.
                self.assertTrue(r.erreurs)
                self.assertEqual(r.ids_manquants, (1, 2))
        # Clé JSON dupliquée.
        fichiers = fichiers_base()
        fichiers["agent-001.json"] = '[{"id": 1, "id": 2}]'
        self.assert_refuse(construire(fichiers), "cle_json_dupliquee")

    def test_tranches_invalides_rien_ingere(self):
        tranches = tranches_base()
        tranches[0]["features"][0]["domain"] = "Sans préfixe"
        r = construire(tranches=tranches)
        self.assert_refuse(r, "domaine_invalide")
        self.assertEqual(r.lignes_ingerees, 0)

        tranches = tranches_base()
        tranches[1]["agent"] = 1
        self.assert_refuse(construire(tranches=tranches),
                           "doublon_agent_tranche")

        tranches = tranches_base()
        del tranches[1]["features"][1]
        r = construire(tranches=tranches)
        self.assert_refuse(r, "ids_tranches_manquants")

        # Divergence name/domain rapport vs tranches.
        fichiers = fichiers_base()
        fichiers["agent-001.json"][0]["name"] = "Autre nom."
        self.assert_refuse(construire(fichiers), "divergence_tranche")

    def test_tout_ou_rien_et_collecte(self):
        # Ligne fautive au milieu : le fichier entier est rejeté, les
        # erreurs des autres fichiers sont quand même collectées.
        fichiers = fichiers_base()
        fichiers["agent-001.json"][1]["status"] = "inventé"
        fichiers["agent-002.json"][0]["evidence"] = ""
        r = construire(fichiers)
        self.assertFalse(r.ok)
        self.assertIsNone(r.markdown)
        self.assertEqual(r.lignes_ingerees, 0)
        self.assertIn("statut_invalide", codes(r))
        self.assertIn("champ_texte_invalide", codes(r))

    def test_entrees_absurdes_sans_crash(self):
        for fichiers, tranches in [
            (None, "{}"), ("texte", "{}"), ({1: "[]"}, "{}"),
            ({"agent-001.json": 42}, "{}"), ({}, None), ({}, 42),
        ]:
            r = construire_matrice(fichiers, tranches, **PARAMS)
            self.assertFalse(r.ok)
            self.assertIsNone(r.markdown)
        r = construire_matrice({}, "[]", nb_agents_attendu=True)
        self.assertIn("parametre_invalide", codes(r))
        r = construire_matrice({}, "[]", id_min=5, id_max=4)
        self.assertIn("parametre_invalide", codes(r))


@unittest.skipUnless(
    os.environ.get("YOURCUT_CATALOGUE_REEL") == "1",
    "test réel optionnel : YOURCUT_CATALOGUE_REEL=1",
)
class TestCatalogueReelLectureSeule(unittest.TestCase):
    def test_golden_reel(self):
        racine = pathlib.Path(__file__).resolve().parents[3]
        catalogue = racine / "docs" / "catalogue"
        matrice = catalogue / "MATRICE-1320.md"
        hash_avant = hashlib.sha256(matrice.read_bytes()).hexdigest()
        tranches_texte = (catalogue / "slices-150.json").read_text(
            encoding="utf-8"
        )
        fichiers = {
            p.name: p.read_text(encoding="utf-8")
            for p in sorted((catalogue / "agents").glob("agent-*.json"))
        }
        self.assertEqual(len(fichiers), 150)

        # Tel quel : refus fail-closed, exactement les 20 noms non paddés.
        r = construire_matrice(fichiers, tranches_texte)
        self.assertFalse(r.ok)
        self.assertIsNone(r.markdown)
        self.assertEqual(len(r.erreurs), 20, r.resume()["erreurs"])
        self.assertEqual({e.code for e in r.erreurs}, {"nom_non_padde"})

        # Renommage plan §0.4 simulé EN MÉMOIRE (aucun fichier touché).
        renommes = {}
        for nom, texte in fichiers.items():
            m = re.fullmatch(r"agent-(\d+)\.json", nom)
            renommes[f"agent-{int(m.group(1)):03d}.json"] = texte
        self.assertEqual(len(renommes), 150)
        r = construire_matrice(renommes, tranches_texte)
        self.assertTrue(r.ok, r.resume()["erreurs"][:5])
        self.assertEqual(r.lignes_ingerees, 1320)
        self.assertEqual(r.created_files_total, 5477)
        # Instantané 2026-12-21 : plan-correction-statuts (23 -> 16) non
        # encore appliqué ; mettre à jour ce golden avec ce lot.
        self.assertEqual(
            r.resume()["statuts"],
            {"a_creer": 316, "codee_non_prouvee": 850,
             "disponible_prouvee_ia": 23, "materiel_cloud_licence": 52,
             "moteur_separe": 79},
        )
        donnees = [l for l in r.markdown.splitlines()
                   if re.match(r"\| \d+ \|", l)]
        self.assertEqual(len(donnees), 1320)
        ids = [int(re.match(r"\| (\d+) \|", l).group(1)) for l in donnees]
        self.assertEqual(sorted(ids), list(range(1, 1321)))
        # Sans perte : la plus longue evidence réelle est présente en entier.
        preuves = [
            ligne_["evidence"]
            for texte in renommes.values()
            for ligne_ in json.loads(texte)
        ]
        plus_longue = max(preuves, key=len)
        self.assertGreater(len(plus_longue), 160)
        self.assertIn(echapper_cellule(plus_longue), r.markdown)
        # Sans perte exhaustif : chaque cellule décodée = champ source.
        sources = {
            ligne_["id"]: ligne_
            for texte in renommes.values()
            for ligne_ in json.loads(texte)
        }
        for ligne_md in donnees:
            cellules = decouper_ligne(ligne_md)
            self.assertEqual(len(cellules), 8)
            source = sources[int(cellules[0])]
            self.assertEqual(decoder_cellule(cellules[1]), source["name"])
            self.assertEqual(decoder_cellule(cellules[2]), source["status"])
            self.assertEqual(decoder_cellule(cellules[3]), source["ai_tool"])
            self.assertEqual(decoder_cellule(cellules[4]), source["evidence"])
            self.assertEqual(
                decoder_cellule(cellules[5]), source["next_action"]
            )
            self.assertEqual(
                json.loads(decoder_cellule(cellules[6])),
                source["created_files"],
            )
        # Golden 2026-12-21 (instantané ci-dessus) : tout changement de
        # données ou de rendu doit mettre ce hash à jour explicitement.
        self.assertEqual(
            r.resume()["markdown_sha256"],
            "9aae9569c69de70534c7323c0ae1691d23da6e84bb5302d267334358605a5853",
        )
        # Déterminisme : ordre d'entrée inversé, même hash.
        inverse = dict(reversed(list(renommes.items())))
        r2 = construire_matrice(inverse, tranches_texte)
        self.assertEqual(r.markdown, r2.markdown)
        # MATRICE-1320.md non régénérée, aucun JSON modifié par ce test.
        self.assertEqual(
            hashlib.sha256(matrice.read_bytes()).hexdigest(), hash_avant
        )


if __name__ == "__main__":
    unittest.main()
