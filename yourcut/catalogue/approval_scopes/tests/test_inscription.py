"""Matrice de tests du prototype inscription scopes (dry-run, non câblé)."""
import pathlib
import unittest

from yourcut.catalogue.approval_policy.policy import POLICIES
from yourcut.catalogue.approval_scopes.inscription import (
    INSCRIPTIONS, SCOPE_FULL, SCOPE_READ, SCOPE_WRITE,
    InscriptionRefusal, authorize_dry_run, dry_run_inscribe,
    inscription_for, matrix, validate_inscriptions,
)

READ_NONE = {
    "publish_list", "qa_file_check", "template_list",
    "automation_rule_list", "automation_rule_check",
    "project_archive_list",
}
WRITE_DYNAMIC = {
    "publish_create", "publish_update", "thumbnail_generate",
    "publish_metadata_generate", "job_priority_set", "template_apply",
    "automation_rule_create", "project_archive_create",
}
WRITE_ENHANCED = {"publish_cancel", "project_archive_restore"}


class TestMatrix(unittest.TestCase):
    def test_exactly_the_16_policy_names(self):
        # Recoupement test-seul avec le registre approval_policy :
        # ni outil policy sans inscription, ni inscription orpheline.
        self.assertEqual(set(INSCRIPTIONS), set(POLICIES))
        self.assertEqual(len(INSCRIPTIONS), 16)
        validate_inscriptions(POLICIES.keys())

    def test_classification_counts(self):
        self.assertEqual(READ_NONE | WRITE_DYNAMIC | WRITE_ENHANCED,
                         set(INSCRIPTIONS))
        for name in READ_NONE:
            row = inscription_for(name)
            self.assertEqual((row.required_scope, row.approval_min,
                              row.approval_max),
                             (SCOPE_READ, "none", "none"), name)
        for name in WRITE_DYNAMIC:
            row = inscription_for(name)
            self.assertEqual((row.required_scope, row.approval_min,
                              row.approval_max, row.dynamic,
                              row.static_approval),
                             (SCOPE_WRITE, "plan", "enhanced", True,
                              "enhanced"), name)
        for name in WRITE_ENHANCED:
            row = inscription_for(name)
            self.assertEqual((row.required_scope, row.approval_min,
                              row.approval_max, row.dynamic),
                             (SCOPE_WRITE, "enhanced", "enhanced", False),
                             name)

    def test_no_enhanced_scope_invented(self):
        # enhanced = approbation, jamais un scope (scopes.py produit).
        for row in matrix():
            self.assertIn(row["required_scope"], (SCOPE_READ, SCOPE_WRITE))
            self.assertNotIn("enhanced", row["required_scope"])
            self.assertEqual(row["mcp_name"], "yourcut." + row["tool"])

    def test_matrix_copies_are_fresh(self):
        rows = matrix()
        rows[0]["tool"] = "mutated"
        self.assertNotEqual(matrix()[0]["tool"], "mutated")

    def test_validate_rejects_drift(self):
        names = list(POLICIES)
        for bad in (names[:-1], names + ["publish_delete"],
                    names + ["automation_rule_*"], names + [names[0]],
                    "publish_create", [None] + names[1:]):
            with self.assertRaises(InscriptionRefusal, msg=repr(bad)):
                validate_inscriptions(bad)


class TestRefusals(unittest.TestCase):
    def test_unknown_wildcard_and_aliases_refused(self):
        for bad in ("automation_rule_*", "project_archive_*", "*", "?",
                    "automation_rule_delete", "publish_delete",
                    "yourcut.publish_create", "Publish_Create",
                    " publish_create", "publish_create ", "",
                    None, 42, b"publish_create", ["publish_create"]):
            with self.assertRaises(InscriptionRefusal, msg=repr(bad)):
                inscription_for(bad)


