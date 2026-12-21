"""Tests logique pure P0 deux chemins MCP (oracle de la politique cible)."""
import unittest

from yourcut.catalogue.p0_mcp.policy import (
    ACTION_CLASSES, ENTRYPOINTS, RAW_FAMILIES,
    audit_shipped_manifest, decide, guarantees,
)

WRITE = dict(scope="quantum:yourcut:write", plan_approved_exact=True,
             approver_differs_from_actor=True)


class TestSurfaceUniqueIA(unittest.TestCase):
    def test_lecture_scope(self):
        self.assertTrue(decide("yourcut_mcp", "read",
                               scope="quantum:yourcut:read").allowed)
        self.assertTrue(decide("yourcut_mcp", "read",
                               scope="quantum:full").allowed)
        d = decide("yourcut_mcp", "read")
        self.assertFalse(d.allowed); self.assertEqual(d.code, "insufficient_scope")

    def test_scope_ne_vaut_pas_approbation(self):
        d = decide("yourcut_mcp", "write_plan", scope="quantum:full")
        self.assertFalse(d.allowed); self.assertEqual(d.code, "approval_required")

    def test_plan_exact_complet(self):
        self.assertTrue(decide("yourcut_mcp", "write_plan", **WRITE).allowed)

    def test_auto_approbation_refusee(self):
        d = decide("yourcut_mcp", "write_plan", scope="quantum:yourcut:write",
                   plan_approved_exact=True, approver_differs_from_actor=False)
        self.assertFalse(d.allowed)
        self.assertEqual(d.code, "self_approval_refused")

    def test_renforcee_distincte(self):
        d = decide("yourcut_mcp", "write_enhanced", **WRITE)
        self.assertFalse(d.allowed)
        self.assertEqual(d.code, "enhanced_approval_required")
        self.assertTrue(decide("yourcut_mcp", "write_enhanced",
                               enhanced_approved=True, **WRITE).allowed)

    def test_lecture_seule_ne_fabrique_pas_ecriture(self):
        d = decide("yourcut_mcp", "write_plan", scope="quantum:yourcut:read",
                   plan_approved_exact=True, approver_differs_from_actor=True)
        self.assertFalse(d.allowed); self.assertEqual(d.code, "insufficient_scope")


class TestBrutJamaisLivre(unittest.TestCase):
    def test_brut_refuse_partout_meme_approuve_et_opt_in(self):
        # Ni scope full, ni plan approuvé, ni interrupteur agents, ni
        # YOURCUT_CRAFT_RAW_COMMANDS=1 ne rouvrent le brut livré.
        for ep in ENTRYPOINTS:
            if ep == "gui_human":
                continue
            for action in RAW_FAMILIES:
                d = decide(ep, action, scope="quantum:full",
                           plan_approved_exact=True, enhanced_approved=True,
                           approver_differs_from_actor=True,
                           command_allowlisted=True, confinement_roots=True,
                           agents_switch_on=True, raw_opt_in_env=True)
                self.assertFalse(d.allowed, (ep, action))
                self.assertEqual(d.code, "raw_command_refused", (ep, action))

    def test_brut_dev_non_livre_seulement(self):
        self.assertTrue(decide("craft_cli_exec", "raw_command",
                               shipped=False).allowed)
        self.assertFalse(decide("craft_cli_exec", "raw_command",
                                shipped=True).allowed)


class TestContournementCliCraft(unittest.TestCase):
    """Le P0 : exec/run/mcp Craft livrés contournent l'approbation YourCut."""

    def test_exec_ecriture_sans_plan_refuse(self):
        for ep in ("craft_cli_exec", "craft_cli_run", "craft_mcp_headless",
                   "craft_mcp_live", "craft_mcp_bridge", "craft_cli_mcp",
                   "gui_control_channel"):
            d = decide(ep, "write_plan", command_allowlisted=True,
                       agents_switch_on=True)
            self.assertFalse(d.allowed, ep)
            self.assertEqual(d.code, "approval_required", ep)

    def test_outil_type_mutant_craft_sans_plan_refuse(self):
        # set_property/media_import/save_project typés : même exigence.
        d = decide("craft_mcp_live", "write_enhanced",
                   command_allowlisted=True, agents_switch_on=True,
                   plan_approved_exact=True,
                   approver_differs_from_actor=True)
        self.assertFalse(d.allowed)
        self.assertEqual(d.code, "enhanced_approval_required")

    def test_hors_allowlist_refuse_meme_approuve(self):
        d = decide("craft_cli_exec", "write_plan", command_allowlisted=False,
                   plan_approved_exact=True, approver_differs_from_actor=True)
        self.assertFalse(d.allowed); self.assertEqual(d.code, "not_allowlisted")

    def test_profil_restreint_approuve_en_amont(self):
        d = decide("craft_cli_exec", "write_plan", command_allowlisted=True,
                   plan_approved_exact=True, approver_differs_from_actor=True)
        self.assertTrue(d.allowed); self.assertEqual(d.code, "restricted_profile")

    def test_humain_cli_typee_reste_possible(self):
        self.assertTrue(decide("craft_cli_typed", "write_plan",
                               actor="human").allowed)
        # Mais la même CLI typée pilotée par une IA sans plan : refus.
        self.assertFalse(decide("craft_cli_typed", "write_plan",
                                actor="ai", command_allowlisted=True).allowed)


