"""TEST ONLY — émetteur double d'approbation v2. NE JAMAIS livrer ni
importer hors tests : seed fixe publique et étiquetée, issuer réservé
``test.invalid``, kid ``test-only-approval``. Le code qui vérifie est le
vérificateur v2 ; seul l'émetteur est un double. Aucun secret réel ici,
aucun mint hors de ce fichier de tests.
"""
from __future__ import annotations

import base64
import hashlib
import json

from ..verifier import DOMAIN_PREFIX, _B, _L, _encode_point, _scalarmult

TEST_ISSUER = "https://test.invalid/quantum"  # TEST ONLY, domaine réservé
TEST_KID = "test-only-approval"  # TEST ONLY
# TEST ONLY : seed déterministe publique, sans aucune valeur de secret.
_TEST_SEED = hashlib.sha256(b"TEST ONLY yourcut approval v2 fixture").digest()
# TEST ONLY : second émetteur (clé attaquante / rotation) pour les refus.
_ATTACKER_SEED = hashlib.sha256(b"TEST ONLY attacker v2 fixture").digest()
# TEST ONLY : troisième émetteur (rotation JWKS).
_ROTATED_SEED = hashlib.sha256(b"TEST ONLY rotated v2 fixture").digest()


def _keypair(seed: bytes):
    h = hashlib.sha512(seed).digest()
    a_bytes = bytearray(h[:32])
    a_bytes[0] &= 248
    a_bytes[31] &= 63
    a_bytes[31] |= 64
    a = int.from_bytes(a_bytes, "little")
    public = _encode_point(_scalarmult(_B, a))
    return a, h[32:], public


def public_for_seed(seed: bytes) -> bytes:
    """TEST ONLY : clé publique fixture pour une seed donnée."""
    return _keypair(seed)[2]


def seed_for_index(index: int) -> bytes:
    """TEST ONLY : seeds distinctes pour les tests de bornes JWKS."""
    return hashlib.sha256(
        f"TEST ONLY yourcut v2 key {index}".encode()).digest()


def _sign(seed: bytes, message: bytes) -> bytes:
    a, prefix, public = _keypair(seed)
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(),
                       "little") % _L
    r_bytes = _encode_point(_scalarmult(_B, r))
    k = int.from_bytes(hashlib.sha512(r_bytes + public + message).digest(),
                       "little") % _L
    s = (r + k * a) % _L
    return r_bytes + s.to_bytes(32, "little")


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def jwks_entry(kid: str = TEST_KID, seed: bytes = _TEST_SEED,
               **overrides) -> dict:
    """TEST ONLY : entrée JWKS fixture, champs surchargeables."""
    entry = {"kty": "OKP", "crv": "Ed25519", "alg": "EdDSA",
             "use": "sig", "kid": kid, "x": b64url(public_for_seed(seed))}
    entry.update(overrides)
    return entry


def test_jwks(kid: str = TEST_KID, seed: bytes = _TEST_SEED) -> dict:
    """JWKS TEST ONLY de la clé fixture."""
    return {"keys": [jwks_entry(kid=kid, seed=seed)]}


def default_claims(now: int = 1_700_000_000, **overrides) -> dict:
    claims = {
        "v": 1, "scope": "yourcut.mcp.write_path.approve",
        "plan_id": "plan-A", "plan_hash": "hash-A", "project_id": "proj-1",
        "approver_id": "user:alice", "approval_level": "plan",
        "tool": "clip.trim", "expires_at": now + 300,
        "nonce": "jti-000000000001",
        "iss": TEST_ISSUER, "aud": "yourcut", "sub": "alice",
        "sid": "session-test-only", "actor_id": "agent-1",
        "decision": "approve", "auth_time": now - 10, "amr": ["pwd"],
        "iat": now, "nbf": now, "exp": now + 300,
        "jti": "jti-000000000001", "kid": TEST_KID,
    }
    claims.update(overrides)
    return claims


def claims_with_jti(now: int, jti: str, **overrides) -> dict:
    """TEST ONLY : claims cohérents (jti == nonce) pour un jti donné."""
    return default_claims(now, jti=jti, nonce=jti, **overrides)


def mint_test_proof(claims: dict, seed: bytes = _TEST_SEED) -> str:
    """TEST ONLY : mint une preuve au format v1 (jamais en production)."""
    body = b64url(json.dumps(claims, sort_keys=True,
                             separators=(",", ":")).encode())
    signature = _sign(seed, DOMAIN_PREFIX + body.encode("ascii"))
    return body + "." + b64url(signature)


def mint_raw_test_proof(body: bytes, seed: bytes = _TEST_SEED) -> str:
    """TEST ONLY : signe un corps brut (clés dupliquées, JSON invalide…)."""
    encoded = b64url(body)
    signature = _sign(seed, DOMAIN_PREFIX + encoded.encode("ascii"))
    return encoded + "." + b64url(signature)


def mint_attacker_proof(claims: dict) -> str:
    """TEST ONLY : preuve signée par une clé hors JWKS (forgée)."""
    return mint_test_proof(claims, seed=_ATTACKER_SEED)


def mint_rotated_proof(claims: dict) -> str:
    """TEST ONLY : preuve signée par la clé de rotation fixture."""
    return mint_test_proof(claims, seed=_ROTATED_SEED)
