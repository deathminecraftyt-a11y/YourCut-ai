"""Tests garde allowlist (guard.py) dans tout dispatch yourcut/mcp.

docs/securite-command-run.md §2-§3/§6-§7, côté YourCut : raw_allowed
vide — command_run/ui_*/shell et alias refusés à tools/list ET
tools/call, au relais, aux scopes, à l'adaptateur Craft et aux
opérations d'écriture, y compris variantes (préfixe, casse,
séparateurs) et clés brutes imbriquées. Aucun effet : l'exécuteur
n'est jamais appelé.

Lancer : python3 -m unittest yourcut.mcp.tests.test_guard -v
"""

import json
import tempfile
import unittest

from yourcut.core.semantic import CraftCall
from yourcut.mcp import relay
from yourcut.mcp.craft_adapter import CraftAdapter, CraftAdapterError
from yourcut.mcp.guard import (
    RawDispatchRefused,
    check_dispatch_name,
    check_no_raw_arguments,
    is_raw_dispatch_name,
    raw_argument_key,
)
from yourcut.mcp.scopes import (
    SCOPE_FULL,
    SCOPE_READ,
    UnknownToolError,
    authorize_tool,
    filter_tools_list,
)
from yourcut.mcp.server import McpServer
from yourcut.mcp.write_path import WritePathError, parse_operations

RAW_NAMES = (
    "command_run", "command_batch", "execute_command", "execute",
    "batch", "run_script", "control", "ui_control", "script_ui",
    "ui_click", "ui_drag", "ui_key", "ui_type", "ui_set", "ui_inspect",
    "ui.click", "ui/key", "script.run", "prefs.set", "shell",
    "shell.run", "shell_run", "menu_invoke", "click",
    # Variantes : préfixe de service, casse, séparateurs, bords.
    "yourcut.command_run", "yourcut.ui_click", "yourcut.shell",
    "filmcraft.command_run", "effectcraft.execute_command",
    "soundcraft.execute", "Command-Run", " UI_CLICK ", "x.y.ui_type",
    "commandRun", "uiClick", "runScript", "commandrun",
)

LEGIT_NAMES = (
    "yourcut.project_list", "yourcut.timeline_apply_operations",
    "yourcut.command_catalog", "yourcut.plan_preview",
    "yourcut.effect_add", "yourcut.captions_get", "plan_apply",
    "project_list", "ecosystem.guide", "wiki.page_get",
    "sequence.inspect", "timeline.razor", "file.exportMedia",
    "export.queue.start", "captions.delete", "clip.split",
    "renderQueue.render", "comp.new", "track.volume",
)


class GuardUnit(unittest.TestCase):
    def test_raw_names_refused_all_variants(self):
        for name in RAW_NAMES:
            with self.subTest(name=name):
                self.assertTrue(is_raw_dispatch_name(name))
                with self.assertRaises(RawDispatchRefused) as ctx:
                    check_dispatch_name(name)
                self.assertEqual(ctx.exception.code, "raw_command_refused")
                self.assertNotIn(name.strip(), str(ctx.exception))

    def test_legit_typed_names_pass(self):
        for name in LEGIT_NAMES:
            with self.subTest(name=name):
                self.assertFalse(is_raw_dispatch_name(name))
                check_dispatch_name(name)  # ne lève pas

    def test_non_names_not_raw(self):
        for bad in (None, 42, "", "   ", {}, []):
            self.assertFalse(is_raw_dispatch_name(bad))

    def test_nested_raw_argument_keys(self):
        for args in (
            {"shell": "id"},
            {"operations": [{"op": "clip.add",
                             "params": {"nested": {"command": "id"}}}]},
            {"a": [{"b": {"run_script": "x"}}]},
            {"Command_Run": {"id": "file.delete"}},
        ):
            with self.subTest(args=args):
                self.assertIsNotNone(raw_argument_key(args))
                with self.assertRaises(RawDispatchRefused):
                    check_no_raw_arguments(args)

    def test_text_values_are_not_keys(self):
        # Un sous-titre parlant de shell/commande reste du texte.
        args = {"operations": [{"op": "captions.setText",
                                "params": {"text": "shell command_run ui_click"}}]}
        self.assertIsNone(raw_argument_key(args))
        check_no_raw_arguments(args)


