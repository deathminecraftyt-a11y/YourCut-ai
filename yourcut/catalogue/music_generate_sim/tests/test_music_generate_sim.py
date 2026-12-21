"""Tests du contrat génération musique IA simulé.

Fixtures fictives : modèle ``sim-music`` (example.invalid), aucune
licence réelle affirmée. Durée de référence 30 s, structure
intro/main/outro = 15/4 + 45/2 + 15/4 = 30 exactement.
WAV 44 100 Hz stéréo 16 bits : 30*44100*2*2 + 44 = 5 292 044 octets.
"""

import copy
import unittest
from datetime import date, datetime
from fractions import Fraction

from yourcut.catalogue.music_generate_sim.contract import (
    PLAN_SCHEMA,
    MusicGenerateError,
    propose_music_generation,
    simulate_music_generation,
)

TODAY = date(2026, 12, 21)


def r(num, den=1):
    return {"num": num, "den": den}


def request(**overrides):
    req = {
        "schema": "yourcut.music-generate/1",
        "prompt": "Nappe piano douce et cordes lentes pour un tutoriel",
        "imitates_identifiable_artist": False,
        "uses_copyrighted_material": False,
        "rights_basis": "original_prompt_only",
        "vocals": "none",
        "genre": "ambient",
        "moods": ["calm"],
        "instruments": ["piano", "strings"],
        "structure": "intro_main_outro",
        "duration_seconds": r(30),
        "variations": 2,
        "tempo_bpm": r(90),
        "key": "C",
        "seed": 42,
        "output": {"format": "wav", "sample_rate_hz": 44100, "channels": 2},
        "monetized_video": True,
        "model": {
            "model_id": "sim-music",
            "version": "1.2.3",
            "distribution": "local_separate_process",
            "licence_id": "Apache-2.0",
            "licence_verified": True,
            "verified_on": "2026-12-20",
            "source_url": "https://example.invalid/sim-music/licence",
            "weights_sha256": "a" * 64,
            "commercial_video_use": "allowed",
            "attribution_required": False,
            "attribution_text": None,
            "cloud_prompt_consent": False,
        },
        "disclosure": {
            "ai_generated_label": True,
            "disclosure_text": "Musique générée par IA avec YourCut",
            "will_be_shown_in_video": True,
            "metadata_tag": True,
        },
    }
    req.update(overrides)
    return req


def plan_for(proposal, **overrides):
    plan = {
        "schema": PLAN_SCHEMA,
        "proposal_id": proposal["proposal_id"],
        "decision": "approved",
        "approver": "Nlox",
        "acknowledges_ai_disclosure": True,
        "acknowledges_licence": True,
        "acknowledges_simulation_only": True,
    }
    plan.update(overrides)
    return plan


