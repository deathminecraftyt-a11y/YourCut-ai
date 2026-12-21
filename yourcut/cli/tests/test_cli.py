import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from yourcut.cli.main import (call_tool, command_catalog, list_tools,
                              main, skill_markdown)
from yourcut.mcp import registry

READ = ["quantum:yourcut:read"]
WRITE = READ + ["quantum:yourcut:write"]


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_tools_list_read_only(self):
        names = [t["name"] for t in list_tools(self.root, READ)]
        self.assertIn("yourcut.project_list", names)
        self.assertNotIn("yourcut.project_create", names)

    def test_call_effect_catalog_json(self):
        code, payload = call_tool(self.root, READ,
                                  "yourcut.effect_catalog", {})
        self.assertEqual(code, 0, payload)

    def test_raw_dispatch_refused(self):
        for name in ("command_run", "ui_click", "yourcut.command_run"):
            code, payload = call_tool(self.root, WRITE, name, {})
            self.assertEqual(code, 1)
            self.assertIn("error", payload)

    def test_unknown_and_unregistered_refused_honestly(self):
        code, payload = call_tool(self.root, WRITE,
                                  "yourcut.nimporte_quoi", {})
        self.assertEqual(payload["error"]["code"], "unknown_tool")
        canonique = next(e for e in registry.ENTREES
                         if e.statut == "canonique")
        code, payload = call_tool(self.root, WRITE,
                                  canonique.nom_complet, {})
        self.assertEqual(payload["error"]["code"],
                         "not_registered_yet")

    def test_registry_coeur_72(self):
        self.assertEqual(registry.compteur()["coeur"], 72)
        code, out = self.run_cli(["--root", self.root, "--json",
                                  "registry"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["compteur"]["coeur"], 72)

    def test_cli_call_json_exit_code(self):
        code, out = self.run_cli(
            ["--root", self.root, "--json", "call",
             "yourcut.effect_catalog", "--args", "{}"])
        self.assertEqual(code, 0, out)
        json.loads(out)

    def test_skill_generated_from_registry(self):
        md = skill_markdown(self.root)
        self.assertIn("yourcut.project_list", md)
        self.assertIn(registry.FORMULE_COEUR, md)
        self.assertNotIn("command_run` |", md)

    def test_catalog_72_groupes(self):
        catalog = command_catalog()
        self.assertEqual(len(catalog), 73)  # 72 cœur + music_analyze hors I
        self.assertTrue(all(c["project"] == "yourcut"
                            for c in catalog))
        self.assertFalse(any("command_run" in c["tool"]
                             or "ui_" in c["tool"] for c in catalog))

    def test_group_command_dispatch(self):
        code, out = self.run_cli(
            ["--root", self.root, "--json", "effect", "catalog",
             "--args", "{}"])
        self.assertEqual(code, 0, out)
        self.assertIn("entries", json.loads(out))

    def test_approve_list_delegates(self):
        code, out = self.run_cli(["--root", self.root,
                                  "approve", "list"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
