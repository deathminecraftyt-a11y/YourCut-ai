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
    "yourcut.captions_get", "yourcut.job_status", "yourcut.job_list",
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
    "yourcut.lottie_import", "yourcut.lottie_export",
    "yourcut.history_undo", "yourcut.history_redo",
    "yourcut.project_snapshot", "yourcut.job_start",
    "yourcut.job_cancel",
]
# Canoniques branchés vagues 1+2+3 (tâche 6b/6c) : listés après la base.
CANONICAL_READ_TOOLS = [
    "yourcut.template_list", "yourcut.preset_list",
    "yourcut.qa_catalog_list", "yourcut.qa_check",
    "yourcut.qa_file_check", "yourcut.render_estimate_size",
    "yourcut.render_estimate_time", "yourcut.export_preview",
    "yourcut.lut_list", "yourcut.lut_diff_get",
    "yourcut.color_scope_list", "yourcut.audio_meter_list",
    "yourcut.publish_list", "yourcut.publish_metric_get",
    "yourcut.music_analyze",  # hors cœur I, lecture seule
    "yourcut.qa_sync", "yourcut.qa_freeze_check",
    "yourcut.qa_contact_sheet_generate",  # P0-3, hors I
    "yourcut.asset_scene_list",  # P2-9, hors I plein 5/5
    # Texte (vague 2), hors cœur texte (ordre des specs registre).
    "yourcut.text_list", "yourcut.text_get",
    "yourcut.multicam_get",  # L16, hors cœur multicam
    # SoundCraft DAW (2026-12-23), hors cœur audio.
    "yourcut.audio_session_get", "yourcut.audio_plugin_list",
    "yourcut.audio_command_list",
    "yourcut.asset_proxy_status",  # L15 proxies, hors cœur proxy
    # Audit MCP 2026-12-26 : 15 lectures extra (collab/K/système/CLI).
    "yourcut.collab_member_list", "yourcut.collab_permission_check",
    "yourcut.comment_list", "yourcut.share_link_list",
    "yourcut.marketplace_item_list", "yourcut.plugin_list",
    "yourcut.system_capability_list", "yourcut.integration_account_list",
    "yourcut.community_item_list", "yourcut.community_item_get",
    "yourcut.asset_deposit_list", "yourcut.asset_credit_get",
    "yourcut.asset_proof_get", "yourcut.stock_search",
    "yourcut.source_catalog_list",
    # Lot21 automatisation lecture (vague50 w08).
    "yourcut.automation_log_list",
    # Lot 12 lectures (420/480).
    "yourcut.text_preset_list", "yourcut.color_grade_version_list",
]
CANONICAL_WRITE_TOOLS = [
    "yourcut.audio_ducking_create",
    "yourcut.audio_dialogue_restore_create",
    "yourcut.audio_normalize_create", "yourcut.thumbnail_generate",
    "yourcut.render_batch_create",
    # Vague 4 + text_update + job_priority_set + publish_* (34/34).
    "yourcut.lut_apply", "yourcut.color_match_apply",
    "yourcut.template_render_create", "yourcut.interchange_import",
    "yourcut.preset_create", "yourcut.preset_delete",
    "yourcut.publish_metadata_generate", "yourcut.captions_generate",
    "yourcut.voice_synthesize", "yourcut.clip_speed_set",
    "yourcut.text_update", "yourcut.job_priority_set",
    "yourcut.publish_create", "yourcut.publish_update",
    "yourcut.publish_cancel",
    "yourcut.audio_session_create",
    "yourcut.audio_session_update",
    "yourcut.audio_bounce_create",
    # L15 proxies natifs bundle, approbation renforcée.
    "yourcut.asset_proxy_create", "yourcut.asset_proxy_toggle",
    "yourcut.multicam_create",  # L16
    # Audit MCP 2026-12-26 : 10 écritures extra approbation renforcée.
    "yourcut.collab_member_update", "yourcut.comment_create",
    "yourcut.comment_update", "yourcut.share_link_create",
    "yourcut.share_link_revoke", "yourcut.collab_lock_acquire",
    "yourcut.collab_lock_release", "yourcut.collab_review_create",
    "yourcut.collab_review_decide", "yourcut.stock_import_create",
    # Lot 12 écritures renforcées (420,479,480,482,484,491).
    "yourcut.text_preset_save", "yourcut.color_correction_track",
    "yourcut.color_grade_versions", "yourcut.audio_voice_record",
    "yourcut.audio_multitrack_record", "yourcut.audio_video_sync",
    # Lot21 automatisation écritures (vague50 w08).
    "yourcut.shortcuts_validate", "yourcut.automation_organize_plan",
    "yourcut.automation_backup_policy",
    "yourcut.automation_recurring_create",
    "yourcut.automation_trigger_create",
    "yourcut.automation_workflow_validate",
]
# 7 modes unifiés (2026-12-26, modes_tools) : listés après extra.
MODES_READ_TOOLS = [
    "yourcut.mode_list", "yourcut.project_unified_get",
    "yourcut.template_unified_list", "yourcut.template_apply",
    "yourcut.export_format_list",
]
MODES_WRITE_TOOLS = [
    "yourcut.mode_set", "yourcut.clip_create",
    "yourcut.clip_update", "yourcut.clip_delete",
    "yourcut.template_montage_create",
]
# Médias/timeline (2026-12-27, media_tools) : listés après modes.
MEDIAS_READ_TOOLS = ["yourcut.timeline_analyze",
                     "yourcut.library_list",
                     # Vague50 : workspace/scene3d lectures.
                     "yourcut.workspace_get",
                     "yourcut.scene3d_scene_get"]
