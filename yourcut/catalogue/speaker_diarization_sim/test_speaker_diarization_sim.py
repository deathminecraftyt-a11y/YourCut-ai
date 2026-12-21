"""Tests unittest du contrat diarisation simulé (logique pure)."""

from __future__ import annotations

import copy
import math
import unittest

try:
    from .contract import (
        MAX_SPEAKERS,
        ContractError,
        Cue,
        DiarizationRequest,
        DiarizationResult,
        EnginePin,
        SpeakerSegment,
        canonicalize_segments,
        check_result_against_request,
        export_srt,
        export_vtt,
        parse_srt,
        parse_vtt,
        speaker_label,
    )
    from .fixtures import (
        EXPECTED_SRT,
        EXPECTED_VTT,
        FIXTURE_ENGINE,
        fixture_request,
        fixture_result,
    )
except ImportError:  # exécution directe hors package
    from .contract import (  # type: ignore[no-redef]
        MAX_SPEAKERS,
        ContractError,
        Cue,
        DiarizationRequest,
        DiarizationResult,
        EnginePin,
        SpeakerSegment,
        canonicalize_segments,
        check_result_against_request,
        export_srt,
        export_vtt,
        parse_srt,
        parse_vtt,
        speaker_label,
    )
    from .fixtures import (  # type: ignore[no-redef]
        EXPECTED_SRT,
        EXPECTED_VTT,
        FIXTURE_ENGINE,
        fixture_request,
        fixture_result,
    )


def seg(start, end, speaker="SPEAKER_00", confidence=0.9, text="Bonjour."):
    return SpeakerSegment(start, end, speaker, confidence, text)


def result(segments, duration_ms=12_000, **kwargs):
    return DiarizationResult(
        asset_id="asset_demo_001",
        duration_ms=duration_ms,
        engine=FIXTURE_ENGINE,
        segments=tuple(segments),
        **kwargs,
    )


class ContractTestCase(unittest.TestCase):
    def assertCode(self, code, fn, *args, **kwargs):
        with self.assertRaises(ContractError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)


class TestFixtureAndExports(ContractTestCase):
    def test_fixture_valid_and_matches_request(self):
        res = fixture_result()
        self.assertEqual(res.speakers, ("SPEAKER_00", "SPEAKER_01"))
        self.assertEqual(res.speaker_count, 2)
        self.assertTrue(check_result_against_request(fixture_request(), res))

    def test_export_srt_exact(self):
        self.assertEqual(export_srt(fixture_result()), EXPECTED_SRT)

    def test_export_vtt_exact(self):
        self.assertEqual(export_vtt(fixture_result()), EXPECTED_VTT)

    def test_srt_round_trip_cues(self):
        res = fixture_result()
        self.assertEqual(parse_srt(export_srt(res)), res.cues())

    def test_vtt_round_trip_cues(self):
        res = fixture_result()
        self.assertEqual(parse_vtt(export_vtt(res)), res.cues())

    def test_label_only_cue_round_trips_both_formats(self):
        res = result([seg(0, 1_000, text=None)])
        self.assertIn("[SPEAKER_00]\n", export_srt(res))
        self.assertIn("<v SPEAKER_00></v>", export_vtt(res))
        self.assertEqual(parse_srt(export_srt(res))[0].text, None)
        self.assertEqual(parse_vtt(export_vtt(res))[0].text, None)

    def test_dict_round_trip_exact(self):
        res = fixture_result()
        payload = res.to_dict()
        self.assertEqual(payload["simulated"], True)
        self.assertEqual(payload["scope"], "single_asset")
        self.assertEqual(DiarizationResult.from_dict(payload).to_dict(), payload)
        # Aucune clé d'identification dans la forme canonique.
        flat = str(payload).lower()
        for forbidden in ("voiceprint", "embedding", "person_id"):
            self.assertNotIn(forbidden, flat)

    def test_stats_coverage_changes_exact(self):
        res = fixture_result()
        stats = res.stats()
        self.assertEqual(stats["SPEAKER_00"]["segments"], 3)
        self.assertEqual(stats["SPEAKER_00"]["speech_ms"], 6_700)
        self.assertEqual(stats["SPEAKER_01"]["speech_ms"], 2_600)
        self.assertAlmostEqual(
            stats["SPEAKER_00"]["share_of_speech"]
            + stats["SPEAKER_01"]["share_of_speech"],
            1.0,
        )
        self.assertEqual(
            res.coverage(),
            {"speech_ms": 9_300, "non_speech_ms": 2_700,
             "duration_ms": 12_000},
        )
        self.assertEqual(
            res.changes(),
            (
                {"at_ms": 2_400, "from_speaker": "SPEAKER_00",
                 "to_speaker": "SPEAKER_01"},
                {"at_ms": 5_500, "from_speaker": "SPEAKER_01",
                 "to_speaker": "SPEAKER_00"},
            ),
        )


