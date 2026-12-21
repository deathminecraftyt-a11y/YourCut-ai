"""Tests de l'adaptateur Craft (tâche 33b) avec faux CLI script.

Lancer : python3 -m unittest yourcut.mcp.tests.test_craft_adapter -v
Aucun binaire Craft réel : un script Python nommé comme chaque CLI
enregistre argv/cwd/env/stdin, puis se comporte selon le mode demandé
(ok, échec, sommeil + enfant, sortie invalide, sortie énorme).
"""
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from yourcut.core.confinement import Confinement
from yourcut.core.semantic import CraftCall, Registry, load_registry
from yourcut.mcp.craft_adapter import CraftAdapter, CraftAdapterError

FAKE_CLI = r'''
import json, os, subprocess, sys, time
RECORD = {record!r}
MODE = {mode!r}
EXTRA = {extra!r}
argv = sys.argv
command_id = "?"
if "exec" in argv:
    command_id = argv[argv.index("exec") + 1]
elif "--cmd" in argv:
    command_id = argv[argv.index("--cmd") + 1].split("=", 1)[0]
with open(RECORD, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "argv": argv,
        "cwd": os.getcwd(),
        "env": dict(os.environ),
        "stdin": sys.stdin.read(),
    }}) + "\n")
if MODE == "fail":
    print("boom " + EXTRA, file=sys.stderr)
    sys.exit(3)
if MODE == "sleep":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    with open(EXTRA, "w", encoding="utf-8") as fh:
        fh.write(str(child.pid))
    time.sleep(30)
    sys.exit(0)
if MODE == "garbage":
    print("pas du json")
    sys.exit(0)
if MODE == "big":
    print("x" * 100000)
    sys.exit(0)
result = {{"ok": True, "id": command_id, "home": os.environ.get("HOME", "")}}
if os.path.basename(argv[0]).startswith("soundcraft"):
    print(command_id + ": " + json.dumps(result))
    print(json.dumps({{"saved": True}}))
else:
    print(json.dumps(result))
'''


def make_registry():
    rules = {
        "policy": {
            "default": "deny",
            "raw_command_run": False,
            "allowlist_prefix_patterns": False,
            "forbidden_caller_params": ["path", "paths", "force", "command"],
            "never_params": ["force"],
            "server_resolved_params": ["path", "paths"],
        },
        "limits": {
            "max_caller_params": 32,
            "max_string_length": 10000,
            "max_list_length": 100,
            "max_nested_depth": 4,
        },
        "forbidden": {"exact": ["command_run"], "prefixes": ["script.", "ui_"]},
        "command": [
            {"engine": "filmcraft", "id": "sequence.inspect", "access": "read",
             "approval": "none", "allowed_params": ["sequence_id"],
             "required_params": ["sequence_id"]},
            {"engine": "filmcraft", "id": "timeline.razor", "access": "write",
             "approval": "plan", "allowed_params": ["clip_id", "at_seconds"],
             "required_params": ["clip_id", "at_seconds"]},
            {"engine": "filmcraft", "id": "file.import", "access": "write",
             "approval": "enhanced", "allowed_params": ["asset_id"],
             "required_params": ["asset_id"], "server_params": ["paths"]},
            {"engine": "effectcraft", "id": "add_effect", "access": "write",
             "approval": "plan", "allowed_params": ["layer_id", "effect_id"],
             "required_params": ["layer_id", "effect_id"]},
            {"engine": "soundcraft", "id": "mix.inspect", "access": "read",
             "approval": "none", "allowed_params": ["session_id"],
             "required_params": ["session_id"]},
            {"engine": "soundcraft", "id": "track.volume", "access": "write",
             "approval": "plan", "allowed_params": ["track_id", "db"],
             "required_params": ["track_id", "db"]},
        ],
    }

    def tool(name, access, approval, commands):
        return {"name": name, "access": access,
                "scope": "quantum:yourcut:" + access, "approval": approval,
                "destructive": False, "idempotent": access == "read",
                "description": name,
                "commands": [{"engine": e, "id": i} for e, i in commands]}

    semantic = {"tool": [
        tool("yourcut.timeline_get", "read", "none",
             [("filmcraft", "sequence.inspect")]),
        tool("yourcut.clip_split", "write", "plan",
             [("filmcraft", "timeline.razor")]),
        tool("yourcut.asset_import", "write", "enhanced",
             [("filmcraft", "file.import")]),
        tool("yourcut.effect_add", "write", "plan",
             [("effectcraft", "add_effect")]),
        tool("yourcut.audio_levels", "read", "none",
             [("soundcraft", "mix.inspect")]),
        tool("yourcut.audio_mix", "write", "plan",
             [("soundcraft", "track.volume")]),
    ]}
    return Registry(rules, semantic)


class AdapterCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.assets = base / "assets"
        self.exports = base / "exports"
        self.project_dir = base / "project"
        self.bindir = base / "bin"
        for folder in (self.assets, self.exports, self.project_dir, self.bindir):
            folder.mkdir()
        self.record = base / "record.jsonl"
        self.projects = {}
        for engine, filename in (("filmcraft", "film.fcproj"),
                                 ("effectcraft", "fx.ecproj"),
                                 ("soundcraft", "snd.scraft")):
            path = self.project_dir / filename
            path.write_text("{}", encoding="utf-8")
            self.projects[engine] = str(path)
        self.registry = make_registry()
        self.confinement = Confinement(
            read_roots={"assets": self.assets, "project": self.project_dir},
            write_roots={"exports": self.exports, "project": self.project_dir},
        )

    def make_cli(self, engine, mode="ok", extra="", directory=None):
        path = (directory or self.bindir) / (engine + "-cli")
        script = FAKE_CLI.format(record=str(self.record), mode=mode, extra=extra)
        path.write_text("#!%s\n%s" % (sys.executable, script), encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def adapter(self, modes=None, confinement=None, projects="default", **kwargs):
        modes = modes or {}
        binaries = {
            engine: self.make_cli(engine, modes.get(engine, "ok"),
                                  extra=kwargs.pop("extra", ""))
            for engine in ("filmcraft", "effectcraft", "soundcraft")
        }
        # Gate explicite simulant le vérificateur signé de la couche
        # plan ; les tests d'auto-approbation le remplacent/retirent.
        kwargs.setdefault("approval_gate", lambda call: True)
        return CraftAdapter(
            self.registry,
            confinement or self.confinement,
            binaries,
            self.projects if projects == "default" else projects,
            **kwargs,
        )

    def records(self):
        if not self.record.exists():
            return []
        return [json.loads(line) for line in
                self.record.read_text(encoding="utf-8").splitlines()]

    def read_call(self):
        return self.registry.build_call(
            "yourcut.timeline_get", "filmcraft", "sequence.inspect",
            {"sequence_id": "seq1"})

    def write_call(self):
        return self.registry.build_call(
            "yourcut.clip_split", "filmcraft", "timeline.razor",
            {"clip_id": "clip1", "at_seconds": 3.5}, approved=True)


class Execution(AdapterCase):
    def test_film_read_argv_env_cwd_stdin(self):
        with mock.patch.dict(os.environ, {"FILMCRAFT_CONTROL_TOKEN": "secret"}):
            result = self.adapter().execute(self.read_call())
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.result["id"], "sequence.inspect")
        (record,) = self.records()
        self.assertEqual(record["argv"][1:], [
            "--project", self.projects["filmcraft"], "exec",
            "sequence.inspect", '{"sequence_id":"seq1"}', "--compact"])
        self.assertEqual(Path(record["cwd"]), self.assets.resolve())
        self.assertEqual(record["stdin"], "")
        self.assertNotIn("FILMCRAFT_CONTROL_TOKEN", record["env"])
        self.assertEqual(record["env"]["HOME"], str(self.assets.resolve()))
        # Le chemin de racine ne ressort pas dans le résultat public.
        self.assertEqual(result.result["home"], "<confined>")
        self.assertNotIn(str(self.assets), json.dumps(result.to_public_dict()))

    def test_film_write_saves_and_injection_stays_one_arg(self):
        evil = 'x"; rm -rf / # $(id)'
        call = self.registry.build_call(
            "yourcut.clip_split", "filmcraft", "timeline.razor",
            {"clip_id": evil, "at_seconds": 1}, approved=True)
        self.adapter().execute(call)
        (record,) = self.records()
        argv = record["argv"]
        self.assertIn("--save", argv)
        params = json.loads(argv[argv.index("timeline.razor") + 1])
        self.assertEqual(params["clip_id"], evil)
        self.assertEqual(len(argv), 8)  # rien n'a été découpé/interprété
        self.assertEqual(Path(record["cwd"]), self.exports.resolve())

    def test_effect_and_sound_argv(self):
        adapter = self.adapter()
        effect = self.registry.build_call(
            "yourcut.effect_add", "effectcraft", "add_effect",
            {"layer_id": "l1", "effect_id": "blur"}, approved=True)
        adapter.execute(effect)
        sound = self.registry.build_call(
            "yourcut.audio_mix", "soundcraft", "track.volume",
            {"track_id": "t1", "db": -6}, approved=True)
        result = adapter.execute(sound)
        self.assertEqual(result.result["id"], "track.volume")
        effect_argv, sound_argv = (r["argv"][1:] for r in self.records())
        self.assertEqual(effect_argv, [
            "--project", self.projects["effectcraft"], "exec", "add_effect",
            "--params", '{"effect_id":"blur","layer_id":"l1"}',
            "--save", "--json"])
        self.assertEqual(sound_argv, [
            "run", "--cmd", 'track.volume={"db":-6,"track_id":"t1"}',
            "--in", self.projects["soundcraft"],
            "--save", self.projects["soundcraft"], "--in-place"])

    def test_sound_read_no_save(self):
        call = self.registry.build_call(
            "yourcut.audio_levels", "soundcraft", "mix.inspect",
            {"session_id": "s1"})
        self.adapter().execute(call)
        (record,) = self.records()
        self.assertNotIn("--save", record["argv"])

    def test_never_dangerous_subcommands(self):
        adapter = self.adapter()
        adapter.execute(self.read_call())
        adapter.execute(self.write_call())
        for record in self.records():
            for token in record["argv"]:
                self.assertNotIn(token, ("mcp", "script", "--bridge",
                                         "command_run", "command_batch"))

    def test_shipped_registry_call_executes(self):
        registry = load_registry()
        call = registry.build_call(
            "yourcut.timeline_get", "filmcraft", "sequence.inspect",
            {"sequence_id": "seq1"})
        adapter = CraftAdapter(
            registry, self.confinement,
            {"filmcraft": self.make_cli("filmcraft")}, self.projects)
        self.assertTrue(adapter.execute(call).result["ok"])

    def test_execute_many_prevalidates_all_before_any_execution(self):
        # docs/securite-command-run.md §3.4 : lot mixte [légitime, brut,
        # légitime] rejeté en entier, zéro step appliqué — pas
        # d'exécution partielle avant le refus.
        adapter = self.adapter()
        forged = CraftCall(tool="yourcut.timeline_get", engine="filmcraft",
                           command_id="command_run", access="read",
                           approval="none")
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute_many([self.read_call(), forged, self.read_call()])
        self.assertEqual(len(ctx.exception.completed), 0)
        self.assertEqual(len(self.records()), 0)


