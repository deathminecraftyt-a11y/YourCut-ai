"""Tests du prototype garde ui_only — négatifs d'abord, fail-closed."""
import unittest

from yourcut.catalogue.ui_only_gate_sim import (
    GateRefusal, GateRequest, GateState, authorize, tool_visibility,
    validate_tools_list, visible_tools,
)

COLLAB_TOOLS = [
    "collab_invite_create", "comment_create", "share_link_create",
    "share_link_list", "share_link_revoke", "presence_list",
    "yourcut.collab_invite_create", "yourcut.share_link_create",
]
MARKETPLACE_TOOLS = [
    "marketplace_item_list", "plugin_list", "marketplace_item_install",
    "plugin_install", "plugin_update", "plugin_remove",
    "yourcut.marketplace_item_list", "yourcut.plugin_install",
]


def state_b(**over):
    """État B complet (tout prêt) ; chaque test retire un prérequis."""
    base = dict(
        p1_9="B", p1_11="B", marketplace_opt_in=True, names_frozen=True,
        identity_ready=True, signed_approval_ready=True, cloud_ready=True,
        signature_system_ready=True, sandbox_ready=True,
        licences_programme_verified=True,
        collab_registered_tools=frozenset(
            {"share_link_create", "comment_create"}),
    )
    base.update(over)
    return GateState(**base)


def ai_install(**over):
    base = dict(action="plugin_install", actor="ai_mcp", human_present=True,
                artefact_signature_verified=True,
                artefact_licence_verified=True)
    base.update(over)
    return GateRequest(**base)


class ToolsListPendingDecision(unittest.TestCase):
    def test_default_state_hides_both_families(self):
        for tool in COLLAB_TOOLS + MARKETPLACE_TOOLS:
            with self.subTest(tool=tool):
                self.assertFalse(tool_visibility(tool, GateState()).allowed)

    def test_filter_drops_families_keeps_out_of_scope(self):
        kept = visible_tools(
            ["project_get", *COLLAB_TOOLS, *MARKETPLACE_TOOLS], GateState())
        self.assertEqual(kept, ("project_get",))

    def test_validate_flags_leak_instead_of_masking(self):
        verdict = validate_tools_list(
            ["project_get", "share_link_create"], GateState())
        self.assertFalse(verdict.allowed)
        self.assertEqual(verdict.code, "tools_list_leak")

    def test_option_a_keeps_collab_and_install_hidden(self):
        state = state_b(p1_9="A", p1_11="A")
        for tool in COLLAB_TOOLS + [
                "marketplace_item_install", "plugin_install",
                "plugin_update", "plugin_remove"]:
            with self.subTest(tool=tool):
                self.assertFalse(tool_visibility(tool, state).allowed)

    def test_unknown_marketplace_tool_refused_even_in_b(self):
        for tool in ["marketplace_item_delete", "plugin_exec",
                     "plugin_download", "marketplace_admin"]:
            with self.subTest(tool=tool):
                verdict = tool_visibility(tool, state_b())
                self.assertFalse(verdict.allowed)
                self.assertEqual(verdict.code, "unknown_marketplace_tool")

    def test_unregistered_collab_tool_refused_even_in_b(self):
        verdict = tool_visibility("collab_invite_create", state_b())
        self.assertFalse(verdict.allowed)
        self.assertIn("collab_tool_not_registered", verdict.reasons)

    def test_registered_collab_tool_visible_only_when_all_ready(self):
        self.assertTrue(
            tool_visibility("share_link_create", state_b()).allowed)
        for field in ["names_frozen", "identity_ready",
                      "signed_approval_ready", "cloud_ready"]:
            with self.subTest(missing=field):
                self.assertFalse(tool_visibility(
                    "share_link_create", state_b(**{field: False})).allowed)

    def test_invalid_names_and_duplicates_refused(self):
        for tools in [["Share_Link_Create"], ["share link create"], [""],
                      [None], [42], ["project_get", "yourcut.project_get"],
                      "share_link_create", None, 42]:
            with self.subTest(tools=tools):
                self.assertFalse(
                    validate_tools_list(tools, state_b()).allowed)

    def test_filter_fail_closed_on_garbage(self):
        self.assertEqual(visible_tools(None, GateState()), ())
        self.assertEqual(visible_tools("plugin_list", state_b()), ())
        self.assertEqual(visible_tools(["plugin_list"], None), ())