class ScopesDispatch(unittest.TestCase):
    def test_raw_never_listed_even_foreign_or_full(self):
        tools = [{"name": name} for name in RAW_NAMES]
        tools += [{"name": "command_run", "scope": SCOPE_READ},
                  {"name": "ecosystem.guide"}]
        visible = [t["name"] for t in filter_tools_list(tools, [SCOPE_FULL])]
        self.assertEqual(visible, ["ecosystem.guide"])

    def test_raw_never_authorized_even_full(self):
        for name in RAW_NAMES:
            with self.subTest(name=name):
                with self.assertRaises(UnknownToolError):
                    authorize_tool(name, [SCOPE_FULL])


class ServerDispatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = McpServer(self.tmp.name, [SCOPE_FULL])
        resp = self.server.handle({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"}})
        self.assertIn("result", resp)
        self.assertNotIn("command_run",
                         resp["result"]["instructions"])

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, name, arguments=None):
        return self.server.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}}})

    def test_tools_list_has_no_raw(self):
        resp = self.server.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/list",
            "params": {}})
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(len(names), 92)  # 38 base + 34 canoniques + 5 hors I + 6 SoundCraft + 2 texte + 3 proxy (L15) + 2 multicam (L16) + 2 Lottie (L18)
        for name in names:
            self.assertFalse(is_raw_dispatch_name(name), name)

    def test_raw_calls_refused_even_full(self):
        for name in RAW_NAMES:
            with self.subTest(name=name):
                resp = self.call(name, {"id": "file.delete"})
                self.assertEqual(resp["error"]["code"], -32602)

    def test_nested_raw_argument_refused_read_and_write(self):
        for name, args in (
            ("yourcut.project_list", {"x": {"shell": "id"}}),
            ("yourcut.timeline_apply_operations",
             {"project_id": "p", "operations": [
                 {"op": "clip.add", "params": {"command": "id"}}]}),
        ):
            with self.subTest(name=name):
                resp = self.call(name, args)
                result = resp["result"]
                self.assertTrue(result["isError"])
                self.assertEqual(
                    result["structuredContent"]["error"]["code"],
                    "invalid_argument")

    def test_legit_read_still_dispatches(self):
        # Dossier vide existant : l'appel légitime traverse garde +
        # scope et atteint read_tools, qui répond liste vide
        # (vague 2 : racine existante sans bundle = zéro projet).
        resp = self.call("yourcut.project_list")
        self.assertFalse(resp["result"]["isError"])
        payload = resp["result"]["structuredContent"]
        self.assertEqual(payload["projects"], [])
        self.assertEqual(payload["total"], 0)


