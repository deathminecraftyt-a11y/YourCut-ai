"""P1 audio YourCut — sidechain natif, restauration dialogue, transcription.

Logique pure (bibliothèque standard, aucune E/S) : voir
``docs/catalogue/p1-audio.md`` pour le constat, l'API et ce qui reste à
brancher dans le moteur SoundCraft / l'UI / le MCP (autres zones).
"""

from .common import AudioContractError
from .dialogue import (
    DialogueConfig,
    DialogueResult,
    preset_dialogue_leger,
    preset_dialogue_telephone,
    preset_dialogue_voix_ia,
    process_dialogue,
)
from .sidechain import (
    SidechainConfig,
    SidechainResult,
    SidechainRoute,
    automation_points,
    preset_compresseur_voix,
    preset_ducking_voix_musique,
    preset_gate_dialogue,
    process_sidechain,
    validate_routes,
)
from .transcription import (
    Transcript,
    TranscriptionRequest,
    TranscriptionSettings,
    Word,
    run_transcription,
    validate_words_document,
)

__all__ = [
    "AudioContractError",
    "DialogueConfig",
    "DialogueResult",
    "SidechainConfig",
    "SidechainResult",
    "SidechainRoute",
    "Transcript",
    "TranscriptionRequest",
    "TranscriptionSettings",
    "Word",
    "automation_points",
    "preset_compresseur_voix",
    "preset_dialogue_leger",
    "preset_dialogue_telephone",
    "preset_dialogue_voix_ia",
    "preset_ducking_voix_musique",
    "preset_gate_dialogue",
    "process_dialogue",
    "process_sidechain",
    "run_transcription",
    "validate_routes",
    "validate_words_document",
]
