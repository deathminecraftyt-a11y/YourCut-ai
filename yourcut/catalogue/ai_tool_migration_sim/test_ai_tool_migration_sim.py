"""Tests unittest de la simulation migration ``ai_tool`` (porte B).

Preuves sur le corpus réel en lecture seule : golden appliqué id par
id aux 100, enrichissement défauts G3d des 1220 canoniques, diff de
matrice simulé borné aux 100 cellules cibles (97 textuellement
modifiées, 3 déjà en forme jointe : ids 10, 96, 107), ``ai_tool_raw``
verbatim sur 1320, rollback exact, idempotence, refus si les
empreintes du corpus changent, aucun JSON/matrice modifié.
"""
import copy
import hashlib
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from yourcut.catalogue.ai_tool_golden96 import (
    CALL_FIELDS, CANONICAL_RE, EXPECTED_HASH_1320, EXPECTED_HASH_96,
    GOLDEN_PATH, build_golden, corpus_hash,
)
from yourcut.catalogue.ai_tool_golden96.golden import DEFAULT_REPORTS_DIR
from yourcut.catalogue.ai_tool_migration_sim import (
    CHAMPS_AJOUTES, MigrationRefusee, appel_canonique, charger_lignes,
    main, rendre_cellule_outil, restaurer, simuler_migration,
)

_REPO = Path(__file__).resolve().parents[3]
_MATRICE = _REPO / "docs" / "catalogue" / "MATRICE-1320.md"


def _empreinte_fichiers(paths) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _empreinte_sources() -> str:
    paths = sorted(Path(DEFAULT_REPORTS_DIR).glob("agent-*.json"))
    return _empreinte_fichiers(paths + [_MATRICE, GOLDEN_PATH])


