"""Tests scopes MCP Quantum / YourCut (tâche 31, t16-a lot 1).

Lancer : python3 -m unittest yourcut.mcp.test_scopes -v
"""
import unittest

from yourcut.mcp.scopes import (
    APPROVAL_ENHANCED, APPROVAL_NONE, APPROVAL_PLAN, CONSENT_ALL,
    CONSENT_CHOOSE, CONSENT_REFUSE, SCOPE_FULL, SCOPE_READ, SCOPE_WRITE,
    SERVICES, TOOL_APPROVAL, TOOL_SCOPES, ConsentChoice, InsufficientScope,
    ScopeError, UnknownToolError, authorize_tool, consent_options,
    expand_scopes, filter_tools_list, has_scope, parse_scope,
    required_scope, resolve_consent, validate_scopes,
)

ALL_TOOLS = [{"name": name, "scope": scope}
             for name, scope in TOOL_SCOPES.items()]


def visible_names(granted, tools=ALL_TOOLS):
    return {tool["name"] for tool in filter_tools_list(tools, granted)}


class TestTable(unittest.TestCase):
    def test_137_tools_65_read_72_write_scope(self):
        self.assertEqual(len(TOOL_SCOPES), 169)  # 129 + 8 lot 12  # 117 + 10 modes unifiés 2026-12-26  # L15 + L16 + L18 : 85 -> 88 -> 90 -> 92
        reads = [n for n, s in TOOL_SCOPES.items() if s == SCOPE_READ]
        writes = [n for n, s in TOOL_SCOPES.items() if s == SCOPE_WRITE]
        # 14 lecture de base + job_status/job_list + 14 canoniques
        # lecture (dont publish_metric_get) + music_analyze hors cœur
        # + 3 SoundCraft DAW lecture + text_list/text_get (vague 2)
        self.assertEqual(len(reads), 69)  # 63 + 2 lectures lot 12  # 57 + 5 lectures modes  # + asset_proxy_status (L15) + multicam_get (L16)
        self.assertEqual(len(writes), 100)  # 66 + 6 écritures lot 12  # 60 + 5 écritures modes renforcées  # 45 + asset_proxy_create/toggle (L15) + multicam_create (L16) + lottie_import/export (L18) renforcés

    def test_canonical_waves_read_write_rest_unlisted(self):
        for name in ("yourcut.template_list", "yourcut.preset_list",
                     "yourcut.qa_catalog_list", "yourcut.qa_check",
                     "yourcut.qa_file_check",
                     "yourcut.render_estimate_size",
                     "yourcut.render_estimate_time",
                     "yourcut.export_preview", "yourcut.lut_list",
                     "yourcut.lut_diff_get", "yourcut.color_scope_list",
                     "yourcut.audio_meter_list", "yourcut.publish_list",
                     "yourcut.publish_metric_get"):
            self.assertEqual(required_scope(name), SCOPE_READ, name)
            self.assertEqual(TOOL_APPROVAL[name], APPROVAL_NONE, name)
        # Vagues 2+4 écriture : scope write + approbation renforcée.
        for name in ("yourcut.audio_ducking_create",
                     "yourcut.audio_dialogue_restore_create",
                     "yourcut.audio_normalize_create",
                     "yourcut.thumbnail_generate",
                     "yourcut.render_batch_create",
                     "yourcut.lut_apply", "yourcut.color_match_apply",
                     "yourcut.template_render_create",
                     "yourcut.interchange_import",
                     "yourcut.preset_create", "yourcut.preset_delete",
                     "yourcut.publish_metadata_generate",
                     "yourcut.captions_generate",
                     "yourcut.voice_synthesize",
                     "yourcut.publish_create",
                     "yourcut.publish_update",
                     "yourcut.publish_cancel"):
            self.assertEqual(required_scope(name), SCOPE_WRITE, name)
            self.assertEqual(TOOL_APPROVAL[name], APPROVAL_ENHANCED,
                             name)
        # clip_speed_set : write + approbation de plan (pas renforcée).
        self.assertEqual(required_scope("yourcut.clip_speed_set"),
                         SCOPE_WRITE)
        self.assertEqual(TOOL_APPROVAL["yourcut.clip_speed_set"],
                         APPROVAL_PLAN)
        self.assertEqual(required_scope("yourcut.text_update"),
                         SCOPE_WRITE)
        self.assertEqual(TOOL_APPROVAL["yourcut.text_update"],
                         APPROVAL_PLAN)
        # job_priority_set : write, pas d'approbation (comme job_cancel).
        self.assertEqual(required_scope("yourcut.job_priority_set"),
                         SCOPE_WRITE)
        self.assertEqual(TOOL_APPROVAL["yourcut.job_priority_set"],
                         APPROVAL_NONE)
        # Les 4 publish_* branchés (34/34) : dans la table, scopes
        # alignés registre, approbation renforcée sauf métrique.
        self.assertEqual(required_scope("yourcut.publish_metric_get"),
                         SCOPE_READ)
        for name in ("yourcut.publish_create",
                     "yourcut.publish_update",
                     "yourcut.publish_cancel"):
            self.assertEqual(required_scope(name), SCOPE_WRITE, name)
            self.assertEqual(TOOL_APPROVAL[name], APPROVAL_ENHANCED,
                             name)

    def test_job_tools_scopes_no_plan_approval(self):
        self.assertEqual(required_scope("yourcut.job_status"), SCOPE_READ)
        self.assertEqual(required_scope("yourcut.job_list"), SCOPE_READ)
        self.assertEqual(required_scope("yourcut.job_start"), SCOPE_WRITE)
        self.assertEqual(required_scope("yourcut.job_cancel"), SCOPE_WRITE)
        # Kinds sensibles refusés sans plan par le gestionnaire de jobs.
        self.assertEqual(TOOL_APPROVAL["yourcut.job_start"], APPROVAL_NONE)
        self.assertEqual(TOOL_APPROVAL["yourcut.job_cancel"], APPROVAL_NONE)

    def test_plan_preview_write_scope_no_approval(self):
        self.assertEqual(required_scope("yourcut.plan_preview"), SCOPE_WRITE)
        self.assertEqual(TOOL_APPROVAL["yourcut.plan_preview"],
                         APPROVAL_NONE)

    def test_enhanced_tools(self):
        for name in ("yourcut.asset_import", "yourcut.render_create",
                     "yourcut.voice_generate", "yourcut.export_interchange",
                     "yourcut.project_create"):
            self.assertEqual(TOOL_APPROVAL[name], APPROVAL_ENHANCED, name)

    def test_yourcut_in_services(self):
        self.assertIn("yourcut", SERVICES)


