"""Lot wave42 (2026-12-27) — moteur_separe, appel MCP réel.

IDs MATRICE lus : 532-536 stems, 557 transcription, 559
reconnaissance vocale, 560 locuteurs, 569/570 sous-titres, 608
doublage. Aucun nouvel outil (131) : captions_generate (tâches
faster-whisper), audio_dialogue_restore_create (stems/locuteur),
voice_synthesize (doublage), system_capability_list (rapport).
Sur cette machine aucun moteur séparé n'est provisionné
(venv/poids whisper et Kokoro absents, Demucs/Spleeter/pyannote/
traduction absents) : chaque tâche refuse typé
``engine_unavailable`` + ``non_promotable`` avant approbation.
Le seul succès ci-dessous utilise un worker factice injecté par
l'environnement de test : il prouve le câblage MCP -> artefact
fichier (task/matrice_id/transcript), PAS le moteur réel, et ne
promeut aucune fonctionnalité.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

IDS = [532, 533, 534, 535, 536, 557, 559, 560, 569, 570, 608]
STEMS = [("separate_voice_music", 532),
         ("separate_instruments", 533),
         ("extract_voice", 534), ("extract_music", 535),
         ("extract_sfx", 536), ("speaker_identify", 560)]
WHISPER = [("transcribe", 557), ("speech_recognize", 559),
           ("captions_generate", 569), ("captions_auto", 570)]
ENV_KEYS = ("YOURCUT_CAPTIONS_PYTHON", "YOURCUT_CAPTIONS_MODEL_DIR",
            "YOURCUT_KOKORO_PYTHON", "YOURCUT_KOKORO_MODEL_DIR")


def _no_engines():
    env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
    return mock.patch.dict(os.environ, env, clear=True)


@unittest.skipUnless(shutil.which("ffmpeg")
                     and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class LotWave42Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave42-")
        self.addCleanup(shutil.rmtree, self.root, True)
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        self.bundle = bundle
        voice = bundle / "media" / "voice.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=2", "-ar", "48000",
             "-ac", "2", str(voice)], check=True, timeout=60)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo wave42",
            "revision": 5, "settings": {"width": 1080,
                                        "height": 1920},
            "documents": [],
            "assets": [{"id": "voice_1", "kind": "audio",
                        "sha256": hashlib.sha256(
                            voice.read_bytes()).hexdigest(),
                        "paths": ["media/voice.wav"]}],
            "timelines": [{"id": "tl1", "name": "Principale",
                           "clips": []}],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.n = 0

    def call(self, name, args=None):
        r = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args or {}}})
        return r["result"]["structuredContent"]

    def base(self):
        self.n += 1
        return {"project_id": "yc_demo", "expected_revision": 5,
                "idempotency_key": f"wave42-{self.n}"}

    def write(self, name, args):
        args = {**self.base(), **args}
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

    def assert_refusal(self, got, matrice_id):
        err = got.get("error") or {}
        self.assertEqual(err.get("code"), "engine_unavailable", got)
        self.assertIn(f"id={matrice_id}", err["message"])
        self.assertIn("non_promotable", err["message"])
        self.assertNotIn("approval_request_id", err)

    def test_aucun_nouvel_outil(self):
        listed = self.srv.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
            "params": {}})["result"]["tools"]
        self.assertEqual(len(listed), 169)
        by_name = {t["name"]: t for t in listed}
        # Wave6 transcription : tâches étendues 560/663/608/1305
        # (mode=supplied_transcript seulement, automatique refusé).
        self.assertEqual(
            by_name["yourcut.captions_generate"]["inputSchema"]
            ["properties"]["task"]["enum"],
            ["transcribe", "speech_recognize", "speaker_identify",
             "captions_generate", "captions_auto",
             "agent_captions", "ai_dubbing",
             "provider_integration"])
        self.assertIn(
            "speaker_identify",
            by_name["yourcut.audio_dialogue_restore_create"]
            ["inputSchema"]["properties"]["separation_task"]
            ["enum"])
        self.assertIn(
            "ai_dubbing",
            by_name["yourcut.voice_synthesize"]["inputSchema"]
            ["properties"]["task"]["enum"])

    def test_capacites_moteurs_separes_honnetes(self):
        with _no_engines():
            got = self.call("yourcut.system_capability_list",
                            {"include_separate_engines": True})
        self.assertNotIn("error", got, got)
        report = got["separate_engines"]
        self.assertEqual(report["ids"], IDS)
        for row in report["tasks"]:
            self.assertFalse(row["promotable"], row)
            self.assertFalse(row["provisioned"], row)
            self.assertTrue(row["missing"], row)
            # Aucun chemin local exposé.
            self.assertNotIn(self.root, json.dumps(row))
        by_id = {r["matrice_id"]: r for r in report["tasks"]}
        for matrice_id in (557, 559, 569, 570):
            self.assertTrue(by_id[matrice_id]["code_present"])
            self.assertEqual(by_id[matrice_id]["status"],
                             "code_present_not_provisioned")
        for matrice_id in (532, 533, 534, 535, 536, 560):
            self.assertFalse(by_id[matrice_id]["code_present"])
            self.assertIn(by_id[matrice_id]["status"],
                          ("engine_absent",
                           "engine_detected_not_wired"))
        self.assertEqual(by_id[608]["status"],
                         "components_missing")
        bad = self.call("yourcut.system_capability_list",
                        {"include_separate_engines": "oui"})
        self.assertEqual(bad["error"]["code"], "invalid_argument")

    def test_refus_locuteur_560_stems_dsp_wave6(self):
        # Wave6 AUDIO-SEP : 532-536 = séparation DSP locale réelle
        # (premier appel = approbation demandée, plus un refus
        # moteur) ; seul 560 locuteurs reste engine_unavailable.
        with _no_engines():
            for task, matrice_id in STEMS:
                got = self.call(
                    "yourcut.audio_dialogue_restore_create",
                    {**self.base(), "asset_id": "voice_1",
                     "separation_task": task})
                if task == "speaker_identify":
                    self.assert_refusal(got, matrice_id)
                else:
                    self.assertEqual(
                        (got.get("error") or {}).get("code"),
                        "approval_required", (task, got))
        # Aucun artefact produit sans approbation.
        exports = self.bundle / "exports"
        self.assertFalse(exports.is_dir()
                         and any(exports.iterdir()))

    def test_refus_whisper_557_559_569_570(self):
        with _no_engines():
            for task, matrice_id in WHISPER:
                got = self.call(
                    "yourcut.captions_generate",
                    {**self.base(), "asset_id": "voice_1",
                     "task": task, "language": "fr"})
                self.assert_refusal(got, matrice_id)

    def test_refus_doublage_608(self):
        with _no_engines():
            got = self.call(
                "yourcut.voice_synthesize",
                {**self.base(), "task": "ai_dubbing",
                 "asset_id": "voice_1", "target_language": "en",
                 "text": "Bonjour tout le monde",
                 "voice_id": "ff_siwis", "language": "fr"})
        self.assert_refusal(got, 608)
        self.assertIn("traduction", got["error"]["message"])

    def test_tache_invalide_refusee(self):
        got = self.call("yourcut.captions_generate",
                        {**self.base(), "asset_id": "voice_1",
                         "task": "separate_voice_music"})
        self.assertEqual(got["error"]["code"], "invalid_argument")

    def test_cablage_captions_artefact_worker_factice(self):
        # Câblage seulement : worker factice + snapshot factice,
        # comme le test historique captions_generate. Ne prouve
        # ni faster-whisper ni une voix réelle, ne promeut rien.
        worker = Path(self.root) / "fake_whisper.py"
        worker.write_text(
            f"#!{sys.executable}\n"
            "import json, pathlib, sys\n"
            "out = pathlib.Path(sys.argv[sys.argv.index("
            "'--out-dir') + 1])\n"
            "(out / 'captions.json').write_text(json.dumps({"
            "'captions': [{'start_s': 0, 'end_s': 0.5,"
            " 'text': 'bonjour'}], 'qa': {}}))\n"
            "(out / 'captions.srt').write_text('1\\n')\n"
            "(out / 'captions.vtt').write_text('WEBVTT\\n')\n"
            "(out / 'words.json').write_text('{}')\n",
            encoding="utf-8")
        worker.chmod(0o755)
        model_dir = Path(self.root) / "whisper"
        snap = (model_dir
                / "models--Systran--faster-whisper-small"
                / "snapshots" / "rev")
        snap.mkdir(parents=True)
        (snap / "model.bin").write_bytes(b"fake")
        with mock.patch.dict(os.environ, {
                "YOURCUT_CAPTIONS_PYTHON": str(worker),
                "YOURCUT_CAPTIONS_MODEL_DIR": str(model_dir)}):
            done = self.write("yourcut.captions_generate", {
                "asset_id": "voice_1", "task": "transcribe",
                "language": "fr"})
        self.assertEqual(done["task"], "transcribe")
        self.assertEqual(done["matrice_id"], 557)
        self.assertEqual(done["transcript"], "bonjour")
        # Fichier artefact réel (pas le sidecar) : hash revérifié.
        artifact = (self.bundle / "exports"
                    / done["artifact"]["file_name"])
        self.assertTrue(artifact.is_file(), done["artifact"])
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                artifact.read_bytes()).hexdigest(),
            done["artifact"]["sha256"])
        payload = json.loads(artifact.read_text(encoding="utf-8"))
        self.assertEqual(payload["task"], "transcribe")
        self.assertEqual(payload["matrice_id"], 557)
        self.assertEqual(payload["transcript"], "bonjour")
        sidecar = json.loads((
            self.bundle / "exports"
            / (done["artifact"]["artifact_id"] + ".json")
        ).read_text(encoding="utf-8"))
        self.assertEqual(sidecar["measurements"]["matrice_id"], 557)
        self.assertEqual(sidecar["file_name"],
                         done["artifact"]["file_name"])

    def test_restore_dialogue_defaut_toujours_reel(self):
        done = self.write("yourcut.audio_dialogue_restore_create",
                          {"asset_id": "voice_1", "hum_hz": 50})
        artifact = (self.bundle / "exports"
                    / (done["artifact"]["artifact_id"] + ".wav"))
        self.assertTrue(artifact.is_file(), done["artifact"])
        self.assertGreater(artifact.stat().st_size, 0)
        self.assertEqual(done["params"]["separation_task"],
                         "restore_dialogue")


if __name__ == "__main__":
    unittest.main()
