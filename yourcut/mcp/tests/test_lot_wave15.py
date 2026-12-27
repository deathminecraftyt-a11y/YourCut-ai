"""Lot wave50-15 (2026-12-27) — génération IA locale, appel MCP réel.

602 musique / 603 bruitages : audio_bounce_create source_kind=
music|sfx (synthèse procédurale locale seedée, WAV mesuré publié).
604 voix / 605 narration : voice_synthesize engine=local_formant
(ffmpeg/libflite, anglais) ; 606 clonage autorisé : refus honnête
sans consentement signé + runner Pocket hôte (jamais déclarés).
613 montage auto / 616 montage transcript / 621 hésitations /
622 répétitions : captions_generate mode=... (silences mesurés +
mots horodatés), artefact JSON + plan_operations consommé par
yourcut.plan_preview. Aucun cloud, aucune clé.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
WORDS = [
    {"word": "Bonjour", "start_ms": 0, "end_ms": 500},
    {"word": "euh", "start_ms": 600, "end_ms": 900},
    {"word": "je", "start_ms": 1000, "end_ms": 1200},
    {"word": "je", "start_ms": 1250, "end_ms": 1450},
    {"word": "vais", "start_ms": 1500, "end_ms": 1800},
    {"word": "bien", "start_ms": 1900, "end_ms": 2200},
    {"word": "merci", "start_ms": 3500, "end_ms": 3900},
]


def _ff(*argv):
    subprocess.run([FFMPEG, "-y", "-v", "error", *argv], check=True,
                   capture_output=True, timeout=120)


@unittest.skipUnless(FFMPEG, "ffmpeg requis")
class LotWave15Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave15-")
        bundle = Path(self.root) / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        # Vidéo 6 s : son 0-2 s, silence 2-4 s, son 4-6 s.
        _ff("-f", "lavfi", "-i",
            "color=c=blue:size=320x180:rate=10:duration=6",
            "-f", "lavfi", "-i",
            "sine=frequency=440:sample_rate=48000:duration=6",
            "-af", "volume=0:enable='between(t,2,4)'",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest",
            str(bundle / "media" / "rush.mp4"))
        _ff("-f", "lavfi", "-i",
            "sine=frequency=220:sample_rate=44100:duration=4",
            "-ac", "1", "-c:a", "pcm_s16le",
            str(bundle / "media" / "ref.wav"))
        assets = []
        for asset_id, kind, rel in (
                ("asset_rush", "video", "media/rush.mp4"),
                ("asset_ref", "audio", "media/ref.wav")):
            assets.append({
                "id": asset_id, "kind": kind, "paths": [rel],
                "sha256": hashlib.sha256(
                    (bundle / rel).read_bytes()).hexdigest()})
        doc = {"format": "yourcut.project", "schema_version": 1,
               "project_id": "yc_demo", "name": "Démo",
               "revision": 3,
               "settings": {"width": 320, "height": 180,
                            "fps": {"num": 10, "den": 1}},
               "assets": assets,
               "timelines": [{"id": "tl_1", "name": "Principal",
                              "clips": []}],
               "history": {"head": None, "operations": []}}
        (bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.bundle = bundle
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return r["result"]["structuredContent"]

    def write(self, name, args, key):
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key, **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def artifact_file(self, artifact):
        path = self.bundle / "exports" / (
            f"{artifact['artifact_id']}.{artifact['format']}")
        self.assertTrue(path.is_file(), path)
        self.assertEqual(
            hashlib.sha256(path.read_bytes()).hexdigest(),
            artifact["sha256"].removeprefix("sha256:"))
        return path

    def test_602_603_musique_bruitages(self):
        music = self.write("yourcut.audio_bounce_create", {
            "source_kind": "music", "music_style": "energetic",
            "duration_s": 4.0, "bpm": 120, "seed": 7}, "w15-music")
        self.assertEqual(music["artifact"]["kind"],
                         "generated_music")
        self.artifact_file(music["artifact"])
        self.assertAlmostEqual(
            music["measurements"]["duration_s"], 4.0, delta=0.05)
        self.assertGreater(music["measurements"]["peak_dbfs"], -20)
        sfx = self.write("yourcut.audio_bounce_create", {
            "source_kind": "sfx", "sfx_type": "whoosh",
            "duration_s": 1.5, "seed": 3}, "w15-sfx")
        self.assertEqual(sfx["artifact"]["kind"], "generated_sfx")
        self.artifact_file(sfx["artifact"])
        again = self.write("yourcut.audio_bounce_create", {
            "source_kind": "sfx", "sfx_type": "whoosh",
            "duration_s": 1.5, "seed": 3}, "w15-sfx-2")
        self.assertEqual(again["artifact"]["sha256"],
                         sfx["artifact"]["sha256"])  # déterministe

    def test_604_605_voix_narration_locale(self):
        voice = self.write("yourcut.voice_synthesize", {
            "engine": "local_formant", "purpose": "voice",
            "text": "Hello from YourCut.", "voice_id": "kal",
            "language": "en"}, "w15-voice")
        self.assertEqual(voice["artifact"]["kind"], "voice")
        self.artifact_file(voice["artifact"])
        self.assertGreater(voice["measurements"]["duration_s"], 0.5)
        self.assertIn("disclosure",
                      str(voice["measurements"]).lower())
        narration = self.write("yourcut.voice_synthesize", {
            "engine": "local_formant", "purpose": "narration",
            "text": "First sentence here. Second sentence follows.",
            "voice_id": "slt", "language": "en"}, "w15-narration")
        self.assertEqual(narration["artifact"]["kind"], "narration")
        self.assertEqual(
            len(narration["measurements"]["segments"]), 2)
        # Français en formant local : refus honnête avant approbation.
        fr = self.call("yourcut.voice_synthesize", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w15-fr", "engine": "local_formant",
            "text": "Bonjour le monde.", "voice_id": "kal",
            "language": "fr"})
        self.assertEqual(fr["error"]["code"], "engine_unavailable")
        self.assertIn("Kokoro", fr["error"]["message"])

    def test_606_clonage_refus_honnete_sans_consentement_hote(self):
        got = self.call("yourcut.voice_synthesize", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w15-clone",
            "engine": "clone_authorized", "purpose": "narration",
            "text": "Bonjour.", "voice_id": "ff_siwis",
            "language": "fr", "reference_asset_id": "asset_ref",
            "voice_profile_id": "profile_1"})
        self.assertEqual(got["error"]["code"], "engine_unavailable")
        self.assertIn("consentement signé", got["error"]["message"])
        self.assertNotIn("approval_request_id", got["error"])

    def test_621_622_hesitations_repetitions(self):
        hes = self.write("yourcut.captions_generate", {
            "asset_id": "asset_rush", "mode": "hesitations",
            "words": WORDS}, "w15-hes")
        kinds = {h["kind"] for h in hes["hesitations"]}
        self.assertEqual(kinds, {"filler", "pause"})
        self.artifact_file(hes["artifact"])
        rep = self.write("yourcut.captions_generate", {
            "asset_id": "asset_rush", "mode": "repetitions",
            "words": WORDS}, "w15-rep")
        self.assertEqual(len(rep["repetitions"]), 1)
        self.assertEqual(rep["repetitions"][0]["cut_word_indexes"],
                         [2])

    def test_616_montage_transcript_plan_consomme(self):
        got = self.write("yourcut.captions_generate", {
            "asset_id": "asset_rush", "mode": "transcript_edit",
            "words": WORDS, "remove_word_indexes": [5],
            "remove_hesitations": True,
            "remove_repetitions": True}, "w15-transcript")
        self.assertLess(got["duration_after_ms"],
                        got["duration_before_ms"])
        self.assertTrue({1, 2, 5} <=
                        set(got["removed_word_indexes"]))
        self.artifact_file(got["artifact"])
        preview = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 3,
            "operations": got["plan_operations"],
            "summary_fr": "Montage transcript wave15"})
        self.assertNotIn("error", preview, preview)
        self.assertIn("plan_id", preview)

    def test_613_montage_auto_silences_plan_consomme(self):
        got = self.write("yourcut.captions_generate", {
            "asset_id": "asset_rush", "mode": "auto_edit"},
            "w15-auto")
        self.assertTrue(got["silence_proposals"], got)
        self.assertLess(got["duration_after_ms"],
                        got["duration_before_ms"] - 1000)
        clips = [op for op in got["plan_operations"]
                 if op["op"] == "clip.add"]
        self.assertGreaterEqual(len(clips), 2)
        preview = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 3,
            "operations": got["plan_operations"],
            "summary_fr": "Montage auto wave15"})
        self.assertNotIn("error", preview, preview)
        self.assertIn("plan_hash", preview)


if __name__ == "__main__":
    unittest.main()
