"""Tests du prototype de résolution ai_tool matrice (logique pure)."""
import copy
import unittest

from yourcut.catalogue.alias_outils.fixtures_p0 import (
    ALIAS_ENTRIES_P0, CANONICAL_FIXTURE_TOOLS, build_fixture_table,
)
from yourcut.catalogue.resolution_matrice.fixtures import (
    EXPECTED_COUNTERS, FIXTURE_ROWS, build_fixture_rapport,
)
from yourcut.catalogue.resolution_matrice.resolution import (
    resolve_ai_tool, resolve_matrice,
)

TABLE = build_fixture_table()


def resoudre(rows, **kw):
    kw.setdefault("alias_table", TABLE)
    return resolve_matrice(rows, **kw)


class TestFixtures(unittest.TestCase):
    def test_verdicts_et_compteurs(self):
        rapport = build_fixture_rapport()
        self.assertEqual(len(rapport.lignes), len(FIXTURE_ROWS))
        for ligne, (_, categorie, canonique, code) in zip(
                rapport.lignes, FIXTURE_ROWS):
            self.assertEqual(ligne.categorie, categorie, ligne.ai_tool)
            self.assertEqual(ligne.canonique, canonique, ligne.ai_tool)
            if code is None:
                self.assertTrue(ligne.ok, ligne.ai_tool)
                self.assertEqual(ligne.codes, ())
            else:
                self.assertIn(code, ligne.codes, ligne.ai_tool)
                self.assertEqual(ligne.arguments, {})  # refus inutilisable
        compteurs = rapport.compteurs
        self.assertEqual(compteurs.total, EXPECTED_COUNTERS["total"])
        self.assertEqual(compteurs.par_categorie,
                         EXPECTED_COUNTERS["par_categorie"])
        self.assertEqual(sum(compteurs.par_categorie.values()),
                         compteurs.total)
        self.assertFalse(rapport.ok)  # des refus existent : fail-closed
        self.assertEqual(rapport.erreurs_globales, ())

    def test_arguments_imposes_et_avertissements(self):
        rapport = build_fixture_rapport()
        par_id = {l.identifiant: l for l in rapport.lignes}
        self.assertEqual(par_id[4].arguments, {"container": "mp4"})
        self.assertEqual(par_id[4].arguments_imposes, {"container": "mp4"})
        self.assertEqual(par_id[5].arguments,
                         {"kind": "edit", "phase": "pre_export"})
        self.assertIn("alias_resolved",
                      [i.code for i in par_id[4].avertissements])
        self.assertIn("legacy_frozen",
                      [i.code for i in par_id[3].avertissements])
        self.assertEqual(rapport.compteurs.par_canonique["render_create"], 2)
        self.assertEqual(rapport.compteurs.alias_distincts, 3)
        self.assertEqual(rapport.compteurs.inconnus_distincts, 3)
        self.assertEqual(
            rapport.compteurs.erreurs_par_code["free_text"], 5)
        self.assertEqual(
            rapport.compteurs.erreurs_par_code["alias_incomplet"], 4)


class TestCategories(unittest.TestCase):
    def test_registre_identite_prefixe_et_nu(self):
        for valeur in ("yourcut.render_create", "render_create"):
            ligne = resolve_ai_tool(valeur, TABLE)
            self.assertEqual((ligne.categorie, ligne.canonique),
                             ("registre", "render_create"))

    def test_ui_only_exact_seul(self):
        self.assertEqual(resolve_ai_tool("ui_only", TABLE).categorie,
                         "ui_only")
        for valeur in ("yourcut.ui_only", "ui-only", "UI_ONLY", " ui_only"):
            ligne = resolve_ai_tool(valeur, TABLE)
            self.assertEqual(ligne.categorie, "refuse", valeur)

    def test_ui_only_avec_arguments_refuse(self):
        ligne = resolve_ai_tool("ui_only", TABLE, {"panel": "x"})
        self.assertIn("invalid_arguments", ligne.codes)

    def test_alias_conflit_argument_impose(self):
        ligne = resolve_ai_tool(
            "qc_montage", TABLE, {"kind": "loudness", "phase": "pre_export"})
        self.assertEqual(ligne.categorie, "refuse")
        self.assertIn("forced_argument_conflict", ligne.codes)
        self.assertEqual(ligne.arguments, {})

    def test_canonique_direct_arguments_juges(self):
        # Sans arguments : référence de matrice, pas un appel.
        self.assertTrue(resolve_ai_tool("qa_check", TABLE).ok)
        # Avec arguments : discriminants exigés (prototype registre).
        ligne = resolve_ai_tool("qa_check", TABLE, {"kind": "edit"})
        self.assertIn("missing_discriminant", ligne.codes)
        ligne = resolve_ai_tool("qa_check", TABLE,
                                {"kind": "edit", "phase": "jamais"})
        self.assertIn("invalid_discriminant", ligne.codes)
        self.assertTrue(resolve_ai_tool(
            "qa_check", TABLE, {"kind": "edit", "phase": "pre_export"}).ok)