class ProposeTests(unittest.TestCase):
    def propose(self, req=None):
        return propose_music_generation(req or request(), today=TODAY)

    def assert_refused(self, req, code=None):
        with self.assertRaises(MusicGenerateError) as ctx:
            self.propose(req)
        if code:
            self.assertEqual(ctx.exception.code, code)

    def test_preview_exact_and_not_generated(self):
        p = self.propose()
        self.assertFalse(p["applied"])
        self.assertFalse(p["generated"])
        preview = p["preview"]
        self.assertEqual(preview["kind"], "metadata_only")
        self.assertFalse(preview["audio_available"])
        self.assertEqual(preview["estimated_bytes_per_variation"], 5292044)
        self.assertEqual(preview["total_duration_seconds"], r(60))
        self.assertEqual([v["seed"] for v in preview["variations"]],
                         [42, 43])
        segments = preview["segments"]
        self.assertEqual([s["duration_seconds"] for s in segments],
                         [r(15, 4), r(45, 2), r(15, 4)])
        total = sum(Fraction(s["duration_seconds"]["num"],
                             s["duration_seconds"]["den"])
                    for s in segments)
        self.assertEqual(total, Fraction(30))
        self.assertEqual(preview["disclosure_preview"]["metadata_value"],
                         "ai-generated-music")

    def test_deterministic_and_input_not_mutated(self):
        req = request()
        snapshot = copy.deepcopy(req)
        self.assertEqual(self.propose(req)["proposal_id"],
                         self.propose(request())["proposal_id"])
        self.assertEqual(req, snapshot)

    def test_loop_and_verse_chorus_segments_sum_exact(self):
        for structure, count in (("loop", 1), ("verse_chorus", 4)):
            p = self.propose(request(structure=structure,
                                     duration_seconds=r(7, 2)))
            segments = p["preview"]["segments"]
            self.assertEqual(len(segments), count)
            total = sum(Fraction(s["duration_seconds"]["num"],
                                 s["duration_seconds"]["den"])
                        for s in segments)
            self.assertEqual(total, Fraction(7, 2))

    def test_mp3_size_unknown_not_invented(self):
        p = self.propose(request(output={"format": "mp3",
                                         "sample_rate_hz": 44100,
                                         "channels": 2}))
        self.assertIsNone(p["preview"]["estimated_bytes_per_variation"])

    def test_prompt_bounds_and_invisible(self):
        self.assert_refused(request(prompt="ab"), "text_length")
        self.assert_refused(request(prompt="x" * 501), "text_length")
        self.assert_refused(request(prompt="piano\u200bdoux et calme"),
                            "invisible_character")
        self.assert_refused(request(prompt="piano\ndoux et calme"),
                            "invisible_character")
        self.assert_refused(request(prompt=123), "not_a_string")

    def test_prompt_imitation_lyrics_secret_url(self):
        for prompt, code in (
            ("in the style of a famous singer, piano", "artist_imitation"),
            ("dans le style de quelqu'un de connu", "artist_imitation"),
            ("reprendre les paroles de la chanson connue",
             "copyrighted_material"),
            ("piano doux api_key=abc123", "secret_in_prompt"),
            ("comme https://example.invalid/track", "url_in_prompt"),
        ):
            self.assert_refused(request(prompt=prompt), code)

    def test_declarations_must_be_exact_false(self):
        self.assert_refused(request(imitates_identifiable_artist=True),
                            "artist_imitation")
        self.assert_refused(request(imitates_identifiable_artist=0),
                            "not_a_bool")
        self.assert_refused(request(uses_copyrighted_material=True),
                            "copyrighted_material")
        self.assert_refused(request(rights_basis="licensed_sample"),
                            "rights_basis")
        self.assert_refused(request(vocals="synthetic_voice"),
                            "vocals_not_supported")

    def test_duration_variations_tempo_bounds(self):
        self.assert_refused(request(duration_seconds=r(0)),
                            "duration_out_of_bounds")
        self.assert_refused(request(duration_seconds=r(181)),
                            "duration_out_of_bounds")
        self.assert_refused(request(duration_seconds=30.0),
                            "not_an_object")
        self.assert_refused(request(duration_seconds=r(1, 0)),
                            "rational_out_of_bounds")
        self.assert_refused(request(duration_seconds=r(30, 1001)),
                            "rational_out_of_bounds")
        self.assert_refused(request(variations=0), "variations")
        self.assert_refused(request(variations=5), "variations")
        self.assert_refused(request(variations=True), "variations")
        self.assert_refused(request(duration_seconds=r(180), variations=4),
                            "total_duration")
        self.assert_refused(request(tempo_bpm=r(39)),
                            "tempo_out_of_bounds")
        self.assert_refused(request(tempo_bpm=r(241)),
                            "tempo_out_of_bounds")
        # Bornes incluses acceptées.
        self.propose(request(duration_seconds=r(180), variations=3,
                             tempo_bpm=r(240)))
        self.propose(request(duration_seconds=r(1), tempo_bpm=None,
                             key=None, seed=None))

    def test_closed_sets_and_seed(self):
        self.assert_refused(request(genre="metal"), "genre")
        self.assert_refused(request(moods=[]), "list_bounds")
        self.assert_refused(request(moods=["calm", "calm"]),
                            "duplicate_value")
        self.assert_refused(request(instruments=["choir"]),
                            "value_not_allowed")
        self.assert_refused(request(structure="free"), "structure")
        self.assert_refused(request(key="H"), "key")
        self.assert_refused(request(seed=-1), "seed")
        self.assert_refused(request(seed=True), "seed")
        self.assert_refused(request(seed=2**31), "seed")
        # seed + variations ne doit pas déborder en aperçu.
        self.assert_refused(request(seed=2**31 - 1, variations=2), "seed")
        self.assert_refused(request(prompt="piano " + " " * 5000 + "doux"),
                            "text_length")

    def test_output_closed(self):
        self.assert_refused(request(output={"format": "ogg",
                                            "sample_rate_hz": 44100,
                                            "channels": 2}),
                            "output_format")
        self.assert_refused(request(output={"format": "wav",
                                            "sample_rate_hz": 48000.0,
                                            "channels": 2}),
                            "sample_rate")
        self.assert_refused(request(output={"format": "wav",
                                            "sample_rate_hz": 44100,
                                            "channels": 6}),
                            "channels")

    def test_unknown_keys_refused_everywhere(self):
        req = request()
        req["api_key"] = "x"
        self.assert_refused(req, "unknown_or_missing_keys")
        req = request()
        req["model"]["download_url"] = "https://example.invalid/x"
        self.assert_refused(req, "unknown_or_missing_keys")
        req = request()
        del req["disclosure"]["metadata_tag"]
        self.assert_refused(req, "unknown_or_missing_keys")
        self.assert_refused(request(schema="yourcut.music-generate/2"),
                            "schema")

    def test_licence_gate(self):
        def with_model(**kw):
            req = request()
            req["model"].update(kw)
            return req

        self.assert_refused(with_model(licence_verified=False),
                            "licence_unverified")
        self.assert_refused(with_model(licence_verified=1), "not_a_bool")
        self.assert_refused(with_model(commercial_video_use="unknown"),
                            "commercial_use_not_allowed")
        self.assert_refused(with_model(licence_id="CC-BY-NC-4.0"),
                            "licence_noncommercial")
        # NC refusé même vidéo déclarée non monétisée.
        req = with_model(licence_id="LicenseRef-NonCommercial")
        req["monetized_video"] = False
        self.assert_refused(req, "licence_noncommercial")
        self.assert_refused(with_model(licence_id="CC-BY-ND-4.0"),
                            "licence_pending_review")
        self.assert_refused(with_model(licence_id="LicenseRef-NCSA"),
                            "licence_noncommercial")
        self.assert_refused(with_model(licence_id="GPLv3",
                                       distribution="bundled"),
                            "copyleft_distribution")
        self.assert_refused(with_model(licence_id="GPL-3.0-only",
                                       distribution="bundled"),
                            "copyleft_distribution")
        self.propose(with_model(licence_id="GPL-3.0-only"))
        self.assert_refused(with_model(version="latest"),
                            "version_not_pinned")
        self.assert_refused(with_model(version="1.x"),
                            "version_not_pinned")
        self.assert_refused(with_model(weights_sha256="0" * 64),
                            "weights_not_pinned")
        self.assert_refused(with_model(weights_sha256="A" * 64),
                            "weights_not_pinned")
        self.assert_refused(with_model(verified_on="2026-12-22"),
                            "verified_on_future")
        self.assert_refused(with_model(verified_on="2026-02-30"),
                            "verified_on")
        self.assert_refused(with_model(
            source_url="http://example.invalid/licence"), "source_url")
        self.assert_refused(with_model(
            source_url="https://user:pw@example.invalid/licence"),
            "source_url")
        self.assert_refused(with_model(licence_id="Apache-2.0\u200b"),
                            "licence_id")

    def test_attribution_and_cloud(self):
        def with_model(**kw):
            req = request()
            req["model"].update(kw)
            return req

        self.assert_refused(with_model(licence_id="CC-BY-4.0"),
                            "attribution_incoherent")
        self.propose(with_model(licence_id="CC-BY-4.0",
                                attribution_required=True,
                                attribution_text="Musique : sim-music"))
        self.assert_refused(with_model(attribution_required=True,
                                       attribution_text="  "),
                            "text_length")
        self.assert_refused(with_model(attribution_text="orphelin"),
                            "attribution_incoherent")
        self.assert_refused(with_model(distribution="cloud_byok"),
                            "cloud_without_consent")
        self.propose(with_model(distribution="cloud_byok",
                                cloud_prompt_consent=True))
        self.assert_refused(with_model(cloud_prompt_consent=True),
                            "cloud_consent_incoherent")

    def test_disclosure_mandatory_and_explicit(self):
        def with_disclosure(**kw):
            req = request()
            req["disclosure"].update(kw)
            return req

        self.assert_refused(with_disclosure(ai_generated_label=False),
                            "disclosure_missing")
        self.assert_refused(with_disclosure(ai_generated_label=1),
                            "not_a_bool")
        self.assert_refused(with_disclosure(will_be_shown_in_video=False),
                            "disclosure_not_shown")
        self.assert_refused(with_disclosure(metadata_tag=False),
                            "disclosure_metadata_missing")
        self.assert_refused(with_disclosure(
            disclosure_text="Musique libre de droits pour la vidéo"),
            "disclosure_text_vague")
        self.propose(with_disclosure(
            disclosure_text="AI-generated music by YourCut"))

    def test_today_type(self):
        with self.assertRaises(MusicGenerateError) as ctx:
            propose_music_generation(request(),
                                     today=datetime(2026, 12, 21))
        self.assertEqual(ctx.exception.code, "today")


