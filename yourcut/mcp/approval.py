"""Assertion d'approbation signée unique YourCut (P0-3, hors-ligne).

Une seule forme d'approbation pour le produit réel (``agent_loop`` +
``write_path``) : une assertion Ed25519 signée par la **clé appareil**
de l'utilisateur, liée au ``plan_hash`` exact (ou au hash d'action),
à usage unique (``jti`` consommé dans un registre durable append-only),
courte (<= 600 s, jamais au-delà de l'expiration de la demande).

Clé appareil, hors-ligne et fail-closed :

- La graine privée vit **hors de la racine des bundles**
  (``$YOURCUT_APPROVAL_KEY_FILE`` ou le dossier de config utilisateur,
  ``0600``), créée uniquement par le geste humain d'approbation
  (CLI/GUI). Copier/partager un bundle ou une racine ne copie donc
  jamais la clé : le clonage d'une approbation vers un autre appareil
  échoue (``kid`` épinglé différent ou inconnu).
- La racine ne contient que l'**épingle publique**
  (``.yourcut-mcp/approval-device.pub.json`` : ``kid`` + clé publique
  + approbateur). Le vérificateur (serveur MCP) ne lit jamais la
  graine ; épingle absente/corrompue/différente = refus, jamais de
  repli déclaratif.
- Scopes ouverts : écriture de plan et action locale uniquement.
  **Publication et clonage (voix) restent fermés** : aucun scope
  d'assertion ne les couvre, une assertion présentée pour eux est
  refusée même signée par la clé appareil ; leur réouverture exigera
  l'assertion en ligne Quantum avec step-up (contrat catalogue
  ``p0_approbation``), pas la clé appareil hors-ligne.

Ed25519 (RFC 8032) en stdlib pure, comme ``engines/voice/consent.py``
(aucune dépendance crypto dans ce dépôt) ; vérification sur données
publiques uniquement, points d'ordre faible et scalaires non
canoniques refusés.

Limite assumée (même modèle que ``agent_loop``) : un agent disposant
aussi d'un shell local sous la même session OS est l'utilisateur
local ; ce mécanisme protège contre l'auto-approbation via MCP et
contre les fichiers d'approbation forgés/rejoués/copiés, pas contre
l'accès shell à la session de l'utilisateur.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.core.journal import file_lock

__all__ = [
    "ALLOWED_SCOPES",
    "CLOSED_SCOPES",
    "PIN_FILENAME",
    "SCOPE_ACTION",
    "SCOPE_WRITE_PATH",
    "ApprovalAssertionError",
    "DurableJtiStore",
    "DeviceKey",
    "device_key_path",
    "ed25519_public_key",
    "ensure_pin",
    "load_or_create_device_key",
    "load_pin",
    "sign_assertion",
    "verify_assertion",
    "verify_token_signature",
]

SCOPE_WRITE_PATH = "yourcut.mcp.write_path.approve"
SCOPE_ACTION = "yourcut.mcp.action.approve"
ALLOWED_SCOPES = frozenset({SCOPE_WRITE_PATH, SCOPE_ACTION})
# Jamais couverts par la clé appareil hors-ligne (fail-closed).
CLOSED_SCOPES = frozenset({
    "yourcut.export.publish.approve",
    "yourcut.publish.approve",
    "yourcut.voice.clone.approve",
    "yourcut.voice_clone.approve",
    "yourcut.clone.approve",
})
ISSUER = "yourcut.device"
AUDIENCE = "yourcut"
MAX_TTL_SECONDS = 600
CLOCK_SKEW_SECONDS = 30
PIN_FILENAME = "approval-device.pub.json"
_DOMAIN = b"yourcut.approval.v1\n"
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
# token_urlsafe (plan_id) peut commencer par - ou _.
_ID_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._:@/-]{0,127}$")
_LEVELS = frozenset({"plan", "enhanced"})
_CLAIMS = frozenset({
    "v", "iss", "aud", "sub", "sid", "scope", "plan_id", "plan_hash",
    "project_id", "tool", "approval_level", "actor_id", "target",
    "decision", "auth_time", "amr", "iat", "nbf", "exp", "jti", "kid",
})


class ApprovalAssertionError(Exception):
    """Refus typé d'assertion ; ``code`` stable, aucun secret dedans."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(message: str, code: str = "approval_unverified") \
        -> ApprovalAssertionError:
    return ApprovalAssertionError(code, message)