class TestRefus(unittest.TestCase):
    def test_texte_libre(self):
        for valeur in ("render create", "yourcut.render_create (existant)",
                       "a/b", "x+y", "mode=plein", "réglages_get",
                       "yourcut.render_create ", " render_create",
                       "RENDER_CREATE", "render_create()"):
            ligne = resolve_ai_tool(valeur, TABLE)
            self.assertEqual(ligne.categorie, "refuse", valeur)
            self.assertIn("free_text", ligne.codes, valeur)

    def test_forme_illisible(self):
        for valeur in ("yourcut..render_create", ".render_create",
                       "render__create", "9lives_get", "render_create."):
            ligne = resolve_ai_tool(valeur, TABLE)
            self.assertEqual(ligne.categorie, "refuse", valeur)
            self.assertIn("invalid_format", ligne.codes, valeur)
        # Segment commençant par un chiffre (2d/3d réels de la matrice) :
        # forme admise, verdict = inconnu, pas forme illisible.
        ligne = resolve_ai_tool("yourcut.animation.2d", TABLE)
        self.assertIn("unknown_tool", ligne.codes)

    def test_inconnu_bien_forme_sans_creation(self):
        avant = TABLE.canonical_names
        ligne = resolve_ai_tool("yourcut.jobs_list", TABLE)
        self.assertIn("unknown_tool", ligne.codes)
        self.assertIn("plural_object", ligne.codes)  # diagnostic registre
        suggestions = [i.suggestion for i in ligne.erreurs]
        self.assertIn("job_list", suggestions)  # empreinte, non résolu
        self.assertEqual(ligne.categorie, "refuse")
        self.assertEqual(TABLE.canonical_names, avant)  # rien créé

    def test_valeur_deguisee_diagnostic(self):
        ligne = resolve_ai_tool("yourcut.export_mp4", TABLE)
        self.assertIn("unknown_tool", ligne.codes)
        self.assertIn("value_as_tool", ligne.codes)

    def test_double_prefixe_non_replie(self):
        ligne = resolve_ai_tool("yourcut.yourcut.render_create", TABLE)
        self.assertEqual(ligne.categorie, "refuse")
        self.assertIn("unknown_tool", ligne.codes)

    def test_valeurs_illisibles_sans_exception(self):
        for valeur in (None, 42, 3.5, True, ["render_create"],
                       {"name": "render_create"}, b"render_create"):
            ligne = resolve_ai_tool(valeur, TABLE)
            self.assertEqual(ligne.categorie, "refuse", repr(valeur))
            self.assertIn("invalid_ai_tool", ligne.codes)

    def test_arguments_illisibles(self):
        for arguments in ("phase=pre_export", [("phase", "pre_export")],
                          {1: "x"}, {"": "x"}):
            ligne = resolve_ai_tool("qc_montage", TABLE, arguments)
            self.assertIn("invalid_arguments", ligne.codes, repr(arguments))


class TestLignesEtCompteurs(unittest.TestCase):
    def test_formes_de_lignes(self):
        rapport = resoudre([
            "ui_only",
            (10, "yourcut.render_create"),
            {"id": 11, "ai_tool": "export.mp4", "status": "a_creer",
             "name": "Export MP4"},
            {"id": 12, "ai_tool": "qc_montage",
             "arguments": {"phase": "pre_export"}},
        ])
        self.assertTrue(rapport.ok)
        self.assertEqual(rapport.compteurs.par_categorie,
                         {"registre": 1, "alias": 2, "ui_only": 1,
                          "refuse": 0})
        self.assertEqual([l.identifiant for l in rapport.lignes],
                         [None, 10, 11, 12])

    def test_mapping_et_ligne_unique(self):
        rapport = resoudre({1: "ui_only", 2: {"ai_tool": "render_create"}})
        self.assertTrue(rapport.ok)
        self.assertEqual(rapport.compteurs.total, 2)
        rapport = resoudre({"id": 1, "ai_tool": "ui_only"})
        self.assertEqual(rapport.compteurs.total, 1)
        rapport = resoudre("ui_only")  # jamais itéré par caractère
        self.assertEqual(rapport.compteurs.total, 1)
        self.assertTrue(rapport.ok)

    def test_generateur_consomme_une_fois(self):
        rapport = resoudre(iter([{"id": 1, "ai_tool": "ui_only"}]))
        self.assertEqual(rapport.compteurs.total, 1)

    def test_id_duplique_refuse_sans_ecrasement(self):
        rapport = resoudre([
            {"id": 1, "ai_tool": "ui_only"},
            {"id": 1, "ai_tool": "render_create"},
            {"id": 2, "ai_tool": "ui_only"},
        ])
        self.assertFalse(rapport.ok)
        self.assertEqual(rapport.compteurs.total, 3)  # rien écrasé
        self.assertEqual(rapport.compteurs.ids_doublons, 1)
        self.assertIn("duplicate_row_id", rapport.lignes[1].codes)
        self.assertTrue(rapport.lignes[0].ok)

    def test_lignes_illisibles_sans_exception(self):
        rapport = resoudre([None, 42, {"id": 1}, {"id": [1],
                            "ai_tool": "ui_only"}])
        self.assertEqual(rapport.compteurs.par_categorie["refuse"], 4)
        self.assertIn("missing_ai_tool", rapport.lignes[2].codes)
        self.assertIn("invalid_row_id", rapport.lignes[3].codes)
        rapport = resoudre(None)
        self.assertFalse(rapport.ok)
        self.assertEqual(rapport.compteurs.total, 0)
        self.assertEqual(rapport.erreurs_globales[0].code, "invalid_rows")

    def test_arguments_divergents_refuses(self):
        rapport = resoudre([{"id": 1, "ai_tool": "qc_montage",
                             "ai_tool_arguments": {"phase": "pre_export"},
                             "arguments": {"phase": "pre_publish"}}])
        self.assertIn("invalid_arguments", rapport.lignes[0].codes)

    def test_compteurs_coherents(self):
        rapport = build_fixture_rapport()
        c = rapport.compteurs
        self.assertEqual(sum(c.par_categorie.values()), c.total)
        self.assertEqual(sum(c.par_canonique.values()),
                         c.par_categorie["registre"] + c.par_categorie["alias"])
        resume = rapport.resume()
        self.assertEqual(resume["compteurs"]["total"], c.total)
        self.assertFalse(resume["ok"])


