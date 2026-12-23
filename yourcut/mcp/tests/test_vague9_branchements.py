"""Régressions vague 9 : midi_export confiné + re-mesure bounce.

- ``midi_export`` est une op typée de ``audio_session_update``
  (49 kinds) : destination = artefact confiné fourni par
  l'intégrateur, jamais un chemin de l'appelant (clé ``path``
  refusée) ; artefact vérifié MThd avant publication.
- ``audio_bounce_create`` re-mesure le fichier produit
  (``qa.remeasured_file``/``qa.remeasured``/``qa.comparison``).
- Les résultats moteur renvoyés ne contiennent aucun chemin serveur.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.soundcraft_tools import (
    OPERATION_KINDS, SoundcraftError, _remeasure_audio_file,
    _scrub_paths, validate_operations)

FFMPEG = shutil.which("ffmpeg")


class MidiExportBrancheTest(unittest.TestCase):
    def test_kind_branche_et_validation(self):
        self.assertIn("midi_export", OPERATION_KINDS)
        self.assertEqual(len(OPERATION_KINDS), 49)
        # Forme valide (destination factice en validation).
        validate_operations([{"kind": "midi_export"}])
        validate_operations(
            [{"kind": "midi_export", "track_ids": [1, 2]}])
        # Chemin libre de l'appelant : refus typé, jamais ignoré.
        with self.assertRaises(SoundcraftError):
            validate_operations(
                [{"kind": "midi_export", "path": "/tmp/x.mid"}])
        with self.assertRaises(SoundcraftError):
            validate_operations(
                [{"kind": "midi_export", "track_ids": ["../1"]}])


class ScrubPathsTest(unittest.TestCase):
    def test_chemins_retires_recursivement(self):
        dirty = {"command": "file.export_midi",
                 "result": {"path": "/secret/x.mid", "tracks": 2,
                            "nested": [{"dir": "/secret", "ok": 1}]}}
        clean = _scrub_paths(dirty)
        self.assertNotIn("/secret", str(clean))
        self.assertEqual(clean["result"]["tracks"], 2)


@unittest.skipUnless(FFMPEG, "ffmpeg absent")
class RemeasureBounceTest(unittest.TestCase):
    def test_remeasure_wav_reel_et_silence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tone = root / "tone.wav"
            subprocess.run(
                [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=2",
                 "-ac", "2", str(tone)],
                check=True, capture_output=True, timeout=120)
            measured = _remeasure_audio_file(tone)
            self.assertIsNotNone(measured)
            self.assertIsNotNone(measured["lufs"])
            self.assertLess(measured["lufs"], 0)
            self.assertIsNotNone(measured["true_peak_dbtp"])
            self.assertFalse(measured["silent"])
            silence = root / "silence.wav"
            subprocess.run(
                [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                 "anullsrc=channel_layout=stereo:sample_rate=48000",
                 "-t", "2", str(silence)],
                check=True, capture_output=True, timeout=120)
            measured = _remeasure_audio_file(silence)
            self.assertIsNotNone(measured)
            self.assertTrue(measured["silent"])
            self.assertIsNone(measured["lufs"])


class AudioOnlyRoundtripTest(unittest.TestCase):
    def test_audio_only_survit_merge_derive(self):
        # Bug trouvé par le harnais vague 9 : clip.add audio_only
        # sur asset audio ordinaire -> bundle_diverged à l'écriture
        # suivante (flag non réécrit dans le bundle).
        from yourcut.mcp.agent_loop import (
            _merge_state_into_doc, derive_state)
        doc = {"revision": 1, "assets": [
                   {"id": "asset_voix", "kind": "audio"}],
               "timelines": [{"id": "tl_mcp", "clips": []}],
               "captions": [], "effects": []}
        state = {"clips": {"ca": {
                     "track_id": "A1", "asset_id": "asset_voix",
                     "start_ms": 0, "duration_ms": 2000,
                     "source_in_ms": 0,
                     "speed": {"num": 1, "den": 1},
                     "gain_db": 0.0, "audio_only": True}},
                 "captions": {}, "effects": {}}
        merged = _merge_state_into_doc(doc, state, 2, "test")
        clip = merged["timelines"][0]["clips"][0]
        self.assertIs(clip.get("audio_only"), True)
        derived = derive_state(merged)
        self.assertIs(
            derived["clips"]["ca"].get("audio_only"), True)


class PublishRenderArtifactTest(unittest.TestCase):
    def test_render_id_accepte_et_resolu(self):
        # Bug harnais vague 9 : publish_create refusait l'id
        # render_<hex> produit par render_create (pattern art_).
        import hashlib
        import json as _json

        from yourcut.mcp.registry_tools import (
            _resolve_export_artifact, tool_specs)
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.publish_create")
        pattern = spec["inputSchema"]["properties"][
            "artifact_id"]["pattern"]
        self.assertIn("render", pattern)
        text_spec = next(s for s in tool_specs()
                         if s["name"] == "yourcut.text_update")
        self.assertIn(
            "reveal", text_spec["inputSchema"]["properties"])
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "demo.yourcut"
            exports = bundle / "exports"
            exports.mkdir(parents=True)
            data = b"\x00\x00\x00\x18ftypmp42" + b"x" * 256
            render_id = "render_" + "c" * 24
            (exports / f"{render_id}.mp4").write_bytes(data)
            sidecar = {
                "file_name": f"{render_id}.mp4",
                "artifact": {
                    "artifact_id": render_id,
                    "render_id": render_id, "container": "mp4",
                    "sha256": "sha256:" + hashlib.sha256(
                        data).hexdigest(),
                    "bytes": len(data)}}
            (exports / f"{render_id}.json").write_text(
                _json.dumps(sidecar), encoding="utf-8")
            path, fmt, digest, size = _resolve_export_artifact(
                bundle, render_id, ("mp4", "mov", "webm", "mkv"))
            self.assertEqual(fmt, "mp4")
            self.assertEqual(size, len(data))
            self.assertTrue(digest.startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
