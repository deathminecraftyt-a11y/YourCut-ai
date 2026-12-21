"""Tests du prototype résolution matrice v2.

Chaque règle v2 a son test : invariants bloquants fail-closed (toutes
lignes refusées, ui_only compris), cinq statuts classés, deprecie
refusé avec remplaçant, propose cité en avertissement puis expiré
bloquant, alias unique vers branche/canonique seulement, discriminants
v2 directs et fusionnés, scénarios 70/72/82/85 rapportés non gelés,
inconnus distincts normalisés avec occurrences.
"""
import copy
import itertools
import unittest

from yourcut.catalogue.resolution_matrice_v2 import (
    EXPECTED_COUNTERS_V2, FIXTURE_ALIASES_V2, FIXTURE_ROWS_V2,
    SCENARIOS_V2, TODAY, build_fixture_entries, build_fixture_rapport_v2,
    build_p0_entries_v2, resolve_ai_tool_v2, resolve_matrice_v2,
    scenario_report_v2,
)
from yourcut.catalogue.resolution_matrice_v2.fixtures import _entry


_DEFAUT = object()


def resoudre(rows, entries=_DEFAUT, aliases=FIXTURE_ALIASES_V2, **kw):
    return resolve_matrice_v2(
        rows, build_fixture_entries() if entries is _DEFAUT else entries,
        alias_entries=aliases, aujourd_hui=TODAY, **kw)


class TestFixtures(unittest.TestCase):
    def test_fixtures_verdicts_et_compteurs(self):
        rapport = build_fixture_rapport_v2()
        self.assertEqual(rapport.erreurs_globales, ())
        for ligne, (_, categorie, statut, code) in zip(
                rapport.lignes, FIXTURE_ROWS_V2):
            self.assertEqual(ligne.categorie, categorie, ligne)
            self.assertEqual(ligne.statut, statut, ligne)
            if code is None:
                self.assertTrue(ligne.ok, ligne)
            else:
                self.assertIn(code, ligne.codes, ligne)
                self.assertEqual(ligne.arguments, {}, ligne)
        compteurs = rapport.compteurs.vers_dict()
        for cle, attendu in EXPECTED_COUNTERS_V2.items():
            self.assertEqual(compteurs[cle], attendu, cle)
        self.assertEqual(sum(compteurs["par_categorie"].values()), 20)
        self.assertFalse(rapport.ok)  # 9 refus : fail-closed

    def test_registre_fixture_comptages(self):
        rapport = build_fixture_rapport_v2()
        self.assertEqual(rapport.registre_counts, {
            "branche": 3, "canonique_maturite": 1, "canonique_v2": 5,
            "deprecie": 1, "propose_hors_v2": 1})
        self.assertEqual(rapport.v2_count, 8)       # 3 branche + 5 cv2
        self.assertEqual(rapport.plafond_count, 10)  # + maturite + deprecie reg
        # MCP : branche + deprecie registered, jamais alias/canonique/propose
        self.assertEqual(rapport.mcp_names, (
            "job_list", "old_qa_check", "qa_report", "render_create"))

    def test_p0_soixante_noms_en_entrees_v2(self):
        rapport = resolve_matrice_v2(
            [{"id": 1, "ai_tool": "ui_only"}], build_p0_entries_v2(),
            alias_entries=(), aujourd_hui=TODAY)
        self.assertTrue(rapport.ok, rapport.erreurs_globales)
        self.assertEqual(rapport.registre_counts["branche"], 38)
        self.assertEqual(rapport.registre_counts["canonique_v2"], 22)
        self.assertEqual((rapport.v2_count, rapport.plafond_count), (60, 60))
        self.assertEqual(len(rapport.mcp_names), 38)
        marges = {s: r["headroom"]
                  for s, r in rapport.scenario_report.items()}
        self.assertEqual(marges, {70: 10, 72: 12, 82: 22, 85: 25})