class TestAnonymousBoundedSpeakers(ContractTestCase):
    def test_names_and_person_ids_refused(self):
        for label in ("Alice", "speaker_00", "SPEAKER_0", "SPEAKER_000",
                      "SPEAKER_16", "SPEAKER_99", "", "SPEAKER_00 ",
                      "person-42", None, 0):
            self.assertCode(
                "speaker_not_anonymous_label", seg, 0, 1_000, label
            )

    def test_max_speakers_boundary(self):
        segments = [
            seg(i * 1_000, i * 1_000 + 500, speaker_label(i))
            for i in range(MAX_SPEAKERS)
        ]
        res = result(segments, duration_ms=MAX_SPEAKERS * 1_000)
        self.assertEqual(res.speaker_count, MAX_SPEAKERS)
        self.assertEqual(speaker_label(MAX_SPEAKERS - 1), "SPEAKER_15")
        self.assertCode("speaker_index_bounds", speaker_label, MAX_SPEAKERS)
        self.assertCode("speaker_index_bounds", speaker_label, -1)
        self.assertCode("speaker_index_bounds", speaker_label, True)

    def test_first_appearance_must_be_canonical(self):
        # Commencer par SPEAKER_01 : trou/fantôme refusé.
        self.assertCode(
            "speaker_order_not_canonical",
            result, [seg(0, 1_000, "SPEAKER_01")],
        )
        # Sauter SPEAKER_01.
        self.assertCode(
            "speaker_order_not_canonical",
            result,
            [seg(0, 1_000, "SPEAKER_00"), seg(1_000, 2_000, "SPEAKER_02")],
        )

    def test_canonicalize_renumbers_by_first_appearance(self):
        raw = [
            seg(0, 1_000, "SPEAKER_07"),
            seg(1_000, 2_000, "SPEAKER_03"),
            seg(2_000, 3_000, "SPEAKER_07"),
        ]
        out = canonicalize_segments(raw)
        self.assertEqual(
            [s.speaker for s in out],
            ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"],
        )
        # Le résultat canonique est accepté tel quel.
        self.assertEqual(result(out).speaker_count, 2)

    def test_canonicalize_still_refuses_names_and_overlap(self):
        self.assertCode(
            "speaker_not_anonymous_label",
            lambda: SpeakerSegment(0, 1_000, "Bob", 0.9),
        )
        self.assertCode(
            "segment_overlap",
            canonicalize_segments,
            [seg(0, 2_000, "SPEAKER_05"), seg(1_000, 3_000, "SPEAKER_06")],
        )
        self.assertCode("segments_empty", canonicalize_segments, [])

    def test_identity_keys_refused_named(self):
        base = fixture_result().to_dict()
        for key in ("voiceprint", "embedding", "speaker_name", "person_id"):
            payload = copy.deepcopy(base)
            payload["segments"][0][key] = "x"
            self.assertCode(
                "identity_forbidden", DiarizationResult.from_dict, payload
            )
        payload = copy.deepcopy(base)
        payload["identity"] = "Alice"
        self.assertCode(
            "identity_forbidden", DiarizationResult.from_dict, payload
        )

    def test_unknown_keys_refused(self):
        payload = fixture_result().to_dict()
        payload["path"] = "/tmp/audio.wav"
        self.assertCode("payload_keys", DiarizationResult.from_dict, payload)
        payload = fixture_result().to_dict()
        del payload["scope"]
        self.assertCode("payload_keys", DiarizationResult.from_dict, payload)

    def test_simulated_and_scope_mandatory(self):
        self.assertCode(
            "not_simulated", result, [seg(0, 1_000)], simulated=False
        )
        self.assertCode(
            "not_simulated", result, [seg(0, 1_000)], simulated=1
        )
        self.assertCode(
            "scope_not_single_asset",
            result, [seg(0, 1_000)], scope="cross_asset",
        )
        payload = fixture_result().to_dict()
        payload["schema"] = "autre/9"
        self.assertCode("schema_mismatch", DiarizationResult.from_dict, payload)


