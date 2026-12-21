import pathlib
import unittest

from yourcut.catalogue.journal_tool_field_sim import (
    MAX_OPERATIONS, PLAN_PREVIEW_TOOL, WRITE_TOOLS, JournalToolRefusal,
    build_timeline_apply_payload, derive_label, legacy_label,
    validate_for_restore,
)

OPS = [{"op": "clip.trim", "params": {"clip_id": "c1"}}]
OPS2 = OPS + [{"op": "clip.move", "params": {"clip_id": "c1"}}]


def legacy_payload(ops=OPS, label=None):
    return {"kind": "timeline_apply",
            "label": legacy_label(len(ops)) if label is None else label,
            "operations": [dict(op) for op in ops]}


class TestAllowlistEcriture(unittest.TestCase):
    def test_les_9_outils_plan_acceptes_et_relus(self):
        self.assertEqual(len(WRITE_TOOLS), 9)
        for tool in sorted(WRITE_TOOLS):
            payload = build_timeline_apply_payload(tool, OPS)
            self.assertEqual(payload["tool"], tool)
            self.assertEqual(payload["label"], derive_label(tool, 1))
            view = validate_for_restore(payload)
            self.assertEqual((view.tool, view.legacy), (tool, False))
            self.assertEqual(view.label, derive_label(tool, 1))

    def test_plan_preview_refuse_outil_non_ecriture(self):
        with self.assertRaises(JournalToolRefusal) as ctx:
            build_timeline_apply_payload(PLAN_PREVIEW_TOOL, OPS)
        self.assertEqual(ctx.exception.code, "tool_not_write")

    def test_hors_allowlist_refuses(self):
        for tool in [
            "yourcut.render_create",      # plan non branché
            "yourcut.transition_set",     # plan non branché
            "yourcut.history_undo",       # action
            "yourcut.project_snapshot",   # action
            "yourcut.job_list",           # lecture
            "clip.trim",                  # nom d'opération, pas d'outil
            "yourcut.clip_trim ",         # espace final
            "Yourcut.Clip_Trim",          # casse
            "yourcut.clip_trim\u200b",  # caractère invisible
            "", None, 42, True, ["yourcut.clip_trim"],
        ]:
            with self.subTest(tool=repr(tool)):
                with self.assertRaises(JournalToolRefusal) as ctx:
                    build_timeline_apply_payload(tool, OPS)
                self.assertEqual(ctx.exception.code,
                                 "unknown_write_tool")

    def test_champs_reserves_refuses_dans_base_fields(self):
        for key in ["kind", "tool", "label", "operations",
                    "Tool", "LABEL"]:
            with self.subTest(key=key):
                with self.assertRaises(JournalToolRefusal) as ctx:
                    build_timeline_apply_payload(
                        "yourcut.clip_trim", OPS, {key: "x"})
                self.assertEqual(ctx.exception.code, "reserved_field")

    def test_base_fields_preserves_et_isoles(self):
        base = {"project_id": "p1", "plan_hash": "sha256:" + "0" * 64}
        payload = build_timeline_apply_payload(
            "yourcut.clip_trim", OPS, base)
        self.assertEqual(payload["project_id"], "p1")
        payload["operations"][0]["params"]["clip_id"] = "muté"
        self.assertEqual(OPS[0]["params"]["clip_id"], "c1")


class TestLegacyNone(unittest.TestCase):
    def test_legacy_relu_tool_none_sans_outil_invente(self):
        # Même une opération clip.trim ne permet pas d'inférer
        # clip_trim : timeline_apply_operations peut la contenir.
        view = validate_for_restore(legacy_payload())
        self.assertIsNone(view.tool)
        self.assertTrue(view.legacy)
        self.assertEqual(view.label, legacy_label(1))
        self.assertEqual(view.operation_count, 1)

    def test_legacy_multi_operations(self):
        view = validate_for_restore(legacy_payload(OPS2))
        self.assertIsNone(view.tool)
        self.assertEqual(view.operation_count, 2)

    def test_tool_null_explicite_nest_pas_legacy(self):
        payload = legacy_payload()
        payload["tool"] = None
        with self.assertRaises(JournalToolRefusal) as ctx:
            validate_for_restore(payload)
        self.assertEqual(ctx.exception.code, "tool_null_not_legacy")

    def test_cle_tool_variante_casse_refusee(self):
        for key in ["Tool", "TOOL"]:
            payload = legacy_payload()
            payload[key] = "yourcut.clip_trim"
            with self.subTest(key=key):
                with self.assertRaises(JournalToolRefusal) as ctx:
                    validate_for_restore(payload)
                self.assertEqual(ctx.exception.code,
                                 "ambiguous_tool_key")