class Refusals(AdapterCase):
    def assert_refused(self, adapter, call, code):
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(call)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self.records(), [])  # aucun processus lancé

    def test_forged_command_run_and_unknown(self):
        adapter = self.adapter()
        for command_id in ("command_run", "script.run", "ui_click",
                           "timeline.unknown"):
            forged = CraftCall(tool="yourcut.timeline_get", engine="filmcraft",
                               command_id=command_id, access="read",
                               approval="none",
                               caller_params={"sequence_id": "s"})
            with self.subTest(command_id=command_id):
                with self.assertRaises(CraftAdapterError):
                    adapter.execute(forged)
        self.assertEqual(self.records(), [])

    def test_forged_approval_downgrade_and_caller_path(self):
        adapter = self.adapter()
        downgraded = CraftCall(
            tool="yourcut.clip_split", engine="filmcraft",
            command_id="timeline.razor", access="write", approval="none",
            caller_params={"clip_id": "c", "at_seconds": 1})
        self.assert_refused(adapter, downgraded, "not_allowlisted")
        with_path = CraftCall(
            tool="yourcut.timeline_get", engine="filmcraft",
            command_id="sequence.inspect", access="read", approval="none",
            caller_params={"sequence_id": "s", "path": "/etc/passwd"})
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(with_path)
        self.assertIn(ctx.exception.code, ("forbidden_param", "unknown_param"))
        self.assertEqual(self.records(), [])

    def test_non_craftcall_input(self):
        adapter = self.adapter()
        for bad in ("sequence.inspect", {"id": "sequence.inspect"}, None):
            with self.assertRaises(CraftAdapterError) as ctx:
                adapter.execute(bad)
            self.assertEqual(ctx.exception.code, "not_allowlisted")
        self.assertEqual(self.records(), [])

    def test_not_confined_fail_closed(self):
        adapter = self.adapter(confinement=Confinement.none())
        self.assert_refused(adapter, self.read_call(), "not_confined")

    def test_write_without_project_refused(self):
        adapter = self.adapter(projects={})
        self.assert_refused(adapter, self.write_call(), "no_project")

    def test_project_outside_roots_refused(self):
        outside = Path(self.tmp.name) / "outside.fcproj"
        outside.write_text("{}", encoding="utf-8")
        projects = dict(self.projects, filmcraft=str(outside))
        adapter = self.adapter(projects=projects)
        self.assert_refused(adapter, self.read_call(), "outside_roots")

    def test_server_path_confinement(self):
        asset = self.assets / "clip.mp4"
        asset.write_bytes(b"fake")
        call = self.registry.build_call(
            "yourcut.asset_import", "filmcraft", "file.import",
            {"asset_id": "ast_x"}, {"paths": [str(asset)]},
            approved=True, enhanced_approval=True)
        self.adapter().execute(call)
        (record,) = self.records()
        self.assertIn(str(asset), record["argv"][5])

        outside = Path(self.tmp.name) / "secret.mp4"
        outside.write_bytes(b"x")
        bad = self.registry.build_call(
            "yourcut.asset_import", "filmcraft", "file.import",
            {"asset_id": "ast_x"}, {"paths": [str(outside)]},
            approved=True, enhanced_approval=True)
        with self.assertRaises(CraftAdapterError) as ctx:
            self.adapter().execute(bad)
        self.assertEqual(ctx.exception.code, "outside_roots")
        self.assertEqual(len(self.records()), 1)

    def test_server_path_symlink_escape_refused(self):
        outside = Path(self.tmp.name) / "secret.mp4"
        outside.write_bytes(b"x")
        link = self.assets / "link.mp4"
        link.symlink_to(outside)
        call = self.registry.build_call(
            "yourcut.asset_import", "filmcraft", "file.import",
            {"asset_id": "ast_x"}, {"paths": [str(link)]},
            approved=True, enhanced_approval=True)
        self.assert_refused(self.adapter(), call, "outside_roots")

    def test_binary_validation(self):
        good = self.make_cli("filmcraft")
        cases = [
            ("filmcraft-cli", "binary_invalid"),          # relatif
            ("/bin/sh", "binary_invalid"),                # mauvais nom
            (str(self.bindir / "filmcraft-cli-missing"), "binary_invalid"),
            (str(Path(self.tmp.name) / "nope" / "filmcraft-cli"),
             "binary_missing"),
        ]
        for binary, code in cases:
            with self.subTest(binary=binary):
                with self.assertRaises(CraftAdapterError) as ctx:
                    CraftAdapter(self.registry, self.confinement,
                                 {"filmcraft": binary}, self.projects)
                self.assertEqual(ctx.exception.code, code)
        in_write_root = self.make_cli("filmcraft", directory=self.exports)
        with self.assertRaises(CraftAdapterError) as ctx:
            CraftAdapter(self.registry, self.confinement,
                         {"filmcraft": in_write_root}, self.projects)
        self.assertEqual(ctx.exception.code, "binary_invalid")
        CraftAdapter(self.registry, self.confinement,
                     {"filmcraft": good}, self.projects)  # ne lève pas

    def test_timeout_config_bounds(self):
        for bad in (0, -1, float("inf"), float("nan"), 3601, True, "10"):
            with self.subTest(timeout=bad):
                with self.assertRaises(CraftAdapterError):
                    self.adapter(timeout_s=bad)
        with self.assertRaises(CraftAdapterError):
            self.adapter().execute(self.read_call(), timeout_s=0)
        self.assertEqual(self.records(), [])


