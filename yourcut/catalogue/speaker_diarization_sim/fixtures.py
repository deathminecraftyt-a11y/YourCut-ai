"""Fixtures déterministes du contrat simulé (aucun modèle réel)."""

from __future__ import annotations

from .contract import (
    DiarizationRequest,
    DiarizationResult,
    EnginePin,
    SpeakerSegment,
)

# Moteur fictif épinglé : ne prétend ni exister ni porter cette licence
# dans le monde réel ; il sert uniquement à exercer le contrat.
FIXTURE_ENGINE = EnginePin(name="sim-diarizer", version="0.1.0", licence="MIT")


def fixture_request() -> DiarizationRequest:
    return DiarizationRequest(
        asset_id="asset_demo_001",
        duration_ms=12_000,
        consent_basis="participants_consented",
        min_speakers=1,
        max_speakers=4,
    )


def fixture_result() -> DiarizationResult:
    """Diarisation FR simulée : 2 locuteurs anonymes, 4 segments.

    Segments 1-2 qui se touchent (fin == début suivant, autorisé),
    trou de silence 5 000→5 500, segment 3 sans texte (diarisation
    seule), segment 4 exerçant l'échappement VTT (& < >) et la fusion
    adjacente avec le segment 3 (même locuteur, trou 200 ms).
    """
    return DiarizationResult(
        asset_id="asset_demo_001",
        duration_ms=12_000,
        engine=FIXTURE_ENGINE,
        segments=(
            SpeakerSegment(
                0, 2_400, "SPEAKER_00", 0.94,
                "Bonjour, on commence le montage.",
            ),
            SpeakerSegment(
                2_400, 5_000, "SPEAKER_01", 0.91,
                "Parfait, je lance la diarisation.",
            ),
            SpeakerSegment(5_500, 8_000, "SPEAKER_00", 0.88, None),
            SpeakerSegment(
                8_200, 10_000, "SPEAKER_00", 0.90,
                "Gain < 3 dB & voix claire.",
            ),
        ),
    )


EXPECTED_SRT = (
    "1\n"
    "00:00:00,000 --> 00:00:02,400\n"
    "[SPEAKER_00] Bonjour, on commence le montage.\n"
    "\n"
    "2\n"
    "00:00:02,400 --> 00:00:05,000\n"
    "[SPEAKER_01] Parfait, je lance la diarisation.\n"
    "\n"
    "3\n"
    "00:00:05,500 --> 00:00:08,000\n"
    "[SPEAKER_00]\n"
    "\n"
    "4\n"
    "00:00:08,200 --> 00:00:10,000\n"
    "[SPEAKER_00] Gain < 3 dB & voix claire.\n"
)

EXPECTED_VTT = (
    "WEBVTT\n"
    "\n"
    "00:00:00.000 --> 00:00:02.400\n"
    "<v SPEAKER_00>Bonjour, on commence le montage.</v>\n"
    "\n"
    "00:00:02.400 --> 00:00:05.000\n"
    "<v SPEAKER_01>Parfait, je lance la diarisation.</v>\n"
    "\n"
    "00:00:05.500 --> 00:00:08.000\n"
    "<v SPEAKER_00></v>\n"
    "\n"
    "00:00:08.200 --> 00:00:10.000\n"
    "<v SPEAKER_00>Gain &lt; 3 dB &amp; voix claire.</v>\n"
)