class TestMonotoneSegments(ContractTestCase):
    def test_touching_segments_allowed(self):
        res = result([seg(0, 1_000), seg(1_000, 2_000, "SPEAKER_01")])
        self.assertEqual(len(res.segments), 2)

    def test_overlap_refused_including_simultaneous_speech(self):
        self.assertCode(
            "segment_overlap",
            result,
            [seg(0, 2_000), seg(1_999, 3_000, "SPEAKER_01")],
        )

    def test_non_monotone_refused(self):
        self.assertCode(
            "segments_not_monotone",
            result,
            [seg(2_000, 3_000), seg(0, 1_000, "SPEAKER_01")],
        )

    def test_out_of_bounds_and_bad_times(self):
        self.assertCode(
            "segment_out_of_bounds", result, [seg(0, 12_001)]
        )
        self.assertCode("time_negative", seg, -1, 1_000)
        self.assertCode("time_order", seg, 1_000, 1_000)
        self.assertCode("time_order", seg, 2_000, 1_000)
        self.assertCode("segment_too_short", seg, 0, 99)
        self.assertEqual(seg(0, 100).duration_ms, 100)  # borne incluse
        for bad in (0.0, "0", True, None):
            self.assertCode("time_type", seg, bad, 1_000)

    def test_empty_and_wrong_types(self):
        self.assertCode("segments_empty", result, [])
        self.assertCode("segments_type", result, "pas une liste")
        self.assertCode("segments_type", result, [object()])
        self.assertCode(
            "asset_id_invalid",
            lambda: DiarizationResult(
                "../audio.wav", 12_000, FIXTURE_ENGINE, (seg(0, 1_000),)
            ),
        )
        self.assertCode(
            "duration_bounds",
            lambda: DiarizationResult(
                "asset_demo_001", 0, FIXTURE_ENGINE, (seg(0, 1_000),)
            ),
        )

    def test_confidence_bounds(self):
        self.assertEqual(seg(0, 1_000, confidence=0).confidence, 0.0)
        self.assertEqual(seg(0, 1_000, confidence=1).confidence, 1.0)
        self.assertCode("confidence_nan", seg, 0, 1_000, confidence=math.nan)
        self.assertCode("confidence_range", seg, 0, 1_000, confidence=1.01)
        self.assertCode("confidence_range", seg, 0, 1_000, confidence=-0.1)
        self.assertCode(
            "confidence_range", seg, 0, 1_000, confidence=math.inf
        )
        self.assertCode("confidence_type", seg, 0, 1_000, confidence="0.9")
        self.assertCode("confidence_type", seg, 0, 1_000, confidence=True)


class TestTextGuards(ContractTestCase):
    def test_text_normalized_and_optional(self):
        self.assertEqual(seg(0, 1_000, text="  Bonjour. ").text, "Bonjour.")
        self.assertIsNone(seg(0, 1_000, text=None).text)
        self.assertCode("empty_text", seg, 0, 1_000, text="   ")
        self.assertCode("text_type", seg, 0, 1_000, text=42)

    def test_injection_and_ambiguity_refused(self):
        self.assertCode("text_arrow", seg, 0, 1_000, text="a --> b")
        self.assertCode(
            "text_speaker_prefix", seg, 0, 1_000,
            text="[SPEAKER_01] usurpation",
        )
        self.assertCode("text_control", seg, 0, 1_000, text="a\nb")
        self.assertCode("text_control", seg, 0, 1_000, text="a‮b")
        self.assertCode("text_too_long", seg, 0, 1_000, text="x" * 501)
        # NFD (e + accent combinant) refusé, NFC accepté.
        self.assertCode("text_not_nfc", seg, 0, 1_000, text="café")
        self.assertEqual(seg(0, 1_000, text="café").text, "café")


