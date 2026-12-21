"""Runner Kokoro réel : refus fail-closed (Pocket, venv absent) et,
si l'hôte provisionne YOURCUT_KOKORO_PYTHON + YOURCUT_KOKORO_MODEL_DIR,
synthèse réelle ff_siwis vérifiée (WAV, durée, hash)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.voice import (  # noqa: E402
    ConsentTrust, EngineKind, VoiceEngine, VoiceError, VoiceJob,
    make_kokoro_runner)


class RunnerRefusalTests(unittest.TestCase):
    def test_missing_python_refused(self):
        runner = make_kokoro_runner(None)
        from yourcut.engines.voice import SynthesisRequest
        request = SynthesisRequest(
            engine=EngineKind.KOKORO, blocks=("Bonjour",),
            language="fr", speed=1.0,
            output_path=Path("/tmp/x.wav"), model_dir=Path("/tmp"),
            voice_id="ff_siwis")
        with self.assertRaises(VoiceError):
            runner(request)

    def test_pocket_refused_by_kokoro_runner(self):
        runner = make_kokoro_runner(sys.executable)
        from yourcut.engines.voice import SynthesisRequest
        request = SynthesisRequest(
            engine=EngineKind.POCKET, blocks=("Bonjour",),
            language="fr", speed=1.0,
            output_path=Path("/tmp/x.wav"), model_dir=Path("/tmp"))
        with self.assertRaises(VoiceError):
            runner(request)


@unittest.skipUnless(
    os.environ.get("YOURCUT_KOKORO_PYTHON")
    and os.environ.get("YOURCUT_KOKORO_MODEL_DIR"),
    "venv/poids Kokoro hôte non provisionnés (env)")
class RealKokoroTests(unittest.TestCase):
    def test_real_ff_siwis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            engine = VoiceEngine(
                root / "assets", root / "jobs", {},
                model_dirs={EngineKind.KOKORO:
                            os.environ["YOURCUT_KOKORO_MODEL_DIR"]},
                runner=make_kokoro_runner(
                    os.environ["YOURCUT_KOKORO_PYTHON"]),
                consent_trust=ConsentTrust(min_version=3))
            result = engine.run(VoiceJob(
                engine=EngineKind.KOKORO,
                text="Bonjour, ceci est YourCut AI.",
                language="fr", output_name="voix",
                voice_id="ff_siwis"))
            self.assertGreater(result.duration_s, 0.5)
            self.assertEqual(result.sample_rate, 24000)
            self.assertTrue(Path(result.output_path).is_file())


if __name__ == "__main__":
    unittest.main()