class TestDryRun(unittest.TestCase):
    EXISTING_SCOPES = {"yourcut.project_list": SCOPE_READ,
                       "yourcut.render_create": SCOPE_WRITE}
    EXISTING_APPROVAL = {"yourcut.project_list": "none",
                         "yourcut.render_create": "enhanced"}

    def test_inscribe_into_snapshot_without_mutating_inputs(self):
        scopes, approval = dict(self.EXISTING_SCOPES), dict(self.EXISTING_APPROVAL)
        report = dry_run_inscribe(scopes, approval)
        self.assertEqual((scopes, approval),
                         (self.EXISTING_SCOPES, self.EXISTING_APPROVAL))
        self.assertEqual(len(report.added), 16)
        self.assertEqual(report.already_present, ())
        self.assertEqual(len(report.proposed_tool_scopes), 18)
        # Plafond statique fail-closed pour les 8 dynamiques.
        self.assertEqual(len(report.dynamic_requires_resolver), 8)
        for name in WRITE_DYNAMIC:
            self.assertEqual(
                report.proposed_tool_approval["yourcut." + name], "enhanced")
        self.assertEqual(
            report.proposed_tool_scopes["yourcut.template_list"], SCOPE_READ)
        self.assertNotIn(SCOPE_FULL, report.proposed_tool_scopes.values())

    def test_idempotent_second_run(self):
        first = dry_run_inscribe(self.EXISTING_SCOPES, self.EXISTING_APPROVAL)
        second = dry_run_inscribe(first.proposed_tool_scopes,
                                  first.proposed_tool_approval)
        self.assertEqual(second.added, ())
        self.assertEqual(len(second.already_present), 16)
        self.assertEqual(dict(second.proposed_tool_scopes),
                         dict(first.proposed_tool_scopes))

    def test_divergent_existing_refused_both_directions(self):
        cases = [
            # écriture déjà en read : un client lecture seule l'appellerait
            ({"yourcut.publish_create": SCOPE_READ},
             {"yourcut.publish_create": "enhanced"}),
            # lecture déjà en write : la passer en read élargirait l'audience
            ({"yourcut.publish_list": SCOPE_WRITE},
             {"yourcut.publish_list": "none"}),
            # approbation sous le plafond : rétrogradation des cas renforcés
            ({"yourcut.publish_create": SCOPE_WRITE},
             {"yourcut.publish_create": "plan"}),
            ({"yourcut.publish_cancel": SCOPE_WRITE},
             {"yourcut.publish_cancel": "plan"}),
            # approbation au-dessus : divergence, pas d'écrasement silencieux
            ({"yourcut.publish_list": SCOPE_READ},
             {"yourcut.publish_list": "plan"}),
        ]
        for scopes, approval in cases:
            snapshot = (dict(scopes), dict(approval))
            with self.assertRaises(InscriptionRefusal, msg=repr(scopes)):
                dry_run_inscribe(scopes, approval)
            self.assertEqual((scopes, approval), snapshot)

    def test_invalid_existing_tables_refused(self):
        cases = [
            ({"yourcut.*": SCOPE_READ}, {"yourcut.*": "none"}),
            ({"yourcut.x": SCOPE_FULL}, {"yourcut.x": "none"}),
            ({"yourcut.x": "quantum:yourcut:enhanced"},
             {"yourcut.x": "enhanced"}),
            ({"yourcut.x": SCOPE_READ}, {}),  # approbation manquante
            ({}, {"yourcut.x": "none"}),      # approbation orpheline
            ({"yourcut.x": SCOPE_READ}, {"yourcut.x": "super"}),
            ({"publish_list": SCOPE_READ}, {"publish_list": "none"}),
            (None, {}), ({}, None),
        ]
        for scopes, approval in cases:
            with self.assertRaises(InscriptionRefusal, msg=repr(scopes)):
                dry_run_inscribe(scopes, approval)


class TestAuthorizeDryRun(unittest.TestCase):
    def test_matrix_all_16(self):
        for name, row in INSCRIPTIONS.items():
            level = row.approval_min
            # Scope exact, write-couvre-read et full couvrent.
            for granted in ({row.required_scope}, {SCOPE_WRITE},
                            {SCOPE_FULL}):
                if row.required_scope == SCOPE_WRITE and granted == {SCOPE_READ}:
                    continue
                decision = authorize_dry_run(name, granted, level)
                self.assertFalse(decision.scope_grants_approval)
                self.assertEqual(decision.approval_required, level != "none")
            # Lecture seule ne couvre jamais une écriture ; rien ne couvre rien.
            if row.required_scope == SCOPE_WRITE:
                with self.assertRaises(InscriptionRefusal):
                    authorize_dry_run(name, {SCOPE_READ}, level)
            with self.assertRaises(InscriptionRefusal):
                authorize_dry_run(name, set(), level)

    def test_dynamic_both_levels_accepted(self):
        for name in WRITE_DYNAMIC:
            for level in ("plan", "enhanced"):
                decision = authorize_dry_run(name, {SCOPE_WRITE}, level)
                self.assertTrue(decision.approval_required)

    def test_level_outside_range_refused(self):
        # Rétrogradation : renforcé fixe résolu en plan/none.
        for level in ("none", "plan"):
            with self.assertRaises(InscriptionRefusal):
                authorize_dry_run("publish_cancel", {SCOPE_FULL}, level)
        # Dérive : lecture résolue au-dessus de none, dynamique en none.
        for tool, level in (("publish_list", "plan"),
                            ("publish_list", "enhanced"),
                            ("qa_file_check", "enhanced"),
                            ("publish_create", "none"),
                            ("publish_create", "super"),
                            ("publish_create", None)):
            with self.assertRaises(InscriptionRefusal, msg=(tool, level)):
                authorize_dry_run(tool, {SCOPE_FULL}, level)

    def test_wildcard_or_foreign_granted_scopes_refused(self):
        for granted in ({"*"}, {"quantum:*"}, {"quantum:yourcut:*"},
                        {"quantum:yourcut:enhanced"},
                        {"quantum:wiki:write"}, {"QUANTUM:YOURCUT:WRITE"},
                        {SCOPE_WRITE, "*"}, SCOPE_WRITE, None, {42}):
            with self.assertRaises(InscriptionRefusal, msg=repr(granted)):
                authorize_dry_run("publish_create", granted, "plan")

    def test_full_never_grants_approval(self):
        decision = authorize_dry_run("publish_cancel", {SCOPE_FULL}, "enhanced")
        self.assertTrue(decision.approval_required)
        self.assertFalse(decision.scope_grants_approval)


class TestIsolation(unittest.TestCase):
    def test_no_product_import(self):
        source = pathlib.Path(__file__).resolve().parents[1].joinpath(
            "inscription.py").read_text(encoding="utf-8")
        self.assertNotIn("from yourcut.mcp", source)
        self.assertNotIn("import yourcut.mcp", source)
        self.assertNotIn("from yourcut.core", source)


if __name__ == "__main__":
    unittest.main()
