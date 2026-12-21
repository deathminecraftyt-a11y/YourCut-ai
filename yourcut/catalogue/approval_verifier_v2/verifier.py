"""Prototype v2 du vérificateur d'approbation Ed25519/JWKS — logique pure.

Corrige, dans une zone séparée et **sans aucun câblage produit**, les failles
prouvées par ``docs/catalogue/qa-approval-verifier.md`` selon les plans
``plan-corrections-approval-verifier.md`` et
``plan-corrections-qa-verifier.md`` (décisions par défaut D0'/D5/D6/D4'/D1'/
D2/D3) :

- **small-order / ordre mixte** : tout point ``A`` (clé JWKS, validé une fois
  à ``parse_jwks`` puis caché) et tout point ``R`` (à chaque vérification)
  doit être dans le sous-groupe d'ordre premier : identité refusée et
  ``[L]P == identité`` exigé. Ré-encodage canonique comparé pour ``A`` et
  ``R``.
- **rejeu fail-closed par défaut** : construire le vérificateur exige soit
  un magasin anti-rejeu (contrat ``jti_store`` : ``consume`` /
  ``verify_consumed`` / ``burn`` ou ``revoke``), soit le drapeau explicite
  ``pure_verify_only=True`` ; les deux ensemble = ``ValueError``.
  ``verify()`` reste **pure** (aucune consommation, répétable entre
  approbation et apply) ; la consommation est une opération séparée et
  typée, à l'apply : :meth:`ApprovalVerifierV2.consume`, puis
  :meth:`ApprovalVerifierV2.verify_consumed`.
- **burn** : :meth:`ApprovalVerifierV2.burn` brûle une preuve vérifiée
  supplantée/rejetée/révoquée sans la rendre exécutable (statut magasin
  ``burned`` si le magasin l'offre, sinon tombstone ``revoke`` du prototype
  ``jti_store`` actuel, qui rend ``verify_consumed`` refusé). Aucun refus
  avant consommation ne brûle : le callback
  compare les claims présentés (comparaison canonique typée) **avant** de
  consommer.
- **cooldown JWKS** : tout fetch tenté (premier chargement, refresh forcé,
  succès ou échec) pose l'horodatage monotone de référence ; aucun nouveau
  fetch avant +60 s. Cache TTL 300 s, single-flight sous verrou, hits cache
  frais jamais bloqués par un fetch lent, réentrée de la source refusée
  codée plutôt que deadlock.
- **JWKS mixte / stale** : les entrées non-Ed25519 ou non destinées à
  vérifier sont écartées, pas le document entier ; doublon de ``kid`` parmi
  les retenues ou zéro retenue = erreur. Aucun stale-if-error : cache
  expiré + source en échec = ``approval_jwks_unavailable`` codée, cache
  conservé mais non servi.
- **bornes/types** : preuve ≤ 8192 octets avant parsing, claims bornés et
  typés strictement (``type(v) is int``, ``scope`` chaîne avant lookup,
  ``jti`` 16–128 aligné magasin, clés JSON dupliquées refusées, ``amr``
  borné…), toute anomalie = :class:`ApprovalVerificationError` codée ou
  ``False`` (callback), jamais d'exception brute.

Format de preuve inchangé (domaine ``yourcut.approval.v1``, claims ``v=1``) :
v2 est l'implémentation du vérificateur, pas une nouvelle version de
preuve. Aucune émission, aucune clé privée, aucun réseau ici : la source
JWKS et le magasin sont injectés, les fixtures de signature vivent dans
``tests/`` uniquement (TEST ONLY).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping, Optional

from ..jti_store.store import JtiError, binding_fingerprint

ISSUER_PINNED = "https://quantum-mcp-nlox.vercel.app"  # domaine d'auth unique
AUDIENCE = "yourcut"
DOMAIN_PREFIX = b"yourcut.approval.v1\n"  # format de preuve inchangé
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
# Outil signé quand la liaison attendue ne fixe pas l'outil d'écriture
# (décision G1=T1 du plan lot A1 : seul l'outil de la demande figée est
# connu de l'émetteur ; l'empreinte de liaison porte alors tool=None).
PLAN_PREVIEW_TOOL = "yourcut.plan_preview"

# Bornes (plan corrigé §4/§6.1 : constantes décidées, pas des exemples).
PROOF_MAX_BYTES = 8192
CLAIMS_MAX_BYTES = 6144
CLAIMS_MAX_KEYS = 64
CLAIM_STR_MAX = 512
EXTRA_STR_MAX = 1024
AMR_MAX = 16
JWKS_MAX_ENTRIES = 256
JWKS_MAX_RETAINED = 64
KID_MAX_CHARS = 128
X_B64_MAX_CHARS = 64  # contrôlé avant décodage ; 32 octets = 43 caractères
JWKS_CACHE_TTL = 300
JWKS_REFRESH_COOLDOWN = 60
_EPOCH_MAX = 4102444800  # 2100-01-01, borne de sanity des horodatages
# Même charset que le magasin jti (alignement §2.1 du plan corrigé).
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_BURN_REASONS = frozenset(
    {"superseded", "rejected", "revoked", "expired_replaced"})
# Codes magasin préservés verbatim côté appelant ; le reste est rabattu.
_PRESERVED_STORE_CODES = frozenset({
    "approval_replay", "jti_conflict", "jti_revoked", "session_revoked",
    "approval_expired", "approval_unverified",
})


class ApprovalVerificationError(Exception):
    """Refus typé ; ``code`` est le contrat stable, sans secret dedans."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _err(message: str) -> ApprovalVerificationError:
    return ApprovalVerificationError("approval_unverified", message)


