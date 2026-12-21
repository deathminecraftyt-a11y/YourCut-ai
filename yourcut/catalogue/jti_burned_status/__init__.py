"""Prototype statut ``burned`` du magasin ``jti`` (non câblé).

Voir ``docs/catalogue/jti-burned-status.md`` : burn supplantée/
rejetée/révoquée non exécutable (``jti_revoked`` des deux côtés),
idempotent, refus après consommation sans mutation, migration des
tombstones ``jti_store_v2``. Logique pure, aucun code produit ne
l'importe.
"""
from .store import (  # noqa: F401
    BURN_REASONS, CLOCK_SKEW, MAX_TTL, SCOPES, STATUSES,
    BurnedJtiStore, JtiError, Receipt, binding_fingerprint,
)