class TestRegistreFourni(unittest.TestCase):
    def test_construction_depuis_noms_et_alias(self):
        rapport = resolve_matrice(
            [{"id": 1, "ai_tool": "export.mp4"}],
            canonical_names=CANONICAL_FIXTURE_TOOLS,
            alias_entries=ALIAS_ENTRIES_P0)
        self.assertTrue(rapport.ok)
        self.assertEqual(rapport.lignes[0].canonique, "render_create")

    def test_registre_non_conforme_refuse(self):
        # Présent au registre fourni mais pluriel : refus registre.
        rapport = resolve_matrice([{"id": 1, "ai_tool": "jobs_list"}],
                                  canonical_names=("jobs_list",))
        self.assertEqual(rapport.lignes[0].categorie, "refuse")
        self.assertIn("plural_object", rapport.lignes[0].codes)

    def test_table_incoherente_erreur_globale_lignes_saines_classees(self):
        rapport = resolve_matrice(
            [{"id": 1, "ai_tool": "render_create"},
             {"id": 2, "ai_tool": "fantome_get"}],
            canonical_names=("render_create",),
            alias_entries=({"alias": "fantome_get",
                            "target": "absent_get"},))
        self.assertFalse(rapport.ok)
        self.assertIn("alias_target_unknown",
                      [i.code for i in rapport.erreurs_globales])
        self.assertTrue(rapport.lignes[0].ok)          # saine classée
        self.assertEqual(rapport.lignes[1].categorie, "refuse")

    def test_table_et_registre_divergents(self):
        rapport = resoudre([{"id": 1, "ai_tool": "ui_only"}],
                           canonical_names=("render_create",))
        self.assertFalse(rapport.ok)
        self.assertIn("registry_mismatch",
                      [i.code for i in rapport.erreurs_globales])
        self.assertTrue(rapport.lignes[0].ok)

    def test_ombre_bloque_identite(self):
        rapport = resolve_matrice(
            [{"id": 1, "ai_tool": "render_create"}],
            canonical_names=("render_create", "qa_check"),
            alias_entries=({"alias": "render_create", "target": "qa_check"},))
        self.assertEqual(rapport.lignes[0].categorie, "refuse")
        self.assertIn("alias_shadow", rapport.lignes[0].codes)


class TestImmuabilite(unittest.TestCase):
    def test_aucune_mutation_entrees(self):
        rows = [{"id": 1, "ai_tool": "qc_montage",
                 "ai_tool_arguments": {"phase": "pre_export",
                                       "nested": {"a": [1]}}}]
        copie = copy.deepcopy(rows)
        rapport = resoudre(rows)
        self.assertEqual(rows, copie)
        rapport.lignes[0].arguments["nested"]["a"].append(2)
        self.assertEqual(rows, copie)  # copies profondes

    def test_critic_loop_sondes(self):
        # Chaîne d'alias profonde : refusée par la table, sans récursion.
        entries = [{"alias": f"alias_{i}", "target": f"alias_{i + 1}"}
                   for i in range(2000)]
        entries.append({"alias": "alias_2000", "target": "render_create"})
        rapport = resolve_matrice(
            [{"id": 1, "ai_tool": "alias_0"},
             {"id": 2, "ai_tool": "render_create"}],
            canonical_names=("render_create",), alias_entries=entries)
        self.assertEqual(rapport.lignes[0].categorie, "refuse")
        self.assertTrue(rapport.lignes[1].ok)
        # Très longue valeur texte libre : refus, pas d'explosion.
        ligne = resolve_ai_tool("x " * 10000, TABLE)
        self.assertIn("free_text", ligne.codes)
        # ai_tool dict façon spec.json imbriqué : refus, pas d'extraction
        # silencieuse du champ name.
        ligne = resolve_ai_tool({"name": "yourcut.render_create"}, TABLE)
        self.assertIn("invalid_ai_tool", ligne.codes)


if __name__ == "__main__":
    unittest.main()
