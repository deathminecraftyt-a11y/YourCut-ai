"""Prototype simulé : store persistant (tmp seulement) de consentement
voix v3. Aucune voix réelle, aucun câblage produit, aucun MCP."""

from .store import (COMMERCIAL_USAGE, SCHEMA, USAGES, ConsentRefused,
                    ConsentStoreSim, Decision, StoreCorrupt,
                    StorePathRefused)

__all__ = [
    "COMMERCIAL_USAGE", "SCHEMA", "USAGES", "ConsentRefused",
    "ConsentStoreSim", "Decision", "StoreCorrupt", "StorePathRefused",
]
