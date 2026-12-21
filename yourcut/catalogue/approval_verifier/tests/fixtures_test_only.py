"""TEST ONLY — émetteur double d'approbation. NE JAMAIS livrer ni importer
hors tests : seed fixe publique et étiquetée, issuer réservé ``test.invalid``,
kid ``test-only-approval``. Le code qui vérifie est le vérificateur prototype ;
seul l'émetteur est un double (plan §6). Aucun secret réel ici.
"""
from __future__ import annotations

import base64
import hashlib
import json

from ..verifier import DOMAIN_PREFIX, _B, _L, _encode_point, _scalarmult

TEST_ISSUER = "https://test.invalid/quantum"  # TEST ONLY, domaine réservé
TEST_KID = "test-only-approval"  # TEST ONLY
# TEST ONLY : seed déterministe publique, sans aucune valeur de secret.
_TEST_SEED = hashlib.sha256(b"TEST ONLY yourcut approval fixture seed").digest()
# TEST ONLY : second émetteur (clé attaquante / rotation) pour les refus.
_ATTACKER_SEED = hashlib.sha256(b"TEST ONLY attacker fixture seed").digest()


def _keypair(seed: bytes):
    h = hashlib.sha512(seed).digest()
    a_bytes = bytearray(h[:32])
    a_bytes[0] &= 248
    a_bytes[31] &= 63
    a_bytes[31] |= 64
    a = int.from_bytes(a_bytes, "little")
    public = _encode_point(_scalarmult(_B, a))
    return a, h[32:], public


def _sign(seed: bytes, message: bytes) -> bytes:
    a, prefix, public = _keypair(seed)
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(),
                       "little") % _L
    r_bytes = _encode_point(_scalarmult(_B, r))
    k = int.from_bytes(hashlib.sha512(r_bytes + public + message).digest(),
                       "little") % _L
    s = (r + k * a) % _L
    return r_bytes + s.to_bytes(32, "little")


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def test_jwks(kid: str = TEST_KID, seed: bytes = _TEST_SEED) -> dict:
    """JWKS TEST ONLY de la clé fixture."""
    _a, _p, public = _keypair(seed)
    return {"keys": [{"kty": "OKP", "crv": "Ed25519", "alg": "EdDSA",
                      "use": "sig", "kid": kid, "x": _b64url(public)}]}


def default_claims(now: int = 1_700_000_000, **overrides) -> dict:
    claims = {
        "v": 1, "scope": "yourcut.mcp.write_path.approve",
        "plan_id": "plan-A", "plan_hash": "hash-A", "project_id": "proj-1",
        "approver_id": "user:alice", "approval_level": "plan",
        "tool": "clip.trim", "expires_at": now + 300, "nonce": "jti-00000001",
        "iss": TEST_ISSUER, "aud": "yourcut", "sub": "alice",
        "sid": "session-test-only", "actor_id": "agent-1",
        "decision": "approve", "auth_time": now - 10, "amr": ["pwd"],
        "iat": now, "nbf": now, "exp": now + 300, "jti": "jti-00000001",
        "kid": TEST_KID,
    }
    claims.update(overrides)
    return claims


def mint_test_proof(claims: dict, seed: bytes = _TEST_SEED) -> str:
    """TEST ONLY : mint une preuve au format plan §3 (jamais en production)."""
    body = _b64url(json.dumps(claims, sort_keys=True,
                              separators=(",", ":")).encode())
    signature = _sign(seed, DOMAIN_PREFIX + body.encode("ascii"))
    return body + "." + _b64url(signature)


def mint_attacker_proof(claims: dict) -> str:
    """TEST ONLY : preuve signée par une clé hors JWKS (forgée)."""
    return mint_test_proof(claims, seed=_ATTACKER_SEED)