def _jwks_unavailable() -> ApprovalVerificationError:
    return ApprovalVerificationError(
        "approval_jwks_unavailable", "JWKS indisponible")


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
_IDENTITY_ENCODED = bytes([1]) + bytes(31)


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
    """Décode un point canonique ou lève ``ValueError``.

    Canonique : ``y < P``, bit de signe refusé si ``x == 0`` (contrôlé
    avant le retournement de signe, sinon ``x = P`` masquerait le cas),
    ré-encodage identique aux octets d'entrée.
    """
    if len(data) != 32:
        raise ValueError("point: 32 octets requis")
    y = int.from_bytes(data, "little") & ((1 << 255) - 1)
    sign = data[31] >> 7
    if y >= _P:
        raise ValueError("point non canonique")
    x = _xrecover(y)
    if x == 0 and sign:
        raise ValueError("point non canonique")
    if x & 1 != sign:
        x = _P - x
    point = (x, y, 1, x * y % _P)
    if _encode_point(point) != data:
        raise ValueError("point non canonique")
    return point


def _decode_subgroup_point(data: bytes):
    """Point canonique **dans le sous-groupe d'ordre premier** ou refus.

    Rejette l'identité et tout point tel que ``[L]P != identité`` : cela
    couvre les points small-order purs (ordre divisant le cofacteur 8,
    dont l'identité de la forgery QA) **et** les points d'ordre mixte
    (composante première + torsion), qu'une liste noire des 12 encodages
    ou le test ``[8]P`` laisseraient passer.
    """
    point = _decode_point(data)
    if data == _IDENTITY_ENCODED:
        raise ValueError("point identité refusé")
    if _encode_point(_scalarmult(point, _L)) != _IDENTITY_ENCODED:
        raise ValueError("point hors sous-groupe d'ordre premier")
    return point


def _verify_equation(a_point, public_key: bytes, message: bytes,
                     signature: bytes) -> bool:
    """Équation RFC 8032, ``A`` déjà validé sous-groupe par l'appelant."""
    r_bytes, s_bytes = signature[:32], signature[32:]
    s = int.from_bytes(s_bytes, "little")
    if s >= _L:
        return False
    try:
        r_point = _decode_subgroup_point(r_bytes)
    except ValueError:
        return False
    k = int.from_bytes(
        hashlib.sha512(r_bytes + public_key + message).digest(),
        "little") % _L
    return _encode_point(_scalarmult(_B, s)) == _encode_point(
        _add(r_point, _scalarmult(a_point, k)))


def ed25519_verify(public_key: Any, message: Any, signature: Any) -> bool:
    """Vérification RFC 8032 stricte, défense en profondeur complète.

    Appelée directement avec une clé non pré-validée, elle valide ``A``
    **et** ``R`` (canonique + sous-groupe ``[L]P``) à chaque appel.
    Types inattendus = ``False``, jamais d'exception.
    """
    try:
        if not isinstance(public_key, (bytes, bytearray)) \
                or not isinstance(message, (bytes, bytearray)) \
                or not isinstance(signature, (bytes, bytearray)):
            return False
        public_key, message, signature = (
            bytes(public_key), bytes(message), bytes(signature))
        if len(public_key) != 32 or len(signature) != 64:
            return False
        a_point = _decode_subgroup_point(public_key)
        return _verify_equation(a_point, public_key, message, signature)
    except Exception:
        return False


# --- base64url canonique borné ----------------------------------------------
def _b64url_decode(text: Any, *, max_chars: int) -> bytes:
    """Décode ou lève ``ValueError`` ; borne contrôlée avant décodage."""
    if not isinstance(text, str) or not text or len(text) > max_chars \
            or "=" in text:
        raise ValueError("base64url invalide")
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        raise ValueError("base64url invalide") from None
    # Canonique : ré-encodage identique (refuse bits de remplissage forgés).
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != text:
        raise ValueError("base64url non canonique")
    return raw


# --- JWKS : filtre, pas tout-ou-rien -----------------------------------------
@dataclass(frozen=True)
class _ValidatedKey:
    raw: bytes
    point: tuple  # point décodé, sous-groupe déjà prouvé à parse_jwks


def _has_control(text: str) -> bool:
    return any(unicodedata.category(c).startswith("C") for c in text)


