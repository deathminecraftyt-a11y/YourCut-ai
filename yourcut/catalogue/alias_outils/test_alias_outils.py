"""Tests unittest du prototype de table d'alias (plan §7, fixtures P0)."""
import copy
import unittest

from yourcut.catalogue.alias_outils import (
    ALIAS_CASES_P0, ALIAS_ENTRIES_P0, CANONICAL_FIXTURE_TOOLS, AliasEntry,
    AliasTable, build_alias_table, build_fixture_table, mcp_tool_names,
    normalize_alias_name, resolve_alias, validate_mcp_exposure,
)

CANON = ("render_create", "qa_check", "job_priority_set", "publish_list")


def table(entries, canonical=CANON, exposed=()):
    return AliasTable(entries, canonical, exposed)


class TestFixturesP0(unittest.TestCase):
    def test_table_p0_valide_deux_incomplets(self):
        t = build_fixture_table()
        self.assertTrue(t.ok, t.errors)
        self.assertEqual([w.alias for w in t.warnings],
                         ["render_estimate", "checklist"])
        self.assertTrue(all(w.code == "alias_incomplet"
                            for w in t.warnings))
        self.assertEqual(len(t.entries), len(ALIAS_ENTRIES_P0))

    def test_cas_p0(self):
        t = build_fixture_table()
        for alias, args, code, canonical, merged in ALIAS_CASES_P0:
            r = t.resolve(alias, args)
            if code is None:
                self.assertTrue(r.ok, (alias, r.errors))
                self.assertTrue(r.is_alias, alias)
                self.assertEqual(r.canonical_name, canonical, alias)
                self.assertEqual(r.arguments, merged, alias)
                self.assertIn("alias_resolved",
                              [w.code for w in r.warnings], alias)
            else:
                self.assertFalse(r.ok, alias)
                self.assertIn(code, r.codes, alias)
                self.assertEqual(r.canonical_name, canonical, alias)
                self.assertEqual(r.arguments, {}, alias)

    def test_cibles_p0_toutes_canoniques(self):
        for entry in build_fixture_table().entries:
            if entry.target is not None:
                self.assertIn(entry.target, CANONICAL_FIXTURE_TOOLS,
                              entry.alias)

    def test_alias_p0_jamais_exposes_mcp(self):
        t = build_fixture_table()
        exposed = mcp_tool_names(t)
        self.assertEqual(set(exposed), set(CANONICAL_FIXTURE_TOOLS))
        self.assertTrue(t.alias_names.isdisjoint(exposed))
        r = validate_mcp_exposure(exposed, t)
        self.assertTrue(r.ok, r.errors)


