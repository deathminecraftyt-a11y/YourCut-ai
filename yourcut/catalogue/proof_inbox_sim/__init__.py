"""Prototype inbox proof-file borné (catalogue, non câblé, sans mint).

Voir ``docs/catalogue/proof-inbox-sim.md``. Aucune signature n'est émise
ni vérifiée ici : le vérificateur est injecté, les stubs vivent dans
``tests/`` et ``demo.py`` (SIMULATION, signature factice inutilisable).
"""
from .inbox import (  # noqa: F401
    MAX_BATCH_BYTES,
    MAX_BATCH_ENTRIES,
    MAX_FILE_BYTES,
    MAX_TTL_SECONDS,
    BoundedReplayRegistry,
    ExpectedBinding,
    InboxEntry,
    IntakeResult,
    ProofInbox,
    RefusalCode,
    canonical_bytes,
)
