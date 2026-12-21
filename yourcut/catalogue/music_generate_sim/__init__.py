"""Prototype pur : contrat génération musique IA (voir contract.py)."""

from .contract import (
    MAX_DURATION,
    MAX_PROMPT_CHARS,
    MAX_TOTAL_DURATION,
    MAX_VARIATIONS,
    PLAN_SCHEMA,
    PROPOSAL_SCHEMA,
    SCHEMA,
    SIMULATED_SCHEMA,
    MusicGenerateError,
    propose_music_generation,
    simulate_music_generation,
)

__all__ = [
    "MAX_DURATION",
    "MAX_PROMPT_CHARS",
    "MAX_TOTAL_DURATION",
    "MAX_VARIATIONS",
    "PLAN_SCHEMA",
    "PROPOSAL_SCHEMA",
    "SCHEMA",
    "SIMULATED_SCHEMA",
    "MusicGenerateError",
    "propose_music_generation",
    "simulate_music_generation",
]
