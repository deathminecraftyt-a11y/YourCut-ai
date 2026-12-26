"""7 modes unifiés (2026-12-26) : les 10 outils modes branchés.

Preuve par appel réel du serveur local (McpServer.handle) :
lectures directes, écritures via demande d'approbation renforcée
+ signature locale + réappel, refus typés (mode inconnu, clip
introuvable, paramètre inconnu), persistance du projet unifié.
Aucun réseau.
"""
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.modes_tools import MODES_TOOL_SPECS, WEB_COMMANDS
from yourcut.mcp.server import McpServer


class ModesToolsTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-modes-")
        self.srv = McpServer(
            self.root,
            scopes=["quantum:yourcut:read",
                    "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r.get("result") or {}).get("structuredContent") or r

    def write(self, name, args, key):
        args = {**args, "idempotency_key": key}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name} premier appel: {first}")
        req = err["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name} réappel: {done}")
        return done

    def test_tools_list_127_et_10_modes(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list",
                               "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 127)  # 117 + 10 modes 7
        names = {t["name"] for t in tools}
        self.assertEqual(len(MODES_TOOL_SPECS), 10)
        for spec in MODES_TOOL_SPECS:
            self.assertIn(spec["name"], names)
            for param, schema in spec["inputSchema"][
                    "properties"].items():
                self.assertTrue(
                    schema.get("description"),
                    f"{spec['name']}.{param} sans description FR")
        # Correspondance commandes web core.js -> outils MCP.
        self.assertEqual(set(WEB_COMMANDS.values()),
                         {s["name"] for s in MODES_TOOL_SPECS})

    def test_lectures_modes_templates_export(self):
        modes = self.call("yourcut.mode_list", {})
        self.assertEqual([m["id"] for m in modes["modes"]],
                         ["montage", "animation", "sound",
                          "photo", "vfx", "capcut", "motion"])
        self.assertEqual(modes["active_mode"], "montage")
        self.assertEqual(modes["central_mode"], "montage")

        project = self.call("yourcut.project_unified_get", {})
        self.assertEqual(project["project"]["schema"],
                         "yourcut.unified/1")
        self.assertEqual(len(project["project"]["clips"]), 2)

        templates = self.call("yourcut.template_unified_list", {})
        self.assertEqual(templates["total"], 7)
        motion = self.call("yourcut.template_unified_list",
                           {"mode": "motion"})
        self.assertEqual([t["id"] for t in motion["templates"]],
                         ["motion-logo"])

        applied = self.call("yourcut.template_apply",
                            {"template_id": "motion-logo",
                             "text": "Royalis"})
        self.assertEqual(applied["draft"]["text"], "Royalis")
        self.assertEqual(applied["active_mode"], "motion")
        self.assertFalse(applied["saved"])

        export = self.call("yourcut.export_format_list",
                           {"mode": "photo"})
        self.assertIn("png", export["formats"])
        self.assertEqual(len(export["formats_par_mode"]), 7)

    def test_ecritures_approuvees_bout_en_bout(self):
        switched = self.write("yourcut.mode_set",
                              {"mode": "capcut"}, "k-mode")
        self.assertEqual(switched["active_mode"], "capcut")

        created = self.write(
            "yourcut.clip_create",
            {"title": "Hook", "text": "Attends la fin…",
             "duration": 5, "source_mode": "capcut"}, "k-clip")
        clip_id = created["clip"]["id"]
        self.assertEqual(created["clip"]["sourceMode"], "capcut")
        self.assertEqual(created["clip"]["track"], "V2")

        updated = self.write(
            "yourcut.clip_update",
            {"id": clip_id, "text": "Nouveau hook",
             "duration": 4}, "k-clip-upd")
        self.assertEqual(updated["clip"]["text"], "Nouveau hook")
        self.assertEqual(updated["clip"]["duration"], 4)

        from_template = self.write(
            "yourcut.template_montage_create",
            {"template_id": "motion-logo", "text": "Royalis"},
            "k-template")
        self.assertEqual(from_template["clip"]["text"], "Royalis")
        self.assertEqual(from_template["clip"]["sourceMode"],
                         "motion")
        self.assertEqual(from_template["active_mode"], "montage")

        deleted = self.write("yourcut.clip_delete",
                             {"id": clip_id}, "k-clip-del")
        self.assertEqual(deleted["deleted"], 1)

        # Persistance réelle sur l'appareil + relecture MCP.
        saved = json.loads(
            (Path(self.root)
             / ".yourcut-unified-project.json").read_text(
                 encoding="utf-8"))
        self.assertEqual(saved["activeMode"], "montage")
        texts = [c["text"] for c in saved["clips"]]
        self.assertIn("Royalis", texts)
        self.assertNotIn("Nouveau hook", texts)
        project = self.call("yourcut.project_unified_get", {})
        self.assertEqual(project["project"]["revision"],
                         saved["revision"])
        self.assertGreaterEqual(saved["revision"], 5)

    def test_refus_types(self):
        bad_mode = self.call("yourcut.mode_set",
                             {"mode": "inconnu",
                              "idempotency_key": "k-bad"})
        self.assertEqual(bad_mode["error"]["code"],
                         "invalid_argument")
        bad_param = self.call("yourcut.mode_list",
                              {"surprise": 1})
        self.assertEqual(bad_param["error"]["code"],
                         "invalid_argument")
        bad_template = self.call(
            "yourcut.template_apply",
            {"template_id": "template-absent"})
        self.assertEqual(bad_template["error"]["code"],
                         "invalid_argument")
        # Clip introuvable : validation passe, refus typé à
        # l'exécution approuvée.
        args = {"id": "clip-absent", "text": "x",
                "idempotency_key": "k-absent"}
        first = self.call("yourcut.clip_update", args)
        req = first["error"]["approval_request_id"]
        loop = ApprovalInbox(Path(self.root))
        loop.approve(req, expected_hash=loop.pending(
            req)["action_hash"])
        done = self.call("yourcut.clip_update",
                         {**args, "approval_request_id": req})
        self.assertEqual(done["error"]["code"], "clip_not_found")
        # Suppression d'un clip absent : deleted=0, pas d'erreur
        # (même sémantique que web/core.js).
        deleted = self.write("yourcut.clip_delete",
                             {"id": "clip-absent"}, "k-del-0")
        self.assertEqual(deleted["deleted"], 0)

    def test_scope_lecture_seule(self):
        srv = McpServer(self.root,
                        scopes=["quantum:yourcut:read"])
        srv.handle({"jsonrpc": "2.0", "id": 0,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"}})
        lst = srv.handle({"jsonrpc": "2.0", "id": 1,
                          "method": "tools/list", "params": {}})
        names = {t["name"] for t in lst["result"]["tools"]}
        self.assertIn("yourcut.mode_list", names)
        self.assertNotIn("yourcut.clip_create", names)
        r = srv.handle({"jsonrpc": "2.0", "id": 2,
                        "method": "tools/call",
                        "params": {"name": "yourcut.clip_create",
                                   "arguments": {
                                       "idempotency_key": "k"}}})
        payload = r["result"]["structuredContent"]
        self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