def _parse_jwks_validated(jwks: Any) -> dict:
    """``{kid: _ValidatedKey}`` selon le filtre du plan corrigé §6.1.

    Écartées (document conservé) : entrées non-mapping, ``kty != OKP``,
    ``crv != Ed25519``, ``use`` présent != ``sig``, ``alg`` présent !=
    ``EdDSA``, ``key_ops`` présent sans ``"verify"``, et candidates
    Ed25519 dont ``kid``/``x``/point sont invalides (dont small-order).
    ``alg``/``use``/``key_ops`` absents : acceptés (RFC 7517, optionnels).
    Erreur document : forme globale invalide, > 256 entrées scannées,
    > 64 retenues, ``kid`` dupliqué parmi les retenues, zéro retenue.
    """
    def invalid(message: str) -> ApprovalVerificationError:
        return ApprovalVerificationError("approval_jwks_invalid", message)

    if not isinstance(jwks, Mapping):
        raise invalid("JWKS invalide")
    keys = jwks.get("keys")
    if not isinstance(keys, list) or not keys \
            or len(keys) > JWKS_MAX_ENTRIES:
        raise invalid("JWKS invalide")
    retained: dict = {}
    for entry in keys:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kty") != "OKP" or entry.get("crv") != "Ed25519":
            continue  # RSA/EC/X25519 d'un issuer multi-usages : écartés
        if "use" in entry and entry["use"] != "sig":
            continue
        if "alg" in entry and entry["alg"] != "EdDSA":
            continue
        if "key_ops" in entry:
            ops = entry["key_ops"]
            if not isinstance(ops, list) \
                    or not all(isinstance(o, str) for o in ops) \
                    or "verify" not in ops:
                continue
        kid = entry.get("kid")
        if not isinstance(kid, str) or not kid \
                or len(kid) > KID_MAX_CHARS or _has_control(kid):
            continue
        try:
            raw = _b64url_decode(entry.get("x"), max_chars=X_B64_MAX_CHARS)
            if len(raw) != 32:
                continue
            point = _decode_subgroup_point(raw)
        except ValueError:
            continue  # candidate invalide/small-order : écartée (D2)
        if kid in retained:
            raise invalid("JWKS: kid retenu dupliqué")
        retained[kid] = _ValidatedKey(raw=raw, point=point)
        if len(retained) > JWKS_MAX_RETAINED:
            raise invalid("JWKS: trop de clés retenues")
    if not retained:
        raise invalid("JWKS: aucune clé Ed25519 retenue")
    return retained


def parse_jwks(jwks: Any) -> dict:
    """``{kid: clé publique 32 octets}`` après filtre §6.1 (voir ci-dessus).

    Lève :class:`ApprovalVerificationError` code ``approval_jwks_invalid``
    pour les erreurs document ; les entrées écartées ne lèvent pas.
    """
    return {kid: key.raw
            for kid, key in _parse_jwks_validated(jwks).items()}


# --- liaison attendue / approbation vérifiée ---------------------------------
@dataclass(frozen=True)
class ExpectedBinding:
    """Liaison à la demande figée (anti cross-plan / cross-scope).

    ``tool=None`` (G1=T1) : la preuve doit porter
    ``tool == "yourcut.plan_preview"`` et l'empreinte de liaison du
    magasin est calculée avec ``tool=None``.
    """
    plan_id: str
    plan_hash: str
    project_id: str
    tool: Optional[str]
    approval_level: str
    actor_id: str
    scope: str = "yourcut.mcp.write_path.approve"

    def _tuple(self) -> tuple:
        return (self.scope, self.plan_id, self.plan_hash, self.project_id,
                self.tool, self.approval_level, self.actor_id)


def _validate_expected(expected: Any) -> ExpectedBinding:
    if not isinstance(expected, ExpectedBinding):
        raise _err("liaison attendue invalide")
    for name in ("plan_id", "plan_hash", "project_id", "actor_id"):
        value = getattr(expected, name)
        if not isinstance(value, str) or not value \
                or len(value) > CLAIM_STR_MAX or _has_control(value):
            raise _err("liaison attendue invalide")
    if expected.tool is not None and (
            not isinstance(expected.tool, str) or not expected.tool
            or len(expected.tool) > CLAIM_STR_MAX
            or _has_control(expected.tool)):
        raise _err("liaison attendue invalide")
    if not isinstance(expected.scope, str) \
            or expected.scope not in MAX_TTL \
            or expected.approval_level not in _LEVELS:
        raise _err("liaison attendue invalide")
    return expected


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass(frozen=True)
class VerifiedApproval:
    """Résultat de ``verify()`` pure ; opaque pour consume/burn.

    ``sid`` et les claims bruts ne sont ni journalisés ni dans le repr :
    seul ``sid_sha256`` est exposé. Les champs privés lient l'objet à
    l'instance de vérificateur qui l'a émis : un ``VerifiedApproval``
    fabriqué à la main ne peut ni consommer ni brûler le ``jti`` d'autrui.
    """
    sub: str
    kid: str
    jti: str
    scope: str
    iat: int
    exp: int
    auth_time: int
    sid_sha256: str
    claims: Mapping[str, Any] = field(repr=False)
    _sid: str = field(repr=False, compare=False)
    _origin: Any = field(repr=False, compare=False)
    _binding: tuple = field(repr=False, compare=False)
    _canonical: bytes = field(repr=False, compare=False)


@dataclass(frozen=True)
class BurnReceipt:
    """Preuve de burn : statut ``burned``, empreintes seulement."""
    status: str                 # toujours "burned"
    underlying_status: str      # "burned" (magasin étendu) ou "revoked"
    binding_fingerprint: str
    expires_at: int
    already: bool = False


