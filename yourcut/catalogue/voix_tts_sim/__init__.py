"""Prototype pur — contrat voix TTS non clonée (simulation, fail-closed)."""
from .contrat import (
    CONSENT_V3_SCHEMA, DEFAULT_CATALOGUE, SCHEMA, DurationPreview, TtsPlan,
    TtsRefused, VoiceEntry, list_voices, parse_json_strict, validate_request,
)

__all__ = [
    "CONSENT_V3_SCHEMA", "DEFAULT_CATALOGUE", "SCHEMA", "DurationPreview",
    "TtsPlan", "TtsRefused", "VoiceEntry", "list_voices",
    "parse_json_strict", "validate_request",
]
