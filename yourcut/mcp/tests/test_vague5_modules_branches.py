"""Vague 5 — branchement des 4 modules validation pure vague 2.

- soundcraft_bounce_qa -> audio_bounce_create (validation avant
  approbation, artefacts confinés, verdict qa) ;
- effectcraft_typed_ops -> effect_catalog + typed_preset
  effect_add/effect_update ;
- effectcraft_color_ops -> effect_catalog.color_ops (gaps honnêtes)
  + validation lut_apply/color_match_apply ;
- render_export_ops -> rollback render_batch_create classé.

Lancer : python3 -m unittest yourcut.mcp.tests.test_vague5_modules_branches -v
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp import soundcraft_tools as sc
from yourcut.mcp.registry_tools import (
    CanonicalToolError, execute_write, validate_write_params)
from yourcut.mcp.server import McpServer
from yourcut.mcp.tests.test_jobs_render_export import make_bundle


class Vague5Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = make_bundle(self.root)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "capabilities": {},
                       "clientInfo": {"name": "test-vague5",
                                      "version": "0"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    # -- typed_ops + color_ops via effect_catalog --------------------
    def test_effect_catalog_sert_typed_et_color_ops(self):
        payload, is_error = self.call("yourcut.effect_catalog", {})
        self.assertFalse(is_error, payload)
        self.assertIn("shake", payload["typed_ops"])
        petit = payload["typed_presets"]["shake_petit"]
        self.assertEqual(petit["effect_kind"], "shake")
        self.assertIn("amplitude_px", petit["params"])
        self.assertNotIn("shake_gros", payload["typed_presets"])
        gros = payload["typed_presets_explicit_only"]["shake_gros"]
        self.assertIn("Non validé par Nlox", gros["note_fr"])
        color = payload["color_ops"]
        self.assertFalse(color["color_grade"]["lumetri_wired"])
        self.assertEqual(color["color_grade"]["timeline_tool"],
                         "yourcut.color_update")
        self.assertIn("gamma",
                      color["color_grade"]["timeline_params"])

    def test_typed_preset_expansion_et_refus(self):
        ops = self.server._operations_for("yourcut.effect_add", {
            "effect_id": "fx1", "clip_id": "clip_1",
            "effect_kind": "shake", "intensity": 0.5,
            "typed_preset": "shake_petit"})
        params = ops[0]["params"]
        self.assertEqual(params["preset"], "nlox_shake_small")
        self.assertIn("amplitude_px", params)
        self.assertNotIn("typed_preset", params)
        # Conflit preset fin + typed_preset : refus, jamais fusion.
        with self.assertRaises(Exception) as ctx:
            self.server._operations_for("yourcut.effect_add", {
                "effect_id": "fx1", "clip_id": "clip_1",
                "effect_kind": "shake", "intensity": 0.5,
                "typed_preset": "shake_petit", "amplitude_px": 9})
        self.assertIn("incompatible", str(ctx.exception))
        # Kind incompatible.
        with self.assertRaises(Exception) as ctx:
            self.server._operations_for("yourcut.effect_add", {
                "effect_id": "fx1", "clip_id": "clip_1",
                "effect_kind": "zoom", "intensity": 0.5,
                "typed_preset": "shake_petit"})
        self.assertIn("pas zoom", str(ctx.exception))

    def test_schema_effect_add_declare_typed_preset(self):
        listed = self.server.handle({
            "jsonrpc": "2.0", "id": 99, "method": "tools/list",
            "params": {}})["result"]["tools"]
        specs = {s["name"]: s for s in listed}
        for name in ("yourcut.effect_add", "yourcut.effect_update"):
            props = specs[name]["inputSchema"]["properties"]
            self.assertIn("typed_preset", props)
            self.assertNotIn("shake_gros",
                             props["typed_preset"]["enum"])

    # -- bounce_qa ----------------------------------------------------
    def test_bounce_validation_avant_approbation(self):
        # Plage > 4 h : refusée par validate_write_params (avant
        # toute demande d'approbation), code typé bounce_qa.
        with self.assertRaises(CanonicalToolError) as ctx:
            validate_write_params("audio_bounce_create", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "bounce-long",
                "mode": "mix", "format": "wav", "bit_depth": 24,
                "normalize": False, "start_s": 0, "end_s": 20000})
        self.assertEqual(ctx.exception.code, "invalid_argument")
        self.assertIn("4 h", ctx.exception.message_fr)
        # stems + preset : combinaison ignorée par le moteur, refus.
        with self.assertRaises(CanonicalToolError) as ctx:
            validate_write_params("audio_bounce_create", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "bounce-stems",
                "mode": "stems", "format": "wav", "bit_depth": 24,
                "normalize": False,
                "loudness_preset": "shorts-youtube"})
        self.assertEqual(ctx.exception.code,
                         "unsupported_combination")

    def test_bounce_qa_verdict_et_artefacts(self):
        audio = self.bundle / "audio"
        audio.mkdir(exist_ok=True)
        (audio / "session.scraft").write_text("{}")
        work = self.root / "work"

        def fake_run(args, *, cwd):
            (work / "bounce.wav").write_bytes(b"RIFF" + b"\0" * 64)
            return ('file.bounce_mix: {"lufs": -14.2, '
                    '"true_peak_db": -1.5, "peak_db": -1.6}')

        with mock.patch.object(sc, "_run_cli", fake_run):
            out = sc.bounce(
                self.bundle, mode="mix", fmt="wav", bit_depth=24,
                loudness_preset="shorts-youtube", normalize=False,
                start_s=None, end_s=None, work_dir=work)
        self.assertEqual(len(out["files"]), 1)
        qa = out["result"]["qa"]
        self.assertEqual(qa["status"], "pass")
        self.assertFalse(qa["remeasured_file"])

        # Fichier .part résiduel : rien de publiable, refus typé.
        work2 = self.root / "work2"

        def fake_run_part(args, *, cwd):
            (work2 / "bounce.wav").write_bytes(b"RIFF" + b"\0" * 64)
            (work2 / "bounce.wav.part").write_bytes(b"x")
            return 'file.bounce_mix: {"lufs": -14.2}'

        with mock.patch.object(sc, "_run_cli", fake_run_part):
            with self.assertRaises(sc.SoundcraftError) as ctx:
                sc.bounce(
                    self.bundle, mode="mix", fmt="wav", bit_depth=24,
                    loudness_preset=None, normalize=False,
                    start_s=None, end_s=None, work_dir=work2)
        self.assertEqual(ctx.exception.code, "engine_error")

    # -- color_ops validation lut/match -------------------------------
    def test_lut_meme_asset_refuse_avant_resolution(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            validate_write_params("lut_apply", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "lut-same",
                "asset_id": "a_video", "lut_asset_id": "a_video",
                "intensity": 1.0})
        self.assertEqual(ctx.exception.code, "same_asset")

    # -- render_export_ops rollback -----------------------------------
    def test_batch_rollback_classe_terminal_et_running(self):
        def starter(clean, index):
            if index == 2:
                raise RuntimeError("démarrage impossible (test)")
            return {"job_id": f"job_test_{index}"}

        statuses = {"job_test_0": {"status": "succeeded"},
                    "job_test_1": {"status": "running"}}
        params = validate_write_params(
            "render_batch_create", self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": "batch-vague5",
                "items": [{"preset_id": "yourcut-shorts"},
                          {"preset_id": "yourcut-apercu-rapide"},
                          {"preset_id": "yourcut-shorts",
                           "priority": 1}]})
        with self.assertRaises(CanonicalToolError) as ctx:
            execute_write(
                "render_batch_create", self.root, params,
                render_starter=starter,
                render_canceller=lambda jid: statuses[jid])
        msg = ctx.exception.message_fr
        self.assertIn("déjà terminés avant annulation", msg)
        self.assertIn("job_test_0", msg)
        self.assertIn("annulation demandée", msg)
        self.assertIn("job_test_1", msg)
        self.assertIn("annulés prouvés (rollback) : aucun", msg)


if __name__ == "__main__":
    unittest.main()
