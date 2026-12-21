"""Tests du contrat simulé — positifs, négatifs, aller-retour SRT/VTT.

Lançables par unittest ou pytest, sans modèle ni fichier média.
"""

from __future__ import annotations

import math
import unittest
from dataclasses import replace

try:  # import package (pytest depuis la racine du dépôt)
    from yourcut.catalogue.transcription_contract_sim.contract import (
        ContractError,
        ModelPin,
        Segment,
        Transcript,
        export_srt,
        export_vtt,
        parse_srt,
        parse_vtt,
    )
    from yourcut.catalogue.transcription_contract_sim.fixtures import (
        EXPECTED_SRT,
        EXPECTED_VTT,
        fixture_transcript,
    )
except ImportError:  # import direct (python -m unittest dans ce dossier)
    from .contract import (  # type: ignore[no-redef]
        ContractError,
        ModelPin,
        Segment,
        Transcript,
        export_srt,
        export_vtt,
        parse_srt,
        parse_vtt,
    )
    from .fixtures import EXPECTED_SRT, EXPECTED_VTT, fixture_transcript  # type: ignore[no-redef]


def seg(start=0, end=1000, text="Bonjour.", confidence=0.9, speaker=None):
    return Segment(start, end, text, confidence, speaker)


def transcript(segments=None, **overrides):
    base = fixture_transcript()
    kwargs = dict(
        asset_id=base.asset_id,
        duration_ms=base.duration_ms,
        language=base.language,
        language_confidence=base.language_confidence,
        model=base.model,
        segments=tuple(segments) if segments is not None else base.segments,
    )
    kwargs.update(overrides)
    return Transcript(**kwargs)


class ContractTestCase(unittest.TestCase):
    def assert_code(self, code, fn, *args, **kwargs):
        with self.assertRaises(ContractError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)


class TestFixtureAndRoundTrip(ContractTestCase):
    def test_fixture_deterministic(self):
        self.assertEqual(fixture_transcript(), fixture_transcript())
        self.assertEqual(fixture_transcript().to_dict(), fixture_transcript().to_dict())

    def test_srt_golden_and_round_trip(self):
        t = fixture_transcript()
        self.assertEqual(export_srt(t), EXPECTED_SRT)
        self.assertEqual(parse_srt(export_srt(t)), t.cues())

    def test_vtt_golden_and_round_trip(self):
        t = fixture_transcript()
        self.assertEqual(export_vtt(t), EXPECTED_VTT)
        self.assertEqual(parse_vtt(export_vtt(t)), t.cues())

    def test_round_trip_preserves_speaker_absence_and_escapes(self):
        cues = parse_vtt(export_vtt(fixture_transcript()))
        self.assertEqual([c.speaker for c in cues], ["SPEAKER_00", "SPEAKER_01", None])
        self.assertEqual(cues[2].text, "Gain < 3 dB & voix claire.")

    def test_dict_round_trip(self):
        t = fixture_transcript()
        self.assertEqual(Transcript.from_dict(t.to_dict()), t)

    def test_touching_segments_allowed(self):
        t = transcript([seg(0, 1000), seg(1000, 2000, "Suite.")])
        self.assertEqual(len(t.segments), 2)

    def test_confidence_bounds_allowed(self):
        self.assertEqual(seg(confidence=0).confidence, 0.0)
        self.assertEqual(seg(confidence=1).confidence, 1.0)
        self.assertEqual(seg(confidence=-0.0).confidence, 0.0)

    def test_text_stripped(self):
        self.assertEqual(seg(text="  Bonjour.  ").text, "Bonjour.")


class TestSegmentRefusals(ContractTestCase):
    def test_overlap_refused(self):
        self.assert_code(
            "segment_overlap",
            transcript,
            [seg(0, 2000), seg(1500, 3000, "Chevauche.")],
        )

    def test_non_monotone_refused(self):
        self.assert_code(
            "segments_not_monotone",
            transcript,
            [seg(2000, 3000), seg(0, 1000, "Avant.")],
        )

    def test_out_of_duration_refused(self):
        self.assert_code(
            "segment_out_of_bounds", transcript, [seg(0, 12_001)]
        )

    def test_end_not_after_start_refused(self):
        self.assert_code("time_order", seg, 1000, 1000)
        self.assert_code("time_order", seg, 2000, 1000)

    def test_negative_start_refused(self):
        self.assert_code("time_negative", seg, -1, 1000)

    def test_float_and_bool_and_nan_times_refused(self):
        self.assert_code("time_type", seg, 0.0, 1000)
        self.assert_code("time_type", seg, True, 1000)
        self.assert_code("time_type", seg, math.nan, 1000)

    def test_empty_text_refused(self):
        self.assert_code("empty_text", seg, text="")
        self.assert_code("empty_text", seg, text="   \t ")

    def test_arrow_and_control_and_prefix_text_refused(self):
        self.assert_code("text_arrow", seg, text="a --> b")
        self.assert_code("text_control", seg, text="ligne1\nligne2")
        self.assert_code("text_speaker_prefix", seg, text="[SPEAKER_00] salut")

    def test_speaker_invalid_refused(self):
        self.assert_code("speaker_invalid", seg, speaker="")
        self.assert_code("speaker_invalid", seg, speaker="Jean Dupont")
        self.assert_code("speaker_invalid", seg, speaker="a:b")

    def test_empty_segments_refused(self):
        self.assert_code("segments_empty", transcript, [])


