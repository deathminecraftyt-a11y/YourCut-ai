"""Ducking/normalisation/music_analyze : mesures durée réelle.

Agent 12 vague 2 (constats agent-04) : voix synthétique présente
seulement 2,5-4,5 s dans 6 s — l'ancienne fenêtre (0, 1 s) aurait
mesuré le silence. Ici la fenêtre détectée doit être ~2,5-4,5 s,
la réduction musique sous voix forte, le changement hors voix
~0 dB, et band_power_top exposé par music_analyze.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

TICKS = 254_016_000_000


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class DuckingMesuresVague2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        bundle = self.root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        self.bundle = bundle
        # Musique continue 6 s ; voix seulement 2,5-4,5 s.
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "sine=frequency=220:sample_rate=48000:duration=6",
             "-f", "lavfi",
             "-i", "sine=frequency=330:sample_rate=48000:duration=6",
             "-filter_complex",
             "[0:a][1:a]amix=inputs=2:normalize=0,volume=0.6,"
             "pan=stereo|c0=c0|c1=c0[m]",
             "-map", "[m]", "-c:a", "pcm_s16le",
             str(bundle / "media" / "music.wav")],
            check=True, timeout=60)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "sine=frequency=1000:sample_rate=48000:duration=6",
             "-af", "volume='if(between(t,2.5,4.5),1.4,0)':eval=frame",
             "-c:a", "pcm_s16le", str(bundle / "media" / "voice.wav")],
            check=True, timeout=60)

        def asset(asset_id, filename):
            path = bundle / "media" / filename
            return {"id": asset_id, "kind": "audio",
                    "sha256": hashlib.sha256(
                        path.read_bytes()).hexdigest(),
                    "paths": [f"media/{filename}"]}
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Ducking mesures",
            "revision": 3, "settings": {"width": 180, "height": 320},
            "documents": [],
            "assets": [asset("voice_1", "voice.wav"),
                       asset("music_1", "music.wav")],
            "timelines": [{"id": "tl1", "name": "Principale",
                           "clips": []}],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ, {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        from yourcut.mcp.server import McpServer
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-ducking-mesures"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_call(self, name, args):
        from yourcut.mcp.agent_loop import ApprovalInbox
        payload, is_error = self.call(name, args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def base(self, key):
        return {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key}

    def test_ducking_fenetre_reelle_voix_a_2_5s(self):
        payload = self.approved_call(
            "yourcut.audio_ducking_create",
            {**self.base("duck-mesures"), "voice_asset_id": "voice_1",
             "music_asset_id": "music_1"})
        m = payload["measurements"]
        print(f"\n[real] ducking measurements : "
              f"{json.dumps(m, ensure_ascii=False)}")
        # Fenêtre mesurée là où est la voix, pas (0, 1 s).
        self.assertAlmostEqual(m["voice_window"]["start_s"], 2.5,
                               delta=0.2)
        self.assertAlmostEqual(m["voice_window"]["duration_s"], 2.0,
                               delta=0.3)
        self.assertIsNotNone(m["quiet_window"])
        # Réduction forte sous voix, ~0 hors voix (vrai sidechain).
        self.assertGreaterEqual(m["music_reduction_db"], 6.0)
        self.assertIsNotNone(m["quiet_change_db"])
        self.assertLessEqual(abs(m["quiet_change_db"]), 1.0)
        self.assertAlmostEqual(m["voice_duration_s"], 6.0, delta=0.1)
        self.assertTrue(m["detached_artifact"])
        self.assertFalse(m["attached_to_timeline"])

    def test_fenetre_explicite_hors_duree_refusee_avant_approbation(self):
        payload, is_error = self.call(
            "yourcut.audio_ducking_create",
            {**self.base("duck-hors-duree"),
             "voice_asset_id": "voice_1", "music_asset_id": "music_1",
             "voice_window_start_s": 5.5,
             "voice_window_duration_s": 2.0})
        self.assertTrue(is_error, payload)
        self.assertNotEqual(payload["error"]["code"],
                            "approval_required", payload)

    def test_music_analyze_expose_bandes(self):
        payload, is_error = self.call(
            "yourcut.music_analyze",
            {"project_id": "yc_demo", "asset_id": "music_1"})
        self.assertFalse(is_error, payload)
        self.assertIn("band_power_top", payload)
        self.assertIn("band_legend", payload)
        self.assertEqual(len(payload["band_power_top"]),
                         len(payload["accent_power_top"]))
        for _t, shares, kind, conf in payload["band_power_top"]:
            self.assertEqual(len(shares), 6)
            self.assertIn(kind, ("kick", "snare", "hat", "accent"))
            self.assertTrue(0.0 <= conf <= 1.0)


if __name__ == "__main__":
    unittest.main()