class Failures(AdapterCase):
    def test_engine_failure_redacted(self):
        adapter = self.adapter(modes={"filmcraft": "fail"},
                               extra=str(self.assets) + "/secret.mp4")
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(self.read_call())
        self.assertEqual(ctx.exception.code, "engine_failed")
        self.assertIn("exit 3", str(ctx.exception))
        self.assertNotIn(str(self.assets), str(ctx.exception))

    def test_garbage_and_big_output(self):
        with self.assertRaises(CraftAdapterError) as ctx:
            self.adapter(modes={"filmcraft": "garbage"}).execute(self.read_call())
        self.assertEqual(ctx.exception.code, "bad_output")
        with self.assertRaises(CraftAdapterError) as ctx:
            self.adapter(modes={"filmcraft": "big"},
                         max_output_bytes=1024).execute(self.read_call())
        self.assertEqual(ctx.exception.code, "output_too_large")

    def test_timeout_kills_process_group(self):
        pid_file = Path(self.tmp.name) / "child.pid"
        adapter = self.adapter(modes={"filmcraft": "sleep"},
                               extra=str(pid_file))
        start = time.monotonic()
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(self.read_call(), timeout_s=1.0)
        self.assertEqual(ctx.exception.code, "timeout")
        self.assertLess(time.monotonic() - start, 10)
        child_pid = int(pid_file.read_text(encoding="utf-8"))
        for _ in range(50):
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail("l'enfant du faux CLI survit au timeout (groupe non tué)")


