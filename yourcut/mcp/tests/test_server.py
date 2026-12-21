"""Tests du serveur MCP local YourCut, via subprocess stdio réel.

Lancer : python3 -m unittest yourcut.mcp.tests.test_server -v

Chaque test lance ``python3 -m yourcut.mcp.server`` en sous-processus,
lui parle en JSON-RPC délimité par lignes sur stdin/stdout (le transport
MCP stdio), et vérifie les réponses. Aucun réseau : le serveur n'écoute
sur aucun port, ce que ``test_no_network_surface`` verrouille aussi côté
source.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SERVER_SOURCE = REPO / "yourcut" / "mcp" / "server.py"

READ_TOOLS = [
    "yourcut.project_list", "yourcut.project_get", "yourcut.timeline_get",
    "yourcut.asset_list", "yourcut.asset_probe", "yourcut.effect_catalog",
    "yourcut.transition_catalog", "yourcut.history_list",
    "yourcut.render_status", "yourcut.qa_report", "yourcut.preview_frame",
    "yourcut.preview_contact_sheet", "yourcut.audio_waveform",
    "yourcut.captions_get",
]
WRITE_TOOLS = [
    "yourcut.plan_preview", "yourcut.project_create",
    "yourcut.asset_import", "yourcut.timeline_apply_operations",
    "yourcut.clip_split", "yourcut.clip_trim", "yourcut.clip_move",
    "yourcut.transition_set", "yourcut.effect_add",
    "yourcut.effect_update", "yourcut.keyframe_set",
    "yourcut.audio_mix_update", "yourcut.captions_update",
    "yourcut.color_update", "yourcut.voice_generate",
    "yourcut.render_create", "yourcut.export_interchange",
    "yourcut.history_undo", "yourcut.history_redo",
    "yourcut.project_snapshot",
]
READ_ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False,
                    "idempotentHint": True, "openWorldHint": False}
FORGED_PLAN = {
    "project_id": "yc_demo",
    "plan_id": "plan_forge",
    "plan_hash": "sha256:" + "a" * 64,
    "expected_revision": 42,
    "idempotency_key": "cle-forgee-1",
}


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo", "revision": 42,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [], "timelines": [], "effects": [],
        "captions": [], "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc), encoding="utf-8")
    return bundle


def req(msg_id, method, params=None):
    message = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


def initialize(msg_id=1, version="2025-06-18", **extra_params):
    params = {"protocolVersion": version, "capabilities": {},
              "clientInfo": {"name": "test", "version": "0"}}
    params.update(extra_params)
    return req(msg_id, "initialize", params)


INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}


class McpStdioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)

    def run_server(self, messages, *cli_args):
        """Envoie des messages (dict ou ligne brute), retourne les réponses."""
        lines = [m if isinstance(m, str) else json.dumps(m)
                 for m in messages]
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.server",
             "--root", self.tmp.name, *cli_args],
            input="\n".join(lines) + "\n", capture_output=True, text=True,
            encoding="utf-8", cwd=REPO, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = [json.loads(line) for line in proc.stdout.splitlines()
                     if line.strip()]
        return responses, proc

    def bundle_hash(self):
        return hashlib.sha256(
            (self.bundle / "yourcut.json").read_bytes()).hexdigest()

    @staticmethod
    def by_id(responses):
        return {r["id"]: r for r in responses}

    # -- initialize / protocole -------------------------------------------

    def test_initialize_ping_and_notification_silence(self):
        responses, _ = self.run_server([
            initialize(), INITIALIZED, req("abc", "ping")])
        # La notification ne produit aucune réponse.
        self.assertEqual(len(responses), 2)
        init = responses[0]["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertEqual(init["serverInfo"]["name"], "yourcut-mcp-local")
        self.assertEqual(init["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(responses[1], {"jsonrpc": "2.0", "id": "abc",
                                        "result": {}})

    def test_initialize_unknown_version_negotiates_latest(self):
        responses, _ = self.run_server([initialize(version="1999-01-01")])
        self.assertEqual(responses[0]["result"]["protocolVersion"],
                         "2025-06-18")
        responses, _ = self.run_server([initialize(version="2024-11-05")])
        self.assertEqual(responses[0]["result"]["protocolVersion"],
                         "2024-11-05")

    def test_tools_before_initialize_refused(self):
        responses, _ = self.run_server([req(1, "tools/list")])
        self.assertEqual(responses[0]["error"]["code"], -32002)

    def test_protocol_errors(self):
        responses, _ = self.run_server([
            initialize(),
            "{json casse",
            req(2, "methode/inconnue"),
            req(3, "tools/call", {"name": "yourcut.shell", "arguments": {}}),
            req(4, "tools/call", {"arguments": {}}),
            [req(5, "ping")],  # batch : refusé
            {"jsonrpc": "1.0", "id": 6, "method": "ping"},
            req(7, "tools/list", {"cursor": "xyz"}),
        ])
        by_id = self.by_id(responses)
        self.assertEqual(by_id[2]["error"]["code"], -32601)
        self.assertEqual(by_id[3]["error"]["code"], -32602)  # outil inconnu
        self.assertEqual(by_id[4]["error"]["code"], -32602)
        # Parse error et batch : tous deux id null, on vérifie les codes
        # bruts (-32700 JSON invalide, -32600 batch refusé).
        codes = [r["error"]["code"] for r in responses if "error" in r]
        self.assertIn(-32700, codes)
        self.assertIn(-32600, codes)
        null_id = [r for r in responses if r["id"] is None]
        self.assertEqual(sorted(r["error"]["code"] for r in null_id),
                         [-32700, -32600])
        self.assertEqual(by_id[6]["error"]["code"], -32600)
        self.assertEqual(by_id[7]["error"]["code"], -32602)

    def test_double_initialize_refused(self):
        responses, _ = self.run_server([initialize(1), initialize(2)])
        self.assertEqual(responses[1]["error"]["code"], -32600)

    # -- tools/list filtré par scopes --------------------------------------

    def list_tools(self, *cli_args, **init_extra):
        responses, _ = self.run_server(
            [initialize(**init_extra), INITIALIZED, req(2, "tools/list")],
            *cli_args)
        return responses[1]["result"]["tools"]

    def test_default_scope_is_read_only_14_tools(self):
        tools = self.list_tools()
        self.assertEqual([t["name"] for t in tools], READ_TOOLS)
        for tool in tools:
            self.assertEqual(tool["annotations"], READ_ANNOTATIONS, tool)
            self.assertEqual(tool["_meta"]["quantum/scope"],
                             "quantum:yourcut:read")
            self.assertFalse(tool["inputSchema"]["additionalProperties"])
            self.assertIn("outputSchema", tool)

    def test_client_cannot_self_grant_scopes(self):
        # Scopes déclarés par le client dans initialize : ignorés.
        tools = self.list_tools(
            scopes=["quantum:yourcut:write", "quantum:full"])
        self.assertEqual([t["name"] for t in tools], READ_TOOLS)

    def test_write_scope_includes_read_34_tools_annotations(self):
        tools = self.list_tools("--scope", "quantum:yourcut:write")
        self.assertEqual([t["name"] for t in tools],
                         READ_TOOLS + WRITE_TOOLS)
        by_name = {t["name"]: t for t in tools}
        # plan_preview : scope write mais readOnly (étape 8 §2).
        self.assertEqual(by_name["yourcut.plan_preview"]["annotations"],
                         READ_ANNOTATIONS)
        self.assertEqual(
            by_name["yourcut.plan_preview"]["_meta"]["quantum/scope"],
            "quantum:yourcut:write")
        apply_tool = by_name["yourcut.timeline_apply_operations"]
        self.assertFalse(apply_tool["annotations"]["readOnlyHint"])
        self.assertTrue(apply_tool["annotations"]["idempotentHint"])
        self.assertFalse(apply_tool["annotations"]["openWorldHint"])
        for key in ("plan_id", "plan_hash", "expected_revision",
                    "idempotency_key"):
            self.assertIn(key, apply_tool["inputSchema"]["required"])
        self.assertFalse(
            by_name["yourcut.project_create"]["annotations"]
            ["idempotentHint"])
        for name in WRITE_TOOLS:
            self.assertFalse(
                by_name[name]["inputSchema"]["additionalProperties"], name)
            for forbidden in ("path", "command", "shell", "url", "approved"):
                self.assertNotIn(
                    forbidden, by_name[name]["inputSchema"]["properties"],
                    name)

    def test_full_scope_lists_everything(self):
        tools = self.list_tools("--scope", "quantum:full")
        self.assertEqual(len(tools), 34)

    def test_no_scope_lists_nothing_and_refuses_calls(self):
        tools = self.list_tools("--scope", "")
        self.assertEqual(tools, [])
        responses, _ = self.run_server([
            initialize(), INITIALIZED,
            req(2, "tools/call", {"name": "yourcut.project_list",
                                  "arguments": {}}),
        ], "--scope", "")
        result = responses[1]["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "insufficient_scope")
        self.assertEqual(
            result["structuredContent"]["error"]["missing_scope"],
            "quantum:yourcut:read")

    def test_unknown_scope_fails_launch(self):
        proc = subprocess.run(
            [sys.executable, "-m", "yourcut.mcp.server",
             "--root", self.tmp.name, "--scope", "quantum:yourcut:reed"],
            input="", capture_output=True, text=True, encoding="utf-8",
            cwd=REPO, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")  # rien sur le canal protocole

    # -- tools/call lecture ---------------------------------------------------

    def call_tool(self, name, arguments, *cli_args):
        responses, proc = self.run_server([
            initialize(), INITIALIZED,
            req(2, "tools/call", {"name": name, "arguments": arguments}),
        ], *cli_args)
        return responses[1]["result"], proc

    def test_read_call_via_read_tools(self):
        result, proc = self.call_tool("yourcut.project_list", {})
        self.assertFalse(result["isError"])
        payload = result["structuredContent"]
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["projects"][0]["project_id"], "yc_demo")
        # content texte = même JSON que structuredContent (convention MCP).
        self.assertEqual(json.loads(result["content"][0]["text"]), payload)
        # Aucun chemin local ne fuit, ni stdout ni stderr.
        self.assertNotIn(self.tmp.name, json.dumps(result))
        self.assertNotIn(self.tmp.name, proc.stderr)

    def test_read_call_typed_errors(self):
        result, _ = self.call_tool("yourcut.project_get",
                                   {"project_id": "yc_absent"})
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "project_not_found")
        result, _ = self.call_tool(
            "yourcut.project_get",
            {"project_id": "yc_demo", "path": "/etc/passwd"})
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "invalid_argument")

    # -- écriture : refusée sans plan approuvé --------------------------------

    def test_write_call_without_write_scope(self):
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.timeline_apply_operations",
            {**FORGED_PLAN, "operations": [{"op": "clip_trim"}]})
        self.assertTrue(result["isError"])
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "insufficient_scope")
        self.assertEqual(error["missing_scope"], "quantum:yourcut:write")
        self.assertEqual(self.bundle_hash(), before)

    def test_write_call_without_plan_refused(self):
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.timeline_apply_operations",
            {"project_id": "yc_demo",
             "operations": [{"op": "clip_trim"}]},
            "--scope", "quantum:yourcut:write")
        self.assertTrue(result["isError"])
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "plan_approval_required")
        self.assertEqual(sorted(error["missing"]),
                         ["expected_revision", "idempotency_key",
                          "plan_hash", "plan_id"])
        self.assertEqual(self.bundle_hash(), before)

    def test_write_call_with_forged_plan_still_refused(self):
        # Un hash bien formé fourni par l'appelant ne prouve pas le
        # consentement : aucun plan approuvé n'est connu du serveur.
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.timeline_apply_operations",
            {**FORGED_PLAN, "operations": [{"op": "clip_trim"}]},
            "--scope", "quantum:full")
        self.assertTrue(result["isError"])
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "plan_not_approved")
        self.assertEqual(error["approval_level"], "plan")
        self.assertEqual(self.bundle_hash(), before)

    def test_write_call_self_approval_and_free_path_refused(self):
        for extra in ({"approved": True}, {"path": "/tmp/x"},
                      {"command": "rm -rf /"}):
            result, _ = self.call_tool(
                "yourcut.clip_trim", {**FORGED_PLAN, **extra},
                "--scope", "quantum:yourcut:write")
            self.assertTrue(result["isError"], extra)
            self.assertEqual(
                result["structuredContent"]["error"]["code"],
                "invalid_argument", extra)

    def test_enhanced_approval_tool_named_in_refusal(self):
        result, _ = self.call_tool(
            "yourcut.render_create", FORGED_PLAN,
            "--scope", "quantum:yourcut:write")
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "plan_not_approved")
        self.assertEqual(error["approval_level"], "enhanced")

    def test_plan_preview_not_wired_honest_refusal(self):
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.plan_preview",
            {"project_id": "yc_demo", "expected_revision": 42,
             "operations": [{"op": "clip_trim"}]},
            "--scope", "quantum:yourcut:write")
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "write_not_available")
        self.assertEqual(self.bundle_hash(), before)
        # Et sans scope write, plan_preview est refusé dès le scope.
        result, _ = self.call_tool(
            "yourcut.plan_preview",
            {"project_id": "yc_demo", "expected_revision": 42,
             "operations": [{"op": "clip_trim"}]})
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "insufficient_scope")

    # -- surface réseau / robustesse -------------------------------------------

    def test_no_network_surface_in_source(self):
        source = SERVER_SOURCE.read_text(encoding="utf-8")
        for forbidden in ("import socket", "socket.", "http.server",
                          "urllib", "requests", "bind(", "listen(",
                          "0.0.0.0"):
            self.assertNotIn(forbidden, source)

    def test_oversized_line_refused_server_survives(self):
        big = json.dumps(req(9, "ping", {"pad": "x" * 1_100_000}))
        responses, _ = self.run_server(
            [initialize(), big, req(10, "ping")])
        codes = [r.get("error", {}).get("code") for r in responses]
        self.assertIn(-32600, codes)
        # Le serveur répond encore après la ligne géante.
        self.assertEqual(responses[-1]["id"], 10)
        self.assertEqual(responses[-1]["result"], {})


if __name__ == "__main__":
    unittest.main()
