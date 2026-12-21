"""Tests du prototype cohérence scopes × tools/list (logique pure).

Fixture positive : 38 actuels simulés + 9 canoniques futurs non
branchés + 9 alias du plan-gel. Le reste est négatif : chaque variante
refusée mute une copie de la fixture et exige le code d'erreur attendu.
"""
import copy
import unittest
from dataclasses import replace
from pathlib import Path

from yourcut.catalogue.scopes_toolslist_sim import (
    PLAN_GEL_ALIASES, SCOPE_ENHANCED_FORBIDDEN, SCOPE_FULL, SCOPE_READ,
    SCOPE_WRITE, ToolDecl, simulated_current_38, validate_coherence,
)


def run(fixture, **overrides):
    kwargs = dict(
        decls=fixture.decls,
        scope_table=fixture.scope_table,
        tools_list=fixture.tools_list,
        aliases=fixture.aliases,
        declared_scopes=fixture.declared_scopes,
    )
    kwargs.update(overrides)
    return validate_coherence(**kwargs)


def codes(report):
    return [error.split(":", 1)[0] for error in report.errors]


class Fixture38Test(unittest.TestCase):
    def setUp(self):
        self.fixture = simulated_current_38()

    def test_38_simules_coherents_compteur(self):
        report = run(self.fixture)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.errors, ())
        self.assertEqual(report.listed_count, 38)
        self.assertEqual(report.unique_count, 38)
        self.assertEqual(report.ceiling, 120)
        self.assertEqual(report.remaining, 82)
        self.assertEqual(report.over_by, 0)
        self.assertEqual(report.read_count, 19)
        self.assertEqual(report.write_count, 19)
        self.assertEqual(
            report.scope_coverage, {SCOPE_READ: 19, SCOPE_WRITE: 19}
        )
        self.assertEqual(report.wired_unlisted_count, 0)

    def test_38_sous_chaque_palier_conditionnel(self):
        # Paliers 50/72/85 du plan-gel : non tranchés, testés comme
        # plafonds injectés, jamais comme promesses.
        for palier in (50, 72, 85):
            report = run(self.fixture, ceiling=palier)
            self.assertTrue(report.ok, (palier, report.errors))
            self.assertEqual(report.remaining, palier - 38)

    def test_alias_et_futurs_absents_de_la_liste(self):
        listed = set(self.fixture.tools_list)
        for alias, target in PLAN_GEL_ALIASES.items():
            self.assertNotIn(alias, listed)
            self.assertNotIn(f"yourcut.{alias}", listed)
            self.assertNotIn(f"yourcut.{target}", listed)
            self.assertNotIn(f"yourcut.{target}", self.fixture.scope_table)
        # publish_metric_get singulier : le pluriel est l'alias refusé.
        self.assertEqual(
            PLAN_GEL_ALIASES["publish_metrics_get"], "publish_metric_get"
        )


