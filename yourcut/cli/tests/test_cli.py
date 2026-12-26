import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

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
        # Tous les entrées du registre sont branchées (127 depuis
        # les modes unifiés 2026-12-26) : plus aucun candidat
        # réservé non branché, et un alias de migration reste
        # refusé honnêtement (jamais un outil).
        self.assertFalse(any(
            e.statut == "candidat_hors_coeur"
            for e in registry.ENTREES))
        code, payload = call_tool(self.root, WRITE,
                                  "yourcut.template_catalog", {})
        self.assertEqual(code, 1)
        self.assertEqual(payload["error"]["code"], "unknown_tool")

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
        self.assertEqual(len(catalog),
                         72 + len(registry.BRANCHES_HORS_COEUR))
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

    # -- complétude 72 outils -------------------------------------------
    def test_catalog_complet_72_plus_1_statuts(self):
        catalog = command_catalog()
        self.assertEqual(len({c["tool"] for c in catalog}),
                         72 + len(registry.BRANCHES_HORS_COEUR))
        self.assertEqual(
            len({(c["group"], c["command"]) for c in catalog}),
            72 + len(registry.BRANCHES_HORS_COEUR))
        statuts = {}
        for c in catalog:
            statuts[c["status"]] = statuts.get(c["status"], 0) + 1
        # Cœur gelé 72 + branchés hors cœur (music_analyze) ; les
        # statuts suivent le registre (branche / declare_non_branche
        # / canonique) sans perte ni doublon.
        self.assertEqual(registry.compteur()["coeur"], 72)
        self.assertEqual(sum(statuts.values()), len(catalog))
        self.assertEqual(
            len(catalog),
            72 + len(registry.BRANCHES_HORS_COEUR))
        # Usage annoncé = voie réelle : music est réservé par
        # ``music analyze <fichier>``, l'outil passe par ``call``.
        music = next(c for c in catalog
                     if c["tool"] == "yourcut.music_analyze")
        self.assertIn("call yourcut.music_analyze", music["usage"])
        code, out = self.run_cli(
            ["--root", self.root, "--json", "call",
             "yourcut.music_analyze", "--args", "{}"])
        self.assertEqual(code, 1)  # arguments requis, pas usage
        self.assertIn("error", json.loads(out))

    def test_tools_list_read_write_enregistres(self):
        names = {t["name"] for t in list_tools(self.root, WRITE)}
        catalog = {c["tool"] for c in command_catalog()}
        self.assertTrue(names <= catalog)
        # Visible = exactement les entrées enregistrées du catalogue
        # (34/34 canoniques) ; le reste est refusé honnêtement.
        self.assertEqual(
            names,
            {e.nom_complet for e in registry.ENTREES
             if e.registered
             and (e.coeur
                  or e.nom in registry.BRANCHES_HORS_COEUR)})
        self.assertEqual(
            catalog - names,
            {e.nom_complet for e in registry.ENTREES
             if not e.registered
             and (e.coeur
                  or e.nom in registry.BRANCHES_HORS_COEUR)})

    def test_canoniques_refus_honnete_via_cli(self):
        # 34/34 canoniques branchés : plus aucun statut canonique ;
        # les candidats hors cœur restent refusés honnêtement.
        self.assertFalse(any(e.statut == "canonique"
                             for e in registry.ENTREES))
        for e in registry.ENTREES:
            if e.statut != "candidat_hors_coeur":
                continue
            code, payload = call_tool(self.root, WRITE,
                                      e.nom_complet, {})
            self.assertEqual(code, 1, e.nom)
            self.assertEqual(payload["error"]["code"],
                             "not_registered_yet", e.nom)

    def test_scope_invalide_code_2_sans_traceback(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code, _ = self.run_cli(
                ["--root", self.root, "--scope", "bogus", "--json",
                 "tools", "list"])
        self.assertEqual(code, 2)
        self.assertIn("--scope", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    # -- approve hash via la CLI yourcut (délégation) -------------------
    def test_approve_hash_exact_et_faux_via_cli(self):
        from yourcut.mcp.agent_loop import ApprovalInbox
        plan_hash = "sha256:" + "c" * 64
        key_file = Path(self.root) / "config" / "device.key"
        inbox = ApprovalInbox(self.root)
        expires = (datetime.now(timezone.utc)
                   + timedelta(minutes=10)).isoformat()
        inbox.deposit_plan(
            {"plan_id": "plan_cli1", "plan_hash": plan_hash,
             "project_id": "yc_demo", "approval_level": "plan",
             "target": {"project_id": "yc_demo", "base_revision": 3,
                        "result_revision": 4},
             "base_revision": 3, "result_revision": 4,
             "diff": {"added": 1, "removed": 0, "changed": 0},
             "created_at": datetime.now(timezone.utc).isoformat(),
             "expires_at": expires},
            actor_id="mcp:test",
            operations=[{"op": "caption.set", "params": {
                "caption_id": "cue_1", "start_ms": 0, "end_ms": 1500,
                "text": "Contenu exact CLI"}}],
            summary="Résumé IA")
        approval_file = (Path(self.root) / ".yourcut-mcp"
                         / "approvals" / "plan_cli1.json")
        env = {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(sys, "stdin", io.StringIO()):
            # Sans hash, non interactif : refus, rien signé.
            err = io.StringIO()
            with redirect_stderr(err):
                code, out = self.run_cli(
                    ["--root", self.root, "approve", "approve",
                     "plan_cli1"])
            self.assertEqual(code, 1)
            self.assertIn("Contenu exact CLI", out)
            self.assertFalse(approval_file.exists())
            # Hash faux : refus, rien signé.
            with redirect_stderr(io.StringIO()):
                code, _ = self.run_cli(
                    ["--root", self.root, "approve", "approve",
                     "plan_cli1", "--hash", "sha256:" + "0" * 64])
            self.assertEqual(code, 1)
            self.assertFalse(approval_file.exists())
            # Hash exact : signé, contenu exact affiché avant.
            code, out = self.run_cli(
                ["--root", self.root, "approve", "approve",
                 "plan_cli1", "--hash", plan_hash])
            self.assertEqual(code, 0, out)
            self.assertIn(plan_hash, out)
            self.assertIn("Contenu exact CLI", out)
            approval = json.loads(
                approval_file.read_text(encoding="utf-8"))
            self.assertEqual(approval["plan_hash"], plan_hash)
            self.assertTrue(approval["assertion"])


class TestCliSubprocess(unittest.TestCase):
    """One-shot (un processus par commande) et session (REPL)."""

    repo = Path(__file__).resolve().parents[3]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def run_oneshot(self, *argv, stdin=""):
        return subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--root", self.root,
             *argv], input=stdin, capture_output=True, text=True,
            encoding="utf-8", cwd=self.repo, timeout=60)

    def test_one_shot_call_registry_catalog(self):
        proc = self.run_oneshot("--json", "call",
                                "yourcut.effect_catalog",
                                "--args", "{}")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("entries", json.loads(proc.stdout))
        proc = self.run_oneshot("--json", "registry")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout)["compteur"]["coeur"], 72)
        proc = self.run_oneshot("--json", "catalog")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(json.loads(proc.stdout)),
                         72 + len(registry.BRANCHES_HORS_COEUR))
        # Groupe généré du registre, one-shot.
        proc = self.run_oneshot("--json", "effect", "catalog",
                                "--args", "{}")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_one_shot_erreurs_codes_sans_traceback(self):
        proc = self.run_oneshot("--json", "call",
                                "yourcut.nimporte_quoi", "--args", "{}")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["error"]["code"],
                         "unknown_tool")
        proc = self.run_oneshot("--json", "call",
                                "yourcut.effect_catalog",
                                "--args", "{bad")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)
        proc = self.run_oneshot("--scope", "bogus", "--json",
                                "tools", "list")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_session_repl_json_espaces_et_reprise_erreur(self):
        stdin = (
            "tools\n"
            'call yourcut.effect_catalog {"ignored": 1}\n'
            "call yourcut.effect_catalog {bad json\n"
            "call yourcut.effect_catalog [1, 2]\n"
            "commande_inconnue\n"
            "registry\n"
            'call yourcut.project_list {}\n'
            "quit\n")
        proc = self.run_oneshot("repl", stdin=stdin)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("yourcut.project_list", proc.stdout)
        self.assertIn('"coeur": 72', proc.stdout)
        # La session survit aux erreurs : le dernier call répond.
        self.assertIn("JSON invalide", proc.stderr)
        self.assertGreaterEqual(proc.stdout.count("yourcut>"), 7)