class TestSimulationReelle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.avant = _empreinte_sources()
        cls.lignes = charger_lignes()
        cls.copie_entree = copy.deepcopy(cls.lignes)
        cls.resultat = simuler_migration(cls.lignes)
        cls.migrees = {l["id"]: l for l in cls.resultat.lignes_migrees}
        cls.originales = {l["id"]: l for l in cls.lignes}
        cls.golden = {e["id"]: e for e in build_golden()["entries"]}

    def test_comptes_exacts(self):
        self.assertEqual(self.resultat.comptes, {
            "lignes": 1320,
            "lignes_golden": 100,
            "lignes_canoniques": 1220,
            "appels_golden": 146,
            "appels_canoniques": 1220,
            "appels_total": 1366,
            "noms_distincts_golden": 93,
            "noms_distincts_total": 1163,
            "alias_incomplet": 11,
            "categories": {"annotation": 34, "canonique": 1220,
                           "composite": 30, "numerique": 2,
                           "parametre": 23, "slash": 11},
            "lignes_multi_noms": 41,
            "ai_tool_champ_modifie": 100,
            "ai_tool_raw_verbatim": 1320,
            "autres_champs_modifies": 0,
            "cellules_cibles": 100,
            "cellules_textuellement_modifiees": 97,
            "cellules_cibles_inchangees": 3,
            "cellules_canoniques_modifiees": 0,
        })
        self.assertEqual(self.resultat.empreintes, {
            "selection_96": EXPECTED_HASH_96,
            "total_1320": EXPECTED_HASH_1320})
        self.assertFalse(self.resultat.deja_migre)

    def test_golden_applique_id_par_id_et_raw_verbatim(self):
        self.assertEqual(sorted(self.golden),
                         self.resultat.cellules_cibles)
        for row_id, entree in self.golden.items():
            ligne = self.migrees[row_id]
            self.assertEqual(ligne["ai_tool_raw"],
                             self.originales[row_id]["ai_tool"])
            self.assertEqual(ligne["ai_tool_raw"], entree["ai_tool_raw"])
            for champ in ("ai_tool", "ai_tools", "ai_tool_category",
                          "ai_tool_calls", "alias_incomplet"):
                self.assertEqual(ligne[champ], entree[champ],
                                 f"id {row_id} champ {champ}")
        for row_id, ligne in self.migrees.items():
            self.assertRegex(ligne["ai_tool"], CANONICAL_RE)
            self.assertEqual(ligne["ai_tool_raw"],
                             self.originales[row_id]["ai_tool"])

    def test_enrichissement_canonique_defauts_g3d(self):
        canoniques = [l for i, l in self.migrees.items()
                      if i not in self.golden]
        self.assertEqual(len(canoniques), 1220)
        for ligne in canoniques:
            nom = self.originales[ligne["id"]]["ai_tool"]
            self.assertEqual(ligne["ai_tool"], nom)
            self.assertEqual(ligne["ai_tools"], [nom])
            self.assertEqual(ligne["ai_tool_category"], "canonique")
            self.assertEqual(ligne["ai_tool_calls"],
                             [appel_canonique(nom)])
            self.assertEqual(tuple(ligne["ai_tool_calls"][0]),
                             CALL_FIELDS)
            self.assertIsNone(ligne["alias_incomplet"])

    def test_diff_matrice_borne_aux_100_cellules(self):
        diff_ids = [d["id"] for d in self.resultat.diff_cellules]
        self.assertEqual(len(diff_ids), 97)
        self.assertTrue(set(diff_ids) <= set(self.golden))
        self.assertEqual(self.resultat.cellules_cibles_inchangees,
                         [10, 96, 107])
        # Les 3 inchangées : raw déjà en forme jointe « a + b ».
        for row_id in (10, 96, 107):
            self.assertEqual(
                self.originales[row_id]["ai_tool"],
                " + ".join(self.migrees[row_id]["ai_tools"]))
        # 41 multi-noms visibles, aucun rendu par le seul 1er appel.
        multi = [l for l in self.migrees.values()
                 if len(l["ai_tools"]) > 1]
        self.assertEqual(len(multi), 41)
        for ligne in multi:
            self.assertEqual(rendre_cellule_outil(ligne),
                             " + ".join(ligne["ai_tools"]))
        # Id 856 : la fausse valeur « crf/cqp » disparaît (G6).
        diff_856 = next(d for d in self.resultat.diff_cellules
                        if d["id"] == 856)
        self.assertEqual(
            diff_856["avant"],
            "yourcut.export_encoding_plan (bitrate_mode=crf/cqp, crf)")
        self.assertEqual(diff_856["apres"],
                         "yourcut.export_encoding_plan")
        # Zéro cellule canonique modifiée, zéro autre champ touché.
        for row_id, ligne in self.migrees.items():
            if row_id not in self.golden:
                self.assertEqual(
                    rendre_cellule_outil(ligne),
                    rendre_cellule_outil(self.originales[row_id]))
            for cle, valeur in self.originales[row_id].items():
                if cle != "ai_tool":
                    self.assertEqual(ligne[cle], valeur)

    def test_entree_non_mutee(self):
        self.assertEqual(self.lignes, self.copie_entree)
        for ligne in self.lignes:
            for champ in CHAMPS_AJOUTES:
                self.assertNotIn(champ, ligne)

    def test_rollback_exact(self):
        restaurees = self.resultat.rollback()
        self.assertEqual(restaurees, self.copie_entree)
        # Ordre des champs d'origine restauré ligne par ligne.
        for restauree, originale in zip(restaurees, self.copie_entree):
            self.assertEqual(list(restauree), list(originale))
        # Rollback autonome depuis les seules lignes migrées.
        self.assertEqual(
            restaurer(copy.deepcopy(self.resultat.lignes_migrees)),
            self.copie_entree)

    def test_idempotence_second_passage(self):
        second = simuler_migration(
            copy.deepcopy(self.resultat.lignes_migrees))
        self.assertTrue(second.deja_migre)
        self.assertEqual(second.diff_cellules, [])
        self.assertEqual(second.lignes_migrees,
                         self.resultat.lignes_migrees)
        self.assertEqual(second.rollback(), self.copie_entree)

    def test_refus_si_empreintes_corpus_changent(self):
        # Une ligne canonique modifiée : empreinte totale fausse.
        lignes = copy.deepcopy(self.copie_entree)
        cible = next(l for l in lignes
                     if CANONICAL_RE.match(l["ai_tool"]))
        cible["ai_tool"] = cible["ai_tool"] + "_modifie"
        with self.assertRaises(MigrationRefusee) as ctx:
            simuler_migration(lignes)
        self.assertEqual(ctx.exception.code, "empreinte_corpus")
        # Une des 100 modifiée : empreinte de sélection fausse.
        lignes = copy.deepcopy(self.copie_entree)
        cible = next(l for l in lignes if l["id"] == 856)
        cible["ai_tool"] = cible["ai_tool"] + " (autre)"
        with self.assertRaises(MigrationRefusee) as ctx:
            simuler_migration(lignes)
        self.assertEqual(ctx.exception.code, "empreinte_corpus")

    def test_refus_etat_partiel_ou_migre_divergent(self):
        lignes = copy.deepcopy(self.copie_entree)
        lignes[0]["ai_tool_raw"] = lignes[0]["ai_tool"]
        with self.assertRaises(MigrationRefusee) as ctx:
            simuler_migration(lignes)
        self.assertEqual(ctx.exception.code, "etat_partiel")

        migrees = copy.deepcopy(self.resultat.lignes_migrees)
        cible = next(l for l in migrees if l["id"] == 444)
        cible["ai_tool_calls"][0]["residual"] = "autre"
        with self.assertRaises(MigrationRefusee) as ctx:
            simuler_migration(migrees)
        self.assertEqual(ctx.exception.code, "etat_migre_divergent")
        with self.assertRaises(MigrationRefusee):
            restaurer(migrees)

    def test_aucun_json_ni_matrice_modifie(self):
        sortie = io.StringIO()
        with redirect_stdout(sortie):
            self.assertEqual(main([]), 0)
        resume = json.loads(sortie.getvalue())
        self.assertTrue(resume["dry_run"])
        self.assertIsNone(resume["ecriture"])
        self.assertEqual(_empreinte_sources(), self.avant)

    def test_cli_sans_option_ecriture(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["--write"])
        self.assertEqual(ctx.exception.code, 2)


