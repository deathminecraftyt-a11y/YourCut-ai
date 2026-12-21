"""Prototype magasin ``jti`` d'approbation durable (logique pure).

Voir ``docs/catalogue/jti-store-prototype.md``. Aucun câblage
production ici : les équipes mcp/export branchent ce contrat sur
un support durable réel (contrainte UNIQUE / journal).
"""
from .store import (  # noqa: F401
    CLOCK_SKEW, MAX_TTL, SCOPES, JtiError, JtiStore, Receipt,
    binding_fingerprint,
)