class TestCliPariteSession(unittest.TestCase):
    """Parité CLI/serveur/registre + session (audit 2026-12-22)."""

    repo = Path(__file__).resolve().parents[3]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def run_oneshot(self, *argv, stdin=""):
        return subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--root", self.root,
             *argv], input=stdin, capture_output=True, text=True,
            encoding="utf-8", cwd=self.repo, timeout=60)

    def test_parite_catalogue_serveur_registre(self):
        catalog = {c["tool"] for c in command_catalog()}
        visible = {t["name"] for t in list_tools(self.root, WRITE)}
        registered = {e.nom_complet for e in registry.ENTREES
                      if e.registered
                      and (e.coeur
                           or e.nom in registry.BRANCHES_HORS_COEUR)}
        # Catalogue = cœur 72 + hors-cœur branchés, sans doublon ;
        # serveur lecture+écriture = exactement les enregistrés.
        self.assertEqual(len(catalog),
                         72 + len(registry.BRANCHES_HORS_COEUR))
        self.assertEqual(visible, registered)
        self.assertTrue(visible <= catalog)
        # Tout écart catalogue/serveur = refus honnête, jamais simulé.
        for name in catalog - visible:
            code, payload = call_tool(self.root, WRITE, name, {})
            self.assertEqual(code, 1, name)
            self.assertEqual(payload["error"]["code"],
                             "not_registered_yet", name)

    def test_session_jsonl_erreurs_et_quit(self):
        stdin = (
            "{invalide\n"
            '{"command": "registry"}\n'
            '{"tool": "yourcut.effect_catalog", "args": {}}\n'
            '{"tool": "command_run", "args": {}}\n'
            '{"command": "quit"}\n')
        proc = self.run_oneshot(
            "--scope", "quantum:yourcut:read",
            "--scope", "quantum:yourcut:write", "session",
            stdin=stdin)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(line)
                 for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(lines[0]["payload"]["session"], "ready")
        self.assertEqual(lines[1]["code"], 2)  # JSON invalide
        self.assertEqual(
            lines[2]["payload"]["compteur"]["coeur"], 72)
        self.assertEqual(lines[3]["code"], 0)
        self.assertIn("entries", lines[3]["payload"])
        self.assertEqual(lines[4]["code"], 1)  # brut refusé
        self.assertEqual(lines[5]["payload"]["session"], "closed")

    def test_approve_help_delegue_et_version(self):
        proc = self.run_oneshot("approve", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("yourcut-approve", proc.stdout)
        proc = self.run_oneshot("approve", "show", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("plan_id ou approval_request_id", proc.stdout)
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--version"],
            capture_output=True, text=True, encoding="utf-8",
            cwd=self.repo, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertRegex(proc.stdout.strip(), r"^yourcut \d+\.\d+\.\d+$")

    def test_wait_negatif_code_2(self):
        proc = self.run_oneshot("--wait", "-1", "--json", "catalog")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_skill_documente_session_et_wait(self):
        md = skill_markdown(self.root)
        self.assertIn("session", md)
        self.assertIn("--wait", md)
        # P1-6 : plans persistants inter-processus documentés.
        self.assertIn("Plans persistants", md)
        self.assertIn(".yourcut-mcp/pending/", md)
        self.assertIn("yourcut.music_analyze", md)


class TestCliVague2(unittest.TestCase):
    """Vague 2 agent 4 : anyOf source, stock --help, BrokenPipe."""

    repo = Path(__file__).resolve().parents[3]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def run_oneshot(self, *argv):
        return subprocess.run(
            [sys.executable, "-m", "yourcut.cli", "--root", self.root,
             *argv], capture_output=True, text=True,
            encoding="utf-8", cwd=self.repo, timeout=60)

    def test_schemas_source_exactement_une_anyof(self):
        specs = {t["name"]: t for t in list_tools(self.root, READ)}
        for name in ("yourcut.music_analyze",
                     "yourcut.asset_scene_list"):
            schema = specs[name]["inputSchema"]
            # Le registre annonce required: [] + anyOf (exactement
            # un de file ou project_id+asset_id) depuis
            # l'intégration vague 2 ; la CLI le relaie tel quel
            # (shim agent 04 retiré).
            self.assertEqual(schema["required"], [], name)
            self.assertEqual(
                schema["anyOf"],
                [{"required": ["file"],
                  "not": {"anyOf": [{"required": ["project_id"]},
                                    {"required": ["asset_id"]}]}},
                 {"required": ["project_id", "asset_id"],
                  "not": {"required": ["file"]}}], name)
            # tools show passe par la même surface.
            proc = self.run_oneshot("--json", "tools", "show", name)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("anyOf",
                          json.loads(proc.stdout)["inputSchema"])
        # Aucun anyOf inventé sur les autres outils.
        self.assertNotIn(
            "anyOf", specs["yourcut.project_list"]["inputSchema"])
        # Le handler refuse toujours {} (schéma et réel alignés).
        for name in ("yourcut.music_analyze",
                     "yourcut.asset_scene_list"):
            code, payload = call_tool(self.root, READ, name, {})
            self.assertEqual(code, 1, name)
            self.assertIn("exactement un de file",
                          json.dumps(payload, ensure_ascii=False))

    def test_stock_help_delegue_aide_reelle(self):
        for argv in (("stock", "--help"), ("stock", "-h")):
            proc = self.run_oneshot(*argv)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for mot in ("sources", "search", "import", "credits",
                        "sfx"):
                self.assertIn(mot, proc.stdout)
            self.assertNotIn("stock_args", proc.stdout)
        # Sous-commande : aide inchangée.
        proc = self.run_oneshot("stock", "search", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--kind", proc.stdout)
        # Sans --help, stock fonctionne toujours (sources local).
        proc = self.run_oneshot("stock", "sources")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("sources", json.loads(proc.stdout))

    def test_broken_pipe_code_141_sans_traceback(self):
        # Unitaire déterministe : stdout qui casse à l'écriture.
        class TuyauCasse:
            def write(self, *_):
                raise BrokenPipeError(32, "Broken pipe")

            def flush(self):
                raise BrokenPipeError(32, "Broken pipe")

            def fileno(self):
                raise ValueError("pas de fd")

        with mock.patch.object(sys, "stdout", TuyauCasse()):
            self.assertEqual(main(["--json", "catalog"]), 141)
        # Réel : sortie > tampon du pipe, lecteur fermé tôt (head).
        proc = subprocess.Popen(
            [sys.executable, "-m", "yourcut.cli", "--root", self.root,
             "--scope", "quantum:yourcut:read",
             "--scope", "quantum:yourcut:write",
             "--json", "tools", "list"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", cwd=self.repo)
        proc.stdout.read(200)
        proc.stdout.close()
        stderr = proc.stderr.read()
        proc.stderr.close()
        self.assertEqual(proc.wait(timeout=60), 141)
        self.assertNotIn("BrokenPipeError", stderr)
        self.assertNotIn("Traceback", stderr)



class TestEmitTerminal(unittest.TestCase):
    def test_emit_str_neutralise_ansi_json_inchange(self):
        from yourcut.cli.main import _emit
        out = io.StringIO()
        with redirect_stdout(out):
            _emit("a\x1b[31mb\u202e\u009b", as_json=False)
        self.assertNotIn("\x1b", out.getvalue())
        self.assertNotIn("\u202e", out.getvalue())
        self.assertIn("<U+001B>", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            _emit({"x": "a\x1b[31mb"}, as_json=True)
        # Protocole machine intact : JSON échappe ESC en \u001b.
        self.assertIn("\\u001b", out.getvalue())
        self.assertEqual(json.loads(out.getvalue()), {"x": "a\x1b[31mb"})

if __name__ == "__main__":
    unittest.main()
