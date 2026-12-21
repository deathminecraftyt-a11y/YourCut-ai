"""Prototype vérificateur d'approbation Ed25519/JWKS — logique pure.

Conforme au plan ``docs/catalogue/plan-agent-loop-approbation.md`` §3-§4.
PROTOTYPE catalogue uniquement : aucun câblage MCP produit, aucune émission,
aucune clé privée, aucun réseau (la source JWKS est injectée). Fail-closed :
toute anomalie lève :class:`ApprovalVerificationError` (ou ``False`` pour le
callback compatible WritePath).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

ISSUER_PINNED = "https://quantum-mcp-nlox.vercel.app"  # domaine d'auth unique
AUDIENCE = "yourcut"
DOMAIN_PREFIX = b"yourcut.approval.v1\n"
MAX_TTL = {"yourcut.mcp.write_path.approve": 600,
           "yourcut.export.publish.approve": 300}
STEP_UP_MAX_AGE = 300
CLOCK_SKEW = 30
# Liste exacte = décision ouverte du plan §9.4 ; défaut prototype restrictif.
STRONG_AMR = frozenset({"webauthn", "hwk"})
_LEVELS = frozenset({"plan", "enhanced"})
_REQUIRED = frozenset({
    "v", "scope", "plan_id", "plan_hash", "project_id", "approver_id",
    "approval_level", "tool", "expires_at", "nonce",
    "iss", "aud", "sub", "sid", "actor_id", "decision", "auth_time",
    "amr", "iat", "nbf", "exp", "jti", "kid",
})


class ApprovalVerificationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _err(message: str) -> ApprovalVerificationError:
    return ApprovalVerificationError("approval_unverified", message)


# --- Ed25519 verify pur (RFC 8032), données publiques uniquement ----------
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    if (x * x - xx) % _P:
        raise ValueError("point hors courbe")
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _xrecover(_BY)
if _BX & 1:  # point de base RFC 8032 : x pair (encodage 5866…66)
    _BX = _P - _BX
# Coordonnées étendues (X, Y, Z, T), a = -1.
_B = (_BX, _BY, 1, _BX * _BY % _P)
_IDENTITY = (0, 1, 1, 0)


def _add(Pt, Qt):
    x1, y1, z1, t1 = Pt
    x2, y2, z2, t2 = Qt
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = 2 * _D * t1 * t2 % _P
    d = 2 * z1 * z2 % _P
    e, f, g, h = (b - a) % _P, (d - c) % _P, (d + c) % _P, (b + a) % _P
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _scalarmult(Pt, e: int):
    Q = _IDENTITY
    while e:
        if e & 1:
            Q = _add(Q, Pt)
        Pt = _add(Pt, Pt)
        e >>= 1
    return Q


def _encode_point(Pt) -> bytes:
    x, y, z, _t = Pt
    zi = pow(z, _P - 2, _P)
    ax, ay = x * zi % _P, y * zi % _P
    bits = [(ay >> i) & 1 for i in range(255)] + [ax & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _decode_point(data: bytes):
    if len(data) != 32:
        raise ValueError("point: 32 octets requis")
    y = int.from_bytes(data, "little") & ((1 << 255) - 1)
    sign = data[31] >> 7
    if y >= _P:
        raise ValueError("point non canonique")
    x = _xrecover(y)
    if x & 1 != sign:
        x = _P - x
    if x == 0 and sign:
        raise ValueError("point non canonique")
    return (x, y, 1, x * y % _P)


def ed25519_verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Vérification RFC 8032 stricte : S < L, points canoniques, équation."""
    try:
        if len(public_key) != 32 or len(signature) != 64:
            return False
        r_bytes, s_bytes = signature[:32], signature[32:]
        s = int.from_bytes(s_bytes, "little")
        if s >= _L:
            return False
        a_point = _decode_point(public_key)
        r_point = _decode_point(r_bytes)
        if _encode_point(a_point) != public_key:
            return False
        k = int.from_bytes(
            hashlib.sha512(r_bytes + public_key + message).digest(),
            "little") % _L
        return _encode_point(_scalarmult(_B, s)) == _encode_point(
            _add(r_point, _scalarmult(a_point, k)))
    except Exception:
        return False


# --- JWKS ------------------------------------------------------------------
def _b64url_decode(text: Any) -> bytes:
    if not isinstance(text, str) or not text or "=" in text:
        raise _err("base64url invalide")
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        raise _err("base64url invalide")
    # Canonique : ré-encodage identique (refuse bits de remplissage forgés).
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != text:
        raise _err("base64url non canonique")
    return raw