class TestParseValidate(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_scope(SCOPE_READ), ("yourcut", "read"))
        self.assertEqual(parse_scope(SCOPE_FULL), (None, "full"))

    def test_unknown_refused(self):
        for bad in ("quantum:yourcut:admin", "quantum:inconnu:read",
                    "quantum:yourcut:*", "quantum:YourCut:read",
                    "yourcut:read", "quantum:full:read", "", None, 42,
                    " quantum:yourcut:read"):
            with self.assertRaises(ScopeError, msg=repr(bad)):
                parse_scope(bad)

    def test_validate_dedupes_and_refuses_string(self):
        self.assertEqual(validate_scopes([SCOPE_READ, SCOPE_READ]),
                         frozenset({SCOPE_READ}))
        with self.assertRaises(ScopeError):
            validate_scopes(SCOPE_READ)  # chaîne unique ≠ liste
        with self.assertRaises(ScopeError):
            validate_scopes(None)


class TestExpansion(unittest.TestCase):
    def test_write_includes_read(self):
        self.assertTrue(has_scope([SCOPE_WRITE], SCOPE_READ))
        self.assertTrue(has_scope([SCOPE_WRITE], SCOPE_WRITE))
        self.assertIn(SCOPE_READ, expand_scopes([SCOPE_WRITE]))

    def test_read_does_not_include_write(self):
        self.assertFalse(has_scope([SCOPE_READ], SCOPE_WRITE))

    def test_full_includes_yourcut_and_others(self):
        self.assertTrue(has_scope([SCOPE_FULL], SCOPE_READ))
        self.assertTrue(has_scope([SCOPE_FULL], SCOPE_WRITE))
        self.assertTrue(has_scope([SCOPE_FULL], "quantum:wiki:write"))

    def test_other_service_grants_nothing_yourcut(self):
        self.assertFalse(has_scope(["quantum:wiki:write"], SCOPE_READ))
        self.assertFalse(has_scope([], SCOPE_READ))

    def test_full_required_only_by_full(self):
        self.assertFalse(has_scope([SCOPE_WRITE], SCOPE_FULL))
        self.assertTrue(has_scope([SCOPE_FULL], SCOPE_FULL))

    def test_unknown_granted_scope_refused(self):
        with self.assertRaises(ScopeError):
            has_scope(["quantum:yourcut:admin"], SCOPE_READ)