# ---------------------------------------------------------------------------
# Ed25519 (RFC 8032), stdlib pure
# ---------------------------------------------------------------------------
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, -1, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)
_BY = (4 * pow(5, -1, _Q)) % _Q


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, -1, _Q) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if (x * x - xx) % _Q != 0:
        raise ValueError("point not on curve")
    if x & 1:
        x = _Q - x
    return x


def _to_extended(point):
    x, y = point
    return x, y, x * y % _Q, 1


_B = _to_extended((_xrecover(_BY), _BY))
_IDENTITY = (0, 1, 0, 1)


def _point_add(p, q_):
    x1, y1, t1, z1 = p
    x2, y2, t2, z2 = q_
    a = (y1 - x1) * (y2 - x2) % _Q
    b = (y1 + x1) * (y2 + x2) % _Q
    c = 2 * _D * t1 * t2 % _Q
    d = 2 * z1 * z2 % _Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _Q, g * h % _Q, e * h % _Q, f * g % _Q


def _scalarmult(p, e: int):
    result = _IDENTITY
    while e > 0:
        if e & 1:
            result = _point_add(result, p)
        p = _point_add(p, p)
        e >>= 1
    return result


def _points_equal(p, q_) -> bool:
    return (p[0] * q_[3] - q_[0] * p[3]) % _Q == 0 and \
        (p[1] * q_[3] - q_[1] * p[3]) % _Q == 0


def _encode_point(p) -> bytes:
    inv_z = pow(p[3], -1, _Q)
    x, y = p[0] * inv_z % _Q, p[1] * inv_z % _Q
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _decode_point(data: bytes):
    if len(data) != 32:
        raise ValueError("encoded point must be 32 bytes")
    value = int.from_bytes(data, "little")
    y, sign = value & (2**255 - 1), value >> 255
    if y >= _Q:
        raise ValueError("non-canonical point encoding")
    x = _xrecover(y)
    if x & 1 != sign:
        x = _Q - x
    if x == 0 and sign:
        raise ValueError("invalid sign bit for x=0")
    return _to_extended((x, y))


def _is_small_order(p) -> bool:
    return _points_equal(_scalarmult(p, 8), _IDENTITY)


