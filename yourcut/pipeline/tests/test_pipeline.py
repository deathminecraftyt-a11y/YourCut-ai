"""Tests synthétiques pipeline captions/voix/auto-edit (bout en bout).

Aucun média réel, aucun poids de modèle : WAV généré (ton/silence/ton),
vrai moteur silences ffmpeg dessus, runner voix factice injecté comme
le ferait l'hôte, captions réelles mesurées sur la police du dépôt.
On prouve : remap ripple des captions après coupes proposées, mot dans
un silence retiré, zone sûre Shorts zéro warning, opérations caption.set
applicables au noyau, progression monotone, annulation/échec sans
partiel, résultat toujours pending_approval jamais appliqué.
"""
import json
import math
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from yourcut.core.operations import AtomicHistory, Operation  # noqa: E402
from yourcut.engines.scenes.types import Scene, SceneJob, SceneResult  # noqa: E402
from yourcut.engines.silences import SilencesEngine  # noqa: E402
from yourcut.engines.voice import (MODEL_SPECS, EngineKind, VoiceEngine,  # noqa: E402
                                   VoiceJob)
from yourcut.pipeline import (CaptionsParams, PipelineCancelled,  # noqa: E402
                              PipelineEngine, PipelineError, PipelineJob,
                              PipelineJobs, PipelineResult, WordTiming,
                              map_time, remap_words)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
ASSET = "asset_pipeline_test01"
RATE = 16000


def write_wav(path, segments):
    """segments: [(kind, secondes)] kind = tone|silence -> WAV PCM mono."""
    frames = []
    for kind, dur in segments:
        n = int(dur * RATE)
        if kind == "tone":
            frames.extend(int(12000 * math.sin(2 * math.pi * 440 * i / RATE))
                          for i in range(n))
        else:
            frames.extend([0] * n)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(struct.pack("<%dh" % len(frames), *frames))


class FakeVoiceRunner:
    """Remplace le processus Kokoro hôte. Aucune vraie synthèse."""

    def __call__(self, request):
        write_wav(request.output_path, [("tone", 3.0)])


class FakeScenesEngine:
    """Moteur scènes hôte factice : frontière à 4,0 s (timeline source)."""

    def run(self, job):
        return SceneResult(
            asset_id=job.asset_id, backend="ffmpeg-scene",
            output_path="scenes.json", duration_s=6.0, fps=30.0,
            scenes=[Scene(0, 0.0, 4.0, 0, 120),
                    Scene(1, 4.0, 6.0, 120, 180)])


WORDS = (
    WordTiming("Bonjour", 0.2, 0.9, 0.99),
    WordTiming("YourCut,", 0.95, 1.6, 0.98),
    WordTiming("euh", 2.5, 2.8, 0.90),          # dans le silence -> retiré
    WordTiming("montage", 4.2, 4.9, 0.97),
    WordTiming("automatique.", 4.95, 5.8, 0.96),
)