class TestAdaptateurInterne(unittest.TestCase):
    BASE = dict(actor="internal", command_allowlisted=True,
                confinement_roots=True, plan_approved_exact=True)

    def test_appel_interne_conforme(self):
        self.assertTrue(decide("craft_adapter_internal", "write_plan",
                               **self.BASE).allowed)
        self.assertTrue(decide("craft_adapter_internal", "read",
                               actor="internal", command_allowlisted=True,
                               confinement_roots=True).allowed)

    def test_ia_ne_peut_pas_appeler_adaptateur(self):
        d = decide("craft_adapter_internal", "read", actor="ai",
                   command_allowlisted=True, confinement_roots=True)
        self.assertFalse(d.allowed); self.assertEqual(d.code, "internal_only")

    def test_sans_confinement_ni_allowlist_refuse(self):
        self.assertEqual(decide("craft_adapter_internal", "read",
                                actor="internal", command_allowlisted=True,
                                confinement_roots=False).code,
                         "confinement_required")
        self.assertEqual(decide("craft_adapter_internal", "read",
                                actor="internal", command_allowlisted=False,
                                confinement_roots=True).code,
                         "not_allowlisted")


class TestFailClosedEtGaranties(unittest.TestCase):
    def test_inconnu_refuse(self):
        self.assertFalse(decide("inconnu", "read").allowed)
        self.assertFalse(decide("yourcut_mcp", "inconnu").allowed)
        self.assertFalse(decide("yourcut_mcp", "read", actor="robot").allowed)

    def test_ia_via_gui_refusee_humain_ok(self):
        self.assertTrue(decide("gui_human", "write_plan", actor="human").allowed)
        self.assertFalse(decide("gui_human", "write_plan", actor="ai").allowed)

    def test_une_seule_surface_ia_publique(self):
        publiques = [e for e in ENTRYPOINTS if guarantees(e)["surface_ia_publique"]]
        self.assertEqual(publiques, ["yourcut_mcp"])
        for e in ENTRYPOINTS:
            self.assertFalse(guarantees(e)["brut"], e)

    def test_toute_action_classee(self):
        self.assertEqual(set(RAW_FAMILIES) | {"read", "write_plan",
                                              "write_enhanced"},
                         set(ACTION_CLASSES))


class TestAuditPackaging(unittest.TestCase):
    def test_cli_brute_sur_path_p0(self):
        v = audit_shipped_manifest([
            {"name": "yourcut-montage-cli", "on_path": True,
             "subcommands": ["exec", "run", "mcp", "inspect"]}])
        self.assertEqual([(x["code"], x["severity"]) for x in v],
                         [("raw_cli_on_path", "P0")])

    def test_opt_in_pose_par_packaging_p0(self):
        v = audit_shipped_manifest([
            {"name": "yourcut-effets-cli", "on_path": False,
             "subcommands": ["inspect"], "raw_opt_in_env_set": True}])
        self.assertEqual(v[0]["code"], "raw_opt_in_in_packaging")

    def test_helper_prive_avertissement_pas_conformite(self):
        v = audit_shipped_manifest([
            {"name": "yourcut-audio-cli", "on_path": False,
             "private_helper": True, "subcommands": ["run", "mcp"]}])
        self.assertEqual([(x["code"], x["severity"]) for x in v],
                         [("private_helper_residual", "warning")])

    def test_manifeste_conforme(self):
        self.assertEqual(audit_shipped_manifest([
            {"name": "yourcut-montage", "on_path": True, "subcommands": []},
            {"name": "yourcut-montage-cli", "on_path": True,
             "subcommands": ["inspect", "probe", "commands"]},
        ]), [])


if __name__ == "__main__":
    unittest.main()