class TestRestaurationForge(unittest.TestCase):
    def setUp(self):
        self.payload = build_timeline_apply_payload(
            "yourcut.clip_trim", OPS, {"project_id": "p1"})

    def assert_refused(self, payload, code):
        with self.assertRaises(JournalToolRefusal) as ctx:
            validate_for_restore(payload)
        self.assertEqual(ctx.exception.code, code)

    def test_label_autre_outil_forge(self):
        self.assert_refused(
            dict(self.payload,
                 label=derive_label("yourcut.clip_move", 1)),
            "forged_label")

    def test_tool_altere_seul_forge(self):
        # tool remplacé après écriture, label d'origine conservé.
        self.assert_refused(
            dict(self.payload, tool="yourcut.clip_move"),
            "forged_label")

    def test_label_compte_faux_forge(self):
        self.assert_refused(
            dict(self.payload,
                 label=derive_label("yourcut.clip_trim", 2)),
            "forged_label")
        self.assert_refused(
            legacy_payload(OPS2, label=legacy_label(1)), "forged_label")

    def test_label_legacy_avec_tool_present_forge(self):
        self.assert_refused(
            dict(self.payload, label=legacy_label(1)), "forged_label")

    def test_label_format_actuel_server_forge(self):
        # Format construit aujourd'hui par server.py, jamais journalisé.
        self.assert_refused(
            dict(self.payload, label="Montage MCP (yourcut.clip_trim)"),
            "forged_label")
        self.assert_refused(
            legacy_payload(label="Montage MCP (yourcut.clip_trim)"),
            "forged_label")

    def test_label_resume_trompeur_forge(self):
        self.assert_refused(
            dict(self.payload, label="Nettoyage approuvé par l'utilisateur"),
            "forged_label")
        self.assert_refused(
            legacy_payload(label="restauration"), "forged_label")

    def test_tool_forge_hors_allowlist_a_la_restauration(self):
        for tool in ["yourcut.render_create", "yourcut.history_undo",
                     "clip.trim", 42]:
            with self.subTest(tool=repr(tool)):
                self.assert_refused(dict(self.payload, tool=tool),
                                    "unknown_write_tool")
        self.assert_refused(dict(self.payload, tool=PLAN_PREVIEW_TOOL),
                            "tool_not_write")

    def test_kind_et_forme_refuses(self):
        self.assert_refused(dict(self.payload, kind="plan_preview"),
                            "wrong_kind")
        self.assert_refused("pas un mapping", "malformed_payload")
        self.assert_refused(dict(self.payload, label=None),
                            "forged_label")

    def test_operations_malformees_refusees(self):
        for ops in [[], "clip.trim", [{"op": "clip.trim"}],
                    [{"params": {}}], [{"op": "", "params": {}}],
                    [{"op": "clip.trim", "params": []}]]:
            with self.subTest(ops=repr(ops)):
                self.assert_refused(
                    dict(self.payload, operations=ops),
                    "malformed_operations")
        trop = [{"op": "clip.trim", "params": {}}] * (
            MAX_OPERATIONS + 1)
        self.assert_refused(dict(self.payload, operations=trop),
                            "too_many_operations")

    def test_refus_ne_reechoe_jamais_la_valeur(self):
        secret = "sk-secret-ne-doit-pas-apparaitre"
        for payload in [dict(self.payload, tool=secret),
                        dict(self.payload, label=secret)]:
            with self.assertRaises(JournalToolRefusal) as ctx:
                validate_for_restore(payload)
            self.assertNotIn(secret, str(ctx.exception))


class TestIsolation(unittest.TestCase):
    def test_aucun_import_produit(self):
        source = pathlib.Path(__file__).resolve().parents[1] \
            .joinpath("sim.py").read_text(encoding="utf-8")
        for forbidden in ["yourcut.mcp", "yourcut.core", "import craft"]:
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