class TestStatuts(unittest.TestCase):
    def test_cinq_statuts(self):
        cas = [("render_create", "registre", "branche"),
               ("qa_check", "registre", "canonique_v2"),
               ("system_capability_list", "registre", "canonique_maturite"),
               ("lut_remove", "registre", "propose_hors_v2"),
               ("old_qa_check", "refuse", "deprecie")]
        for nom, categorie, statut in cas:
            ligne = resoudre([nom]).lignes[0]
            self.assertEqual((ligne.categorie, ligne.statut),
                             (categorie, statut), nom)

    def test_deprecie_registered_refuse_avec_remplacant(self):
        ligne = resoudre(["old_qa_check"]).lignes[0]
        self.assertIn("deprecated_tool", ligne.codes)
        self.assertIn("qa_check", ligne.erreurs[0].suggestion)
        # Exposé au MCP (registered) mais non citable : distinction tenue.
        self.assertIn("old_qa_check", resoudre(["ui_only"]).mcp_names)

    def test_propose_cite_avertissement_pas_branche(self):
        ligne = resoudre(["lut_remove"]).lignes[0]
        self.assertTrue(ligne.ok)
        self.assertIn("propose_hors_v2_cite",
                      [a.code for a in ligne.avertissements])
        self.assertNotIn("lut_remove", resoudre(["ui_only"]).mcp_names)

    def test_propose_expire_bloque_tout_ui_only_compris(self):
        entries = build_fixture_entries()
        for e in entries:
            if e["name"] == "lut_remove":
                e["echeance_revue"] = "2026-12-20"
        rapport = resoudre(["render_create", "ui_only", "inconnu_check"],
                           entries=entries)
        self.assertIn("propose_expired",
                      [e.code for e in rapport.erreurs_globales])
        self.assertEqual(rapport.compteurs.par_categorie["refuse"], 3)
        self.assertTrue(all("registry_invalid" in l.codes
                            for l in rapport.lignes))
        self.assertEqual(rapport.compteurs.inconnus_distincts, 0)


class TestFailClosedRegistre(unittest.TestCase):
    def test_registre_vide_ou_illisible(self):
        for entries in ([], None, "registre", 42, ["qa_check"]):
            rapport = resoudre(["ui_only", "qa_check"], entries=entries)
            self.assertFalse(rapport.ok, entries)
            self.assertEqual(
                rapport.compteurs.par_categorie["refuse"], 2, entries)
            self.assertTrue(all("registry_invalid" in l.codes
                                for l in rapport.lignes), entries)

    def test_invariant_incoherent_bloque(self):
        entries = build_fixture_entries()
        entries[3]["registered"] = True   # canonique_v2 + registered
        rapport = resoudre(["render_create"], entries=entries)
        self.assertIn("invariant_registered",
                      [e.code for e in rapport.erreurs_globales])
        self.assertEqual(rapport.lignes[0].categorie, "refuse")

    def test_statut_inconnu_alias_ui_only_en_entree_bloque(self):
        for statut in ("alias", "ui_only", "canonique", "invente"):
            entries = build_fixture_entries()
            entries[3]["status"] = statut
            rapport = resoudre(["ui_only"], entries=entries)
            self.assertIn("unknown_status",
                          [e.code for e in rapport.erreurs_globales], statut)
            self.assertEqual(rapport.lignes[0].categorie, "refuse", statut)

    def test_sans_aujourd_hui_propose_bloque(self):
        rapport = resolve_matrice_v2(
            ["ui_only"], build_fixture_entries(),
            alias_entries=FIXTURE_ALIASES_V2)  # aujourd_hui absent
        self.assertIn("expiration_unverifiable",
                      [e.code for e in rapport.erreurs_globales])
        self.assertEqual(rapport.lignes[0].categorie, "refuse")


class TestAliasV2(unittest.TestCase):
    def test_alias_resolu_imposes_fusionnes_statut_cible(self):
        ligne = resoudre([{"id": 1, "ai_tool": "qc_montage",
                           "ai_tool_arguments": {"phase": "pre_export"}}]
                         ).lignes[0]
        self.assertEqual((ligne.categorie, ligne.canonique, ligne.statut),
                         ("alias", "qa_check", "canonique_v2"))
        self.assertEqual(ligne.arguments,
                         {"kind": "edit", "phase": "pre_export"})
        self.assertEqual(ligne.arguments_imposes, {"kind": "edit"})

    def test_alias_conflit_et_incomplet(self):
        ligne = resoudre([{"id": 1, "ai_tool": "qc_montage",
                           "ai_tool_arguments": {"kind": "audio",
                                                 "phase": "pre_export"}}]
                         ).lignes[0]
        self.assertIn("forced_argument_conflict", ligne.codes)
        self.assertEqual(ligne.arguments, {})
        ligne = resoudre(["qc_montage"]).lignes[0]
        self.assertIn("alias_incomplet", ligne.codes)

    def test_alias_vers_propose_ou_deprecie_bloque_registre(self):
        for cible in ("lut_remove", "old_qa_check"):
            rapport = resoudre(
                ["ui_only"],
                aliases=[{"alias": "ancien_nom_check", "target": cible}])
            self.assertIn("alias_target_unknown",
                          [e.code for e in rapport.erreurs_globales], cible)
            self.assertEqual(rapport.lignes[0].categorie, "refuse", cible)

    def test_alias_ombre_bloque(self):
        rapport = resoudre(
            ["qa_check"],
            aliases=[{"alias": "qa_check", "target": "render_create"}])
        self.assertIn("alias_shadow",
                      [e.code for e in rapport.erreurs_globales])
        self.assertEqual(rapport.lignes[0].categorie, "refuse")

    def test_alias_discriminant_v2_sur_fusion(self):
        # asset_import sans kind imposé : la table v1 ne le voit pas,
        # le discriminant v2 refuse l'alias fusionné.
        aliases = [{"alias": "import_fichier", "target": "asset_import"}]
        ligne = resoudre(["import_fichier"], aliases=aliases).lignes[0]
        self.assertIn("missing_discriminant", ligne.codes)
        aliases = [{"alias": "import_lut", "target": "asset_import",
                    "arguments": {"kind": "lut"}}]
        ligne = resoudre(["import_lut"], aliases=aliases).lignes[0]
        self.assertTrue(ligne.ok, ligne)
        self.assertEqual(ligne.arguments, {"kind": "lut"})
        aliases = [{"alias": "import_exe", "target": "asset_import",
                    "arguments": {"kind": "executable"}}]
        ligne = resoudre(["import_exe"], aliases=aliases).lignes[0]
        self.assertIn("invalid_discriminant", ligne.codes)