# --- comparaison typée des claims présentés ----------------------------------
def canonical_claims(value: Any) -> Optional[bytes]:
    """Forme canonique JSON typée, ou ``None`` si non canonisable/borné.

    ``1``, ``1.0`` et ``True`` donnent trois formes distinctes ; tuple
    normalisé en liste (``amr`` côté présentateur vs liste signée) ;
    ``NaN``/infini, clés non-chaînes, structures trop profondes/grandes
    ou entiers énormes = refus. Mêmes paramètres JSON que
    ``binding_fingerprint`` du magasin (cohérence, domaine distinct).
    """
    nodes = [0]

    def normalize(item: Any, depth: int) -> Any:
        nodes[0] += 1
        if nodes[0] > 512 or depth > 6:
            raise ValueError("claims présentés hors bornes")
        if item is None or isinstance(item, bool):
            return item
        if isinstance(item, int):
            if abs(item) > 2 ** 63:
                raise ValueError("entier hors bornes")
            return item
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("flottant non fini")
            return item
        if isinstance(item, str):
            if len(item) > PROOF_MAX_BYTES:
                raise ValueError("chaîne hors bornes")
            return item
        if isinstance(item, (list, tuple)):
            if len(item) > 128:
                raise ValueError("liste hors bornes")
            return [normalize(v, depth + 1) for v in item]
        if isinstance(item, Mapping):
            if len(item) > CLAIMS_MAX_KEYS:
                raise ValueError("dict hors bornes")
            out = {}
            for k, v in item.items():
                if not isinstance(k, str) or len(k) > CLAIM_STR_MAX:
                    raise ValueError("clé hors bornes")
                out[k] = normalize(v, depth + 1)
            return out
        raise ValueError("type non canonisable")

    try:
        if not isinstance(value, Mapping):
            return None
        encoded = json.dumps(
            normalize(value, 0), sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        return None
    return encoded if len(encoded) <= PROOF_MAX_BYTES else None


# --- validation des claims signés ---------------------------------------------
def _check_claims_shape(claims: dict) -> None:
    """Bornes récursives sur toutes les valeurs, avant tout usage."""
    def walk(item: Any, depth: int) -> None:
        if depth > 4:
            raise _err("claims trop profonds")
        if item is None or isinstance(item, bool):
            return
        if isinstance(item, int):
            if abs(item) > 2 ** 63:
                raise _err("claim entier hors bornes")
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise _err("claim flottant non fini")
            return
        if isinstance(item, str):
            if len(item) > EXTRA_STR_MAX:
                raise _err("claim chaîne hors bornes")
            return
        if isinstance(item, list):
            if len(item) > 32:
                raise _err("claim liste hors bornes")
            for v in item:
                walk(v, depth + 1)
            return
        if isinstance(item, dict):
            if len(item) > 32:
                raise _err("claim dict hors bornes")
            for k, v in item.items():
                if not isinstance(k, str) or len(k) > CLAIM_STR_MAX:
                    raise _err("claim clé hors bornes")
                walk(v, depth + 1)
            return
        raise _err("claim de type inconnu")

    if len(claims) > CLAIMS_MAX_KEYS:
        raise _err("trop de claims")
    for value in claims.values():
        walk(value, 1)


def _check_str(c: Mapping, name: str, *, max_len: int = CLAIM_STR_MAX) -> str:
    v = c[name]
    if not isinstance(v, str) or not v or len(v) > max_len \
            or _has_control(v):
        raise _err(f"claim {name} invalide")
    return v


def _check_id(c: Mapping, name: str, *, min_len: int = 1) -> str:
    v = c[name]
    if not isinstance(v, str) or len(v) < min_len or not _ID_RE.match(v):
        raise _err(f"claim {name} invalide")
    return v


def _check_int(c: Mapping, name: str) -> int:
    v = c[name]
    if type(v) is not int or not 0 <= v <= _EPOCH_MAX:
        raise _err(f"claim {name} invalide")
    return v


def _no_duplicate_keys(pairs: list) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("clé JSON dupliquée")
        out[key] = value
    return out


def _reject_constant(_name: str) -> Any:
    raise ValueError("constante JSON refusée")


class ApprovalVerifierV2:
    """Vérificateur v2 injectable, fail-closed par défaut.

    ``jwks_source`` : dict JWKS statique (parsé une fois, aucun fetch) ou
    callable() -> dict (fetch paresseux, cache 300 s, cooldown 60 s sur
    horloge monotone injectée). Anti-rejeu : ``replay_store`` (contrat
    ``jti_store``) **ou** ``pure_verify_only=True`` explicite ; ni l'un ni
    l'autre, ou les deux, = ``ValueError`` à la construction. L'issuer par
    défaut est épinglé ; le paramètre n'existe que pour le double de test /
    future config signée, jamais via env (à garantir au point d'appel).
    """

    def __init__(self, *, issuer: str = ISSUER_PINNED,
                 audience: str = AUDIENCE, jwks_source: Any,
                 clock: Callable[[], float] = time.time,
                 monotonic_clock: Callable[[], float] = time.monotonic,
                 jwks_cache_ttl: int = JWKS_CACHE_TTL,
                 jwks_refresh_cooldown: int = JWKS_REFRESH_COOLDOWN,
                 strong_amr: frozenset = STRONG_AMR,
                 replay_store: Any = None,
                 pure_verify_only: bool = False):
        if not isinstance(issuer, str) or not issuer \
                or len(issuer) > CLAIM_STR_MAX or _has_control(issuer):
            raise ValueError("issuer invalide")
        if not isinstance(audience, str) or not audience \
                or len(audience) > CLAIM_STR_MAX or _has_control(audience):
            raise ValueError("audience invalide")
        if not callable(clock) or not callable(monotonic_clock):
            raise ValueError("horloges callables requises")
        for name, value, lo, hi in (
                ("jwks_cache_ttl", jwks_cache_ttl, 1, 3600),
                ("jwks_refresh_cooldown", jwks_refresh_cooldown, 0, 3600)):
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(f"{name} hors bornes")
        if not isinstance(strong_amr, (frozenset, set)) \
                or not strong_amr or len(strong_amr) > AMR_MAX \
                or not all(isinstance(a, str) and a and len(a) <= 64
                           for a in strong_amr):
            raise ValueError("strong_amr invalide")
        if type(pure_verify_only) is not bool:
            raise ValueError("pure_verify_only booléen requis")
        if replay_store is not None and pure_verify_only:
            raise ValueError(
                "configuration ambiguë : replay_store et "
                "pure_verify_only=True")
        if replay_store is None and not pure_verify_only:
            raise ValueError(
                "anti-rejeu requis : fournir replay_store, ou "
                "pure_verify_only=True explicite (verify() pure, "
                "aucune anti-rejeu promise)")
        if replay_store is not None:
            for method in ("consume", "verify_consumed"):
                if not callable(getattr(replay_store, method, None)):
                    raise ValueError(
                        f"replay_store sans {method} callable")
            if not callable(getattr(replay_store, "burn", None)) \
                    and not callable(getattr(replay_store, "revoke", None)):
                raise ValueError("replay_store sans burn/revoke callable")
        self._issuer, self._audience = issuer, audience
        self._clock, self._monotonic = clock, monotonic_clock
        self._ttl, self._cooldown = jwks_cache_ttl, jwks_refresh_cooldown
        self._strong_amr = frozenset(strong_amr)
        self._store = replay_store
        self._origin = object()
        self._lock = threading.Lock()
        self._tls = threading.local()
        self.fetch_count = 0
        self._last_fetch_at: Optional[float] = None
        # Cache : tuple (clés validées, fetched_at monotone) remplacé
        # atomiquement ; lecture sans verrou pour les hits frais.
        self._cache: Optional[tuple] = None
        self._static = not callable(jwks_source)
        if self._static:
            if not isinstance(jwks_source, Mapping):
                raise ValueError("jwks_source : dict ou callable requis")
            # Parsé une fois, fail-closed dès la construction ; les
            # mutations ultérieures du dict source sont sans effet.
            self._cache = (_parse_jwks_validated(jwks_source), 0.0)
            self._source = None
        else:
            self._source = jwks_source

    @property
    def refresh_count(self) -> int:
        return self.fetch_count

    # -- horloges ----------------------------------------------------------
    def _wall_now(self) -> int:
        try:
            value = self._clock()
        except Exception:
            raise _err("horloge murale indisponible") from None
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise _err("horloge murale invalide")
        return int(math.floor(value))

    def _mono_now(self) -> float:
        try:
            value = self._monotonic()
        except Exception:
            raise _jwks_unavailable() from None
        if isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise _jwks_unavailable()
        return float(value)

    # -- JWKS : cache, cooldown, single-flight ------------------------------
    def _fresh_keys(self, now_mono: float) -> Optional[dict]:
        cache = self._cache
        if cache is None:
            return None
        keys, fetched_at = cache
        age = now_mono - fetched_at
        return keys if 0 <= age < self._ttl else None

    def _key_for(self, kid: str) -> _ValidatedKey:
        if getattr(self._tls, "fetching", False):
            # La source (ou l'horloge) rappelle le vérificateur : refus
            # codé, jamais de deadlock sur le verrou single-flight.
            raise _jwks_unavailable()
        if self._static:
            keys = self._cache[0]
            if kid not in keys:
                raise _err("kid inconnu")
            return keys[kid]
        # Hit cache frais : aucun verrou, jamais bloqué par un fetch lent.
        cache = self._cache
        if cache is not None:
            keys, fetched_at = cache
            if kid in keys:
                age = self._mono_now() - fetched_at
                if 0 <= age < self._ttl:
                    return keys[kid]
        with self._lock:
            now_mono = self._mono_now()
            fresh = self._fresh_keys(now_mono)
            if fresh is not None and kid in fresh:
                return fresh[kid]
            if self._last_fetch_at is not None \
                    and now_mono - self._last_fetch_at < self._cooldown:
                # Cooldown : aucun fetch. Cache frais + kid inconnu =
                # kid inconnu ; cache expiré/absent = indisponible
                # (fail-closed borné, aucun stale servi).
                if fresh is not None:
                    raise _err("kid inconnu")
                raise _jwks_unavailable()
            # Tout fetch tenté pose la référence du cooldown, succès ou
            # échec, avant l'appel (la source peut avancer l'horloge).
            self._last_fetch_at = now_mono
            self.fetch_count += 1
            self._tls.fetching = True
            try:
                raw = self._source()
            except Exception:
                raise _jwks_unavailable() from None
            finally:
                self._tls.fetching = False
            try:
                keys = _parse_jwks_validated(raw)
            except Exception:
                raise _jwks_unavailable() from None
            # Parser d'abord, assigner après succès : un refresh raté
            # n'écrase jamais le cache existant.
            self._cache = (keys, now_mono)
            if kid not in keys:
                raise _err("kid inconnu")
            return keys[kid]

    # -- vérification pure ----------------------------------------------------
    def verify(self, proof: Any, expected: ExpectedBinding
               ) -> VerifiedApproval:
        """Authentifie la preuve. **Pure** : ne consomme rien, répétable.

        Ne promet aucune anti-rejeu à elle seule : consommer à l'apply via
        :meth:`consume` (ou le callback phase ``"apply"``).
        """
        expected = _validate_expected(expected)
        # Taille bornée avant tout parsing (anti-amplification CPU).
        if not isinstance(proof, str) or not proof \
                or len(proof) > PROOF_MAX_BYTES or proof.count(".") != 1:
            raise _err("preuve illisible ou hors bornes")
        body, sig_text = proof.split(".", 1)
        if not body or len(sig_text) != 86:  # 64 octets en base64url
            raise _err("preuve illisible")
        try:
            claims_raw = _b64url_decode(body, max_chars=PROOF_MAX_BYTES)
            signature = _b64url_decode(sig_text, max_chars=86)
        except ValueError:
            raise _err("preuve illisible") from None
        if len(signature) != 64 or len(claims_raw) > CLAIMS_MAX_BYTES:
            raise _err("preuve hors bornes")
        try:
            claims = json.loads(
                claims_raw.decode("utf-8"),
                object_pairs_hook=_no_duplicate_keys,
                parse_constant=_reject_constant)
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise _err("claims illisibles") from None
        if not isinstance(claims, dict) or not _REQUIRED.issubset(claims):
            raise _err("claims requis absents")
        c = claims
        _check_claims_shape(c)
        # Identité / portée épinglées, types stricts avant tout lookup.
        if type(c["v"]) is not int or c["v"] != 1:
            raise _err("version de preuve non supportée")
        if not isinstance(c["scope"], str) or c["scope"] not in MAX_TTL \
                or c["scope"] != expected.scope:
            raise _err("scope étranger (cross-scope)")
        if c["iss"] != self._issuer or not isinstance(c["iss"], str):
            raise _err("iss étranger")
        if c["aud"] != self._audience or not isinstance(c["aud"], str):
            raise _err("aud étrangère")
        if c["decision"] != "approve" \
                or not isinstance(c["decision"], str):
            raise _err("decision != approve")
        kid = _check_str(c, "kid", max_len=KID_MAX_CHARS)
        sub = _check_id(c, "sub")
        sid = _check_id(c, "sid")
        actor = _check_str(c, "actor_id")
        if _check_str(c, "approver_id") != "user:" + sub:
            raise _err("approver_id != user:sub")
        jti = _check_id(c, "jti", min_len=16)
        nonce = _check_id(c, "nonce", min_len=16)
        if jti != nonce or len(jti) > 128:
            raise _err("jti != nonce ou longueur invalide")
        exp, expires_at = _check_int(c, "exp"), _check_int(c, "expires_at")
        if exp != expires_at:
            raise _err("exp != expires_at")
        # Liaison demande figée : refus cross-plan/outil/niveau/acteur.
        for name, want in (("plan_id", expected.plan_id),
                           ("plan_hash", expected.plan_hash),
                           ("project_id", expected.project_id),
                           ("approval_level", expected.approval_level),
                           ("actor_id", expected.actor_id)):
            if _check_str(c, name) != want:
                raise _err(f"liaison {name} différente de la demande")
        tool_claim = _check_str(c, "tool")
        if expected.tool is None:
            if tool_claim != PLAN_PREVIEW_TOOL:
                raise _err("liaison tool différente de la demande")
        elif tool_claim != expected.tool:
            raise _err("liaison tool différente de la demande")
        if c["approval_level"] not in _LEVELS:
            raise _err("approval_level inconnu")
        if sub == actor or "user:" + sub == actor:
            raise ApprovalVerificationError(
                "approval_self_approval", "auto-approbation refusée")
        # Temps : TTL, fenêtre, skew, step-up.
        iat, nbf = _check_int(c, "iat"), _check_int(c, "nbf")
        auth_time = _check_int(c, "auth_time")
        now = self._wall_now()
        if exp - iat > MAX_TTL[c["scope"]] or exp <= iat:
            raise _err("TTL excessif ou incohérent")
        if now >= exp:
            raise ApprovalVerificationError(
                "approval_expired", "preuve expirée")
        if nbf > now + CLOCK_SKEW or iat > now + CLOCK_SKEW:
            raise _err("preuve pas encore valide")
        if auth_time > iat + CLOCK_SKEW:
            raise _err("auth_time incohérent")
        amr = c["amr"]
        if not isinstance(amr, list) or not 1 <= len(amr) <= AMR_MAX \
                or not all(isinstance(a, str) and a and len(a) <= 64
                           and not _has_control(a) for a in amr) \
                or len(set(amr)) != len(amr):
            raise _err("amr invalide")
        step_up = c["approval_level"] == "enhanced" \
            or c["scope"].endswith("publish.approve")
        if step_up and (iat - auth_time > STEP_UP_MAX_AGE
                        or not self._strong_amr.intersection(amr)):
            raise ApprovalVerificationError(
                "approval_step_up_required",
                "step-up récent avec facteur fort requis")
        canonical = canonical_claims(c)
        if canonical is None:
            raise _err("claims non canonisables")
        # Signature en dernier : lookup kid (cooldown), R sous-groupe,
        # équation. A est déjà validé sous-groupe depuis parse_jwks.
        key = self._key_for(kid)
        try:
            message = DOMAIN_PREFIX + body.encode("ascii")
        except UnicodeEncodeError:
            raise _err("preuve illisible") from None
        if not _verify_equation(key.point, key.raw, message, signature):
            raise _err("signature invalide")
        return VerifiedApproval(
            sub=sub, kid=kid, jti=jti, scope=c["scope"], iat=iat, exp=exp,
            auth_time=auth_time,
            sid_sha256=hashlib.sha256(sid.encode()).hexdigest(),
            claims=_freeze(c), _sid=sid, _origin=self._origin,
            _binding=expected._tuple(), _canonical=canonical)

    # -- consommation / burn typés (contrat jti_store) -----------------------
    def _check_verified(self, verified: Any, expected: Any,
                        now: Any) -> tuple:
        if not isinstance(verified, VerifiedApproval) \
                or verified._origin is not self._origin:
            raise _err("approbation non émise par ce vérificateur")
        expected = _validate_expected(expected)
        if expected._tuple() != verified._binding:
            raise _err("liaison différente de la preuve vérifiée")
        if type(now) is not int or not 0 <= now <= _EPOCH_MAX:
            raise _err("now invalide")
        binding = binding_fingerprint(
            scope=expected.scope, plan_id=expected.plan_id,
            plan_hash=expected.plan_hash, project_id=expected.project_id,
            tool=expected.tool, approval_level=expected.approval_level,
            actor_id=expected.actor_id)
        return expected, binding

    def _require_store(self) -> Any:
        if self._store is None:
            raise ApprovalVerificationError(
                "approval_replay_unavailable",
                "aucun magasin anti-rejeu (pure_verify_only)")
        return self._store

    @staticmethod
    def _map_store_error(exc: Exception) -> ApprovalVerificationError:
        if isinstance(exc, JtiError) \
                and exc.code in _PRESERVED_STORE_CODES:
            return ApprovalVerificationError(exc.code, str(exc))
        # jti_store_full/corrupt, invalid_argument, exception brute :
        # code générique côté appelant, cause au journal seulement.
        return ApprovalVerificationError(
            "jti_store_unavailable", "magasin jti indisponible")

    @staticmethod
    def _check_receipt(receipt: Any, *, statuses: frozenset,
                       binding: str, exp: int) -> Any:
        if getattr(receipt, "status", None) not in statuses \
                or getattr(receipt, "binding_fingerprint", None) != binding \
                or getattr(receipt, "expires_at", None) != exp:
            # Retour non-Receipt / incohérent : fail-closed. Le jti peut
            # être brûlé : ne jamais réessayer la même preuve.
            raise _err("reçu magasin incohérent")
        return receipt

    def consume(self, verified: VerifiedApproval,
                expected: ExpectedBinding, *, now: int) -> Any:
        """Consomme le ``jti`` exactement une fois, à l'apply/publish.

        Séquence prescrite : pré-contrôles d'exécution d'abord (tout refus
        avant consommation ne brûle pas), puis ``consume``, puis
        :meth:`verify_consumed`, puis exécution. Échec après consommation
        = terminal pour cette preuve : nouvelle approbation sur nouvel
        aperçu, jamais de retry de la même preuve.
        """
        store = self._require_store()
        _expected, binding = self._check_verified(verified, expected, now)
        if now >= verified.exp:
            raise ApprovalVerificationError(
                "approval_expired", "preuve expirée")
        try:
            receipt = store.consume(
                verified.jti, scope=verified.scope, binding=binding,
                sub=verified.sub, sid=verified._sid, iat=verified.iat,
                exp=verified.exp, now=now, signature_verified=True)
        except Exception as exc:
            raise self._map_store_error(exc) from None
        return self._check_receipt(
            receipt, statuses=frozenset({"consumed"}),
            binding=binding, exp=verified.exp)

    def verify_consumed(self, verified: VerifiedApproval,
                        expected: ExpectedBinding, *, now: int) -> Any:
        """Re-contrôle révocation/session/expiration avant exécution."""
        store = self._require_store()
        _expected, binding = self._check_verified(verified, expected, now)
        try:
            receipt = store.verify_consumed(
                verified.jti, binding=binding, now=now)
        except Exception as exc:
            raise self._map_store_error(exc) from None
        return self._check_receipt(
            receipt, statuses=frozenset({"consumed"}),
            binding=binding, exp=verified.exp)

    def burn(self, verified: VerifiedApproval,
             expected: ExpectedBinding, *, now: int,
             reason: str = "superseded") -> BurnReceipt:
        """Brûle une preuve vérifiée supplantée/rejetée/révoquée.

        Ne rend jamais la preuve exécutable : ``verify_consumed`` refuse
        ensuite (``approval_unverified`` avec le tombstone du magasin
        actuel, ``jti_revoked`` en re-présentation ``consume`` ; le statut
        ``burned`` distinct du plan exige l'extension ``jti_store``, hors
        zone de ce prototype). Une preuve déjà
        consommée ne se brûle pas ici (``approval_already_consumed``,
        sans mutation). Idempotent si déjà brûlée/révoquée. On ne brûle
        que des preuves vérifiées entrées au registre : une présentation
        non authentifiée ne peut pas griller la preuve d'autrui.
        """
        if reason not in _BURN_REASONS:
            raise ValueError(f"reason de burn inconnue : {reason!r}")
        store = self._require_store()
        _expected, binding = self._check_verified(verified, expected, now)
        try:
            self.verify_consumed(verified, expected, now=now)
        except ApprovalVerificationError as exc:
            if exc.code in ("session_revoked", "approval_expired",
                            "jti_conflict"):
                # Un enregistrement consommé existe (ces codes de
                # verify_consumed le supposent) : ne pas le masquer.
                raise ApprovalVerificationError(
                    "approval_already_consumed",
                    "preuve déjà consommée : burn refusé") from None
            if exc.code not in ("approval_unverified", "jti_revoked"):
                raise
            # approval_unverified = jamais consommée ; jti_revoked =
            # déjà brûlée/révoquée (idempotence ci-dessous).
        else:
            raise ApprovalVerificationError(
                "approval_already_consumed",
                "preuve déjà consommée : burn refusé")
        burn_fn = getattr(store, "burn", None)
        try:
            if callable(burn_fn):
                receipt = burn_fn(
                    verified.jti, scope=verified.scope, binding=binding,
                    sub=verified.sub, sid=verified._sid,
                    iat=verified.iat, exp=verified.exp, now=now,
                    signature_verified=True, reason=reason)
                statuses = frozenset({"burned"})
            else:
                # Magasin actuel : tombstone revoke (statut revoked).
                receipt = store.revoke(
                    verified.jti, revoker_sub=verified.sub, now=now,
                    is_admin=False, signature_verified=True,
                    scope=verified.scope, binding=binding,
                    sub=verified.sub, sid=verified._sid,
                    iat=verified.iat, exp=verified.exp)
                statuses = frozenset({"revoked", "burned"})
        except Exception as exc:
            raise self._map_store_error(exc) from None
        self._check_receipt(receipt, statuses=statuses, binding=binding,
                            exp=verified.exp)
        return BurnReceipt(
            status="burned", underlying_status=receipt.status,
            binding_fingerprint=binding, expires_at=verified.exp,
            already=bool(getattr(receipt, "already", False)))

    # -- callback WritePath (phases approve / apply) --------------------------
    def as_write_path_callback(
            self, expected: Optional[ExpectedBinding] = None, *,
            phase: str = "apply") -> Callable[..., bool]:
        """Callback ``(claims, proof[, binding]) -> bool``, fail-closed.

        Phase ``"approve"`` : vérifier + comparer les claims présentés,
        **sans consommer** (la revérification à l'apply doit passer).
        Phase ``"apply"`` (défaut) : vérifier, comparer, consommer,
        re-vérifier consommé — exige un magasin, refusé dès la création
        du callback sinon. La comparaison typée précède toujours la
        consommation : aucun refus ne brûle le ``jti``. ``binding``
        optionnel (dict du contrat G2) construit la liaison par appel ;
        s'il contredit ``expected`` figé, refus sans burn.
        """
        if phase not in ("approve", "apply"):
            raise ValueError(f"phase inconnue : {phase!r}")
        if phase == "apply" and self._store is None:
            raise ValueError(
                "callback apply sans magasin anti-rejeu refusé")
        if expected is not None:
            _validate_expected(expected)

        def _callback(claims: Any, proof: Any,
                      binding: Any = None) -> bool:
            try:
                expct = expected
                if binding is not None:
                    built = _binding_from_mapping(binding)
                    if expct is not None and built != expct:
                        return False
                    expct = built
                if expct is None:
                    return False
                verified = self.verify(proof, expct)
                if canonical_claims(claims) != verified._canonical:
                    return False
                if phase == "approve":
                    return True
                now = self._wall_now()
                self.consume(verified, expct, now=now)
                self.verify_consumed(verified, expct, now=now)
                return True
            except Exception:
                return False

        return _callback


def _binding_from_mapping(binding: Any) -> ExpectedBinding:
    if not isinstance(binding, Mapping):
        raise _err("binding illisible")
    allowed = {"plan_id", "plan_hash", "project_id", "tool",
               "approval_level", "actor_id", "scope"}
    if not set(binding).issubset(allowed) \
            or not {"plan_id", "plan_hash", "project_id",
                    "approval_level", "actor_id"}.issubset(binding):
        raise _err("binding illisible")
    return _validate_expected(ExpectedBinding(
        plan_id=binding["plan_id"], plan_hash=binding["plan_hash"],
        project_id=binding["project_id"], tool=binding.get("tool"),
        approval_level=binding["approval_level"],
        actor_id=binding["actor_id"],
        scope=binding.get("scope", "yourcut.mcp.write_path.approve")))


# Alias de migration depuis le prototype v1 (même contrat de preuve).
ApprovalVerifier = ApprovalVerifierV2


def make_approval_verifier_v2(**kwargs: Any) -> ApprovalVerifierV2:
    return ApprovalVerifierV2(**kwargs)
