"""Prototype vérificateur d'approbation Ed25519/JWKS (catalogue, non câblé)."""
from .verifier import (  # noqa: F401
    AUDIENCE, ISSUER_PINNED, ApprovalVerificationError, ApprovalVerifier,
    ExpectedBinding, VerifiedApproval, ed25519_verify, make_approval_verifier,
    parse_jwks,
)