class TestDiscriminantsV2(unittest.TestCase):
    def test_appels_directs(self):
        cas = [
            ("asset_import", None, True),          # référence matrice
            ("asset_import", {}, "missing_discriminant"),
            ("asset_import", {"kind": "lut"}, True),
            ("asset_import", {"kind": "executable"}, "invalid_discriminant"),
            ("template_apply", {"template_kind": "title"}, True),
            ("template_apply", {"kind": "genre"}, "discriminant_renamed"),
            ("template_apply", {"template_kind": "genre"},
             "invalid_discriminant"),
            ("color_denoise_update", {}, "missing_discriminant"),
            ("color_denoise_update", {"kind": "chroma"}, True),
            ("color_denoise_update", {"kind": "audio"},
             "invalid_discriminant"),
            ("qa_check", {"kind": "edit"}, "missing_discriminant"),
        ]
        for nom, args, attendu in cas:
            ligne = resolve_ai_tool_v2(
                nom, build_fixture_entries(),
                alias_entries=FIXTURE_ALIASES_V2, arguments=args,
                aujourd_hui=TODAY)
            if attendu is True:
                self.assertTrue(ligne.ok, (nom, args, ligne))
            else:
                self.assertIn(attendu, ligne.codes, (nom, args, ligne))


class TestInconnusEtFormes(unittest.TestCase):
    def test_inconnus_distincts_normalises_avec_occurrences(self):
        rapport = resoudre([
            "yourcut.jobs_list", "jobs_list", "yourcut.export_mp4",
            "export_mp4", "render_create"])
        self.assertEqual(rapport.compteurs.inconnus,
                         {"export_mp4": 2, "jobs_list": 2})
        self.assertEqual(rapport.compteurs.inconnus_distincts, 2)
        self.assertEqual(
            rapport.compteurs.erreurs_par_code["unknown_tool"], 4)
        # Suggestion d'empreinte, jamais résolution automatique.
        ligne = rapport.lignes[0]
        self.assertEqual(ligne.categorie, "refuse")
        self.assertEqual(ligne.erreurs[0].suggestion, "job_list")

    def test_texte_libre_ui_only_deguise_double_prefixe(self):
        for valeur, code in [
                ("yourcut.a_check + yourcut.b_check", "free_text"),
                ("Yourcut.Render_Create", "free_text"),
                ("render_create ", "free_text"),
                ("yourcut.ui_only", "invalid_format"),
                ("UI_ONLY", "free_text"),
                ("yourcut.yourcut.render_create", "unknown_tool"),
                ("", "invalid_ai_tool"), (None, "invalid_ai_tool"),
                ({"name": "render_create"}, "invalid_ai_tool")]:
            ligne = resoudre([{"id": 1, "ai_tool": valeur}]).lignes[0]
            self.assertIn(code, ligne.codes, valeur)

    def test_ui_only_avec_arguments_refuse(self):
        ligne = resoudre([{"id": 1, "ai_tool": "ui_only",
                           "ai_tool_arguments": {"x": 1}}]).lignes[0]
        self.assertIn("invalid_arguments", ligne.codes)

    def test_formes_lignes_et_id_duplique(self):
        rapport = resoudre({1: "render_create", 2: "ui_only"})
        self.assertTrue(rapport.ok, rapport.resume())
        rapport = resoudre(iter([(1, "render_create"), (2, "ui_only")]))
        self.assertTrue(rapport.ok, rapport.resume())
        rapport = resoudre([{"id": 1, "ai_tool": "render_create"},
                            {"id": 1, "ai_tool": "ui_only"}])
        self.assertIn("duplicate_row_id", rapport.lignes[1].codes)
        self.assertEqual(rapport.compteurs.ids_doublons, 1)
        rapport = resoudre([{"id": [1], "ai_tool": "render_create"}])
        self.assertIn("invalid_row_id", rapport.lignes[0].codes)
        rapport = resoudre(None)
        self.assertFalse(rapport.ok)
        self.assertEqual(rapport.compteurs.total, 0)