class TestConfidenceRefusals(ContractTestCase):
    def test_segment_confidence_out_of_range(self):
        self.assert_code("confidence_range", seg, confidence=-0.1)
        self.assert_code("confidence_range", seg, confidence=1.1)
        self.assert_code("confidence_range", seg, confidence=math.inf)

    def test_segment_confidence_nan_and_bool(self):
        self.assert_code("confidence_nan", seg, confidence=math.nan)
        self.assert_code("confidence_type", seg, confidence=True)
        self.assert_code("confidence_type", seg, confidence="0.9")

    def test_language_confidence_same_rules(self):
        self.assert_code(
            "confidence_nan", transcript, language_confidence=math.nan
        )
        self.assert_code(
            "confidence_range", transcript, language_confidence=1.5
        )


class TestMetadataRefusals(ContractTestCase):
    def test_asset_id_only_opaque(self):
        for bad in ("/home/user/audio.wav", "../audio.wav", "https://x.test/a.wav",
                    "a b", "", "ab"):
            self.assert_code("asset_id_invalid", transcript, asset_id=bad)

    def test_language_must_be_declared_code(self):
        for bad in ("", "français", "FR", "und", "fr_BE", "f"):
            self.assert_code("language_invalid", transcript, language=bad)
        self.assertEqual(transcript(language="fr").language, "fr")

    def test_model_must_be_pinned_with_licence(self):
        self.assert_code(
            "model_version_not_pinned", ModelPin, "sim-whisper", "latest", "MIT"
        )
        self.assert_code(
            "model_version_not_pinned", ModelPin, "sim-whisper", ">=1.2.3", "MIT"
        )
        self.assert_code(
            "model_version_not_pinned", ModelPin, "sim-whisper", "1.2", "MIT"
        )
        self.assert_code("model_licence", ModelPin, "sim-whisper", "1.2.3", "")
        self.assert_code("model_name", ModelPin, "", "1.2.3", "MIT")

    def test_duration_bounds(self):
        self.assert_code("duration_bounds", transcript, duration_ms=0)
        self.assert_code(
            "duration_bounds", transcript, duration_ms=24 * 60 * 60 * 1000 + 1
        )

    def test_dict_unknown_keys_refused_path_url(self):
        payload = fixture_transcript().to_dict()
        payload["path"] = "/tmp/audio.wav"
        self.assert_code("payload_keys", Transcript.from_dict, payload)
        payload = fixture_transcript().to_dict()
        payload["segments"][0]["url"] = "https://x.test/a.wav"
        self.assert_code("payload_keys", Transcript.from_dict, payload)

    def test_dict_missing_key_refused(self):
        payload = fixture_transcript().to_dict()
        del payload["language"]
        self.assert_code("payload_keys", Transcript.from_dict, payload)


class TestSubtitleParseRefusals(ContractTestCase):
    def test_srt_bad_index_and_timing(self):
        self.assert_code(
            "srt_block", parse_srt,
            "2\n00:00:00,000 --> 00:00:01,000\nBonjour.\n",
        )
        self.assert_code(
            "srt_timing", parse_srt,
            "1\n00:00:60,000 --> 00:00:61,000\nBonjour.\n",
        )

    def test_srt_overlap_refused_on_parse(self):
        payload = (
            "1\n00:00:00,000 --> 00:00:02,000\nUn.\n\n"
            "2\n00:00:01,000 --> 00:00:03,000\nDeux.\n"
        )
        self.assert_code("segment_overlap", parse_srt, payload)

    def test_vtt_header_and_markup(self):
        self.assert_code(
            "vtt_header", parse_vtt,
            "00:00:00.000 --> 00:00:01.000\nBonjour.\n",
        )
        self.assert_code(
            "vtt_markup", parse_vtt,
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n<b>Bonjour.</b>\n",
        )

    def test_empty_subtitles_refused(self):
        self.assert_code("subtitle_empty", parse_srt, "")
        self.assert_code("subtitle_empty", parse_vtt, "WEBVTT\n")

    def test_crlf_accepted(self):
        payload = EXPECTED_SRT.replace("\n", "\r\n")
        self.assertEqual(parse_srt(payload), fixture_transcript().cues())


class TestImmutability(ContractTestCase):
    def test_frozen(self):
        with self.assertRaises(Exception):
            fixture_transcript().language = "en"  # type: ignore[misc]
        changed = replace(fixture_transcript(), language="en")
        self.assertEqual(changed.language, "en")


if __name__ == "__main__":
    unittest.main()
