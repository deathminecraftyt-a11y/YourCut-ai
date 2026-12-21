"""Prototype magasin ``jti`` v2 durable (non câblé).

Voir ``docs/catalogue/jti-store-v2.md`` : corrections QA F1–F7 du
prototype v1, instantané MAC, empreintes HMAC sous clé injectée,
durabilité fichier atomique + fsync. Aucun code produit ne l'importe.
"""
from .durable import DurableJtiStore  # noqa: F401
from .store import (  # noqa: F401
    CLOCK_SKEW, DEFAULT_MAX_SESSION_REVOKE_SECONDS, MAX_TTL, SCOPES,
    JtiError, JtiStoreV2, Receipt, binding_fingerprint,
)