class TestRequestAndEngine(ContractTestCase):
    def test_consent_basis_mandatory_and_enumerated(self):
        for basis in ("self_recorded", "participants_consented",
                      "public_broadcast"):
            req = DiarizationRequest("asset_demo_001", 12_000, basis)
            self.assertEqual(req.min_speakers, 1)
            self.assertEqual(req.max_speakers, MAX_SPEAKERS)
        for basis in (None, "", "unknown", "consent"):
            self.assertCode(
                "consent_basis_invalid",
                DiarizationRequest, "asset_demo_001", 12_000, basis,
            )

    def test_speaker_bounds_in_request(self):
        base = ("asset_demo_001", 12_000, "self_recorded")
        self.assertCode(
            "speaker_bounds", DiarizationRequest, *base,
            min_speakers=0,
        )
        self.assertCode(
            "speaker_bounds", DiarizationRequest, *base,
            max_speakers=MAX_SPEAKERS + 1,
        )
        self.assertCode(
            "speaker_bounds", DiarizationRequest, *base,
            min_speakers=3, max_speakers=2,
        )
        self.assertCode(
            "speaker_bounds_type", DiarizationRequest, *base,
            min_speakers=True,
        )

    def test_result_against_request_mismatches(self):
        res = fixture_result()
        self.assertCode(
            "speaker_count_out_of_request_bounds",
            check_result_against_request,
            DiarizationRequest(
                "asset_demo_001", 12_000, "self_recorded",
                min_speakers=3, max_speakers=4,
            ),
            res,
        )
        self.assertCode(
            "asset_mismatch",
            check_result_against_request,
            DiarizationRequest("asset_autre_002", 12_000, "self_recorded"),
            res,
        )
        self.assertCode(
            "duration_mismatch",
            check_result_against_request,
            DiarizationRequest("asset_demo_001", 9_000, "self_recorded"),
            res,
        )

    def test_engine_pin_form_only(self):
        self.assertCode(
            "engine_version_not_pinned", EnginePin, "sim", "latest", "MIT"
        )
        self.assertCode(
            "engine_version_not_pinned", EnginePin, "sim", ">=1.0", "MIT"
        )
        self.assertCode("engine_name", EnginePin, "../sim", "1.0.0", "MIT")
        self.assertCode("engine_licence", EnginePin, "sim", "1.0.0", "")


class TestMergeAdjacent(ContractTestCase):
    def test_merge_same_speaker_within_gap(self):
        res = fixture_result()
        merged = res.merge_adjacent(max_gap_ms=300)
        self.assertEqual(len(merged), 3)
        last = merged[-1]
        self.assertEqual((last.start_ms, last.end_ms), (5_500, 10_000))
        self.assertEqual(last.text, "Gain < 3 dB & voix claire.")
        # Confiance pondérée par durée : (0.88*2500 + 0.90*1800)/4300.
        self.assertAlmostEqual(
            last.confidence, (0.88 * 2_500 + 0.90 * 1_800) / 4_300
        )
        # L'original n'est pas modifié.
        self.assertEqual(len(res.segments), 4)

    def test_no_merge_beyond_gap_or_across_speakers(self):
        res = fixture_result()
        self.assertEqual(len(res.merge_adjacent(max_gap_ms=199)), 4)
        touching = result([seg(0, 1_000), seg(1_000, 2_000, "SPEAKER_01")])
        self.assertEqual(len(touching.merge_adjacent(max_gap_ms=2_000)), 2)

    def test_merge_gap_bounds(self):
        res = fixture_result()
        self.assertCode("merge_gap_bounds", res.merge_adjacent, -1)
        self.assertCode("merge_gap_bounds", res.merge_adjacent, 2_001)
        self.assertCode("merge_gap_type", res.merge_adjacent, 1.5)
        self.assertCode("merge_gap_type", res.merge_adjacent, True)

    def test_merge_texts_joined(self):
        res = result([
            seg(0, 1_000, text="Première partie"),
            seg(1_100, 2_000, text="seconde partie."),
        ])
        merged = res.merge_adjacent(max_gap_ms=100)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].text, "Première partie seconde partie.")


