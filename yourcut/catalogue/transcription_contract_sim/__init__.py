"""Prototype pur « contrat transcription IA » (simulation, aucun modèle)."""

from .contract import (
    ContractError,
    Cue,
    ModelPin,
    Segment,
    Transcript,
    export_srt,
    export_vtt,
    parse_srt,
    parse_vtt,
)
from .fixtures import EXPECTED_SRT, EXPECTED_VTT, fixture_transcript

__all__ = [
    "ContractError",
    "Cue",
    "ModelPin",
    "Segment",
    "Transcript",
    "export_srt",
    "export_vtt",
    "parse_srt",
    "parse_vtt",
    "EXPECTED_SRT",
    "EXPECTED_VTT",
    "fixture_transcript",
]