class RefusalsTest(unittest.TestCase):
    def setUp(self):
        self.fixture = simulated_current_38()
        self.decls = list(self.fixture.decls)
        self.scopes = dict(self.fixture.scope_table)
        self.listed = list(self.fixture.tools_list)
        self.aliases = dict(self.fixture.aliases)

    def check(self, expected_code, **overrides):
        report = run(self.fixture, **overrides)
        self.assertFalse(report.ok, f"{expected_code} non refusé")
        self.assertIn(expected_code, codes(report), report.errors)
        return report

    # -- tout outil listé a un scope / tout scope couvre >= 1 outil --
    def test_liste_sans_scope_refuse(self):
        del self.scopes[self.listed[0]]
        self.check("listed_without_scope", scope_table=self.scopes)

    def test_scope_orphelin_refuse(self):
        # Plus aucune lecture listée/scoppée : le scope read déclaré
        # ne couvre plus rien.
        reads = [n for n, s in self.scopes.items() if s == SCOPE_READ]
        for name in reads:
            del self.scopes[name]
        listed = [n for n in self.listed if n not in reads]
        self.check(
            "orphan_scope", scope_table=self.scopes, tools_list=listed
        )

    def test_scope_non_declare_refuse(self):
        self.check(
            "undeclared_scope", declared_scopes=(SCOPE_READ,)
        )

    def test_scope_sur_outil_non_liste_refuse(self):
        # Canonique futur non branché doté d'un scope : promesse fantôme.
        self.scopes["yourcut.template_list"] = SCOPE_READ
        self.check("scoped_but_unlisted", scope_table=self.scopes)

    def test_scope_sur_inconnu_refuse(self):
        self.scopes["yourcut.ghost_get"] = SCOPE_READ
        self.check("scoped_unknown_tool", scope_table=self.scopes)

    # -- lecture != écriture --
    def test_lecture_avec_scope_write_refuse(self):
        self.scopes[self.listed[0]] = SCOPE_WRITE
        self.check("effect_scope_mismatch", scope_table=self.scopes)

    def test_ecriture_avec_scope_read_refuse(self):
        write_name = next(
            n for n, s in self.scopes.items() if s == SCOPE_WRITE
        )
        self.scopes[write_name] = SCOPE_READ
        self.check("effect_scope_mismatch", scope_table=self.scopes)

    def test_lecture_avec_approbation_refuse(self):
        self.decls[0] = replace(self.decls[0], approval="plan")
        self.check("read_with_approval", decls=self.decls)

    def test_ecriture_sans_approbation_refuse(self):
        index = next(
            i for i, d in enumerate(self.decls) if d.effect == "write"
        )
        self.decls[index] = replace(self.decls[index], approval="none")
        self.check("write_without_approval", decls=self.decls)

    # -- enhanced jamais implicite, jamais un scope --
    def test_enhanced_implicite_refuse(self):
        index = next(
            i for i, d in enumerate(self.decls) if d.approval == "enhanced"
        )
        self.decls[index] = replace(
            self.decls[index], approval_explicit=False
        )
        self.check("enhanced_implicit", decls=self.decls)

    def test_enhanced_comme_scope_requis_refuse(self):
        self.scopes[self.listed[-1]] = SCOPE_ENHANCED_FORBIDDEN
        self.check("enhanced_is_not_a_scope", scope_table=self.scopes)

    def test_enhanced_comme_scope_declare_refuse(self):
        self.check(
            "enhanced_is_not_a_scope",
            declared_scopes=(SCOPE_READ, SCOPE_WRITE,
                             SCOPE_ENHANCED_FORBIDDEN),
        )

    def test_full_jamais_scope_requis(self):
        self.scopes[self.listed[-1]] = SCOPE_FULL
        self.check("full_scope_required", scope_table=self.scopes)

    # -- alias jamais exposé --
    def test_alias_prefixe_expose_refuse(self):
        self.check(
            "alias_exposed",
            tools_list=self.listed + ["yourcut.publish_metrics_get"],
        )

    def test_alias_nu_expose_refuse(self):
        self.check(
            "alias_exposed", tools_list=self.listed + ["scope_read"]
        )

    def test_alias_avec_scope_refuse(self):
        self.scopes["yourcut.template_catalog"] = SCOPE_READ
        self.check("alias_scoped", scope_table=self.scopes)

    def test_alias_ombre_refuse(self):
        self.decls.append(ToolDecl("yourcut.scope_read", "read", False))
        self.check("alias_shadow", decls=self.decls)

    def test_alias_chaine_et_cible_inconnue_refuses(self):
        self.aliases["ancien"] = "scope_read"  # cible = autre alias
        self.check("alias_chain", aliases=self.aliases)
        aliases = dict(self.fixture.aliases)
        aliases["fantome"] = "outil_inexistant"
        self.check("alias_target_unknown", aliases=aliases)

    # -- inconnu / non branché absent de la liste --
    def test_inconnu_liste_refuse(self):
        self.check(
            "unknown_tool_listed",
            tools_list=self.listed + ["yourcut.ghost_get"],
        )

    def test_non_branche_liste_refuse(self):
        # publish_metric_get déclaré mais non branché : le lister
        # promettrait un outil qui n'existe pas encore côté serveur.
        self.scopes["yourcut.publish_metric_get"] = SCOPE_READ
        self.check(
            "unwired_tool_listed",
            scope_table=self.scopes,
            tools_list=self.listed + ["yourcut.publish_metric_get"],
        )

    # -- plafond et compteur --
    def test_plafond_depasse_refuse_avec_compteur(self):
        report = self.check("ceiling_exceeded", ceiling=37)
        self.assertEqual(report.unique_count, 38)
        self.assertEqual(report.ceiling, 37)
        self.assertEqual(report.over_by, 1)
        self.assertEqual(report.remaining, -1)

    def test_plafond_exact_accepte(self):
        report = run(self.fixture, ceiling=38)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.remaining, 0)

    def test_plafond_invalide_refuse(self):
        for bad in (0, -1, True, "72", None):
            report = run(self.fixture, ceiling=bad)
            self.assertFalse(report.ok, bad)
            self.assertIn("invalid_ceiling", codes(report))

    def test_doublon_liste_refuse_compteur_unique(self):
        report = self.check(
            "duplicate_listed",
            tools_list=self.listed + [self.listed[0]],
        )
        self.assertEqual(report.listed_count, 39)
        self.assertEqual(report.unique_count, 38)

    # -- formes invalides, fail-closed sans exception --
    def test_formes_invalides_refusees(self):
        self.check(
            "invalid_listed_name",
            tools_list=self.listed + ["YourCut.Tool"],
        )
        self.check(
            "invalid_listed_name_type", tools_list=self.listed + [42]
        )
        self.check("empty_tools_list", tools_list=[])
        self.check(
            "unknown_required_scope",
            scope_table={**self.scopes, self.listed[0]: "quantum:other:read"},
        )

    def test_aucune_mutation_des_entrees(self):
        decls = copy.deepcopy(self.decls)
        scopes = dict(self.scopes)
        listed = list(self.listed)
        aliases = dict(self.aliases)
        validate_coherence(decls, scopes, listed, aliases)
        self.assertEqual(decls, self.decls)
        self.assertEqual(scopes, self.scopes)
        self.assertEqual(listed, self.listed)
        self.assertEqual(aliases, self.aliases)

    def test_branche_non_liste_sans_scope_compte_pas_refuse(self):
        # Déploiement par vagues : branché, pas encore exposé, sans
        # scope = compté, pas refusé (aucune promesse).
        self.decls.append(
            ToolDecl("yourcut.staged_get", "read", True, "none")
        )
        report = run(self.fixture, decls=self.decls)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.wired_unlisted_count, 1)


class IsolationTest(unittest.TestCase):
    def test_aucun_import_produit(self):
        package = Path(__file__).resolve().parents[1]
        for source in package.rglob("*.py"):
            if "tests" in source.parts:
                continue
            text = source.read_text(encoding="utf-8")
            self.assertNotIn("yourcut.mcp", text.replace(
                "``yourcut.mcp``", ""), source)
            self.assertNotIn("yourcut.core", text.replace(
                "``yourcut.core``", ""), source)
            self.assertNotIn("import yourcut", text, source)


if __name__ == "__main__":
    unittest.main()