def _public_from_seed(seed: bytes):
    if len(seed) != 32:
        raise ValueError("ed25519 seed must be 32 bytes")
    digest = hashlib.sha512(seed).digest()
    a = int.from_bytes(digest[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _encode_point(_scalarmult(_B, a)), a, digest


def ed25519_public_key(seed: bytes) -> bytes:
    return _public_from_seed(bytes(seed))[0]


def _sign(seed: bytes, message: bytes) -> bytes:
    public, a, digest = _public_from_seed(seed)
    r = int.from_bytes(
        hashlib.sha512(digest[32:] + message).digest(), "little") % _L
    encoded_r = _encode_point(_scalarmult(_B, r))
    k = int.from_bytes(hashlib.sha512(
        encoded_r + public + message).digest(), "little") % _L
    s = (r + k * a) % _L
    return encoded_r + s.to_bytes(32, "little")


def _verify(public: bytes, message: bytes, signature: bytes) -> bool:
    if len(public) != 32 or len(signature) != 64:
        return False
    try:
        point_a = _decode_point(public)
        point_r = _decode_point(signature[:32])
    except ValueError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    if _is_small_order(point_a) or _is_small_order(point_r):
        return False
    k = int.from_bytes(hashlib.sha512(
        signature[:32] + public + message).digest(), "little") % _L
    return _points_equal(_scalarmult(_B, s),
                         _point_add(point_r, _scalarmult(point_a, k)))


# ---------------------------------------------------------------------------
# Encodage canonique / jeton
# ---------------------------------------------------------------------------

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: Any) -> bytes:
    if not isinstance(text, str) or not text \
            or not re.fullmatch(r"[A-Za-z0-9_\-]+", text):
        raise ValueError("base64url invalide")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def canonical_claims(claims: Mapping[str, Any]) -> bytes:
    return json.dumps(dict(claims), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _kid_for(public: bytes) -> str:
    return "ycdev-" + hashlib.sha256(public).hexdigest()[:24]


# ---------------------------------------------------------------------------
# Clé appareil (signataire uniquement) et épingle publique (vérificateur)
# ---------------------------------------------------------------------------

class DeviceKey:
    """Graine privée appareil ; ne jamais journaliser ni exposer."""

    def __init__(self, seed: bytes) -> None:
        self._seed = bytes(seed)
        self.public = ed25519_public_key(self._seed)
        self.kid = _kid_for(self.public)

    def sign(self, message: bytes) -> bytes:
        return _sign(self._seed, message)


def device_key_path() -> Path:
    """Chemin de la graine, hors racine des bundles (anti-clonage)."""
    override = os.environ.get("YOURCUT_APPROVAL_KEY_FILE")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":  # pragma: no cover - Windows
        base = os.environ.get("APPDATA")
        if not base:
            raise _err("dossier de config utilisateur introuvable : "
                       "approbation refusée (fail-closed)",
                       code="approval_refused")
        return Path(base) / "YourCut" / "approval-device.key"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / "yourcut" / "approval-device.key"
    home = os.environ.get("HOME")
    if not home:
        raise _err("dossier personnel introuvable : approbation "
                   "refusée (fail-closed)", code="approval_refused")
    return Path(home) / ".config" / "yourcut" / "approval-device.key"


def _read_key_file(path: Path) -> DeviceKey:
    if path.is_symlink() or not path.is_file():
        raise _err("clé appareil illisible : approbation refusée",
                   code="approval_refused")
    if os.name != "nt":
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            raise _err(
                "clé appareil lisible par d'autres comptes "
                f"(mode {mode:03o}) : corriger en 0600, refusée",
                code="approval_refused")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        seed = _unb64(record["seed"])
        key = DeviceKey(seed)
        if record.get("v") != 1 or record.get("alg") != "ed25519" \
                or record.get("kid") != key.kid \
                or _unb64(record["public"]) != key.public:
            raise ValueError("incohérent")
    except ApprovalAssertionError:
        raise
    except Exception:
        raise _err("clé appareil corrompue : approbation refusée",
                   code="approval_refused") from None
    return key


def load_or_create_device_key() -> DeviceKey:
    """Côté humain uniquement : charge ou crée la clé appareil.

    Création atomique ``O_EXCL`` en ``0600`` ; une course entre deux
    processus d'approbation fait relire la clé du gagnant, jamais
    deux clés. Le vérificateur n'appelle jamais cette fonction.
    """
    path = device_key_path()
    # Verrou inter-processus : un second approbateur ne lit jamais
    # un fichier en cours de création (vide = fausse corruption).
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise _err("dossier de clé appareil non créable : refus",
                   code="approval_refused") from None
    with file_lock(path.parent / ".approval-device.lock"):
        return _load_or_create_locked(path)


def _load_or_create_locked(path: Path) -> DeviceKey:
    if path.exists() or path.is_symlink():
        return _read_key_file(path)
    seed = secrets.token_bytes(32)
    key = DeviceKey(seed)
    record = {
        "v": 1, "alg": "ed25519", "kid": key.kid,
        "public": _b64(key.public), "seed": _b64(seed),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(path.parent, 0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read_key_file(path)
    except OSError:
        raise _err("clé appareil non créable : approbation refusée "
                   "(fail-closed)", code="approval_refused") from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        raise _err("clé appareil non écrite : approbation refusée",
                   code="approval_refused") from None
    return key


def _pin_record(key: DeviceKey, approver_id: str) -> dict[str, Any]:
    return {"v": 1, "alg": "ed25519", "kid": key.kid,
            "public": _b64(key.public), "approver_id": approver_id,
            "issuer": ISSUER}


def load_pin(base: Path) -> dict[str, Any]:
    """Épingle publique de la racine, ou refus fail-closed."""
    path = Path(base) / PIN_FILENAME
    try:
        if Path(base).is_symlink() or path.is_symlink() \
                or not path.is_file() \
                or path.stat().st_size > 65_536:
            raise ValueError("absente")
        pin = json.loads(path.read_text(encoding="utf-8"))
        public = _unb64(pin["public"])
        if pin.get("v") != 1 or pin.get("alg") != "ed25519" \
                or pin.get("issuer") != ISSUER \
                or pin.get("kid") != _kid_for(public) \
                or len(public) != 32 \
                or not isinstance(pin.get("approver_id"), str) \
                or not pin["approver_id"].startswith("user:"):
            raise ValueError("incohérente")
    except Exception:
        raise _err("aucune clé appareil épinglée valide pour cette "
                   "racine : approbation refusée (fail-closed)") \
            from None
    return pin


def ensure_pin(base: Path, key: DeviceKey, approver_id: str) -> dict:
    """Épingle la clé au premier geste humain ; jamais d'écrasement.

    Une racine copiée d'un autre appareil porte l'épingle de cet
    appareil : la clé locale différente est refusée (clonage fermé),
    la rotation exige un geste manuel explicite hors de ce code.
    """
    if Path(base).is_symlink():
        raise _err("dossier d'approbation en lien symbolique : "
                   "approbation refusée (confinement)",
                   code="approval_refused")
    path = Path(base) / PIN_FILENAME
    if path.exists() or path.is_symlink():
        pin = load_pin(base)
        if pin["kid"] != key.kid or pin["approver_id"] != approver_id:
            raise _err(
                "racine épinglée à une autre clé appareil/"
                "approbateur : approbation refusée (clonage fermé)",
                code="approval_refused")
        return pin
    pin = _pin_record(key, approver_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(pin, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        return ensure_pin(base, key, approver_id)
    except OSError:
        raise _err("épingle de clé appareil non écrite : refus",
                   code="approval_refused") from None
    return pin


# ---------------------------------------------------------------------------
# Émission (humain) et vérification (serveur)
# ---------------------------------------------------------------------------

def sign_assertion(key: DeviceKey, *, scope: str, plan_id: str,
                   plan_hash: str, project_id: Optional[str],
                   tool: Optional[str], approval_level: str,
                   actor_id: str, target: Any, approver_id: str,
                   expires_at: datetime,
                   now: Optional[datetime] = None) -> tuple[str, dict]:
    """Assertion signée liée au hash exact ; scopes fermés refusés."""
    if scope in CLOSED_SCOPES or scope not in ALLOWED_SCOPES:
        raise _err("scope d'approbation fermé ou inconnu : "
                   "publication/clonage non approuvables hors-ligne",
                   code="approval_scope_closed")
    # Émission fail-closed aussi : ne jamais signer un contenu que
    # le vérificateur refuserait (hash/level/identités invalides,
    # auto-approbation).
    if not isinstance(plan_hash, str) or not _HASH_RE.match(plan_hash):
        raise _err("plan_hash invalide : signature refusée",
                   code="approval_refused")
    if approval_level not in _LEVELS:
        raise _err("niveau d'approbation invalide : signature refusée",
                   code="approval_refused")
    if not isinstance(approver_id, str) \
            or not approver_id.startswith("user:") \
            or approver_id == actor_id:
        raise _err("approbateur non local ou auto-approbation : "
                   "signature refusée", code="approval_refused")
    _check_id("plan_id", plan_id)
    _check_id("actor_id", actor_id)
    if project_id is not None:
        _check_id("project_id", project_id)
    if tool is not None:
        _check_id("tool", tool)
    now = now or datetime.now(timezone.utc)
    iat = int(now.timestamp())
    exp = int(expires_at.timestamp())
    if exp <= iat or exp - iat > MAX_TTL_SECONDS:
        raise _err("expiration d'assertion invalide ou trop longue",
                   code="approval_refused")
    claims = {
        "v": 1, "iss": ISSUER, "aud": AUDIENCE, "sub": approver_id,
        "sid": "sha256:" + hashlib.sha256(
            f"{approver_id}:{key.kid}".encode("utf-8")).hexdigest(),
        "scope": scope, "plan_id": plan_id, "plan_hash": plan_hash,
        "project_id": project_id, "tool": tool,
        "approval_level": approval_level, "actor_id": actor_id,
        "target": target, "decision": "approve",
        "auth_time": iat, "amr": ["local-session", "device-key"],
        "iat": iat, "nbf": iat, "exp": exp,
        "jti": "jti_" + secrets.token_urlsafe(24), "kid": key.kid,
    }
    body = canonical_claims(claims)
    token = f"{_b64(body)}.{_b64(key.sign(_DOMAIN + body))}"
    return token, claims


def _check_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or any(unicodedata.category(c).startswith("C") for c in value):
        raise _err(f"assertion : {name} invalide")
    return value


def verify_token_signature(pin: Mapping[str, Any], token: Any) -> bool:
    """Signature Ed25519 du jeton sous l'épingle (callback write_path)."""
    try:
        body_b64, sig_b64 = str(token).split(".", 1)
        body = _unb64(body_b64)
        claims = json.loads(body)
        return isinstance(claims, dict) \
            and set(claims) == _CLAIMS \
            and canonical_claims(claims) == body \
            and claims.get("v") == 1 \
            and claims.get("decision") == "approve" \
            and claims.get("amr") == ["local-session", "device-key"] \
            and claims.get("kid") == pin.get("kid") \
            and claims.get("sub") == pin.get("approver_id") \
            and claims.get("iss") == ISSUER \
            and claims.get("aud") == AUDIENCE \
            and claims.get("scope") == SCOPE_WRITE_PATH \
            and _verify(_unb64(pin["public"]), _DOMAIN + body,
                        _unb64(sig_b64))
    except Exception:
        return False


def verify_assertion(token: Any, pin: Mapping[str, Any], *,
                     scope: str, plan_id: str, plan_hash: str,
                     project_id: Optional[str], tool: Optional[str],
                     approval_level: str, actor_id: str, target: Any,
                     approver_id: str, deadline: datetime,
                     now: Optional[datetime] = None) -> dict:
    """Vérification stricte complète, ou refus typé (rien consommé).

    Le ``jti`` n'est pas consommé ici : l'appelant le brûle dans le
    registre durable au point d'engagement, après signature valide
    (un jeton corrompu ne brûle pas le ``jti`` légitime).
    """
    if scope in CLOSED_SCOPES or scope not in ALLOWED_SCOPES:
        raise _err("scope d'approbation fermé : publication/clonage "
                   "non approuvables hors-ligne",
                   code="approval_scope_closed")
    now = now or datetime.now(timezone.utc)
    try:
        body_b64, sig_b64 = str(token).split(".", 1)
        body = _unb64(body_b64)
        signature = _unb64(sig_b64)
        claims = json.loads(body)
    except Exception:
        raise _err("assertion d'approbation illisible : refus") from None
    if not isinstance(claims, dict) or set(claims) != _CLAIMS \
            or canonical_claims(claims) != body:
        raise _err("assertion non canonique ou champs inconnus : refus")
    c = claims
    if c["v"] != 1 or isinstance(c["v"], bool) \
            or c["iss"] != ISSUER or c["aud"] != AUDIENCE \
            or c["decision"] != "approve":
        raise _err("assertion étrangère ou décision != approve : refus")
    if c["scope"] in CLOSED_SCOPES:
        raise _err("scope publication/clonage fermé hors-ligne : refus",
                   code="approval_scope_closed")
    if c["scope"] != scope:
        raise _err("assertion liée à un autre scope : refus")
    sub = _check_id("sub", c["sub"])
    _check_id("sid", c["sid"])
    _check_id("kid", c["kid"])
    _check_id("plan_id", c["plan_id"])
    _check_id("actor_id", c["actor_id"])
    if c["sid"] != "sha256:" + hashlib.sha256(
            f"{sub}:{c['kid']}".encode("utf-8")).hexdigest():
        raise _err("sid incohérent avec sub/kid : refus")
    jti = _check_id("jti", c["jti"])
    if len(jti) < 16:
        raise _err("jti trop court : refus")
    if c["kid"] != pin.get("kid") or sub != pin.get("approver_id") \
            or sub != approver_id:
        raise _err("assertion d'une autre clé appareil/approbateur "
                   "que l'épingle : refus (clonage fermé)")
    if c["plan_id"] != plan_id or c["project_id"] != project_id \
            or c["tool"] != tool \
            or c["approval_level"] != approval_level \
            or approval_level not in _LEVELS \
            or c["actor_id"] != actor_id or c["target"] != target:
        raise _err("assertion liée à un autre plan/projet/outil/"
                   "niveau/acteur/cible : refus")
    if not isinstance(c["plan_hash"], str) \
            or not _HASH_RE.match(c["plan_hash"]) \
            or not hmac.compare_digest(c["plan_hash"], plan_hash):
        raise _err("plan_hash différent du plan présenté : refus")
    if sub == actor_id:
        raise _err("auto-approbation : approbateur == acteur",
                   code="approval_refused")
    for name in ("iat", "nbf", "exp", "auth_time"):
        if isinstance(c[name], bool) or not isinstance(c[name], int):
            raise _err(f"assertion : {name} doit être un entier epoch")
    if c["amr"] != ["local-session", "device-key"]:
        raise _err("assertion : amr différent de la session locale "
                   "signée par la clé appareil : refus")
    now_s = int(now.timestamp())
    if c["nbf"] > now_s + CLOCK_SKEW_SECONDS \
            or c["iat"] > now_s + CLOCK_SKEW_SECONDS:
        raise _err("assertion pas encore valide : refus")
    if c["exp"] <= now_s:
        raise _err("assertion expirée : refus", code="approval_expired")
    if c["exp"] <= c["iat"] or c["nbf"] > c["exp"] \
            or c["exp"] - c["iat"] > MAX_TTL_SECONDS \
            or c["exp"] > int(deadline.timestamp()):
        raise _err("TTL trop long ou au-delà de l'expiration de la "
                   "demande : refus")
    if c["auth_time"] > c["iat"] + CLOCK_SKEW_SECONDS \
            or c["iat"] - c["auth_time"] > MAX_TTL_SECONDS:
        raise _err("auth_time incohérent ou trop ancien : refus")
    try:
        ok = _verify(_unb64(pin["public"]), _DOMAIN + body, signature)
    except Exception:
        ok = False
    if not ok:
        raise _err("signature d'approbation invalide : refus")
    return c


# ---------------------------------------------------------------------------
# Anti-rejeu jti durable (append-only, fsync, inter-processus)
# ---------------------------------------------------------------------------

class DurableJtiStore:
    """``jti`` à usage unique survivant au redémarrage.

    Fichier append-only sous la racine (hash du ``jti``, expiration,
    scope, plan) ; lecture complète sous verrou inter-processus à
    chaque consommation. Ligne corrompue = refus fail-closed plutôt
    qu'oubli d'un rejeu. Les entrées expirées ne bloquent plus (le
    jeton lui-même est expiré), le fichier n'est jamais réécrit.
    """

    def __init__(self, base: Path) -> None:
        self.base = Path(base)
        self.path = self.base / "approval-jti.jsonl"

    def _entries(self) -> list[dict[str, Any]]:
        # Lien mort compris : exists() est faux sur un symlink
        # pendant, et l'append suivrait le lien hors de la racine.
        if self.base.is_symlink() or self.path.is_symlink():
            raise _err("registre anti-rejeu en lien symbolique : refus")
        if not self.path.exists():
            return []
        if not self.path.is_file():
            raise _err("registre anti-rejeu illisible : refus")
        entries = []
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            raise _err("registre anti-rejeu illisible : refus") from None
        for line in lines:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
                if not isinstance(entry, dict) \
                        or not isinstance(entry.get("jti_hash"), str) \
                        or isinstance(entry.get("exp"), bool) \
                        or not isinstance(entry.get("exp"), int):
                    raise ValueError("ligne invalide")
            except ValueError:
                raise _err("registre anti-rejeu corrompu : refus "
                           "fail-closed") from None
            entries.append(entry)
        return entries

    @staticmethod
    def _hash(jti: str) -> str:
        return hashlib.sha256(jti.encode("utf-8")).hexdigest()

    def is_consumed(self, jti: str, now: Optional[datetime] = None) -> bool:
        now_s = int((now or datetime.now(timezone.utc)).timestamp())
        digest = self._hash(jti)
        with file_lock(self.base / "approval-jti.lock"):
            return any(e["jti_hash"] == digest and e["exp"] > now_s
                       for e in self._entries())

    def consume(self, jti: str, *, exp: int, scope: str, plan_id: str,
                now: Optional[datetime] = None) -> bool:
        """True si première présentation ; False si rejeu durable."""
        now_s = int((now or datetime.now(timezone.utc)).timestamp())
        digest = self._hash(jti)
        with file_lock(self.base / "approval-jti.lock"):
            if any(e["jti_hash"] == digest and e["exp"] > now_s
                   for e in self._entries()):
                return False
            record = {"jti_hash": digest, "exp": exp, "scope": scope,
                      "plan_id": plan_id, "consumed_at": now_s}
            try:
                self.base.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.path,
                             os.O_WRONLY | os.O_CREAT | os.O_APPEND
                             | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, sort_keys=True) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError:
                raise _err("registre anti-rejeu non inscriptible : "
                           "refus fail-closed") from None
            return True