class SimulateTests(unittest.TestCase):
    def setUp(self):
        self.proposal = propose_music_generation(request(), today=TODAY)

    def assert_refused(self, proposal, plan, code):
        with self.assertRaises(MusicGenerateError) as ctx:
            simulate_music_generation(proposal, plan)
        self.assertEqual(ctx.exception.code, code)

    def test_simulated_record_never_generated(self):
        record = simulate_music_generation(self.proposal,
                                           plan_for(self.proposal))
        self.assertEqual(record["status"], "simulated_not_generated")
        self.assertFalse(record["generated"])
        self.assertIsNone(record["asset_id"])
        self.assertIsNone(record["audio_bytes"])
        self.assertEqual(record["licence_record"]["licence_id"],
                         "Apache-2.0")
        self.assertEqual(
            record["disclosure_record"]["disclosure_text"],
            "Musique générée par IA avec YourCut")

    def test_plan_mismatch_and_acknowledgements(self):
        p = self.proposal
        self.assert_refused(p, plan_for(p, proposal_id="0" * 64),
                            "plan_mismatch")
        self.assert_refused(p, plan_for(p, decision="rejected"),
                            "plan_not_approved")
        self.assert_refused(p, plan_for(p, approver="  "), "text_length")
        for field in ("acknowledges_ai_disclosure",
                      "acknowledges_licence",
                      "acknowledges_simulation_only"):
            self.assert_refused(p, plan_for(p, **{field: False}),
                                "acknowledgement_missing")
            self.assert_refused(p, plan_for(p, **{field: 1}), "not_a_bool")
        plan = plan_for(p)
        plan["generated"] = True
        self.assert_refused(p, plan, "unknown_or_missing_keys")

    def test_tampered_proposal_refused(self):
        for mutate in (
            lambda p: p["preview"].update(audio_available=True),
            lambda p: p["request"]["model"].update(
                licence_id="CC-BY-NC-4.0"),
            lambda p: p["request"]["disclosure"].update(
                disclosure_text="Musique libre pour la vidéo entière"),
            lambda p: p.update(proposal_id="f" * 64),
        ):
            proposal = copy.deepcopy(self.proposal)
            mutate(proposal)
            with self.assertRaises(MusicGenerateError):
                simulate_music_generation(proposal, plan_for(proposal))


if __name__ == "__main__":
    unittest.main()
