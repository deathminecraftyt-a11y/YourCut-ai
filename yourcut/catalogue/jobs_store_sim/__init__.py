"""Prototype jobs_store_sim : jobs persistants idempotents, simulés.

Voir ``docs/catalogue/jobs-store-sim.md``. tmp/SQLite uniquement, aucun
handler exécuté, aucun job réel, aucun câblage produit/MCP.
"""
from .store import (
    IdempotencyConflict, InvalidTransition, Job, JobsStoreError,
    JobsStoreSim, NotFound, StaleLease, Tombstone, ValidationError,
    canonical_json, request_hash, scoped_key_hash,
)

__all__ = [
    "IdempotencyConflict", "InvalidTransition", "Job", "JobsStoreError",
    "JobsStoreSim", "NotFound", "StaleLease", "Tombstone",
    "ValidationError", "canonical_json", "request_hash", "scoped_key_hash",
]