class NoAutoApproval(AdapterCase):
    """Aucune auto-approbation CraftAdapter (tâche 3 plan concret)."""

    def enhanced_call(self):
        return self.registry.build_call(
            "yourcut.asset_import", "filmcraft", "file.import",
            {"asset_id": "asset1"},
            {"paths": [str(self.assets / "clip.mp4")]},
            approved=True, enhanced_approval=True)

    def test_write_without_gate_refused_nothing_launched(self):
        adapter = self.adapter(approval_gate=None)
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(self.write_call())
        self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.records(), [])

    def test_enhanced_without_gate_refused(self):
        adapter = self.adapter(approval_gate=None)
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter.execute(self.enhanced_call())
        self.assertEqual(ctx.exception.code, "enhanced_approval_required")
        self.assertEqual(self.records(), [])

    def test_gate_false_exception_and_truthy_non_true_refused(self):
        def boom(call):
            raise RuntimeError("vérificateur hors-ligne")
        for gate in (lambda call: False, boom, lambda call: 1,
                     lambda call: "approved"):
            with self.subTest(gate=gate):
                adapter = self.adapter(approval_gate=gate)
                with self.assertRaises(CraftAdapterError) as ctx:
                    adapter.execute(self.write_call())
                self.assertEqual(ctx.exception.code, "approval_required")
        self.assertEqual(self.records(), [])

    def test_forged_descriptor_approval_field_proves_nothing(self):
        # Descripteur forgé déclarant plan/enhanced, sans gate : refus.
        forged = CraftCall(tool="yourcut.clip_split", engine="filmcraft",
                           command_id="timeline.razor", access="write",
                           approval="plan",
                           caller_params={"clip_id": "clip1",
                                          "at_seconds": 1})
        adapter = self.adapter(approval_gate=None)
        with self.assertRaises(CraftAdapterError):
            adapter.execute(forged)
        self.assertEqual(self.records(), [])

    def test_read_none_needs_no_gate(self):
        adapter = self.adapter(approval_gate=None)
        self.assertEqual(adapter.execute(self.read_call()).exit_code, 0)

    def test_gate_receives_exact_call_and_allows(self):
        seen = []
        adapter = self.adapter(
            approval_gate=lambda call: seen.append(call) or True)
        adapter.execute(self.write_call())
        self.assertEqual([c.command_id for c in seen],
                         ["timeline.razor"])
        self.assertEqual(len(self.records()), 1)

    def test_execute_many_write_without_gate_launches_nothing(self):
        adapter = self.adapter(approval_gate=None)
        with self.assertRaises(CraftAdapterError):
            adapter.execute_many([self.read_call(), self.write_call()])
        self.assertEqual(self.records(), [])


if __name__ == "__main__":
    unittest.main()
