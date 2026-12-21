"""Tests purs P1 audio — signaux synthétiques déterministes, aucune E/S."""

from __future__ import annotations

import math
import random
import unittest

from yourcut.catalogue.p1_audio import (
    AudioContractError,
    DialogueConfig,
    SidechainConfig,
    SidechainRoute,
    TranscriptionRequest,
    TranscriptionSettings,
    automation_points,
    preset_dialogue_telephone,
    preset_ducking_voix_musique,
    preset_gate_dialogue,
    process_dialogue,
    process_sidechain,
    run_transcription,
    validate_routes,
    validate_words_document,
)

SR = 8000


def sine(freq: float, seconds: float, amp: float = 0.5,
         sr: int = SR) -> list[float]:
    return [amp * math.sin(2 * math.pi * freq * i / sr)
            for i in range(int(seconds * sr))]


def rms(samples) -> float:
    return math.sqrt(sum(s * s for s in samples) / len(samples))


class SidechainTests(unittest.TestCase):
    def test_silent_key_does_not_duck(self):
        # Régression vs ducking par clips : clip voix silencieux = rien.
        music = [sine(220, 1.0, 0.4)]
        result = process_sidechain(music, [[0.0] * SR], SR,
                                   preset_ducking_voix_musique())
        self.assertEqual(result.summary()["max_reduction_db"], 0.0)
        self.assertAlmostEqual(rms(result.channels[0]), rms(music[0]),
                               places=6)

    def test_loud_voice_ducks_music_about_10db(self):
        music = sine(220, 1.0, 0.4)
        voice = [0.0] * (SR // 4) + sine(300, 0.5, 0.7) + [0.0] * (SR // 4)
        result = process_sidechain([music], [voice], SR,
                                   preset_ducking_voix_musique())
        during = result.channels[0][SR // 2: SR // 2 + SR // 4]
        before = result.channels[0][:SR // 8]
        duck_db = 20 * math.log10(rms(during) / rms(before))
        self.assertLess(duck_db, -6.0)
        self.assertGreaterEqual(result.summary()["max_reduction_db"], 6.0)
        self.assertLessEqual(result.summary()["max_reduction_db"], 10.0)

    def test_lookahead_starts_reduction_before_key(self):
        music = [0.4] * SR
        voice = [0.0] * (SR // 2) + [0.9] * (SR // 2)
        cfg = SidechainConfig(attack_ms=1.0, lookahead_ms=20.0,
                              key_highpass_hz=None, hold_ms=0.0)
        result = process_sidechain([music], [voice], SR, cfg)
        first = next(i for i, g in enumerate(result.gain_reduction_db)
                     if g > 0.5)
        self.assertLess(first, SR // 2)

    def test_hold_delays_release(self):
        music = [0.4] * SR
        voice = [0.9] * (SR // 4) + [0.0] * (3 * SR // 4)
        base = dict(attack_ms=1.0, release_ms=50.0, lookahead_ms=0.0,
                    key_highpass_hz=None)
        held = process_sidechain([music], [voice], SR, SidechainConfig(
            hold_ms=300.0, **base))
        free = process_sidechain([music], [voice], SR, SidechainConfig(
            hold_ms=0.0, **base))
        probe = SR // 4 + SR // 8
        self.assertGreater(held.gain_reduction_db[probe],
                           free.gain_reduction_db[probe] + 1.0)

    def test_stereo_gain_linked(self):
        left, right = sine(220, 0.5, 0.4), sine(220, 0.5, 0.2)
        voice = sine(300, 0.5, 0.8)
        result = process_sidechain([left, right], [voice], SR,
                                   preset_ducking_voix_musique())
        for i in range(0, SR // 2, 997):
            if abs(left[i]) > 0.05:
                self.assertAlmostEqual(
                    result.channels[0][i] / left[i],
                    result.channels[1][i] / right[i], places=9)

    def test_gate_attenuates_when_key_quiet(self):
        target = sine(300, 1.0, 0.3)
        key = sine(300, 0.5, 0.5) + [0.0] * (SR // 2)
        result = process_sidechain([target], [key], SR,
                                   preset_gate_dialogue())
        open_rms = rms(result.channels[0][SR // 4:SR // 2])
        shut_rms = rms(result.channels[0][3 * SR // 4:])
        self.assertLess(shut_rms, open_rms * 0.4)

    def test_key_highpass_ignores_bass_pumping(self):
        music = [0.4] * SR
        bass_key = sine(40, 1.0, 0.9)
        filtered = process_sidechain([music], [bass_key], SR,
                                     preset_ducking_voix_musique())
        unfiltered = process_sidechain(
            [music], [bass_key], SR,
            SidechainConfig(key_highpass_hz=None))
        self.assertLess(filtered.summary()["max_reduction_db"],
                        unfiltered.summary()["max_reduction_db"])

    def test_automation_points_editable_and_bounded(self):
        music = [0.4] * SR
        voice = [0.0] * (SR // 4) + [0.9] * (SR // 2) + [0.0] * (SR // 4)
        result = process_sidechain([music], [voice], SR,
                                   preset_ducking_voix_musique())
        points = automation_points(result, step_ms=20.0)
        self.assertGreater(len(points), 2)
        self.assertTrue(all(-10.0 <= p["gain_db"] <= 0.0 for p in points))
        times = [p["time_s"] for p in points]
        self.assertEqual(times, sorted(times))

    def test_routes_cycle_self_unknown_duplicate_refused(self):
        cfg = preset_ducking_voix_musique()
        with self.assertRaises(AudioContractError) as ctx:
            SidechainRoute("p1", "voix", "voix", cfg)
        self.assertEqual(ctx.exception.code, "sidechain_self_route")
        cycle = [SidechainRoute("p1", "voix", "musique", cfg),
                 SidechainRoute("p2", "musique", "voix", cfg)]
        with self.assertRaises(AudioContractError) as ctx:
            validate_routes(cycle)
        self.assertEqual(ctx.exception.code, "sidechain_feedback")
        ok = validate_routes(cycle[:1], known_track_ids={"voix", "musique"})
        self.assertEqual(len(ok), 1)
        with self.assertRaises(AudioContractError):
            validate_routes(cycle[:1], known_track_ids={"voix"})
        with self.assertRaises(AudioContractError):
            validate_routes([cycle[0], cycle[0]])

    def test_invalid_inputs_fail_closed(self):
        cfg = preset_ducking_voix_musique()
        with self.assertRaises(AudioContractError):
            process_sidechain([[0.1] * 10], [[0.1] * 9], SR, cfg)
        with self.assertRaises(AudioContractError):
            process_sidechain([[float("nan")] * 10], [[0.1] * 10], SR, cfg)
        with self.assertRaises(AudioContractError):
            SidechainConfig(mode="duck", makeup_db=3.0)
        with self.assertRaises(AudioContractError):
            SidechainConfig(ratio=0.5)


class DialogueTests(unittest.TestCase):
    def test_declick_repairs_isolated_spike_only(self):
        voice = sine(300, 0.5, 0.3)
        voice[1000] = 1.0
        result = process_dialogue(
            [voice], SR,
            DialogueConfig(highpass_hz=None, declick_threshold=0.25))
        self.assertEqual(result.report["clicks_repaired"], 1)
        self.assertLess(abs(result.channels[0][1000]), 0.35)

    def test_dehum_removes_50hz_and_harmonics_keeps_voice(self):
        sr = 16000
        mixed = [a + b + c for a, b, c in zip(
            sine(300, 1.0, 0.3, sr), sine(50, 1.0, 0.25, sr),
            sine(150, 1.0, 0.1, sr))]
        result = process_dialogue(
            [mixed], sr,
            DialogueConfig(highpass_hz=None, hum_hz=50.0,
                           hum_harmonics=3, declick_threshold=None))
        self.assertLess(result.report["hum_db_after"],
                        result.report["hum_db_before"] - 15.0)
        self.assertGreater(rms(result.channels[0][sr // 2:]), 0.15)

    def test_spectral_denoise_learned_profile(self):
        rng = random.Random(42)
        noise = [rng.gauss(0, 0.05) for _ in range(SR // 4)]
        voice = [a + rng.gauss(0, 0.05)
                 for a in sine(440, 0.75, 0.35)]
        signal = noise + voice
        result = process_dialogue(
            [signal], SR,
            DialogueConfig(highpass_hz=None, declick_threshold=None,
                           noise_reduction=0.85,
                           noise_range_s=(0.0, 0.2)))
        self.assertEqual(result.report["noise_profile_source"],
                         "learned_selection")
        noise_after = rms(result.channels[0][SR // 16:SR // 4])
        voice_after = rms(result.channels[0][SR // 2:])
        self.assertLess(noise_after, rms(noise) * 0.6)
        self.assertGreater(voice_after, 0.18)

    def test_leveler_raises_quiet_voice_not_silence(self):
        quiet = sine(300, 1.0, 0.03)
        signal = [0.0] * (SR // 2) + quiet
        result = process_dialogue(
            [signal], SR,
            DialogueConfig(highpass_hz=None, declick_threshold=None,
                           leveler_target_rms_db=-20.0))
        self.assertEqual(max(abs(s) for s in result.channels[0][:SR // 4]),
                         0.0)
        raised = rms(result.channels[0][SR:])
        self.assertGreater(raised, rms(quiet) * 2.0)

    def test_deess_tames_sibilance_more_than_voice(self):
        voice = sine(300, 0.5, 0.4)
        sibilant = [0.4 if i % 2 else -0.4 for i in range(SR // 2)]
        cfg = DialogueConfig(highpass_hz=None, declick_threshold=None,
                             deess_amount=0.9)
        voice_out = process_dialogue([voice], SR, cfg).channels[0]
        sib_out = process_dialogue([sibilant], SR, cfg).channels[0]
        self.assertGreater(rms(voice_out) / rms(voice), 0.85)
        self.assertLess(rms(sib_out) / rms(sibilant), 0.75)

    def test_ceiling_clipping_and_silence_reported_honestly(self):
        loud = [1.0, -1.0] * (SR // 2)
        result = process_dialogue(
            [loud], SR,
            DialogueConfig(highpass_hz=None, declick_threshold=None,
                           ceiling_db=-6.0))
        self.assertGreater(result.report["clipped_input_samples"], 0)
        self.assertGreater(result.report["limited_output_samples"], 0)
        self.assertLessEqual(max(abs(s) for s in result.channels[0]),
                             10 ** (-6 / 20) + 1e-9)
        silent = process_dialogue([[0.0] * 100], SR, DialogueConfig())
        self.assertTrue(any("silencieux" in w
                            for w in silent.report["warnings"]))

    def test_input_not_mutated_and_preset_chain_runs(self):
        rng = random.Random(7)
        signal = [a + b + rng.gauss(0, 0.02) for a, b in zip(
            sine(300, 1.0, 0.2), sine(50, 1.0, 0.1))]
        snapshot = list(signal)
        result = process_dialogue([signal], SR,
                                  preset_dialogue_telephone())
        self.assertEqual(signal, snapshot)
        self.assertEqual(len(result.channels[0]), SR)
        self.assertTrue(result.report["config_hash"].startswith("sha256:"))

    def test_invalid_config_refused(self):
        with self.assertRaises(AudioContractError):
            DialogueConfig(hum_hz=55.0)
        with self.assertRaises(AudioContractError):
            DialogueConfig(noise_range_s=(0.0, 1.0))  # réduction éteinte
        with self.assertRaises(AudioContractError):
            process_dialogue([[0.1] * 10], 1234, DialogueConfig())


def fake_document(**overrides):
    doc = {
        "schema": "yourcut.words/1",
        "source": "faster-whisper",
        "engine": {"name": "faster-whisper", "model": "small",
                   "compute_type": "int8", "device": "cpu"},
        "language": "fr",
        "language_probability": 0.98,
        "duration_s": 3.0,
        "segments": [
            {"start": 0.0, "end": 1.4, "text": "Bonjour à tous."},
            {"start": 1.8, "end": 3.0, "text": "On commence le montage"},
        ],
        "words": [
            {"id": "w0001", "word": "Bonjour", "start": 0.0, "end": 0.4,
             "probability": 0.99},
            {"id": "w0002", "word": "à", "start": 0.45, "end": 0.55,
             "probability": 0.95},
            {"id": "w0003", "word": "tous.", "start": 0.6, "end": 1.0,
             "probability": 0.4},
            {"id": "w0004", "word": "On", "start": 1.8, "end": 2.0,
             "probability": 0.9},
            {"id": "w0005", "word": "commence", "start": 2.05, "end": 2.5,
             "probability": 0.92},
            {"id": "w0006", "word": "montage", "start": 2.55, "end": 3.0,
             "probability": 0.88},
        ],
    }
    doc.update(overrides)
    return doc


class FakeEngine:
    def __init__(self, document):
        self.document = document
        self.calls = 0

    def transcribe(self, request):
        self.calls += 1
        return self.document


def request(**overrides):
    base = dict(asset_id="asset-voix-1",
                asset_sha256="sha256:" + "a" * 64,
                duration_hint_s=3.0)
    base.update(overrides)
    return TranscriptionRequest(**base)


class TranscriptionTests(unittest.TestCase):
    def test_run_transcription_wired_to_contract(self):
        engine = FakeEngine(fake_document())
        transcript = run_transcription(request(), engine)
        self.assertEqual(engine.calls, 1)
        self.assertEqual(transcript.language, "fr")
        self.assertIn("Bonjour", transcript.text)
        self.assertEqual(
            [w.id for w in transcript.low_confidence_words()], ["w0003"])

    def test_search_accent_insensitive_and_cues_srt_vtt(self):
        transcript = validate_words_document(fake_document())
        hits = transcript.search("bonjour a tous")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["word_ids"], ["w0001", "w0002", "w0003"])
        cues = transcript.cues()
        self.assertEqual(len(cues), 2)  # ponctuation + pause
        self.assertIn("00:00:00,000 -->", transcript.to_srt())
        self.assertTrue(transcript.to_vtt().startswith("WEBVTT"))

    def test_cut_plan_merges_and_keeps_complement(self):
        transcript = validate_words_document(fake_document())
        plan = transcript.cut_plan(["w0004", "w0005"], pad_ms=50)
        self.assertEqual(len(plan["cuts"]), 1)
        self.assertAlmostEqual(plan["cuts"][0]["start_s"], 1.75)
        self.assertGreater(plan["removed_s"], 0.7)
        self.assertEqual(plan["keep"][0]["start_s"], 0.0)
        with self.assertRaises(AudioContractError):
            transcript.cut_plan(["w9999"])
        with self.assertRaises(AudioContractError):
            transcript.cut_plan([])

    def test_provisional_and_forbidden_fields_refused(self):
        with self.assertRaises(AudioContractError) as ctx:
            validate_words_document(
                fake_document(source="script_windows_provisional"))
        self.assertEqual(ctx.exception.code, "transcription_provisional")
        doc = fake_document()
        doc["engine"] = {"name": "x", "model": "small", "path": "/tmp/m"}
        with self.assertRaises(AudioContractError) as ctx:
            validate_words_document(doc)
        self.assertEqual(ctx.exception.code,
                         "transcription_forbidden_field")

    def test_malformed_words_refused(self):
        doc = fake_document()
        doc["words"] = list(reversed(doc["words"]))
        with self.assertRaises(AudioContractError):
            validate_words_document(doc)
        doc = fake_document()
        doc["words"][0]["probability"] = 1.5
        with self.assertRaises(AudioContractError):
            validate_words_document(doc)
        doc = fake_document()
        doc["words"][-1]["end"] = 99.0
        with self.assertRaises(AudioContractError):
            validate_words_document(doc)

    def test_disabled_cloud_and_model_mismatch_fail_closed(self):
        with self.assertRaises(AudioContractError) as ctx:
            run_transcription(
                request(settings=TranscriptionSettings(enabled=False)),
                FakeEngine(fake_document()))
        self.assertEqual(ctx.exception.code, "transcription_disabled")
        with self.assertRaises(AudioContractError) as ctx:
            request(local_only=False)
        self.assertEqual(ctx.exception.code,
                         "transcription_cloud_not_allowed")
        doc = fake_document()
        doc["engine"] = {"name": "faster-whisper", "model": "tiny"}
        with self.assertRaises(AudioContractError) as ctx:
            run_transcription(request(), FakeEngine(doc))
        self.assertEqual(ctx.exception.code,
                         "transcription_model_mismatch")
        with self.assertRaises(AudioContractError):
            request(word_timestamps=False)
        with self.assertRaises(AudioContractError):
            request(model_tier="modele-libre-invente")

    def test_job_key_idempotent_and_sensitive(self):
        self.assertEqual(request().job_key(), request().job_key())
        self.assertNotEqual(request().job_key(),
                            request(model_tier="medium").job_key())

    def test_srt_text_sanitized(self):
        doc = fake_document()
        doc["words"][0]["word"] = "{\\an8}Bonjour-->pirate"
        transcript = validate_words_document(doc)
        srt = transcript.to_srt()
        self.assertNotIn("{\\an8}", srt)
        self.assertNotIn("Bonjour-->pirate", srt)


if __name__ == "__main__":
    unittest.main()