class ValidationTests(unittest.TestCase):
    def test_asset_id_chemin_refuse(self):
        for bad in ("../secret", "/etc/passwd", "a/b", "", None):
            with self.assertRaises(ValueError):
                PipelineJob(bad)

    def test_aucune_etape_refusee(self):
        with self.assertRaises(ValueError):
            PipelineJob(ASSET, silence_params=None, captions=None)

    def test_scene_asset_different_refuse(self):
        with self.assertRaises(ValueError):
            PipelineJob(ASSET, scene_job=SceneJob("autre_asset"))

    def test_mots_non_tries_refuses(self):
        with self.assertRaises(ValueError):
            PipelineJob(ASSET, words=(WordTiming("b", 2.0, 2.5),
                                      WordTiming("a", 0.0, 0.5)))

    def test_resultat_jamais_pre_approuve(self):
        base = dict(job_id="a" * 32, source_asset_id=ASSET, stages=(),
                    duration_source_s=1.0, duration_edited_s=1.0)
        self.assertFalse(PipelineResult(**base).applied)
        for override in ({"applied": True}, {"status": "approved"},
                         {"requires_approval": False}):
            with self.assertRaises(ValueError):
                PipelineResult(**{**base, **override})

    def test_remap_ripple_pur(self):
        cuts = [(2.0, 4.0)]
        self.assertEqual(map_time(1.0, cuts), 1.0)
        self.assertEqual(map_time(3.0, cuts), 2.0)   # dans la coupe
        self.assertEqual(map_time(5.0, cuts), 3.0)
        kept, dropped = remap_words(
            [WordTiming("avant", 0.0, 0.5), WordTiming("dedans", 2.5, 3.0),
             WordTiming("apres", 4.5, 5.0)], cuts)
        self.assertEqual([w.word for w in kept], ["avant", "apres"])
        self.assertEqual(dropped, 1)
        self.assertEqual(kept[1].start_s, 2.5)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class SyntheticEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        write_wav(self.assets / "source.wav",
                  [("tone", 2.0), ("silence", 2.0), ("tone", 2.0)])
        kokoro_dir = self.root / "kokoro-weights"
        kokoro_dir.mkdir()
        for name in MODEL_SPECS[EngineKind.KOKORO].expected_files:
            (kokoro_dir / name).write_bytes(b"user-obtained-placeholder")
        self.engine = PipelineEngine(
            self.root / "out",
            voice_engine=VoiceEngine(
                self.assets, self.root / "voice-jobs", {},
                model_dirs={EngineKind.KOKORO: kokoro_dir},
                runner=FakeVoiceRunner()),
            silences_engine=SilencesEngine(
                self.assets, {ASSET: "source.wav"}),
            scenes_engine=FakeScenesEngine())

    def tearDown(self):
        self.tmp.cleanup()

    def full_job(self):
        return PipelineJob(
            ASSET,
            voice_job=VoiceJob(
                engine=EngineKind.KOKORO, voice_id="ff_siwis",
                text="Bonjour YourCut, montage automatique.",
                language="fr", output_name="voix"),
            scene_job=SceneJob(ASSET),
            captions=CaptionsParams(keep_phrases=("montage automatique",)),
            words=WORDS)

    def test_bout_en_bout_voix_autoedit_scenes_captions(self):
        events = []
        result = self.engine.run(self.full_job(), progress=events.append)
        # Progression monotone, complète.
        fractions = [e.fraction for e in events]
        self.assertEqual(fractions, sorted(fractions))
        self.assertEqual(fractions[-1], 1.0)
        # Jamais appliqué, approbation requise, hash de plan présent.
        self.assertEqual(result.status, "pending_approval")
        self.assertFalse(result.applied)
        self.assertTrue(result.plan_hash.startswith("sha256:"))
        # Auto-edit réel : ~1,76 s de silence coupée (marges 0,12 s).
        self.assertAlmostEqual(result.duration_source_s, 6.0, delta=0.05)
        self.assertAlmostEqual(result.duration_edited_s, 4.24, delta=0.1)
        self.assertEqual(len(result.cut_proposals), 1)
        self.assertFalse(result.cut_proposals[0]["applied"])
        self.assertEqual(len(result.keep_segments), 2)
        self.assertEqual(result.keep_segments[1].timeline_start_s,
                         result.keep_segments[0].duration_s)
        # Frontière scène 4,0 s source -> remappée sur timeline éditée.
        self.assertEqual(len(result.scene_split_points_s), 1)
        self.assertAlmostEqual(result.scene_split_points_s[0], 2.24,
                               delta=0.1)
        # Voix : provenance + divulgation IA, artefact copié.
        self.assertEqual(result.voice["voice_id"], "ff_siwis")
        self.assertIn("IA", result.voice["ai_voice_disclosure_fr"])
        self.assertIn("voice.wav", result.artifacts)
        # Captions : mot du silence retiré, 2e groupe recalé en ripple,
        # zone sûre Shorts zéro warning (skill captions).
        self.assertEqual(result.dropped_words, 1)
        self.assertEqual(result.words_source, "typed_words")
        texts = [c["text"] for c in result.captions]
        self.assertNotIn("EUH", " ".join(texts))
        self.assertEqual(result.captions_qa["warnings"], [])
        self.assertEqual(result.captions_qa["overlaps"], 0)
        last = result.captions[-1]
        self.assertAlmostEqual(last["start_s"], 2.44, delta=0.15)
        self.assertTrue(all(c["safe_zone"] for c in result.captions))
        # Opérations caption.set applicables telles quelles au noyau.
        history = AtomicHistory()
        batch = history.apply_batch(
            "pipeline test",
            [Operation(op["kind"], op["params"])
             for op in result.operations])
        self.assertEqual(batch.operation_count, len(result.captions))
        self.assertEqual(len(history.state["captions"]),
                         len(result.captions))
        # Artefacts écrits, rapport sans chemin absolu.
        out = Path(result.output_dir)
        for name in ("pipeline.json", "captions.json", "captions.srt",
                     "captions.vtt", "voice.wav"):
            self.assertTrue((out / name).is_file(), name)
        report = (out / "pipeline.json").read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), report)
        self.assertEqual(json.loads(report)["approval"]["status"],
                         "pending_approval")

    def test_voix_seule_captions_provisoires_etiquetees(self):
        job = PipelineJob(
            ASSET, silence_params=None,
            voice_job=VoiceJob(
                engine=EngineKind.KOKORO, voice_id="ff_siwis",
                text="Bonjour YourCut montage automatique.",
                language="fr", output_name="voix"))
        result = self.engine.run(job)
        self.assertEqual(result.words_source, "script_windows_provisional")
        self.assertTrue(any("provisoires" in w for w in result.warnings))
        self.assertTrue(result.captions)

    def test_provisoire_plus_coupes_refuse(self):
        # Timings estimés sur la voix != coupes sur l'asset source.
        job = PipelineJob(
            ASSET,
            voice_job=VoiceJob(
                engine=EngineKind.KOKORO, voice_id="ff_siwis",
                text="Bonjour YourCut montage automatique.",
                language="fr", output_name="voix"))
        with self.assertRaises(PipelineError):
            self.engine.run(job)
        self.assertEqual(list((self.root / "out").glob("*")), [])

    def test_captions_sans_mots_ni_voix_echec_sans_partiel(self):
        job = PipelineJob(ASSET, silence_params=None)
        with self.assertRaises(PipelineError):
            self.engine.run(job)
        self.assertEqual(list((self.root / "out").glob("*")), [])

    def test_moteur_absent_echec_ferme(self):
        engine = PipelineEngine(self.root / "out2")
        with self.assertRaises(PipelineError) as ctx:
            engine.run(PipelineJob(ASSET, words=WORDS))
        self.assertIn("non configuré", str(ctx.exception))

    def test_annulation_entre_etapes_sans_partiel(self):
        cancel = threading.Event()

        def progress(event):
            if event.fraction > 0:
                cancel.set()

        with self.assertRaises(PipelineCancelled):
            self.engine.run(self.full_job(), progress=progress,
                            cancel_event=cancel)
        self.assertEqual(list((self.root / "out").glob("*")), [])

    def test_registre_jobs_submit_status_wait(self):
        jobs = PipelineJobs(self.engine)
        job_id = jobs.submit(self.full_job())
        status = jobs.wait(job_id, timeout_s=30)
        self.assertEqual(status["status"], "succeeded")
        self.assertEqual(status["progress"], 1.0)
        self.assertEqual(status["result"]["approval"]["status"],
                         "pending_approval")
        self.assertFalse(jobs.cancel(job_id))  # déjà terminé
        with self.assertRaises(PipelineError):
            jobs.status("0" * 32)


if __name__ == "__main__":
    unittest.main()
