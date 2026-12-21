"""Prototype v2 vérificateur d'approbation Ed25519/JWKS (catalogue, non câblé).

Voir ``docs/catalogue/approval-verifier-v2.md``. Aucune émission ni mint
ici : les fixtures de signature vivent dans ``tests/`` (TEST ONLY).
"""
from .verifier import (  # noqa: F401
    AUDIENCE, DOMAIN_PREFIX, ISSUER_PINNED, JWKS_CACHE_TTL,
    JWKS_MAX_ENTRIES, JWKS_MAX_RETAINED, JWKS_REFRESH_COOLDOWN, MAX_TTL,
    PLAN_PREVIEW_TOOL, PROOF_MAX_BYTES, STRONG_AMR, ApprovalVerificationError,
    ApprovalVerifier, ApprovalVerifierV2, BurnReceipt, ExpectedBinding,
    VerifiedApproval, canonical_claims, ed25519_verify,
    make_approval_verifier_v2, parse_jwks,
)