class TestFilterToolsList(unittest.TestCase):
    def test_no_scope_no_yourcut_tool(self):
        self.assertEqual(visible_names([]), set())
        self.assertEqual(visible_names(["quantum:wiki:write"]), set())

    def test_read_only_sees_no_write(self):
        names = visible_names([SCOPE_READ])
        self.assertEqual(len(names), 69)  # 57 + 5 lectures modes unifiés
        self.assertNotIn("yourcut.plan_preview", names)
        self.assertNotIn("yourcut.timeline_apply_operations", names)

    def test_write_sees_all_53(self):
        self.assertEqual(visible_names([SCOPE_WRITE]), set(TOOL_SCOPES))

    def test_full_sees_all_53(self):
        self.assertEqual(visible_names([SCOPE_FULL]), set(TOOL_SCOPES))

    def test_unknown_yourcut_tool_hidden_even_full(self):
        tools = [{"name": "yourcut.shell_run"},
                 {"name": "yourcut.futur_outil", "scope": SCOPE_READ}]
        self.assertEqual(visible_names([SCOPE_FULL], tools), set())

    def test_downgraded_declared_scope_hidden(self):
        # Un descripteur qui déclare une écriture en read ne la rétrograde
        # pas : masquée même avec write accordé.
        tools = [{"name": "yourcut.render_create", "scope": SCOPE_READ}]
        self.assertEqual(visible_names([SCOPE_WRITE], tools), set())
        self.assertEqual(visible_names([SCOPE_READ], tools), set())

    def test_other_services_filtered_by_declared_scope(self):
        tools = [{"name": "ecosystem.guide"},
                 {"name": "wiki.page_get", "scope": "quantum:wiki:read"},
                 {"name": "wiki.page_edit", "scope": "quantum:wiki:write"},
                 {"name": "x.y", "scope": "quantum:inconnu:read"}]
        self.assertEqual(
            visible_names(["quantum:wiki:read"], tools),
            {"ecosystem.guide", "wiki.page_get"})
        self.assertEqual(
            visible_names([SCOPE_FULL], tools),
            {"ecosystem.guide", "wiki.page_get", "wiki.page_edit"})


class TestAuthorize(unittest.TestCase):
    def test_read_tool_with_read(self):
        decision = authorize_tool("yourcut.timeline_get", [SCOPE_READ])
        self.assertEqual(decision.required_scope, SCOPE_READ)
        self.assertFalse(decision.approval_required)

    def test_write_tool_refused_read_only_names_missing_scope(self):
        with self.assertRaises(InsufficientScope) as ctx:
            authorize_tool("yourcut.clip_trim", [SCOPE_READ])
        self.assertEqual(ctx.exception.code, "insufficient_scope")
        self.assertEqual(ctx.exception.missing_scope, SCOPE_WRITE)
        self.assertIn(SCOPE_WRITE, str(ctx.exception))
        self.assertEqual(ctx.exception.to_dict()["missing_scope"],
                         SCOPE_WRITE)

    def test_plan_preview_refused_read_only(self):
        with self.assertRaises(InsufficientScope):
            authorize_tool("yourcut.plan_preview", [SCOPE_READ])

    def test_unknown_and_foreign_tools_refused(self):
        with self.assertRaises(UnknownToolError):
            authorize_tool("yourcut.shell_run", [SCOPE_FULL])
        with self.assertRaises(UnknownToolError):
            authorize_tool("wiki.page_get", [SCOPE_FULL])
        self.assertIsNone(required_scope("wiki.page_get"))

    def test_scope_never_grants_approval_even_full(self):
        for granted in ([SCOPE_WRITE], [SCOPE_FULL]):
            decision = authorize_tool("yourcut.timeline_apply_operations",
                                      granted)
            self.assertTrue(decision.approval_required)
            self.assertEqual(decision.approval_level, APPROVAL_PLAN)
            self.assertFalse(decision.scope_grants_approval)
            enhanced = authorize_tool("yourcut.render_create", granted)
            self.assertEqual(enhanced.approval_level, APPROVAL_ENHANCED)
            self.assertFalse(enhanced.scope_grants_approval)


