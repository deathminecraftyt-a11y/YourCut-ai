"""Fixtures déterministes du contrat simulé (aucun modèle réel)."""

from __future__ import annotations

from .contract import ModelPin, Segment, Transcript

# Modèle fictif épinglé : ne prétend ni exister ni porter cette licence
# dans le monde réel ; il sert uniquement à exercer le contrat.
FIXTURE_MODEL = ModelPin(name="sim-whisper", version="1.2.3", licence="MIT")


def fixture_transcript() -> Transcript:
    """Transcription FR simulée : 2 locuteurs + 1 segment sans locuteur.

    Le 3e segment exerce l'échappement VTT (& < >) ; les segments 1-2
    se touchent (fin == début suivant), ce qui est autorisé.
    """
    return Transcript(
        asset_id="asset_demo_001",
        duration_ms=12_000,
        language="fr-BE",
        language_confidence=0.97,
        model=FIXTURE_MODEL,
        segments=(
            Segment(0, 2_400, "Bonjour, on commence le montage.", 0.94, "SPEAKER_00"),
            Segment(2_400, 5_000, "Parfait, je lance la transcription.", 0.91, "SPEAKER_01"),
            Segment(5_500, 8_000, "Gain < 3 dB & voix claire.", 0.88, None),
        ),
    )


EXPECTED_SRT = (
    "1\n"
    "00:00:00,000 --> 00:00:02,400\n"
    "[SPEAKER_00] Bonjour, on commence le montage.\n"
    "\n"
    "2\n"
    "00:00:02,400 --> 00:00:05,000\n"
    "[SPEAKER_01] Parfait, je lance la transcription.\n"
    "\n"
    "3\n"
    "00:00:05,500 --> 00:00:08,000\n"
    "Gain < 3 dB & voix claire.\n"
)

EXPECTED_VTT = (
    "WEBVTT\n"
    "\n"
    "00:00:00.000 --> 00:00:02.400\n"
    "<v SPEAKER_00>Bonjour, on commence le montage.</v>\n"
    "\n"
    "00:00:02.400 --> 00:00:05.000\n"
    "<v SPEAKER_01>Parfait, je lance la transcription.</v>\n"
    "\n"
    "00:00:05.500 --> 00:00:08.000\n"
    "Gain &lt; 3 dB &amp; voix claire.\n"
)