def parse_jwks(jwks: Any) -> dict:
    """{kid: clé publique 32 octets}. EdDSA/OKP/Ed25519 uniquement."""
    if not isinstance(jwks, Mapping) or not isinstance(jwks.get("keys"), list) \
            or not jwks["keys"]:
        raise _err("JWKS invalide")
    keys: dict = {}
    for entry in jwks["keys"]:
        if not isinstance(entry, Mapping):
            raise _err("entrée JWKS invalide")
        if entry.get("kty") != "OKP" or entry.get("crv") != "Ed25519":
            raise _err("JWKS: seuls OKP/Ed25519 sont acceptés")
        if entry.get("alg", "EdDSA") != "EdDSA":
            raise _err("JWKS: alg non autorisé")
        if entry.get("use", "sig") != "sig":
            raise _err("JWKS: use non autorisé")
        kid = entry.get("kid")
        if not isinstance(kid, str) or not kid or kid in keys:
            raise _err("JWKS: kid absent ou dupliqué")
        raw = _b64url_decode(entry.get("x"))
        if len(raw) != 32:
            raise _err("JWKS: x doit faire 32 octets")
        try:
            _decode_point(raw)
        except ValueError:
            raise _err("JWKS: point invalide")
        keys[kid] = raw
    return keys


@dataclass(frozen=True)
class ExpectedBinding:
    """Liaison à la demande figée (anti cross-plan / cross-scope)."""
    plan_id: str
    plan_hash: str
    project_id: str
    tool: str
    approval_level: str
    actor_id: str
    scope: str = "yourcut.mcp.write_path.approve"


@dataclass(frozen=True)
class VerifiedApproval:
    sub: str
    kid: str
    jti: str
    auth_time: int
    exp: int
    sid_sha256: str  # jamais le sid ni le jeton en journal (plan §4)
    claims: Mapping[str, Any]


def _check_str(c: Mapping, name: str) -> str:
    v = c[name]
    if not isinstance(v, str) or not v or len(v) > 512:
        raise _err(f"claim {name} invalide")
    return v


def _check_int(c: Mapping, name: str) -> int:
    v = c[name]
    if not isinstance(v, int) or isinstance(v, bool):
        raise _err(f"claim {name} invalide")
    return v


