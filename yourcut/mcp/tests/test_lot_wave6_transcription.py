"""Lot wave6 transcription (2026-12-27) — IDs 557, 559, 560,
569, 570, 663, 608, 1305.

Aucun moteur ASR local présent mesuré (faster-whisper/whisper/
vosk/torch absents, aucun poids/provisionnement, ffmpeg sans
filtre whisper) : rien installé de lourd, aucun cloud.
Automatique = refus typé avant approbation, non promu.
Prouvé par appel MCP réel + mesure : pipeline complet depuis
transcription fournie (segments horodatés + locuteurs) via
yourcut.captions_generate mode=supplied_transcript existant
(0 nouvel outil, 169 inchangés) — transcript, locuteurs, cues
SRT/VTT/QA, plan agent, doublage dictionnaire+flite, registre
de fournisseurs. matrix_promotable=false pour les 8 IDs.
"""
import hashlib
import json
import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
SEGMENTS = [
    {"start_ms": 0, "end_ms": 1600, "speaker": "MARIE",
     "text": "bonjour le monde"},
    {"start_ms": 2000, "end_ms": 4200, "speaker": "PAUL",
     "text": "la montagne est belle et le soleil brille "
             "sur la maison de mon ami"},
    {"start_ms": 4600, "end_ms": 6000, "speaker": "MARIE",
     "text": "merci mon ami"}]


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    media = bundle / "media"
    media.mkdir(parents=True)
    sr = 16000
    frames = []
    for i in range(sr * 6):
        t = i / sr
        freq = 180 if t < 1.6 or t >= 4.6 else 120
        amp = 0.4 if (t < 1.6 or 2.0 <= t < 4.2
                      or t >= 4.6) else 0.0
        frames.append(struct.pack(
            "<h", int(amp * 30000
                      * math.sin(2 * math.pi * freq * t))))
    with wave.open(str(media / "voix.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(b"".join(frames))
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave6Transcription",
        "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_voix", "kind": "audio",
                    "name": "voix",
                    "sha256": hashlib.sha256(
                        (media / "voix.wav").read_bytes()
                    ).hexdigest(),
                    "paths": ["media/voix.wav"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": []}],
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": []}
    (bundle / "yourcut.json").write_text(
        json.dumps(doc), encoding="utf-8")
    return bundle


class _Mcp:
    def __init__(self, root, bundle):
        self.root, self.bundle = Path(root), bundle
        self.srv = McpServer(root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize", "params": {
                             "protocolVersion": "2025-06-18"}})
        self.mid = 0

    def call(self, args):
        self.mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self.mid,
                             "method": "tools/call", "params": {
                                 "name":
                                 "yourcut.captions_generate",
                                 "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def revision(self):
        return json.loads((self.bundle / "yourcut.json")
                          .read_text())["revision"]

    def exports(self):
        d = self.bundle / "exports"
        return len(list(d.iterdir())) if d.is_dir() else 0

    def args(self, key, **extra):
        return {"project_id": "yc_demo",
                "asset_id": "asset_voix",
                "expected_revision": self.revision(),
                "idempotency_key": f"wave6-{key}", **extra}

    def approved(self, key, **extra):
        args = self.args(key, **extra)
        payload, err = self.call(args)
        assert err and payload["error"]["code"] == \
            "approval_required", payload
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, err = self.call(
            {**args, "approval_request_id": req})
        assert not err, payload
        return payload

    def refused(self, key, code, **extra):
        rev, exp = self.revision(), self.exports()
        payload, err = self.call(self.args(key, **extra))
        assert err, payload
        assert payload["error"]["code"] == code, payload
        assert "approval_request_id" not in payload["error"]
        assert self.revision() == rev
        assert self.exports() == exp
        return payload

    def artifact_text(self, artifact):
        path = self.bundle / "exports" / (
            artifact.get("file_name")
            or artifact["artifact_id"] + "."
            + artifact["format"])
        assert path.is_file(), artifact
        assert "sha256:" + hashlib.sha256(
            path.read_bytes()).hexdigest() == artifact["sha256"]
        return path

    def close(self):
        self.srv.close()


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave6TranscriptionTest(unittest.TestCase):
    def test_pipeline_fourni_et_refus_automatique(self):
        with tempfile.TemporaryDirectory() as root:
            bundle = _bundle(root)
            mcp = _Mcp(root, bundle)
            try:
                r = mcp.srv.handle({"jsonrpc": "2.0", "id": 999,
                                    "method": "tools/list",
                                    "params": {}})
                names = [t["name"]
                         for t in r["result"]["tools"]]
                self.assertEqual(len(names), 169, names)

                # Automatique sans moteur : refus avant
                # approbation, aucun artefact (557/559/569/570
                # + tâches 560/663/608/1305 en mode captions).
                for task in ("transcribe", "speech_recognize",
                             "captions_generate", "captions_auto",
                             "speaker_identify", "agent_captions",
                             "ai_dubbing", "provider_integration"):
                    mcp.refused(f"auto-{task}",
                                "engine_unavailable", task=task)
                # Fournisseurs non provisionnés (1305) : refus
                # typé, aucun cloud, aucune clé acceptée.
                for provider in ("faster_whisper_local",
                                 "whisper_cpp", "vosk_local",
                                 "external_byok"):
                    payload = mcp.refused(
                        f"prov-{provider}", "engine_unavailable",
                        mode="supplied_transcript",
                        transcription_provider=provider,
                        transcript_segments=SEGMENTS)
                    self.assertIn(provider,
                                  payload["error"]["message"])
                # Segments invalides : refus avant approbation.
                mcp.refused("overlap", "invalid_argument",
                            mode="supplied_transcript",
                            transcript_segments=[
                                SEGMENTS[0],
                                {**SEGMENTS[1], "start_ms": 1000}])
                mcp.refused("beyond", "invalid_argument",
                            mode="supplied_transcript",
                            transcript_segments=[
                                {**SEGMENTS[0], "end_ms": 99999}])
                mcp.refused("empty", "invalid_argument",
                            mode="supplied_transcript",
                            transcript_segments=[])

                # Pipeline fourni complet, une tâche par ID.
                expected = {"transcribe": 557,
                            "speech_recognize": 559,
                            "speaker_identify": 560,
                            "captions_generate": 569,
                            "captions_auto": 570,
                            "agent_captions": 663,
                            "provider_integration": 1305}
                for task, matrice_id in expected.items():
                    payload = mcp.approved(
                        task, task=task,
                        mode="supplied_transcript",
                        transcript_segments=SEGMENTS)
                    self.assertEqual(payload["matrice_id"],
                                     matrice_id)
                    self.assertFalse(payload["automatic"])
                    self.assertFalse(
                        payload["matrix_promotable"])
                    self.assertEqual(payload["provider"],
                                     "supplied")
                    self.assertIn("bonjour le monde",
                                  payload["transcript"])
                    # 560 : locuteurs fournis agrégés mesurés.
                    speakers = {s["speaker"]: s
                                for s in payload["speakers"]}
                    self.assertEqual(
                        speakers["MARIE"]["speaking_ms"], 3000)
                    self.assertEqual(
                        speakers["PAUL"]["speaking_ms"], 2200)
                    self.assertAlmostEqual(
                        speakers["MARIE"]["share"]
                        + speakers["PAUL"]["share"], 1.0,
                        places=3)
                    self.assertEqual(
                        len(payload["speaker_changes"]), 2)
                    # 569/570 : cues/QA mesurés, aucun overlap.
                    qa = payload["qa"]
                    self.assertEqual(qa["overlaps"], 0)
                    self.assertGreaterEqual(qa["cues"], 3)
                    self.assertEqual(qa["speech_ms"], 5200)
                    self.assertLessEqual(
                        qa["max_chars_per_cue"], 84)
                    # 663 : plan agent fait/restant + opérations.
                    steps = {s["step"]: s["status"] for s in
                             payload["agent_plan"]["steps"]}
                    self.assertEqual(steps["chunk_cues_qa"],
                                     "done")
                    self.assertEqual(steps["human_review"],
                                     "pending")
                    self.assertEqual(
                        len(payload["agent_plan"]
                            ["plan_operations"]), qa["cues"])
                    # 1305 : fournisseurs mesurés honnêtes.
                    providers = {p["provider"]: p for p in
                                 payload["providers"]}
                    self.assertTrue(
                        providers["supplied"]["available"])
                    self.assertFalse(
                        providers["external_byok"]["available"])
                    self.assertTrue(
                        providers["external_byok"]["cloud"])
                    # Artefacts JSON+SRT+VTT hash relus + contenu.
                    self.assertEqual(len(payload["artifacts"]), 3)
                    by_fmt = {}
                    for art in payload["artifacts"]:
                        path = mcp.artifact_text(art)
                        by_fmt[art["format"]] = \
                            path.read_text(encoding="utf-8")
                    self.assertIn("MARIE: bonjour le monde",
                                  by_fmt["srt"])
                    self.assertIn("00:00:02,000 -->",
                                  by_fmt["srt"])
                    self.assertTrue(
                        by_fmt["vtt"].startswith("WEBVTT"))
                    self.assertIn("<v PAUL>", by_fmt["vtt"])
                    doc = json.loads(by_fmt["json"])
                    self.assertFalse(doc["automatic"])
                    self.assertEqual(doc["matrice_id"],
                                     matrice_id)

                # 608 : doublage depuis le fourni, mesuré.
                payload = mcp.approved(
                    "dubbing", task="ai_dubbing",
                    mode="supplied_transcript",
                    transcript_segments=SEGMENTS)
                self.assertEqual(payload["matrice_id"], 608)
                dub = payload["dubbing"]
                self.assertGreater(
                    dub["translation_coverage"], 0.5)
                self.assertIn("Hello",
                              dub["dubbed_segments"][0]
                              ["dubbed_text"])
                self.assertAlmostEqual(
                    dub["output_duration_s"], 6.0, delta=0.15)
                self.assertGreater(dub["output_rms"], 0.01)
                self.assertEqual(len(payload["artifacts"]), 4)
                wav_art = [a for a in payload["artifacts"]
                           if a["format"] == "wav"][0]
                path = mcp.artifact_text(wav_art)
                with wave.open(str(path), "rb") as handle:
                    self.assertEqual(handle.getframerate(), 16000)
                    self.assertGreater(handle.getnframes(),
                                       16000 * 5)
            finally:
                mcp.close()


if __name__ == "__main__":
    unittest.main()