class TestRenduGardeEtSynthetique(unittest.TestCase):
    def test_rendu_garde_g6(self):
        base = {"ai_tool": "yourcut.a|b\nc"}
        self.assertEqual(rendre_cellule_outil(base), "yourcut.a/b c")
        for outils in ([], None, "yourcut.x", [1], [""]):
            self.assertEqual(
                rendre_cellule_outil(dict(base, ai_tools=outils)),
                "yourcut.a/b c")
        self.assertEqual(
            rendre_cellule_outil(
                dict(base, ai_tools=["yourcut.x", "yourcut.y"])),
            "yourcut.x + yourcut.y")

    def test_fixture_synthetique_et_refus(self):
        lignes = [
            {"id": 1, "ai_tool": "yourcut.alpha"},
            {"id": 2, "ai_tool": "yourcut.beta + yourcut.gamma"},
            {"id": 3, "ai_tool": "yourcut.delta (propose)"},
        ]
        appel = appel_canonique("placeholder")

        def entree(row_id, raw, noms, categorie):
            appels = [dict(appel, name=n) for n in noms]
            return {"id": row_id, "ai_tool_raw": raw,
                    "ai_tool": noms[0], "ai_tools": noms,
                    "ai_tool_category": categorie,
                    "ai_tool_calls": appels, "alias_incomplet": None}

        golden = {"entries": [
            entree(2, lignes[1]["ai_tool"],
                   ["yourcut.beta", "yourcut.gamma"], "composite"),
            entree(3, lignes[2]["ai_tool"], ["yourcut.delta"],
                   "annotation"),
        ]}
        empreintes = (
            corpus_hash([(2, lignes[1]["ai_tool"]),
                         (3, lignes[2]["ai_tool"])]),
            corpus_hash([(l["id"], l["ai_tool"]) for l in lignes]),
        )
        resultat = simuler_migration(
            copy.deepcopy(lignes), golden=golden,
            empreintes_attendues=empreintes, total_attendu=3)
        self.assertEqual(resultat.comptes["lignes_canoniques"], 1)
        self.assertEqual(
            resultat.comptes["cellules_textuellement_modifiees"], 1)
        self.assertEqual(resultat.cellules_cibles_inchangees, [2])
        self.assertEqual(resultat.rollback(), lignes)

        lignes[0]["ai_tool"] = "yourcut.alpha_modifie"
        with self.assertRaises(MigrationRefusee) as ctx:
            simuler_migration(
                lignes, golden=golden,
                empreintes_attendues=empreintes, total_attendu=3)
        self.assertEqual(ctx.exception.code, "empreinte_corpus")


if __name__ == "__main__":
    unittest.main()
