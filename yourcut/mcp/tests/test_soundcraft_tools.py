"""SoundCraft DAW branché MCP : session, édition pro, bounce réels.

Moteur réel craft/soundcraft (soundcraft-cli) sur bundle fixture et
asset synthétique ffmpeg. Skip honnête si le binaire est absent
(image sans moteur) : jamais de faux succès.
"""
import hashlib
import json
import pathlib
import subprocess
import tempfile
import unittest

from yourcut.mcp import soundcraft_tools as sc
from yourcut.mcp.registry_tools import (
    CanonicalToolError, CanonicalTools, execute_write,
    validate_write_params)
from yourcut.mcp.tests.test_registry_tools import make_bundle

HAS_ENGINE = sc.find_binary() is not None
HAS_FFMPEG = subprocess.run(
    ["ffmpeg", "-version"], capture_output=True).returncode == 0


@unittest.skipUnless(HAS_ENGINE and HAS_FFMPEG,
                     "soundcraft-cli/ffmpeg absent")
class SoundcraftToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = make_bundle(self.tmp.name)
        self.tools = CanonicalTools(self.tmp.name)
        # Asset audio réel du bundle, hash déclaré vérifié.
        media = self.bundle / "media"
        media.mkdir()
        tone = media / "tone.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=2", "-ar", "48000",
             str(tone)], check=True)
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        doc["assets"] = [{
            "id": "a_tone", "kind": "audio",
            "paths": ["media/tone.wav"],
            "sha256": hashlib.sha256(tone.read_bytes()).hexdigest(),
        }]
        (self.bundle / "yourcut.json").write_text(json.dumps(doc))

    def _write(self, name, args):
        params = validate_write_params(
            f"yourcut.{name}", self.tmp.name,
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": f"k-{name}", **args})
        return execute_write(f"yourcut.{name}", self.tmp.name, params)

    def test_catalogues_reels(self):
        plugins = self.tools.call("yourcut.audio_plugin_list", {})
        self.assertEqual(plugins["total"], 32)
        ids = {p["id"] for p in plugins["plugins"]}
        self.assertTrue({"eq_7band", "compressor", "room_reverb",
                         "subtractive_synth"} <= ids)
        catalog = self.tools.call(
            "yourcut.audio_command_list", {"query": "mix.", "limit": 5})
        self.assertEqual(catalog["engine_commands_total"], 524)
        self.assertIn("insert_create", catalog["typed_operations"])

    def test_session_edition_pro_bounce(self):
        before = self.tools.call(
            "yourcut.audio_session_get", {"project_id": "yc_demo"})
        self.assertFalse(before["exists"])
        created = self._write("audio_session_create",
                              {"name": "Mix Test"})
        self.assertEqual(created["session"]["sample_rate"], 48000)
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "tempo_set", "bpm": 128},
            {"kind": "track_create", "track_kind": "audio",
             "format": "stereo", "name": "Vox"},
            {"kind": "track_create", "track_kind": "aux",
             "format": "stereo", "name": "Reverb"},
            {"kind": "track_create", "track_kind": "instrument",
             "name": "Synth", "instrument": "subtractive_synth"},
        ]})
        tracks = updated["session"]["tracks"]
        vox, aux, synth = (t["id"] for t in tracks)
        updated = self._write("audio_session_update", {"operations": [
            {"kind": "clip_import", "asset_id": "a_tone",
             "track_id": vox},
            {"kind": "track_mix", "track_id": vox,
             "volume_db": -6, "pan": -0.5},
            {"kind": "insert_create", "track_id": vox, "slot": 0,
             "plugin_id": "eq_7band",
             "params": {"high_shelf_gain": 3}},
            {"kind": "insert_create", "track_id": vox, "slot": 1,
             "plugin_id": "compressor",
             "params": {"threshold": -18, "ratio": 4}},
            {"kind": "bus_create", "name": "ReverbBus",
             "format": "stereo"},
            {"kind": "track_input", "track_id": aux,
             "input": "ReverbBus"},
            {"kind": "insert_create", "track_id": aux, "slot": 0,
             "plugin_id": "room_reverb", "params": {"mix": 35}},
            {"kind": "send_create", "track_id": vox, "slot": 0,
             "bus": "ReverbBus", "level_db": -12},
            {"kind": "automation_set", "track_id": vox,
             "param": "volume", "at_samples": 48000, "value": -3},
            {"kind": "marker_create", "name": "Drop", "at_s": 1},
            {"kind": "midi_clip_create", "track_id": synth,
             "length_samples": 96000},
        ]})
        clip = updated["session"]["tracks"][0]["clips"][0]["id"]
        midi_clip = updated["session"]["tracks"][2]["clips"][0]["id"]
        self._write("audio_session_update", {"operations": [
            {"kind": "clip_gain", "clip_id": clip, "gain_db": -3},
            {"kind": "fade_create", "clip_id": clip, "side": "in",
             "length_samples": 4800},
            {"kind": "fade_create", "clip_id": clip, "side": "out",
             "length_samples": 4800, "shape": "s-curve"},
            {"kind": "midi_note_create", "clip_id": midi_clip,
             "pitch": 60, "start_ticks": 0},
            {"kind": "process_apply", "process": "normalize",
             "clip_id": clip, "params": {"target_db": -3}},
        ]})
        got = self.tools.call(
            "yourcut.audio_session_get", {"project_id": "yc_demo"})
        self.assertTrue(got["exists"])
        self.assertEqual(len(got["session"]["tracks"]), 3)
        bounced = self._write(
            "audio_bounce_create",
            {"loudness_preset": "shorts-youtube"})
        self.assertEqual(len(bounced["artifacts"]), 1)
        artifact = bounced["artifacts"][0]
        self.assertGreater(artifact["size_bytes"], 0)
        self.assertAlmostEqual(
            bounced["measurements"]["lufs"], -14.0, delta=1.0)
        produced = (self.bundle / "exports"
                    / f"{artifact['artifact_id']}.wav")
        self.assertTrue(produced.is_file())

    def test_refus_typed_sans_session_ni_op_inconnue(self):
        with self.assertRaises(CanonicalToolError) as ctx:
            self._write("audio_session_update", {"operations": [
                {"kind": "track_create", "track_kind": "audio"}]})
        self.assertEqual(ctx.exception.code, "session_not_found")
        with self.assertRaises(CanonicalToolError):
            validate_write_params(
                "yourcut.audio_session_update", self.tmp.name,
                {"project_id": "yc_demo", "expected_revision": 3,
                 "idempotency_key": "k-x",
                 "operations": [{"kind": "shell_run"}]})


if __name__ == "__main__":
    unittest.main()