class MarketplaceReadsOptIn(unittest.TestCase):
    def test_reads_hidden_without_opt_in(self):
        state = state_b(p1_11="A", marketplace_opt_in=False)
        for tool in ["marketplace_item_list", "plugin_list"]:
            self.assertFalse(tool_visibility(tool, state).allowed)

    def test_reads_hidden_when_decision_pending_despite_opt_in(self):
        state = state_b(p1_11=None)
        self.assertFalse(
            tool_visibility("marketplace_item_list", state).allowed)

    def test_reads_hidden_before_names_frozen(self):
        state = state_b(p1_11="A", names_frozen=False)
        self.assertFalse(tool_visibility("plugin_list", state).allowed)

    def test_reads_visible_a_or_b_with_opt_in_and_frozen(self):
        for decision in ["A", "B"]:
            state = state_b(p1_11=decision)
            self.assertTrue(
                tool_visibility("marketplace_item_list", state).allowed)
            self.assertTrue(tool_visibility("plugin_list", state).allowed)

    def test_ai_read_action_requires_opt_in(self):
        req = GateRequest(action="marketplace_read", actor="ai_mcp",
                          tool="plugin_list")
        self.assertFalse(authorize(
            req, state_b(p1_11="A", marketplace_opt_in=False)).allowed)
        self.assertTrue(authorize(req, state_b(p1_11="A")).allowed)

    def test_ai_read_refused_for_write_or_missing_tool(self):
        for tool in ["plugin_install", None, "project_get"]:
            req = GateRequest(action="marketplace_read", actor="ai_mcp",
                              tool=tool)
            with self.subTest(tool=tool):
                self.assertFalse(authorize(req, state_b()).allowed)

    def test_human_ui_catalogue_read_allowed_ui_only(self):
        req = GateRequest(action="marketplace_read", actor="human_ui")
        self.assertTrue(authorize(req, GateState()).allowed)


class AiInstallGate(unittest.TestCase):
    def test_ai_install_refused_by_default(self):
        self.assertFalse(authorize(ai_install(), GateState()).allowed)

    def test_ai_install_refused_in_option_a_even_all_ready(self):
        verdict = authorize(ai_install(), state_b(p1_11="A"))
        self.assertFalse(verdict.allowed)
        self.assertIn("marketplace_install_ui_only", verdict.reasons)

    def test_each_missing_prerequisite_refuses(self):
        for field in ["marketplace_opt_in", "names_frozen",
                      "signature_system_ready", "sandbox_ready",
                      "licences_programme_verified", "identity_ready",
                      "signed_approval_ready"]:
            with self.subTest(missing=field):
                self.assertFalse(authorize(
                    ai_install(), state_b(**{field: False})).allowed)
        for field in ["human_present", "artefact_signature_verified",
                      "artefact_licence_verified"]:
            with self.subTest(missing=field):
                self.assertFalse(authorize(
                    ai_install(**{field: False}), state_b()).allowed)

    def test_signature_sandbox_licence_are_conjunctive(self):
        # Deux sur trois ne suffisent jamais.
        for ready in [("signature_system_ready", "sandbox_ready"),
                      ("signature_system_ready",
                       "licences_programme_verified"),
                      ("sandbox_ready", "licences_programme_verified")]:
            over = {f: f in ready for f in (
                "signature_system_ready", "sandbox_ready",
                "licences_programme_verified")}
            with self.subTest(ready=ready):
                self.assertFalse(
                    authorize(ai_install(), state_b(**over)).allowed)

    def test_ai_install_allowed_only_full_conjunction_b(self):
        self.assertTrue(authorize(ai_install(), state_b()).allowed)
        for action in ["marketplace_install", "plugin_update",
                       "plugin_remove"]:
            self.assertTrue(authorize(
                ai_install(action=action), state_b()).allowed)

    def test_human_install_requires_signed_licensed_artefact(self):
        ok = GateRequest(action="plugin_install", actor="human_ui",
                         human_present=True,
                         artefact_signature_verified=True,
                         artefact_licence_verified=True)
        self.assertTrue(authorize(ok, GateState()).allowed)  # chemin A UI
        no_human = GateRequest(action="plugin_install", actor="human_ui",
                               artefact_signature_verified=True,
                               artefact_licence_verified=True)
        self.assertFalse(authorize(no_human, state_b()).allowed)
        for field in ["artefact_signature_verified",
                      "artefact_licence_verified"]:
            bad = GateRequest(action="plugin_install", actor="human_ui",
                              human_present=True,
                              artefact_signature_verified=True,
                              artefact_licence_verified=True)
            object.__setattr__(bad, field, False)
            with self.subTest(missing=field):
                self.assertFalse(authorize(bad, state_b()).allowed)