class TestStrictParsers(ContractTestCase):
    def test_srt_requires_label_on_every_cue(self):
        payload = "1\n00:00:00,000 --> 00:00:01,000\nSans étiquette.\n"
        self.assertCode("srt_speaker_label_missing", parse_srt, payload)
        payload = "1\n00:00:00,000 --> 00:00:01,000\n[Alice] Bonjour.\n"
        self.assertCode("srt_speaker_label_missing", parse_srt, payload)

    def test_vtt_requires_voice_tag(self):
        payload = "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nBonjour.\n"
        self.assertCode("vtt_speaker_label_missing", parse_vtt, payload)
        payload = (
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n"
            "<v Alice>Bonjour.</v>\n"
        )
        self.assertCode("vtt_speaker_label_missing", parse_vtt, payload)

    def test_parsers_refuse_non_canonical_and_overlap(self):
        payload = (
            "1\n00:00:00,000 --> 00:00:01,000\n[SPEAKER_01] Bonjour.\n"
        )
        self.assertCode("speaker_order_not_canonical", parse_srt, payload)
        payload = (
            "WEBVTT\n\n"
            "00:00:00.000 --> 00:00:02.000\n<v SPEAKER_00>a</v>\n\n"
            "00:00:01.000 --> 00:00:03.000\n<v SPEAKER_01>b</v>\n"
        )
        self.assertCode("segment_overlap", parse_vtt, payload)

    def test_parsers_refuse_malformed(self):
        self.assertCode("subtitle_empty", parse_srt, "  \n")
        self.assertCode("vtt_header", parse_vtt, "PASWEBVTT\n")
        self.assertCode(
            "srt_block", parse_srt,
            "2\n00:00:00,000 --> 00:00:01,000\n[SPEAKER_00] a\n",
        )
        self.assertCode(
            "vtt_markup", parse_vtt,
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n"
            "<v SPEAKER_00>a <b>gras</b></v>\n",
        )
        self.assertCode("subtitle_type", parse_srt, None)
        self.assertCode(
            "subtitle_too_large", parse_vtt, "x" * 1_000_001
        )

    def test_engine_name_is_not_identity_but_extra_keys_refused(self):
        payload = fixture_result().to_dict()
        self.assertEqual(payload["engine"]["name"], "sim-diarizer")
        DiarizationResult.from_dict(payload)  # ne lève pas
        payload["engine"]["voiceprint"] = "x"
        self.assertCode("payload_keys", DiarizationResult.from_dict, payload)

    def test_vtt_literal_entity_round_trip(self):
        res = result([seg(0, 1_000, text="balise &lt;v&gt; littérale")])
        self.assertEqual(parse_vtt(export_vtt(res)), res.cues())
        self.assertEqual(parse_srt(export_srt(res)), res.cues())

    def test_merge_overlong_joined_text_fails_closed(self):
        res = result([
            seg(0, 1_000, text="x" * 400),
            seg(1_100, 2_000, text="y" * 400),
        ])
        self.assertCode("text_too_long", res.merge_adjacent, 100)

    def test_segment_ending_exactly_at_duration_allowed(self):
        res = result([seg(11_000, 12_000)])
        self.assertEqual(res.coverage()["non_speech_ms"], 11_000)

    def test_cue_direct_validation(self):
        cue = Cue(0, 1_000, "SPEAKER_00", None)
        self.assertIsNone(cue.text)
        self.assertCode(
            "speaker_not_anonymous_label", Cue, 0, 1_000, "Alice", "a"
        )


if __name__ == "__main__":
    unittest.main()
