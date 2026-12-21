"""Tests du prototype journal d'audit outil (G1(a) simulé)."""
import inspect
import json
import unittest
from pathlib import Path

from yourcut.catalogue.journal_audit_sim import (
    PLAN_PREVIEW_TOOL, WRITE_TOOLS, JournalAuditRefusal,
    build_plan_preview_record, build_timeline_apply_entry,
    derive_label, legacy_label, read_entry,
)
from yourcut.catalogue.journal_audit_sim import journal as journal_mod

OPS = [{"op": "clip.trim", "params": {"clip_id": "c1", "start_ms": 10}}]
FIELDS = {
    "project_id": "proj-1", "actor_id": "actor-1",
    "plan_id": "plan-1", "plan_hash": "sha256:" + "a" * 64,
    "base_revision": 3, "result_revision": 4,
    "proposed_state_hash": "sha256:" + "b" * 64,
    "idempotency_key_hash": "sha256:" + "c" * 64,
    "request_hash": "sha256:" + "d" * 64,
}


def build(**kw):
    args = dict(tool="yourcut.clip_trim", operations=OPS,
                fields=dict(FIELDS))
    args.update(kw)
    return build_timeline_apply_entry(**args)


class ToolJournaliseTest(unittest.TestCase):
    def test_tool_et_approval_tool_distincts_journalises(self):
        entry = build()
        self.assertEqual(entry["kind"], "timeline_apply")
        self.assertEqual(entry["tool"], "yourcut.clip_trim")
        self.assertEqual(entry["approval_tool"], PLAN_PREVIEW_TOOL)
        self.assertEqual(entry["label"],
                         "Montage MCP (yourcut.clip_trim, "
                         "1 opération(s))")
        self.assertEqual(entry["operation_count"], 1)
        json.dumps(entry)  # sérialisable tel quel pour le journal
        view = read_entry(entry)
        self.assertEqual(view.tool, "yourcut.clip_trim")
        self.assertEqual(view.approval_tool, PLAN_PREVIEW_TOOL)
        self.assertFalse(view.legacy)

    def test_tous_les_outils_plan_acceptes(self):
        self.assertEqual(len(WRITE_TOOLS), 9)
        for tool in sorted(WRITE_TOOLS):
            with self.subTest(tool=tool):
                self.assertEqual(read_entry(build(tool=tool)).tool, tool)

    def test_plan_preview_refuse_comme_tool_ecriture(self):
        with self.assertRaises(JournalAuditRefusal) as cm:
            build(tool=PLAN_PREVIEW_TOOL)
        self.assertEqual(cm.exception.code, "tool_not_write")

    def test_outils_hors_allowlist_refuses(self):
        for tool in ("yourcut.project_list",      # lecture
                     "yourcut.history_undo",       # action
                     "yourcut.job_start",          # job
                     "yourcut.render_create",      # renforcé non branché
                     "yourcut.transition_set",     # plan non branché
                     "clip.trim",                  # nom d'opération
                     "yourcut.clip_trim ", "", None, 42, ["x"]):
            with self.subTest(tool=repr(tool)):
                with self.assertRaises(JournalAuditRefusal) as cm:
                    build(tool=tool)
                self.assertEqual(cm.exception.code, "unknown_write_tool")

    def test_approval_tool_doit_etre_plan_preview(self):
        # T1 : un outil d'écriture comme outil d'approbation = refus.
        for approval_tool in ("yourcut.clip_trim", "clip.trim", None):
            with self.subTest(approval_tool=approval_tool):
                with self.assertRaises(JournalAuditRefusal) as cm:
                    build(approval_tool=approval_tool)
                self.assertEqual(
                    cm.exception.code,
                    "approval_tool_not_plan_preview")

    def test_aucun_secret_journalise(self):
        for fields in (
                {**FIELDS, "api_key": "x"},
                {**FIELDS, "nested": {"approval_key": "x"}},
                {**FIELDS, "operations_meta": [{"token": "x"}]},
                {**FIELDS, "proof": "x"},
                {**FIELDS, "idempotency_key": "brute"},
                {**FIELDS, "Authorization": "Bearer x"}):
            with self.subTest(fields=sorted(fields)):
                with self.assertRaises(JournalAuditRefusal) as cm:
                    build(fields=fields)
                self.assertEqual(cm.exception.code, "secret_in_journal")
                self.assertNotIn("Bearer", str(cm.exception))
        # Les empreintes *_hash restent admises (pas des clés).
        self.assertIn("idempotency_key_hash", build())

    def test_tool_porteur_secret_non_reechoe(self):
        secret = "yourcut.clip_trim?token=SECRET-VALEUR"
        with self.assertRaises(JournalAuditRefusal) as cm:
            build(tool=secret)
        self.assertNotIn("SECRET-VALEUR", str(cm.exception))

    def test_champs_reserves_refuses_dans_fields(self):
        for key in ("tool", "Tool", "label", "kind", "audit_v",
                    "approval_tool", "operations", "summary_fr"):
            with self.subTest(key=key):
                with self.assertRaises(JournalAuditRefusal):
                    build(fields={**FIELDS, key: "forgé"})

    def test_pas_de_parametre_resume(self):
        params = inspect.signature(
            build_timeline_apply_entry).parameters
        self.assertNotIn("summary", params)
        self.assertNotIn("summary_fr", params)

    def test_entree_non_json_refusee_et_copie_defensive(self):
        with self.assertRaises(JournalAuditRefusal):
            build(fields={**FIELDS, "blob": b"\x00"})
        fields = dict(FIELDS)
        entry = build(fields=fields)
        fields["project_id"] = "muté"
        self.assertEqual(entry["project_id"], "proj-1")