class ApprovalVerifier:
    """Vérificateur injectable. ``jwks_source`` : dict JWKS statique ou
    callable() -> dict (refresh borné : un seul par kid inconnu, cache TTL).
    ``jti_consumer(jti, exp) -> bool`` optionnel (magasin durable = lot B).
    L'issuer par défaut est épinglé ; le paramètre n'existe que pour le
    double de test / future config signée (plan §4), jamais via env."""

    def __init__(self, *, issuer: str = ISSUER_PINNED,
                 audience: str = AUDIENCE, jwks_source: Any,
                 clock: Callable[[], float] = time.time,
                 jwks_cache_ttl: int = 300,
                 strong_amr: frozenset = STRONG_AMR,
                 jti_consumer: Optional[Callable[[str, int], bool]] = None):
        self._issuer, self._audience = issuer, audience
        self._source, self._clock = jwks_source, clock
        self._ttl, self._strong_amr = jwks_cache_ttl, strong_amr
        self._jti_consumer = jti_consumer
        self._keys: Optional[dict] = None
        self._fetched_at = 0.0
        self.refresh_count = 0

    def _load_keys(self, *, force: bool = False) -> dict:
        now = self._clock()
        if self._keys is not None and not force \
                and now - self._fetched_at < self._ttl:
            return self._keys
        raw = self._source() if callable(self._source) else self._source
        self._keys = parse_jwks(raw)
        self._fetched_at = now
        self.refresh_count += 1
        return self._keys

    def _key_for(self, kid: str) -> bytes:
        keys = self._load_keys()
        if kid not in keys and callable(self._source):
            keys = self._load_keys(force=True)  # un seul refresh borné
        if kid not in keys:
            raise _err("kid inconnu")
        return keys[kid]

    def verify(self, proof: Any, expected: ExpectedBinding) -> VerifiedApproval:
        if not isinstance(proof, str) or proof.count(".") != 1:
            raise _err("preuve illisible")
        body, sig_text = proof.split(".", 1)
        claims_raw = _b64url_decode(body)
        signature = _b64url_decode(sig_text)
        try:
            claims = json.loads(claims_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _err("claims illisibles")
        if not isinstance(claims, dict) or not _REQUIRED.issubset(claims):
            raise _err("claims requis absents")
        c = claims
        # Identité / portée épinglées.
        if c["iss"] != self._issuer:
            raise _err("iss étranger")
        if c["aud"] != self._audience:
            raise _err("aud étrangère")
        if c["v"] != 1 or isinstance(c["v"], bool):
            raise _err("version de preuve non supportée")
        if c["scope"] not in MAX_TTL or c["scope"] != expected.scope:
            raise _err("scope étranger (cross-scope)")
        if c["decision"] != "approve":
            raise _err("decision != approve")
        kid = _check_str(c, "kid")
        sub, sid, actor = (_check_str(c, "sub"), _check_str(c, "sid"),
                           _check_str(c, "actor_id"))
        # Cohérences sur-ensemble (plan §3).
        if _check_str(c, "approver_id") != "user:" + sub:
            raise _err("approver_id != user:sub")
        jti, nonce = _check_str(c, "jti"), _check_str(c, "nonce")
        if jti != nonce or not 8 <= len(jti) <= 128:
            raise _err("jti != nonce ou longueur invalide")
        exp, expires_at = _check_int(c, "exp"), _check_int(c, "expires_at")
        if exp != expires_at:
            raise _err("exp != expires_at")
        # Liaison demande figée : refus cross-plan/outil/niveau.
        for name, want in (("plan_id", expected.plan_id),
                           ("plan_hash", expected.plan_hash),
                           ("project_id", expected.project_id),
                           ("tool", expected.tool),
                           ("approval_level", expected.approval_level),
                           ("actor_id", expected.actor_id)):
            if _check_str(c, name) != want:
                raise _err(f"liaison {name} différente de la demande")
        if c["approval_level"] not in _LEVELS:
            raise _err("approval_level inconnu")
        if sub == actor or "user:" + sub == actor:
            raise ApprovalVerificationError(
                "approval_self_approval", "auto-approbation refusée")
        # Temps : TTL, fenêtre, skew, step-up.
        iat, nbf = _check_int(c, "iat"), _check_int(c, "nbf")
        auth_time = _check_int(c, "auth_time")
        now = int(self._clock())
        if exp - iat > MAX_TTL[c["scope"]] or exp <= iat:
            raise _err("TTL excessif ou incohérent")
        if now >= exp:
            raise ApprovalVerificationError("approval_expired", "preuve expirée")
        if nbf > now + CLOCK_SKEW or iat > now + CLOCK_SKEW:
            raise _err("preuve pas encore valide")
        if auth_time > iat + CLOCK_SKEW:
            raise _err("auth_time incohérent")
        amr = c["amr"]
        if not isinstance(amr, list) or not amr \
                or not all(isinstance(a, str) and a for a in amr):
            raise _err("amr absent")
        step_up = c["approval_level"] == "enhanced" \
            or c["scope"].endswith("publish.approve")
        if step_up and (iat - auth_time > STEP_UP_MAX_AGE
                        or not self._strong_amr.intersection(amr)):
            raise ApprovalVerificationError(
                "approval_step_up_required",
                "step-up récent avec facteur fort requis")
        # Signature en dernier, sur l'entrée de domaine du plan §3.
        public_key = self._key_for(kid)
        if not ed25519_verify(public_key, DOMAIN_PREFIX + body.encode("ascii"),
                              signature):
            raise _err("signature invalide")
        if self._jti_consumer is not None \
                and not self._jti_consumer(jti, exp):
            raise ApprovalVerificationError("approval_replay", "jti déjà consommé")
        return VerifiedApproval(
            sub=sub, kid=kid, jti=jti, auth_time=auth_time, exp=exp,
            sid_sha256=hashlib.sha256(sid.encode()).hexdigest(), claims=c)

    def as_write_path_callback(self, expected: ExpectedBinding
                               ) -> Callable[[dict, str], bool]:
        """Callback ``(claims, proof) -> bool`` du contrat WritePath (plan §3).
        Les claims présentés doivent égaler ceux signés dans la preuve."""
        def _callback(claims: dict, proof: str) -> bool:
            try:
                verified = self.verify(proof, expected)
                return dict(claims) == dict(verified.claims)
            except Exception:
                return False
        return _callback


def make_approval_verifier(**kwargs: Any) -> ApprovalVerifier:
    return ApprovalVerifier(**kwargs)
