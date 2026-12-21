"""Prototype pur : contrat structure musicale déclarative IA (contract.py)."""

from .contract import (
    DEFAULT_MAX_CANDIDATES,
    HOST_SCHEMA,
    KEYS,
    LICENCES,
    MAX_CANDIDATES_LIMIT,
    MAX_SECTIONS,
    PROPOSAL_SCHEMA,
    REQUEST_SCHEMA,
    SECTION_TYPES,
    TYPE_WEIGHTS,
    USAGES,
    MusicStructureError,
    propose_music_structure,
)

__all__ = [
    "DEFAULT_MAX_CANDIDATES",
    "HOST_SCHEMA",
    "KEYS",
    "LICENCES",
    "MAX_CANDIDATES_LIMIT",
    "MAX_SECTIONS",
    "PROPOSAL_SCHEMA",
    "REQUEST_SCHEMA",
    "SECTION_TYPES",
    "TYPE_WEIGHTS",
    "USAGES",
    "MusicStructureError",
    "propose_music_structure",
]