class RelayDispatch(unittest.TestCase):
    def poll(self, command):
        posted = []

        def opener(req, timeout=0):
            if req.full_url.endswith("/poll"):
                return _Resp({"command": command})
            posted.append(json.loads(req.data))
            return _Resp({"ok": True})

        ran = []
        result = relay.poll_once(
            "yc_1", "tok", lambda a, args: ran.append(a) or {},
            opener=opener, bound_subject_hash="a" * 64,
            now_fn=lambda: 1_800_000_000)
        return result, ran, posted

    def test_raw_actions_never_executed(self):
        for action in RAW_NAMES:
            with self.subTest(action=action):
                result, ran, posted = self.poll(
                    {"command_id": "c", "action": action, "args": {}})
                self.assertEqual(result["status"], "failed")
                self.assertEqual(ran, [])
                self.assertEqual(
                    posted[0]["result"]["error"]["code"],
                    "raw_command_refused")

    def test_raw_tool_field_with_legit_action_refused(self):
        result, ran, _ = self.poll(
            {"command_id": "c", "action": "project_list",
             "tool": "command_run", "args": {}})
        self.assertEqual(result["status"], "failed")
        self.assertEqual(ran, [])

    def test_nested_raw_args_never_executed(self):
        result, ran, posted = self.poll(
            {"command_id": "c", "action": "plan_apply",
             "args": {"operations": [
                 {"op": "clip.add", "params": {"shell": "id"}}]}})
        self.assertEqual(result["status"], "failed")
        self.assertEqual(ran, [])
        self.assertEqual(posted[0]["result"]["error"]["code"],
                         "raw_command_refused")

    def test_legit_action_still_executed(self):
        # Commande complete L2 : sans les trois champs, meme une
        # lecture legitime est refusee (cycle12, anti-downgrade).
        result, ran, _ = self.poll(
            {"command_id": "c", "action": "project_list", "args": {},
             "subject_hash": "a" * 64,
             "granted_scopes": ["quantum:yourcut:read"],
             "expires_at": 1_800_000_600})
        self.assertEqual(result["status"], "done")
        self.assertEqual(ran, ["project_list"])


class _Resp:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def read(self, n=-1):
        return self.data if n is None or n < 0 else self.data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class CraftAdapterDispatch(unittest.TestCase):
    """Garde indépendante du registre : même un registre qui accepterait
    tout ne laisse pas passer le brut (doc §3.5/§6.7)."""

    def adapter_with_permissive_registry(self):
        adapter = object.__new__(CraftAdapter)

        class Permissive:
            def build_call(self, *a, **kw):
                raise AssertionError("registre consulté malgré la garde")

        adapter._registry = Permissive()
        return adapter

    def test_forged_raw_command_id_refused_before_registry(self):
        adapter = self.adapter_with_permissive_registry()
        for command_id in ("command_run", "ui_click", "script.run",
                           "shell.exec", "prefs.set", "execute_command"):
            forged = CraftCall(
                tool="yourcut.timeline_get", engine="filmcraft",
                command_id=command_id, access="read", approval="none",
                caller_params={"sequence_id": "s"})
            with self.subTest(command_id=command_id):
                with self.assertRaises(CraftAdapterError) as ctx:
                    adapter._revalidate(forged)
                self.assertEqual(ctx.exception.code, "not_allowlisted")

    def test_nested_raw_caller_param_refused_before_registry(self):
        adapter = self.adapter_with_permissive_registry()
        forged = CraftCall(
            tool="yourcut.timeline_get", engine="filmcraft",
            command_id="sequence.inspect", access="read", approval="none",
            caller_params={"sequence_id": "s", "x": {"shell": "id"}})
        with self.assertRaises(CraftAdapterError) as ctx:
            adapter._revalidate(forged)
        self.assertEqual(ctx.exception.code, "forbidden_param")


class WritePathDispatch(unittest.TestCase):
    def test_raw_ops_refused(self):
        for op in ("shell.run", "command_run", "ui_click", "script.run",
                   "execute_command"):
            with self.subTest(op=op):
                with self.assertRaises(WritePathError) as ctx:
                    parse_operations([{"op": op, "params": {}}])
                self.assertEqual(ctx.exception.code, "invalid_argument")

    def test_nested_raw_param_refused(self):
        with self.assertRaises(WritePathError):
            parse_operations([{
                "op": "clip.add",
                "params": {"clip_id": "c1", "track_id": "V1",
                           "asset_id": "a1", "start_ms": 0,
                           "duration_ms": 10, "x": {"shell": "id"}}}])

    def test_legit_op_still_parses(self):
        ops = parse_operations([{
            "op": "clip.add",
            "params": {"clip_id": "c1", "track_id": "V1",
                       "asset_id": "a1", "start_ms": 0,
                       "duration_ms": 4000}}])
        self.assertEqual(ops[0].kind, "clip.add")


if __name__ == "__main__":
    unittest.main()