class HumanPresenceSharePublish(unittest.TestCase):
    def test_share_refused_without_human_for_both_actors(self):
        for actor in ["ai_mcp", "human_ui"]:
            req = GateRequest(action="share_link_create", actor=actor,
                              tool="share_link_create")
            with self.subTest(actor=actor):
                verdict = authorize(req, state_b())
                self.assertFalse(verdict.allowed)
                self.assertIn("human_presence_required", verdict.reasons)

    def test_share_ai_allowed_b_with_human_and_registered(self):
        req = GateRequest(action="share_link_create", actor="ai_mcp",
                          tool="share_link_create", human_present=True)
        self.assertTrue(authorize(req, state_b()).allowed)
        self.assertFalse(authorize(req, state_b(p1_9="A")).allowed)
        self.assertFalse(authorize(req, GateState()).allowed)

    def test_share_human_live_closed_without_cloud_or_identity(self):
        req = GateRequest(action="share_link_create", actor="human_ui",
                          human_present=True)
        self.assertTrue(authorize(req, state_b()).allowed)
        self.assertFalse(authorize(req, state_b(cloud_ready=False)).allowed)
        self.assertFalse(
            authorize(req, state_b(identity_ready=False)).allowed)
        self.assertFalse(authorize(req, GateState()).allowed)

    def test_publish_send_requires_human_actor_and_presence(self):
        cases = [
            ("ai_mcp", False, False), ("ai_mcp", True, False),
            ("human_ui", False, False), ("human_ui", True, True),
        ]
        for actor, present, expected in cases:
            req = GateRequest(action="publish_send", actor=actor,
                              human_present=present)
            with self.subTest(actor=actor, present=present):
                self.assertEqual(
                    authorize(req, state_b()).allowed, expected)

    def test_publish_prepare_open_to_ai(self):
        req = GateRequest(action="publish_prepare", actor="ai_mcp")
        self.assertTrue(authorize(req, GateState()).allowed)

    def test_comment_ai_requires_collab_gate(self):
        req = GateRequest(action="collab_comment_create", actor="ai_mcp",
                          tool="comment_create")
        self.assertTrue(authorize(req, state_b()).allowed)
        self.assertFalse(authorize(req, state_b(p1_9="A")).allowed)
        unregistered = GateRequest(action="collab_comment_create",
                                   actor="ai_mcp", tool="comment_delete")
        self.assertFalse(authorize(unregistered, state_b()).allowed)