MEDIAS_WRITE_TOOLS = ["yourcut.media_organize",
                      # Vague50 : workspace/timeline_sync/
                      # transcript/scene3d écritures.
                      "yourcut.workspace_set",
                      "yourcut.timeline_sync_update",
                      "yourcut.transcript_update",
                      "yourcut.scene3d_rotation_set",
                      "yourcut.scene3d_position_set",
                      "yourcut.scene3d_scale_set",
                      "yourcut.scene3d_material_set",
                      "yourcut.scene3d_texture_set",
                      "yourcut.scene3d_light_set",
                      "yourcut.scene3d_camera_set",
                      "yourcut.scene3d_shadows_set",
                      "yourcut.scene3d_reflections_set",
                      "yourcut.scene3d_dof_set",
                      "yourcut.scene3d_camera_animation_set",
                      "yourcut.scene3d_object_animation_set",
                      "yourcut.scene3d_character_animation_set",
                      "yourcut.scene3d_particles_set",
                      "yourcut.scene3d_render_create",
                      "yourcut.format_dnxhd_export",
                      "yourcut.format_dnxhr_export",
                      # Wave5 interp649 : interpolation 649/650.
                      "yourcut.frame_interpolation_create",
                      "yourcut.inbetween_frame_generate"]
CANONICAL_TOOLS = CANONICAL_READ_TOOLS + CANONICAL_WRITE_TOOLS
# Adaptateurs médias candidats refusés par le registre gelé (cœur 72) :
# jamais listés, appel refusé typé tool_not_in_registry. Seul
# voice_generate (déjà dans WRITE_TOOLS) passe la porte.
MEDIA_REFUSED_TOOLS = [
    "yourcut.captions_transcribe", "yourcut.captions_burn_in",
    "yourcut.silences_detect", "yourcut.silences_apply",
    "yourcut.scenes_detect", "yourcut.scenes_apply",
]
# 3 publish_* distants branchés en refus explicite sans connecteur.
CONNECTOR_REFUSED_TOOLS = [
    "yourcut.publish_metric_get",
    "yourcut.publish_update", "yourcut.publish_cancel",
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

    def test_default_scope_is_read_only_65_tools(self):
        tools = self.list_tools()
        self.assertEqual([t["name"] for t in tools],
                         READ_TOOLS + CANONICAL_READ_TOOLS
                         + MODES_READ_TOOLS + MEDIAS_READ_TOOLS)
        for name in CANONICAL_WRITE_TOOLS:
            self.assertNotIn(name, [t["name"] for t in tools])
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
        self.assertEqual([t["name"] for t in tools],
                         READ_TOOLS + CANONICAL_READ_TOOLS
                         + MODES_READ_TOOLS + MEDIAS_READ_TOOLS)

    def test_write_scope_includes_read_137_tools_annotations(self):
        tools = self.list_tools("--scope", "quantum:yourcut:write")
        # Ordre des specs : canoniques lecture (sans publish_metric_get
        # ni hors I), écritures, publish_* groupés, puis hors cœur I
        # (music_analyze, 3 QA P0-3, asset_scene_list P2-9).
        self.assertEqual(
            {t["name"] for t in tools},
            set(READ_TOOLS + CANONICAL_READ_TOOLS
                + CANONICAL_WRITE_TOOLS + WRITE_TOOLS
                + MODES_READ_TOOLS + MODES_WRITE_TOOLS
                + MEDIAS_READ_TOOLS + MEDIAS_WRITE_TOOLS))
        self.assertEqual(len(tools), 169)  # 129 + 8 lot 12 2026-12-27
        for name in MEDIA_REFUSED_TOOLS:
            self.assertNotIn(name, [t["name"] for t in tools])
        by_name = {t["name"]: t for t in tools}
        # voice_generate : schéma métier de l'adaptateur média +
        # canal d'approbation renforcée (comme render_create),
        # idempotent par clé (rejeu du résultat stocké).
        voice = by_name["yourcut.voice_generate"]
        self.assertEqual(voice["annotations"], {
            "readOnlyHint": False, "destructiveHint": False,
            "idempotentHint": True, "openWorldHint": False})
        for key in ("project_id", "text", "voice_id", "language",
                    "expected_revision", "idempotency_key"):
            self.assertIn(key, voice["inputSchema"]["required"])
        self.assertIn("output_name",
                      voice["inputSchema"]["properties"])
        self.assertIn("approval_request_id",
                      voice["inputSchema"]["properties"])
        self.assertNotIn("plan_id", voice["inputSchema"]["properties"])
        # render_create : même canal renforcé, mêmes annotations.
        self.assertEqual(
            by_name["yourcut.render_create"]["annotations"],
            voice["annotations"])
        # plan_preview : scope write, dépose une demande (pas readOnly),
        # nouveau plan à chaque appel (pas idempotent).
        self.assertEqual(by_name["yourcut.plan_preview"]["annotations"], {
            "readOnlyHint": False, "destructiveHint": False,
            "idempotentHint": False, "openWorldHint": False})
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
        # project_create est idempotent par clé (rejeu = même projet).
        self.assertTrue(
            by_name["yourcut.project_create"]["annotations"]
            ["idempotentHint"])
        # Outils de plan branchés : rejeu par idempotency_key.
        self.assertTrue(
            by_name["yourcut.clip_split"]["annotations"]
            ["idempotentHint"])
        self.assertTrue(
            by_name["yourcut.timeline_apply_operations"]["annotations"]
            ["destructiveHint"])
        self.assertTrue(
            by_name["yourcut.history_undo"]["annotations"]
            ["destructiveHint"])
        self.assertFalse(
            by_name["yourcut.project_snapshot"]["annotations"]
            ["destructiveHint"])
        for name in WRITE_TOOLS:
            self.assertFalse(
                by_name[name]["inputSchema"]["additionalProperties"], name)
            # Schémas métier non vides : au-delà de project/plan, chaque
            # outil déclare ses paramètres propres (P0-1 parité IA).
            business = set(
                by_name[name]["inputSchema"]["properties"]) - {
                    "project_id", "plan_id", "plan_hash",
                    "expected_revision", "idempotency_key"}
            self.assertTrue(business, name)
            for forbidden in ("path", "command", "shell", "url", "approved"):
                self.assertNotIn(
                    forbidden, by_name[name]["inputSchema"]["properties"],
                    name)

    def test_full_scope_lists_everything(self):
        tools = self.list_tools("--scope", "quantum:full")
        self.assertEqual(len(tools), 169)  # 129 + 8 lot 12 2026-12-27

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

    # -- canoniques vagues 1+2+3 exposés + 16 refusés typé (6b/6c) --------

    def test_canonical_read_calls_via_stdio(self):
        cases = [
            ("yourcut.preset_list", {}, "presets"),
            ("yourcut.template_list", {}, "templates"),
            ("yourcut.qa_catalog_list", {}, "checks"),
            ("yourcut.render_estimate_size",
             {"preset_id": "yourcut-shorts", "duration_ms": 60000},
             "estimated_bytes"),
            ("yourcut.render_estimate_time",
             {"preset_id": "yourcut-shorts", "duration_ms": 60000},
             "estimated_seconds_max"),
            ("yourcut.qa_check", {"project_id": "yc_demo"}, "report"),
            # export_preview/qa_file_check : prouvés par
            # test_registry_tools (bundle/timeline et MP4 réels).
        ]
        for name, args, key in cases:
            result, _ = self.call_tool(name, args)
            self.assertFalse(result["isError"], (name, result))
            self.assertIn(key, result["structuredContent"], name)
        result, _ = self.call_tool("yourcut.preset_list", {})
        # 8 + 5 presets plateforme wave6 publication = 13.
        self.assertEqual(result["structuredContent"]["total"], 13)

    def test_canonical_invalid_and_raw_args_refused(self):
        result, _ = self.call_tool("yourcut.preset_list",
                                   {"container": "avi"})
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "invalid_argument")
        result, _ = self.call_tool("yourcut.preset_list",
                                   {"command": "rm -rf /"})
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "raw_command_refused")

    def test_publish_distants_refus_connecteur_write_scope(self):
        # Un seul processus stdio, 3 appels distants valides : refus
        # connector_unavailable + raison, aucune mutation, aucune
        # demande d'approbation pour l'impossible.
        before = self.bundle_hash()
        target = {"project_id": "yc_demo", "platform": "youtube",
                  "account_id": "nlox", "remote_id": "vid123"}
        calls = [
            ("yourcut.publish_metric_get", target),
            ("yourcut.publish_update",
             {**target, "title": "X", "expected_revision": 42,
              "idempotency_key": "upd-stdio"}),
            ("yourcut.publish_cancel",
             {**target, "expected_revision": 42,
              "idempotency_key": "can-stdio"})]
        messages = [initialize(), INITIALIZED] + [
            req(i + 2, "tools/call",
                {"name": name, "arguments": args})
            for i, (name, args) in enumerate(calls)]
        responses, _ = self.run_server(
            messages, "--scope", "quantum:yourcut:write")
        self.assertEqual(len(responses), 4)
        for response, (name, _args) in zip(responses[1:], calls):
            result = response["result"]
            self.assertTrue(result["isError"], name)
            error = result["structuredContent"]["error"]
            self.assertEqual(error["code"],
                             "connector_unavailable", name)
            self.assertIn("connecteur", error["message"])
        self.assertEqual(self.bundle_hash(), before)
        self.assertFalse(
            (Path(self.tmp.name) / ".yourcut-mcp" / "pending").exists())

    def test_canonical_write_requires_signed_approval(self):
        # Écriture canonique vague 2 : sans approbation humaine
        # signée, seule une demande est déposée, rien n'est exécuté.
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.render_batch_create",
            {"project_id": "yc_demo", "expected_revision": 42,
             "idempotency_key": "batch-test",
             "items": [{"preset_id": "yourcut-shorts"},
                       {"preset_id": "yourcut-apercu-rapide"}]},
            "--scope", "quantum:yourcut:write")
        self.assertTrue(result["isError"])
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "approval_required")
        self.assertTrue(error["approval_request_id"].startswith("req_"))
        self.assertEqual(self.bundle_hash(), before)
        # Scope lecture : refusée dès le scope, pas de demande.
        result, _ = self.call_tool(
            "yourcut.render_batch_create",
            {"project_id": "yc_demo", "expected_revision": 42,
             "idempotency_key": "batch-test-2",
             "items": [{"preset_id": "yourcut-shorts"}]})
        self.assertEqual(
            result["structuredContent"]["error"]["code"],
            "insufficient_scope")

    def test_publish_scope_checked_first(self):
        # Lecture seule : publish_create refusée au scope ;
        # publish_metric_get (lecture) rend connector_unavailable.
        result, _ = self.call_tool("yourcut.publish_create", {})
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "insufficient_scope")
        self.assertEqual(error["missing_scope"],
                         "quantum:yourcut:write")
        result, _ = self.call_tool(
            "yourcut.publish_metric_get",
            {"project_id": "yc_demo", "platform": "youtube",
             "account_id": "nlox", "remote_id": "vid123"})
        self.assertEqual(result["structuredContent"]["error"]["code"],
                         "connector_unavailable")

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
                "yourcut.clip_trim",
                {**FORGED_PLAN, "clip_id": "clip_1",
                 "duration_ms": 1000, **extra},
                "--scope", "quantum:yourcut:write")
            self.assertTrue(result["isError"], extra)
            self.assertEqual(
                result["structuredContent"]["error"]["code"],
                "invalid_argument", extra)

    def test_enhanced_approval_tool_named_in_refusal(self):
        # Voix routée vers l'adaptateur média mais non provisionnée
        # par l'hôte dans ce lancement stdio : refus honnête
        # write_not_available (pas de demande d'approbation pour une
        # action impossible), niveau renforcée nommé.
        result, _ = self.call_tool(
            "yourcut.voice_generate",
            {"project_id": "yc_demo", "expected_revision": 42,
             "idempotency_key": "voice-test", "text": "Bonjour",
             "voice_id": "ff_siwis", "language": "fr"},
            "--scope", "quantum:yourcut:write")
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "write_not_available")
        self.assertEqual(error["approval_level"], "enhanced")
        self.assertFalse(
            (Path(self.tmp.name) / ".yourcut-mcp" / "pending").exists())

    def test_media_tools_refused_by_frozen_registry(self):
        # Porte du registre : les 6 outils médias hors cœur 72, un
        # alias de migration et un nom inventé sont refusés typé,
        # jamais exécutés, aucune approbation déposée.
        before = self.bundle_hash()
        names = MEDIA_REFUSED_TOOLS + ["yourcut.scope_read",
                                       "yourcut.outil_invente"]
        messages = [initialize(), INITIALIZED] + [
            req(i + 2, "tools/call", {"name": name, "arguments": {}})
            for i, name in enumerate(names)]
        responses, _ = self.run_server(
            messages, "--scope", "quantum:yourcut:write")
        for response, name in zip(responses[1:], names):
            result = response["result"]
            self.assertTrue(result["isError"], name)
            error = result["structuredContent"]["error"]
            self.assertEqual(error["code"], "tool_not_in_registry",
                             name)
            self.assertIn(name, error["message"])
        self.assertEqual(self.bundle_hash(), before)
        self.assertFalse(
            (Path(self.tmp.name) / ".yourcut-mcp" / "pending").exists())
        # Scope d'abord : un client lecture seule ne sonde pas une
        # écriture média refusée.
        result, _ = self.call_tool("yourcut.captions_transcribe",
                                   {"asset_id": "asset_1"})
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "insufficient_scope")
        self.assertEqual(error["missing_scope"],
                         "quantum:yourcut:write")

    def test_render_create_requires_human_approval(self):
        # Rendu branché : sans approbation humaine, seule une demande
        # est déposée (approval_required), rien n'est rendu ni écrit
        # dans le bundle.
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.render_create",
            {"project_id": "yc_demo", "preset_id": "yourcut-shorts",
             "expected_revision": 42, "idempotency_key": "render-test"},
            "--scope", "quantum:yourcut:write")
        self.assertTrue(result["isError"])
        error = result["structuredContent"]["error"]
        self.assertEqual(error["code"], "approval_required")
        self.assertTrue(error["approval_request_id"].startswith("req_"))
        self.assertEqual(self.bundle_hash(), before)

    def test_plan_preview_real_no_mutation(self):
        before = self.bundle_hash()
        result, _ = self.call_tool(
            "yourcut.plan_preview",
            {"project_id": "yc_demo", "expected_revision": 42,
             "operations": [{"op": "caption.set", "params": {
                 "caption_id": "cue_1", "start_ms": 0, "end_ms": 1000,
                 "text": "Bonjour"}}],
             "summary_fr": "Ajouter un sous-titre"},
            "--scope", "quantum:yourcut:write")
        self.assertFalse(result["isError"], result)
        preview = result["structuredContent"]
        self.assertTrue(preview["plan_hash"].startswith("sha256:"))
        self.assertEqual(preview["base_revision"], 42)
        self.assertEqual(preview["result_revision"], 43)
        self.assertFalse(preview["approved"])
        self.assertEqual(preview["approval"]["status"],
                         "pending_human_approval")
        # Zéro mutation du bundle ; demande déposée localement.
        self.assertEqual(self.bundle_hash(), before)
        pending = (Path(self.tmp.name) / ".yourcut-mcp" / "pending"
                   / f"{preview['plan_id']}.json")
        self.assertTrue(pending.is_file())
        # Et sans scope write, plan_preview est refusé dès le scope.
        result, _ = self.call_tool(
            "yourcut.plan_preview",
            {"project_id": "yc_demo", "expected_revision": 42,
             "operations": [{"op": "caption.set", "params": {
                 "caption_id": "cue_1", "start_ms": 0, "end_ms": 1000,
                 "text": "Bonjour"}}]})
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
