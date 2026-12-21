"""Adaptateurs MCP médias : specs fermées, refus typés, lot
d'opérations sans mutation, voix Kokoro via runner factice,
Pocket jamais exposé en outil MCP."""
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from yourcut.engines.captions import CaptionsEngine  # noqa: E402
from yourcut.engines.scenes import ScenesEngine  # noqa: E402
from yourcut.engines.silences import SilencesEngine  # noqa: E402
from yourcut.engines.silences.tests.test_timeline_apply import (  # noqa: E402
    state)
from yourcut.engines.voice import (  # noqa: E402
    ConsentTrust, EngineKind, VoiceEngine)
from yourcut.mcp.adapters_media import (  # noqa: E402
    TOOL_SPECS, AdapterRefusal, MediaAdapters)


def fake_runner(request):
    with wave.open(str(request.output_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 24000)


class AdaptersTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "assets").mkdir()
        (root / "model").mkdir()
        (root / "model" / "kokoro-v1.0.onnx").write_bytes(b"x")
        (root / "model" / "voices-v1.0.bin").write_bytes(b"x")
        registry = {"asset1": "a.wav"}
        self.adapters = MediaAdapters(
            captions_engine=CaptionsEngine(
                root / "assets", root / "jobs", registry),
            voice_engine=VoiceEngine(
                root / "assets", root / "jobs", registry,
                model_dirs={EngineKind.KOKORO: root / "model"},
                runner=fake_runner,
                consent_trust=ConsentTrust(min_version=3)),
            silences_engine=SilencesEngine(root / "assets", registry),
            scenes_engine=ScenesEngine(
                root / "assets", root / "jobs", registry))

    def tearDown(self):
        self.tmp.cleanup()

    def test_specs_closed_and_no_pocket_tool(self):
        names = [s["name"] for s in TOOL_SPECS]
        self.assertIn("yourcut.voice_generate", names)
        self.assertFalse(any("pocket" in n or "consent" in n
                             for n in names))
        for spec in TOOL_SPECS:
            self.assertFalse(
                spec["inputSchema"]["additionalProperties"])

    def test_voice_generate_kokoro(self):
        out = self.adapters.handle("yourcut.voice_generate", {
            "text": "Bonjour", "voice_id": "ff_siwis",
            "language": "fr"})
        self.assertEqual(out["engine"], "kokoro")
        self.assertEqual(out["duration_s"], 1.0)

    def test_forbidden_and_unknown_args_refused(self):
        for args in ({"text": "x", "voice_id": "ff_siwis",
                      "language": "fr", "consent": {}},
                     {"text": "x", "voice_id": "ff_siwis",
                      "language": "fr", "path": "/etc/passwd"},
                     {"text": "x", "voice_id": "ff_siwis"}):
            with self.assertRaises(AdapterRefusal):
                self.adapters.handle("yourcut.voice_generate", args)

    def test_silences_apply_requires_state_and_known_report(self):
        with self.assertRaises(AdapterRefusal):
            self.adapters.handle("yourcut.silences_apply", {
                "report_id": "silences_x", "clip_id": "clip1",
                "approved_proposal_ids": ["cut_001"]})
        with self.assertRaises(AdapterRefusal):
            self.adapters.handle("yourcut.silences_apply", {
                "report_id": "silences_x", "clip_id": "clip1",
                "approved_proposal_ids": ["cut_001"]}, state=state())

    def test_silences_apply_returns_ops_without_mutating(self):
        report = {"asset_id": "asset1", "proposals": [
            {"proposal_id": "cut_001", "kind": "remove_silence",
             "start_ms": 2000, "end_ms": 3500}]}
        report_id = self.adapters._store("silences", report)
        before = state()
        out = self.adapters.handle("yourcut.silences_apply", {
            "report_id": report_id, "clip_id": "clip1",
            "approved_proposal_ids": ["cut_001"]}, state=before)
        self.assertFalse(out["applied"])
        self.assertTrue(out["requires_approval"])
        self.assertEqual(out["removed_ms"], 1500)
        self.assertTrue(out["operations"])
        self.assertEqual(before, state())  # aucune mutation


if __name__ == "__main__":
    unittest.main()