class TestResolution(unittest.TestCase):
    def test_exemple_plan_section7(self):
        t = table([{"alias": "export.mp4", "target": "render_create",
                    "arguments": {"container": "mp4"}}])
        r = resolve_alias(t, "yourcut.export.mp4", {"project_id": "p1"})
        self.assertTrue(r.ok, r.errors)
        self.assertEqual((r.alias, r.canonical_name),
                         ("export.mp4", "render_create"))
        self.assertEqual(r.arguments,
                         {"project_id": "p1", "container": "mp4"})
        self.assertEqual(r.forced_arguments, {"container": "mp4"})

    def test_canonique_identite_et_prefixe_casse(self):
        t = build_fixture_table()
        for name in ("render_create", "yourcut.render_create",
                     "YourCut.Render_Create"):
            r = t.resolve(name, {"project_id": "p1"})
            self.assertTrue(r.ok, (name, r.errors))
            self.assertFalse(r.is_alias, name)
            self.assertEqual(r.arguments, {"project_id": "p1"}, name)

    def test_conflit_argument_impose_refuse_meme_valeur_ok(self):
        t = table([("export.mp4", "render_create", {"container": "mp4"})])
        r = t.resolve("export.mp4", {"container": "mov"})
        self.assertFalse(r.ok)
        self.assertIn("forced_argument_conflict", r.codes)
        self.assertEqual(r.arguments, {})
        r = t.resolve("export.mp4", {"container": "mp4"})
        self.assertTrue(r.ok, r.errors)

    def test_discriminant_invalide_et_absent(self):
        t = table([{"alias": "qc_montage", "target": "qa_check",
                    "arguments": {"kind": "edit"}}])
        self.assertIn("alias_incomplet", t.resolve("qc_montage").codes)
        self.assertIn("alias_incomplet",
                      t.resolve("qc_montage", {"phase": ""}).codes)
        r = t.resolve("qc_montage", {"phase": "pendant"})
        self.assertIn("invalid_discriminant", r.codes)
        # kind imposé par l'alias : l'appel ne peut pas le détourner.
        r = t.resolve("qc_montage",
                      {"phase": "pre_export", "kind": "loudness"})
        self.assertIn("forced_argument_conflict", r.codes)

    def test_inconnu_jamais_outil_nouveau(self):
        t = build_fixture_table()
        before = t.canonical_names
        for name in ("outil_invente_create", "publish.youtube", "ui_only",
                     "", None, 42):
            r = t.resolve(name, {})
            self.assertFalse(r.ok, name)
            self.assertIn("unknown_tool", r.codes, name)
        self.assertEqual(t.canonical_names, before)
        self.assertNotIn("outil_invente_create", mcp_tool_names(t))

    def test_arguments_appel_illisibles(self):
        t = build_fixture_table()
        for args in ("container=mp4", [("a", 1)], {1: "x"}, {"": 1}):
            r = t.resolve("export.mp4", args)
            self.assertFalse(r.ok, args)
            self.assertIn("invalid_arguments", r.codes, args)

    def test_incomplet_bloque_meme_si_appel_precise(self):
        t = build_fixture_table()
        r = t.resolve("checklist", {"phase": "pre_export"})
        self.assertFalse(r.ok)
        self.assertIn("alias_incomplet", r.codes)

    def test_aucune_mutation_entrees_ni_sorties(self):
        forced = {"tags": ["a"]}
        caller = {"meta": {"x": 1}}
        snapshot = (copy.deepcopy(forced), copy.deepcopy(caller))
        t = table([{"alias": "ancien_export", "target": "render_create",
                    "arguments": forced}])
        r = t.resolve("ancien_export", caller)
        self.assertTrue(r.ok, r.errors)
        r.arguments["tags"].append("b")
        r.arguments["meta"]["x"] = 2
        self.assertEqual((forced, caller), snapshot)
        r2 = t.resolve("ancien_export", caller)
        self.assertEqual(r2.arguments["tags"], ["a"])


