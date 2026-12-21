"""Prototype garde copies crypto + quarantaine (catalogue, non câblé).

Voir ``docs/catalogue/crypto-copies-gate-sim.md``. Lecture seule de l'arbre,
aucun mint, aucune copie modifiée.
"""
from .gate import (  # noqa: F401
    ED25519_COPY,
    ED25519_MINT,
    HMAC_MINT,
    PRODUIT,
    PROTOTYPE,
    QUARANTAINE,
    REGISTRY,
    TEST_ONLY,
    Declared,
    Finding,
    Report,
    scan,
)