class PlanPreviewTest(unittest.TestCase):
    def test_record_preview_pas_un_apply(self):
        record = build_plan_preview_record(
            plan_id="plan-1", project_id="proj-1",
            actor_id="actor-1", operations=OPS)
        self.assertEqual(record["kind"], "plan_preview")
        self.assertEqual(record["tool"], PLAN_PREVIEW_TOOL)
        self.assertNotIn("summary_fr", record)
        # Un record d'aperçu relu comme apply est refusé.
        with self.assertRaises(JournalAuditRefusal):
            read_entry(record)

    def test_record_preview_ids_valides(self):
        with self.assertRaises(JournalAuditRefusal):
            build_plan_preview_record(
                plan_id="../etc", project_id="proj-1",
                actor_id="actor-1", operations=OPS)


class LabelForgeTest(unittest.TestCase):
    def test_label_fourni_conforme_accepte_rederive(self):
        entry = build(supplied_label=derive_label(
            "yourcut.clip_trim", 1))
        self.assertEqual(entry["label"], derive_label(
            "yourcut.clip_trim", 1))

    def test_labels_forges_refuses_a_ecriture(self):
        for label in (
                "Montage MCP (yourcut.clip_move, 1 opération(s))",
                "Montage MCP (yourcut.clip_trim, 99 opération(s))",
                "Montage MCP (yourcut.clip_trim)",   # format server.py
                "Montage MCP (1 opération(s))",       # format legacy
                "Suppression approuvée par l'utilisateur",
                "", 42):
            with self.subTest(label=repr(label)):
                with self.assertRaises(JournalAuditRefusal) as cm:
                    build(supplied_label=label)
                self.assertEqual(cm.exception.code, "forged_label")

    def test_label_altere_refuse_a_relecture(self):
        entry = build()
        entry["label"] = "Montage MCP (yourcut.clip_move, " \
                         "1 opération(s))"
        with self.assertRaises(JournalAuditRefusal) as cm:
            read_entry(entry)
        self.assertEqual(cm.exception.code, "forged_label")

    def test_tool_altere_sans_label_refuse_a_relecture(self):
        entry = build()
        entry["tool"] = "yourcut.clip_move"
        with self.assertRaises(JournalAuditRefusal) as cm:
            read_entry(entry)
        self.assertEqual(cm.exception.code, "forged_label")

    def test_compte_altere_refuse_a_relecture(self):
        entry = build()
        entry["operation_count"] = 2
        with self.assertRaises(JournalAuditRefusal) as cm:
            read_entry(entry)
        self.assertEqual(cm.exception.code, "journal_inconsistent")


class RetrocompatibiliteTest(unittest.TestCase):
    def legacy(self, **kw):
        entry = {"kind": "timeline_apply", **FIELDS,
                 "label": legacy_label(1), "operations": OPS}
        entry.update(kw)
        return entry

    def test_legacy_sans_tool_relu_sans_outil_invente(self):
        view = read_entry(self.legacy())
        self.assertTrue(view.legacy)
        self.assertIsNone(view.tool)
        self.assertIsNone(view.approval_tool)
        self.assertEqual(view.label, "Montage MCP (1 opération(s))")
        self.assertEqual(view.operation_count, 1)

    def test_legacy_label_forge_refuse(self):
        for label in ("Montage MCP (yourcut.clip_trim, "
                      "1 opération(s))",
                      "Montage MCP (2 opération(s))",  # compte faux
                      "Résumé IA trompeur", None):
            with self.subTest(label=repr(label)):
                with self.assertRaises(JournalAuditRefusal) as cm:
                    read_entry(self.legacy(label=label))
                self.assertEqual(cm.exception.code, "forged_label")

    def test_migration_partielle_refusee(self):
        for entry in (self.legacy(tool="yourcut.clip_trim"),
                      self.legacy(audit_v=1),
                      {**build(), "audit_v": 2},
                      {**build(), "audit_v": 1.0},
                      {**build(), "approval_tool":
                       "yourcut.clip_trim"}):
            with self.subTest(entry=sorted(entry)):
                with self.assertRaises(JournalAuditRefusal):
                    read_entry(entry)

    def test_secret_dans_entree_relue_refuse(self):
        with self.assertRaises(JournalAuditRefusal) as cm:
            read_entry(self.legacy(api_key="x"))
        self.assertEqual(cm.exception.code, "secret_in_journal")

    def test_operations_bornees(self):
        for ops in ([], None, "clip.trim",
                    [{}] * 1001):
            with self.subTest(ops=type(ops).__name__):
                with self.assertRaises(JournalAuditRefusal):
                    build(operations=ops)


class IsolationTest(unittest.TestCase):
    def test_aucun_import_produit(self):
        source = Path(journal_mod.__file__).read_text(
            encoding="utf-8")
        for forbidden in ("yourcut.mcp", "yourcut.export",
                          "from ..", "import yourcut"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