class FailClosedInputs(unittest.TestCase):
    def test_truthy_non_bools_refused(self):
        for value in [1, "true", "yes", [], object()]:
            with self.subTest(value=repr(value)):
                with self.assertRaises(GateRefusal):
                    GateState(marketplace_opt_in=value)
                with self.assertRaises(GateRefusal):
                    GateRequest(action="publish_send", actor="human_ui",
                                human_present=value)

    def test_invalid_decisions_refused(self):
        for value in ["C", "a", "", True, 1]:
            with self.subTest(value=value):
                with self.assertRaises(GateRefusal):
                    GateState(p1_9=value)
                with self.assertRaises(GateRefusal):
                    GateState(p1_11=value)

    def test_unknown_keys_refused_in_mappings(self):
        with self.assertRaises(GateRefusal):
            GateState.from_mapping({"p1_11": "B", "force": True})
        verdict = authorize(
            {"action": "plugin_install", "actor": "ai_mcp",
             "bypass": True}, state_b())
        self.assertFalse(verdict.allowed)
        self.assertEqual(verdict.code, "unknown_request_key")

    def test_unknown_action_actor_and_garbage_refused(self):
        for payload in [
                {"action": "plugin_exec", "actor": "ai_mcp"},
                {"action": "publish_send", "actor": "admin"},
                {"actor": "ai_mcp"}, {}, None, 42, "publish_send"]:
            with self.subTest(payload=payload):
                self.assertFalse(authorize(payload, state_b()).allowed)
        self.assertFalse(authorize(ai_install(), None).allowed)
        self.assertFalse(tool_visibility("plugin_list", None).allowed)

    def test_registered_tools_must_be_collab_family(self):
        for tools in [{"plugin_list"}, {"project_get"}, {"Bad Name"},
                      "share_link_create", 42]:
            with self.subTest(tools=tools):
                with self.assertRaises(GateRefusal):
                    GateState(collab_registered_tools=tools)

    def test_mapping_round_trip_full_b(self):
        state = GateState.from_mapping({
            "p1_9": "B", "p1_11": "B", "marketplace_opt_in": True,
            "names_frozen": True, "signature_system_ready": True,
            "sandbox_ready": True, "licences_programme_verified": True,
            "identity_ready": True, "signed_approval_ready": True})
        verdict = authorize(
            {"action": "plugin_install", "actor": "ai_mcp",
             "human_present": True, "artefact_signature_verified": True,
             "artefact_licence_verified": True}, state)
        self.assertTrue(verdict.allowed)


class CriticRegressions(unittest.TestCase):
    """Failles trouvées en passe adversariale, verrouillées."""

    def test_trailing_newline_name_refused(self):
        # Le $ de regex matche avant un \n final : fullmatch requis.
        for tool in ["plugin_list\n", "share_link_create\n",
                     " plugin_list", "plugin_list ", "plugin-list"]:
            with self.subTest(tool=repr(tool)):
                self.assertFalse(tool_visibility(tool, state_b()).allowed)

    def test_unhashable_action_actor_refused_not_raised(self):
        for payload in [{"action": [], "actor": "ai_mcp"},
                        {"action": "publish_send", "actor": {}},
                        {"action": None, "actor": None}]:
            with self.subTest(payload=payload):
                self.assertFalse(authorize(payload, state_b()).allowed)

    def test_tool_action_mismatch_refused(self):
        cases = [
            GateRequest(action="plugin_install", actor="ai_mcp",
                        tool="plugin_list", human_present=True,
                        artefact_signature_verified=True,
                        artefact_licence_verified=True),
            GateRequest(action="share_link_create", actor="ai_mcp",
                        tool="comment_create", human_present=True),
            GateRequest(action="marketplace_read", actor="human_ui",
                        tool="plugin_install"),
        ]
        for req in cases:
            with self.subTest(action=req.action, tool=req.tool):
                self.assertFalse(authorize(req, state_b()).allowed)


if __name__ == "__main__":
    unittest.main()