class TestScenarios(unittest.TestCase):
    def test_quatre_scenarios_rapportes_aucun_gele(self):
        self.assertEqual(SCENARIOS_V2, (70, 72, 82, 85))
        rapport = scenario_report_v2(83)
        self.assertEqual(
            {s: (r["headroom"], r["within"], r["gele"])
             for s, r in rapport.items()},
            {70: (-13, False, False), 72: (-11, False, False),
             82: (-1, False, False), 85: (2, True, False)})
        for r in rapport.values():
            self.assertTrue(r["source"])

    def _entries_v2(self, n):
        # Noms distincts filtrés par empreinte + Jaro-Winkler même verbe,
        # comme le test registre v2 (71 entrées canonique_v2 valides).
        from yourcut.catalogue.registre_outils.validation import (
            fingerprint, jaro_winkler)
        words = ("alpha bravo charlie delta echo foxtrot golf hotel "
                 "india juliet kilo lima mike november oscar papa "
                 "quebec romeo sierra tango uniform victor whiskey "
                 "xray yankee zulu amber birch cedar dune ember flint "
                 "granite harbor ivory jasper kelp lagoon marble nectar "
                 "onyx pearl quartz ridge solar tundra umber velvet "
                 "willow xenon yellow zephyr").split()
        verbs = ["check", "list", "get", "create", "update", "probe",
                 "preview", "export"]
        names = []
        for i, (a, b) in enumerate(itertools.product(words, words)):
            if a == b:
                continue
            name = f"{a}_{b}_{verbs[i % len(verbs)]}"
            if all(fingerprint(name) != fingerprint(m) and not (
                    jaro_winkler(name, m) >= 0.90
                    and name.rsplit("_", 1)[1] == m.rsplit("_", 1)[1])
                    for m in names):
                names.append(name)
            if len(names) >= n:
                break
        self.assertEqual(len(names), n)
        return [_entry(name, "canonique_v2") for name in names]

    def test_scenario_explicite_contraignant_85_admis_non_gele(self):
        entries = self._entries_v2(71)
        rapport = resoudre(["ui_only"], entries=entries, aliases=())
        self.assertTrue(rapport.ok, rapport.erreurs_globales)
        self.assertEqual(rapport.v2_count, 71)
        for scenario, ok in [(70, False), (72, True), (82, True),
                             (85, True)]:
            rapport = resoudre(["ui_only"], entries=entries, aliases=(),
                               scenario=scenario)
            self.assertEqual(rapport.ok, ok, scenario)
            if not ok:
                self.assertIn("budget_scenario_exceeded",
                              [e.code for e in rapport.erreurs_globales])
                self.assertIn("registry_invalid",
                              rapport.lignes[0].codes)
        for scenario in (71, "72", True, 120, 72.0):
            rapport = resoudre(["ui_only"], entries=entries, aliases=(),
                               scenario=scenario)
            self.assertIn("unknown_scenario",
                          [e.code for e in rapport.erreurs_globales],
                          scenario)


class TestImmuabilite(unittest.TestCase):
    def test_aucune_mutation(self):
        rows = [{"id": 1, "ai_tool": "qc_montage",
                 "ai_tool_arguments": {"phase": "pre_export"}},
                {"id": 2, "ai_tool": "render_create"}]
        entries = build_fixture_entries()
        aliases = copy.deepcopy(FIXTURE_ALIASES_V2)
        avant = copy.deepcopy((rows, entries, aliases))
        rapport = resoudre(rows, entries=entries, aliases=aliases)
        self.assertTrue(rapport.ok, rapport.resume())
        self.assertEqual((rows, entries, list(aliases)),
                         (avant[0], avant[1], list(avant[2])))
        rapport.lignes[0].arguments["phase"] = "muté"
        self.assertEqual(rows[0]["ai_tool_arguments"]["phase"],
                         "pre_export")


if __name__ == "__main__":
    unittest.main()
