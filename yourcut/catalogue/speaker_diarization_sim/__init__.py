"""Prototype pur « contrat diarisation locuteurs IA » (simulation).

Locuteurs anonymes bornés, aucune identification vocale, aucun modèle.
"""

from .contract import (
    CONSENT_BASES,
    MAX_SPEAKERS,
    SCHEMA,
    SCOPE,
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
    fixture_request,
    fixture_result,
)

__all__ = [
    "CONSENT_BASES",
    "MAX_SPEAKERS",
    "SCHEMA",
    "SCOPE",
    "ContractError",
    "Cue",
    "DiarizationRequest",
    "DiarizationResult",
    "EnginePin",
    "SpeakerSegment",
    "canonicalize_segments",
    "check_result_against_request",
    "export_srt",
    "export_vtt",
    "parse_srt",
    "parse_vtt",
    "speaker_label",
    "EXPECTED_SRT",
    "EXPECTED_VTT",
    "fixture_request",
    "fixture_result",
]
