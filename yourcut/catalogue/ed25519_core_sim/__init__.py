"""Prototype extraction core Ed25519 (catalogue, non câblé, verify-only).

Voir ``docs/catalogue/ed25519-core-sim.md``. Aucun mint ni signature ici :
le signataire de test vit dans ``tests/fixtures_test_only.py`` (TEST ONLY).
"""
from .core import (  # noqa: F401
    Ed25519PublicKey,
    ed25519_validate_public_key,
    ed25519_verify,
)
