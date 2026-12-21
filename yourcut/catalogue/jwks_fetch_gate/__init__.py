"""Prototype garde fetch JWKS (catalogue, non câblé).

Voir ``docs/catalogue/jwks-fetch-gate.md``. Aucun réseau ici : le transport
est injecté, les tests utilisent des doubles en mémoire.
"""
from .gate import (  # noqa: F401
    FETCH_COOLDOWN_SECONDS, FETCH_MAX_BYTES, FETCH_TIMEOUT_SECONDS,
    ISSUER_PINNED, JSON_MAX_DEPTH, JWKS_MAX_ENTRIES, JWKS_PATH_DEFAULT,
    FetchRequest, FetchResponse, JwksFetchError, JwksFetchGate,
    build_jwks_url, parse_bounded_jwks,
)