class TestConsent(unittest.TestCase):
    def test_options_yourcut_labels_fr(self):
        options = consent_options([SCOPE_WRITE])
        self.assertEqual(len(options), 1)
        entry = options[0]
        self.assertEqual(entry["service"], "yourcut")
        self.assertEqual(entry["label_read_fr"],
                         "YourCut AI — lire vos projets de montage")
        self.assertIn("modifier et rendre", entry["label_write_fr"])
        self.assertTrue(entry["read_requested"])   # write inclut read
        self.assertTrue(entry["write_requested"])

    def test_options_full_unfolds_all_services(self):
        options = consent_options([SCOPE_FULL])
        self.assertEqual([o["service"] for o in options], list(SERVICES))
        self.assertTrue(all(o["write_requested"] for o in options))

    def test_all_grants_exactly_requested(self):
        requested = [SCOPE_READ, "quantum:wiki:write"]
        self.assertEqual(resolve_consent(requested,
                                         ConsentChoice(CONSENT_ALL)),
                         frozenset(requested))
        self.assertEqual(resolve_consent([SCOPE_FULL],
                                         ConsentChoice(CONSENT_ALL)),
                         frozenset({SCOPE_FULL}))

    def test_refuse_grants_nothing(self):
        self.assertEqual(resolve_consent([SCOPE_FULL],
                                         ConsentChoice(CONSENT_REFUSE)),
                         frozenset())

    def test_choose_per_service(self):
        requested = [SCOPE_WRITE, "quantum:wiki:write"]
        granted = resolve_consent(requested, ConsentChoice(
            CONSENT_CHOOSE, {"yourcut": "read", "wiki": "none"}))
        self.assertEqual(granted, frozenset({SCOPE_READ}))
        granted = resolve_consent(requested, ConsentChoice(
            CONSENT_CHOOSE, {"yourcut": "write"}))
        self.assertEqual(granted, frozenset({SCOPE_WRITE}))

    def test_choose_never_exceeds_requested(self):
        # read demandé, write choisi → read accordé, pas plus.
        granted = resolve_consent([SCOPE_READ], ConsentChoice(
            CONSENT_CHOOSE, {"yourcut": "write"}))
        self.assertEqual(granted, frozenset({SCOPE_READ}))

    def test_choose_from_full_grants_services_not_full(self):
        granted = resolve_consent([SCOPE_FULL], ConsentChoice(
            CONSENT_CHOOSE, {"yourcut": "read"}))
        self.assertEqual(granted, frozenset({SCOPE_READ}))
        self.assertNotIn(SCOPE_FULL, granted)

    def test_choose_unrequested_or_unknown_refused(self):
        with self.assertRaises(ScopeError):
            resolve_consent([SCOPE_READ], ConsentChoice(
                CONSENT_CHOOSE, {"wiki": "read"}))
        with self.assertRaises(ScopeError):
            resolve_consent([SCOPE_READ], ConsentChoice(
                CONSENT_CHOOSE, {"inconnu": "read"}))
        with self.assertRaises(ScopeError):
            resolve_consent([SCOPE_READ], ConsentChoice(
                CONSENT_CHOOSE, {"yourcut": "admin"}))

    def test_invalid_mode_and_all_with_selections_refused(self):
        with self.assertRaises(ScopeError):
            resolve_consent([SCOPE_READ], ConsentChoice("peut-etre"))
        with self.assertRaises(ScopeError):
            resolve_consent([SCOPE_READ], ConsentChoice(
                CONSENT_ALL, {"yourcut": "read"}))

    def test_unknown_requested_scope_refused(self):
        with self.assertRaises(ScopeError):
            resolve_consent(["quantum:yourcut:admin"],
                            ConsentChoice(CONSENT_ALL))
        with self.assertRaises(ScopeError):
            consent_options(["quantum:yourcut:admin"])


if __name__ == "__main__":
    unittest.main()
