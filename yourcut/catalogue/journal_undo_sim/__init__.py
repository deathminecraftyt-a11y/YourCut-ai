"""Prototype contrat journal undo rejouable (logique pure, non câblé).

Voir ``docs/catalogue/journal-undo-sim.md``. Aucun import produit,
aucun code produit n'importe ce package.
"""
from .journal import (
    GENESIS_HASH, JOURNAL_V, MAX_OPS_PER_ENTRY, Journal, JournalRefusal,
    ReplayResult, canonical_bytes, compact, compute_entry_hash,
    empty_state, hash_obj, replay, replay_compacted, state_hash,
    validate_operations, verify_chain,
)

__all__ = [
    "GENESIS_HASH", "JOURNAL_V", "MAX_OPS_PER_ENTRY", "Journal",
    "JournalRefusal", "ReplayResult", "canonical_bytes", "compact",
    "compute_entry_hash", "empty_state", "hash_obj", "replay",
    "replay_compacted", "state_hash", "validate_operations",
    "verify_chain",
]