class TestRefusTable(unittest.TestCase):
    def test_ombre_alias_egal_canonique(self):
        t = table([{"alias": "render_create", "target": "qa_check",
                    "arguments": {"kind": "edit", "phase": "pre_export"}}])
        self.assertFalse(t.ok)
        self.assertIn("alias_shadow", t.codes)
        # Ni comme alias ni comme canonique : résolution refusée.
        self.assertIn("alias_shadow", t.resolve("render_create").codes)

    def test_alias_expose_mcp_refuse(self):
        entries = [{"alias": "export.mp4", "target": "render_create",
                    "arguments": {"container": "mp4"}}]
        t = table(entries, exposed=("render_create", "export.mp4"))
        self.assertFalse(t.ok)
        self.assertIn("alias_exposed_mcp", t.codes)
        self.assertIn("alias_exposed_mcp", t.resolve("export.mp4").codes)
        # Contrôle a posteriori, même refus ; canonique seul = ok.
        clean = table(entries)
        self.assertIn("alias_exposed_mcp",
                      validate_mcp_exposure(["yourcut.export.mp4"],
                                            clean).codes)
        self.assertTrue(validate_mcp_exposure(["render_create"],
                                              clean).ok)
        self.assertEqual(mcp_tool_names(clean), tuple(sorted(CANON)))

    def test_exposition_non_canonique_et_doublon(self):
        t = table([])
        r = validate_mcp_exposure(
            ["render_create", "yourcut.render_create", "outil_nouveau"],
            t)
        self.assertFalse(r.ok)
        self.assertIn("duplicate_mcp_tool", r.codes)
        self.assertIn("mcp_tool_not_canonical", r.codes)
        self.assertEqual(r.exposed, ("render_create",))

    def test_cycle_deux_trois_et_boucle(self):
        t = table([("alias_a", "alias_b"), ("alias_b", "alias_a"),
                   ("alias_c", "alias_d"), ("alias_d", "alias_e"),
                   ("alias_e", "alias_c"), ("alias_f", "alias_f"),
                   ("export.mp4", "render_create", {"container": "mp4"})])
        self.assertFalse(t.ok)
        cycle = {i.alias for i in t.errors if i.code == "alias_cycle"}
        self.assertEqual(cycle, {"alias_a", "alias_b", "alias_c",
                                 "alias_d", "alias_e", "alias_f"})
        for alias in cycle:
            self.assertIn("alias_cycle", t.resolve(alias).codes, alias)
        # Une ligne saine de la même table reste résoluble.
        self.assertTrue(t.resolve("export.mp4").ok)

    def test_chaine_alias_vers_alias_refusee(self):
        t = table([("ancien_export", "export.mp4"),
                   ("export.mp4", "render_create", {"container": "mp4"})])
        self.assertIn("alias_target_is_alias", t.codes)
        self.assertIn("alias_target_is_alias",
                      t.resolve("ancien_export").codes)
        self.assertTrue(t.resolve("export.mp4").ok)

    def test_cible_inconnue_jamais_creee(self):
        t = table([("ancien_export", "export_nouveau_create")])
        self.assertIn("alias_target_unknown", t.codes)
        self.assertIn("alias_target_unknown",
                      t.resolve("ancien_export").codes)
        self.assertNotIn("export_nouveau_create", t.canonical_names)
        self.assertNotIn("export_nouveau_create", mcp_tool_names(t))

    def test_doublon_normalise(self):
        t = table([("export.mp4", "render_create"),
                   ("YourCut.Export.MP4", "render_create")])
        self.assertIn("duplicate_alias", t.codes)
        self.assertIn("duplicate_alias", t.resolve("export.mp4").codes)

    def test_noms_et_lignes_illisibles_sans_exception(self):
        t = table([
            {"alias": "export mp4", "target": "render_create"},
            {"alias": "publish/youtube", "target": "render_create"},
            {"alias": "ui_only", "target": "render_create"},
            {"alias": "ancien", "target": "render_create",
             "arguments": "container=mp4"},
            {"alias": "ancien2", "target": "render_create",
             "arguments": {"Container": "mp4"}},
            {"target": "render_create"},
            42, None, ("seul",),
        ], canonical=CANON + ("collab.comment_create", 42))
        self.assertFalse(t.ok)
        for code in ("invalid_alias_name", "reserved_alias_name",
                     "invalid_forced_arguments", "invalid_alias_entry",
                     "invalid_canonical_name"):
            self.assertIn(code, t.codes, code)

    def test_formes_entree_equivalentes(self):
        forms = (
            [{"alias": "export.mp4", "target": "render_create",
              "arguments": {"container": "mp4"}}],
            {"export.mp4": {"target": "render_create",
                            "arguments": {"container": "mp4"}}},
            {"export.mp4": ("render_create", {"container": "mp4"})},
            [("export.mp4", "render_create", {"container": "mp4"})],
            ("export.mp4", "render_create", {"container": "mp4"}),
            {"alias": "export.mp4", "target": "render_create",
             "arguments": {"container": "mp4"}},
            [AliasEntry("export.mp4", "render_create",
                        (("container", "mp4"),))],
        )
        for form in forms:
            t = build_alias_table(form, CANON)
            self.assertTrue(t.ok, (form, t.errors))
            r = t.resolve("export.mp4")
            self.assertTrue(r.ok, (form, r.errors))
            self.assertEqual(r.arguments, {"container": "mp4"}, form)
        t = build_alias_table({"jobs_set_priority": "job_priority_set"},
                              CANON)
        self.assertTrue(t.resolve("jobs_set_priority").ok)

    def test_critic_loop_sondes(self):
        # Chaîne de 3 000 alias : pas de RecursionError, refus en chaîne.
        n = 3000
        entries = [(f"alias_{i}", f"alias_{i + 1}") for i in range(n)]
        entries.append((f"alias_{n}", "render_create"))
        t = table(entries)
        self.assertFalse(t.ok)
        self.assertIn("alias_target_is_alias", t.codes)
        # Clé typo : les arguments imposés ne disparaissent pas en silence.
        t = table([{"alias": "export.mp4", "target": "render_create",
                    "argumets": {"container": "mp4"}}])
        self.assertIn("invalid_alias_entry", t.codes)
        # Argument imposé déclaré deux fois avec des valeurs différentes.
        t = table([AliasEntry("export.mp4", "render_create",
                              (("container", "mp4"), ("container", "mov")))])
        self.assertIn("invalid_forced_arguments", t.codes)
        # Cible non-chaîne, même avec un motif d'incomplétude.
        t = table([{"alias": "ancien", "target": 42,
                    "incomplete_reason": "à préciser"}])
        self.assertIn("invalid_alias_entry", t.codes)

    def test_normalisation_alias(self):
        self.assertEqual(normalize_alias_name(" YourCut.Export.MP4 "),
                         "export.mp4")
        self.assertEqual(normalize_alias_name("checklist"), "checklist")
        self.assertEqual(normalize_alias_name(None), "")


if __name__ == "__main__":
    unittest.main()
