"""Pocket TTS cloning consent: signed JSON or the job is blocked.

Schema ``yourcut.voice-consent/3`` (current) is schema /2 plus an
``engine`` binding ("pocket" only), a signed ``disclosure`` block
(the exact AI-voice disclosure text hash the subject acknowledged),
statement_version 2 with a revocation attestation, and Ed25519-only
signatures (the HMAC fallback is refused in v3). Schema /2 is /1
plus a ``signature``
block. The signature covers the canonical JSON of every other field
(domain-separated), so the declared ``signed_name`` alone proves
nothing: tampering with scope, dates, profile or reference hash after
signing invalidates the document.

Algorithms (pinned per trusted key — the document cannot switch
algorithm for a known ``key_id``):

- ``ed25519`` (preferred): the voice subject (or their authorized
  signer) holds the private seed; YourCut only ever holds the public
  key in a host-supplied trust store. Verification is pure-stdlib
  RFC 8032 (no ``cryptography``/PyNaCl dependency in this repo),
  checked against the RFC test vectors. Limits: pure-Python signing
  is not side-channel hardened, so :func:`sign_consent` with an
  Ed25519 seed belongs on the signer's side, never on the YourCut
  host; verification touches only public data.
- ``hmac-sha256`` (fallback): symmetric MAC with a >=32-byte key the
  host keeps in its vault. Limits: anyone holding the key can forge
  consent (no non-repudiation, signer == verifier). It only proves
  the document was issued through a flow holding the vault key, e.g.
  a consent-collection service — not that the subject personally
  signed. Prefer Ed25519 whenever the subject can hold a key.

Fail-closed rules: v3/v2 without a trusted signer, with an unknown or
revoked key, a bad signature, a signer/subject binding mismatch, or
an expired/revoked consent never authorizes cloning. Legacy v1
documents still parse (migration/inspection, read-only) but are
marked ``authenticated=False`` and :func:`authorize` refuses them;
migrating means the signer re-signs the content as v2, never an
automatic upgrade. Revocation after issuance is host-side:
``ConsentTrust.revoked_consent_ids`` / ``revoked_key_ids``.
Error messages never echo personal data from the document.
"""
import base64
import hashlib
import hmac as _hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .types import Purpose, validate_asset_id, validate_language

SCHEMA = "yourcut.voice-consent/2"
SCHEMA_V3 = "yourcut.voice-consent/3"
LEGACY_SCHEMA = "yourcut.voice-consent/1"
STATEMENT_VERSION = 1
STATEMENT_VERSION_V3 = 2
MAX_VALIDITY = timedelta(days=5 * 366)
MAX_DOCUMENT_BYTES = 64 * 1024  # a consent JSON is ~1 KiB
CLOCK_SKEW = timedelta(minutes=5)
ALGORITHMS = ("ed25519", "hmac-sha256")
_DOMAIN = b"yourcut.voice-consent/2\n"
_DOMAIN_V3 = b"yourcut.voice-consent/3\n"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")

_BASE_REQUIRED = {
    "schema", "consent_id", "subject_id", "signed_name",
    "voice_profile_id", "reference_audio_sha256",
    "purposes", "languages", "commercial_use",
    "granted_at", "expires_at", "status", "revoked_at",
    "statement_version", "attestations",
}
_SIGNATURE_FIELDS = {"algorithm", "signer_id", "key_id", "signed_at",
                     "signature"}
_ATTESTATIONS = {
    "is_voice_owner_or_authorized",
    "understands_synthetic_cloning",
    "acknowledges_ai_disclosure",
}
_ATTESTATIONS_V3 = _ATTESTATIONS | {"understands_revocation"}
_V3_EXTRA = {"engine", "disclosure"}


class ConsentError(ValueError):
    """Blocking consent refusal. ``code`` is stable for UI/MCP mapping."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _fail(code, message):
    raise ConsentError(code, message)


@dataclass(frozen=True)
class TrustedSigner:
    """One host-trusted verification key. ``key`` is the Ed25519
    public key (32 bytes) or the HMAC vault key (>=32 bytes).
    ``subject_id`` optionally binds the key to one voice subject;
    ``not_after`` optionally expires the key (signed_at must precede
    it). Private Ed25519 seeds never belong here."""
    signer_id: str
    key_id: str
    algorithm: str
    key: bytes
    subject_id: str | None = None
    not_after: datetime | None = None

    def __post_init__(self):
        for name in ("signer_id", "key_id", "subject_id"):
            value = getattr(self, name)
            if value is not None:
                validate_asset_id(value)
        if self.algorithm not in ALGORITHMS:
            raise ValueError(f"algorithm must be one of {ALGORITHMS}")
        if not isinstance(self.key, (bytes, bytearray)):
            raise ValueError("key must be bytes")
        object.__setattr__(self, "key", bytes(self.key))
        if self.algorithm == "ed25519" and len(self.key) != 32:
            raise ValueError("ed25519 public key must be 32 bytes")
        if self.algorithm == "hmac-sha256" and len(self.key) < 32:
            raise ValueError("hmac-sha256 vault key must be >= 32 bytes")
        if self.not_after is not None and self.not_after.tzinfo is None:
            raise ValueError("not_after must be timezone-aware")


@dataclass(frozen=True)
class ConsentTrust:
    """Host-supplied trust store + revocation lists. Empty by
    default, which refuses every v2 document (fail-closed)."""
    signers: tuple = ()
    revoked_consent_ids: frozenset = frozenset()
    revoked_key_ids: frozenset = frozenset()
    # Host pin: 3 refuses every v2 document (fail-closed migration);
    # v1 stays parse-only and never authorizes either way.
    min_version: int = 2

    def __post_init__(self):
        object.__setattr__(self, "signers", tuple(self.signers))
        object.__setattr__(self, "revoked_consent_ids",
                           frozenset(self.revoked_consent_ids))
        object.__setattr__(self, "revoked_key_ids",
                           frozenset(self.revoked_key_ids))
        if self.min_version not in (2, 3):
            raise ValueError("min_version must be 2 or 3")
        key_ids = [s.key_id for s in self.signers]
        if len(set(key_ids)) != len(key_ids):
            raise ValueError("duplicate key_id in trust store")

    def signer_for(self, key_id):
        for signer in self.signers:
            if signer.key_id == key_id:
                return signer
        return None


@dataclass(frozen=True)
class ConsentRecord:
    consent_id: str
    subject_id: str
    voice_profile_id: str
    reference_audio_sha256: str
    purposes: frozenset
    languages: frozenset
    commercial_use: bool
    granted_at: datetime
    expires_at: datetime
    document_sha256: str  # hash of the canonical JSON, for provenance
    # Provenance: v1 records are read-only and never authenticated.
    authenticated: bool = False
    legacy: bool = True
    signer_id: str | None = None
    key_id: str | None = None
    algorithm: str | None = None
    signed_at: datetime | None = None
    payload_sha256: str | None = None  # hash of the signed payload
    schema_version: int = 1
    disclosure_text_sha256: str | None = None  # v3 signed binding

    def provenance(self):
        """Non-personal provenance for journals/results."""
        return {
            "consent_id": self.consent_id,
            "authenticated": self.authenticated,
            "legacy": self.legacy,
            "signer_id": self.signer_id,
            "key_id": self.key_id,
            "algorithm": self.algorithm,
            "signed_at": (self.signed_at.isoformat()
                          if self.signed_at else None),
            "schema_version": self.schema_version,
            "disclosure_text_sha256": self.disclosure_text_sha256,
            "document_sha256": self.document_sha256,
            "payload_sha256": self.payload_sha256,
        }


# ---------------------------------------------------------------------
# Ed25519 (RFC 8032), pure stdlib. Verification uses only public data.
# ---------------------------------------------------------------------
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, -1, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)
_BY = (4 * pow(5, -1, _Q)) % _Q


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, -1, _Q) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if (x * x - xx) % _Q != 0:
        raise ValueError("point not on curve")
    if x & 1:  # RFC 8032 reference: canonical root is even
        x = _Q - x
    return x


# Extended coordinates (X, Y, T, Z), x=X/Z, y=Y/Z: additions need no
# modular inversion, so pure-Python verification stays fast.
def _to_extended(point):
    x, y = point
    return x, y, x * y % _Q, 1


_B = _to_extended((_xrecover(_BY), _BY))
_IDENTITY = (0, 1, 0, 1)


def _point_add(p, q_):
    # Unified addition for a=-1 twisted Edwards (EFD add-2008-hwcd).
    x1, y1, t1, z1 = p
    x2, y2, t2, z2 = q_
    a = (y1 - x1) * (y2 - x2) % _Q
    b = (y1 + x1) * (y2 + x2) % _Q
    c = 2 * _D * t1 * t2 % _Q
    d = 2 * z1 * z2 % _Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _Q, g * h % _Q, e * h % _Q, f * g % _Q


def _scalarmult(p, e):
    result = _IDENTITY
    while e > 0:
        if e & 1:
            result = _point_add(result, p)
        p = _point_add(p, p)
        e >>= 1
    return result


def _points_equal(p, q_):
    return (p[0] * q_[3] - q_[0] * p[3]) % _Q == 0 and \
        (p[1] * q_[3] - q_[1] * p[3]) % _Q == 0


def _encode_point(p):
    inv_z = pow(p[3], -1, _Q)
    x, y = p[0] * inv_z % _Q, p[1] * inv_z % _Q
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))


def _decode_point(data):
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


def _is_small_order(p):
    return _points_equal(_scalarmult(p, 8), _IDENTITY)


def _ed25519_public_key(seed):
    if len(seed) != 32:
        raise ValueError("ed25519 seed must be 32 bytes")
    digest = hashlib.sha512(seed).digest()
    a = int.from_bytes(digest[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _encode_point(_scalarmult(_B, a)), a, digest


def ed25519_public_key(seed):
    """Public key for a 32-byte private seed (signer-side helper)."""
    return _ed25519_public_key(bytes(seed))[0]


def _ed25519_sign(seed, message):
    public, a, digest = _ed25519_public_key(seed)
    r = int.from_bytes(hashlib.sha512(digest[32:] + message).digest(),
                       "little") % _L
    encoded_r = _encode_point(_scalarmult(_B, r))
    k = int.from_bytes(hashlib.sha512(
        encoded_r + public + message).digest(), "little") % _L
    s = (r + k * a) % _L
    return encoded_r + s.to_bytes(32, "little")


def _ed25519_verify(public, message, signature):
    if len(public) != 32 or len(signature) != 64:
        return False
    try:
        point_a = _decode_point(public)
        point_r = _decode_point(signature[:32])
    except ValueError:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:  # malleable / non-canonical scalar
        return False
    if _is_small_order(point_a) or _is_small_order(point_r):
        return False
    k = int.from_bytes(hashlib.sha512(
        signature[:32] + public + message).digest(), "little") % _L
    return _points_equal(_scalarmult(_B, s),
                         _point_add(point_r, _scalarmult(point_a, k)))


# ---------------------------------------------------------------------
# Signing / canonical payload
# ---------------------------------------------------------------------
def _canonical(document):
    return json.dumps(document, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def _signed_payload(document_without_signature, signature_meta):
    """Domain-separated canonical payload. The signature metadata
    (algorithm/signer/key/signed_at) is inside the signed bytes, so
    none of it can be altered after signing. The domain is bound to
    the schema version: a v2 signature can never verify as v3."""
    domain = (_DOMAIN_V3 if document_without_signature.get("schema")
              == SCHEMA_V3 else _DOMAIN)
    return domain + _canonical({
        "document": document_without_signature,
        "signature": signature_meta,
    })


def _b64encode(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _b64decode(value):
    if not isinstance(value, str) or not value:
        _fail("consent_signature_invalid", "signature is missing")
    try:
        raw = base64.b64decode(value.encode("ascii"), altchars=b"-_",
                               validate=True)
    except (ValueError, UnicodeEncodeError):
        _fail("consent_signature_invalid", "signature is not base64url")
    if _b64encode(raw) != value:  # canonical encoding only
        _fail("consent_signature_invalid", "signature is not canonical")
    return raw


def sign_consent(document, *, signer_id, key_id, algorithm, key,
                 signed_at, version=2):
    """Return a signed v2/v3 copy of an unsigned consent document.
    v3 requires the engine/disclosure fields, statement_version 2
    and an Ed25519 key (HMAC is refused in v3).

    This is the signer's act (subject-side for Ed25519, vault-key
    holder for HMAC); it also is the v1 migration path — the content
    must be re-attested by whoever signs, never auto-upgraded.
    ``key`` is the Ed25519 private seed or the HMAC vault key.
    The result is not validated here; parse_consent does that.
    """
    if algorithm not in ALGORITHMS:
        raise ValueError(f"algorithm must be one of {ALGORITHMS}")
    if version not in (2, 3):
        raise ValueError("version must be 2 or 3")
    if version == 3 and algorithm != "ed25519":
        raise ValueError("consent v3 is ed25519-only (no HMAC fallback)")
    validate_asset_id(signer_id)
    validate_asset_id(key_id)
    if signed_at.tzinfo is None:
        raise ValueError("signed_at must be timezone-aware")
    unsigned = {k: v for k, v in dict(document).items()
                if k != "signature"}
    unsigned["schema"] = SCHEMA_V3 if version == 3 else SCHEMA
    meta = {
        "algorithm": algorithm,
        "signer_id": signer_id,
        "key_id": key_id,
        "signed_at": signed_at.astimezone(timezone.utc).isoformat(),
    }
    payload = _signed_payload(unsigned, meta)
    if algorithm == "ed25519":
        signature = _ed25519_sign(bytes(key), payload)
    else:
        if len(key) < 32:
            raise ValueError("hmac-sha256 vault key must be >= 32 bytes")
        signature = _hmac.new(bytes(key), payload,
                              hashlib.sha256).digest()
    signed = dict(unsigned)
    signed["signature"] = dict(meta, signature=_b64encode(signature))
    return signed


# ---------------------------------------------------------------------
# Parsing / authorization
# ---------------------------------------------------------------------
def _parse_time(value, field_name):
    if not isinstance(value, str):
        _fail("consent_incomplete", f"{field_name} must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail("consent_incomplete", f"{field_name} is not ISO-8601")
    if parsed.tzinfo is None:
        _fail("consent_incomplete", f"{field_name} must carry a timezone")
    return parsed.astimezone(timezone.utc)


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            _fail("consent_malformed", "duplicate key in consent JSON")
        obj[key] = value
    return obj


def _validate_base(document):
    """Structural validation shared by v1/v2/v3. Returns kwargs."""
    version = {LEGACY_SCHEMA: 1, SCHEMA: 2, SCHEMA_V3: 3}[
        document["schema"]]
    expected_statement = (STATEMENT_VERSION_V3 if version == 3
                          else STATEMENT_VERSION)
    if document["statement_version"] != expected_statement or isinstance(
            document["statement_version"], bool):
        _fail("consent_incomplete", "unsupported statement_version")
    disclosure_sha = None
    if version == 3:
        if document["engine"] != "pocket":
            _fail("consent_incomplete",
                  "consent v3 engine binding must be 'pocket'")
        disclosure = document["disclosure"]
        if not isinstance(disclosure, dict) or set(disclosure) != {
                "required", "text_sha256"} \
                or disclosure["required"] is not True \
                or not isinstance(disclosure["text_sha256"], str) \
                or not _SHA256.match(disclosure["text_sha256"]):
            _fail("consent_incomplete",
                  "consent v3 disclosure block incomplete")
        disclosure_sha = disclosure["text_sha256"]
    for name in ("consent_id", "subject_id", "voice_profile_id"):
        try:
            validate_asset_id(document[name])
        except ValueError:
            _fail("consent_incomplete", f"{name} is invalid")
    signed_name = document["signed_name"]
    if (not isinstance(signed_name, str) or not signed_name.strip()
            or len(signed_name) > 200):
        _fail("consent_incomplete", "signed_name is required")
    digest = document["reference_audio_sha256"]
    if not isinstance(digest, str) or not _SHA256.match(digest):
        _fail("consent_incomplete",
              "reference_audio_sha256 must be lowercase hex SHA-256")

    purposes_raw = document["purposes"]
    if (not isinstance(purposes_raw, list) or not purposes_raw
            or len(purposes_raw) > len(Purpose)
            or len(set(map(str, purposes_raw))) != len(purposes_raw)):
        _fail("consent_incomplete", "purposes must be a non-empty list")
    try:
        purposes = frozenset(Purpose(p) for p in purposes_raw)
    except (ValueError, TypeError):
        _fail("consent_incomplete", "purposes contains an unknown purpose")

    languages_raw = document["languages"]
    if (not isinstance(languages_raw, list) or not languages_raw
            or len(languages_raw) > 32
            or len(set(map(str, languages_raw))) != len(languages_raw)):
        _fail("consent_incomplete", "languages must be a non-empty list")
    for lang in languages_raw:
        try:
            validate_language(lang)
        except ValueError:
            _fail("consent_incomplete", "languages contains an invalid code")

    if not isinstance(document["commercial_use"], bool):
        _fail("consent_incomplete", "commercial_use must be a bool")

    granted_at = _parse_time(document["granted_at"], "granted_at")
    expires_at = _parse_time(document["expires_at"], "expires_at")
    if expires_at <= granted_at:
        _fail("consent_incomplete", "expires_at must be after granted_at")
    if expires_at - granted_at > MAX_VALIDITY:
        _fail("consent_incomplete", "consent validity exceeds 5 years")

    if document["status"] == "revoked" or document["revoked_at"] is not None:
        _fail("consent_revoked", "consent has been revoked")
    if document["status"] != "granted":
        _fail("consent_incomplete", "status must be 'granted'")

    attestations = document["attestations"]
    expected_attestations = (_ATTESTATIONS_V3 if version == 3
                             else _ATTESTATIONS)
    if not isinstance(attestations, dict) \
            or set(attestations) != expected_attestations:
        _fail("consent_incomplete", "attestations incomplete")
    for name in sorted(expected_attestations):
        if attestations[name] is not True:
            _fail("consent_incomplete", f"attestation not given: {name}")

    return {
        "consent_id": document["consent_id"],
        "subject_id": document["subject_id"],
        "voice_profile_id": document["voice_profile_id"],
        "reference_audio_sha256": digest,
        "purposes": purposes,
        "languages": frozenset(languages_raw),
        "commercial_use": document["commercial_use"],
        "granted_at": granted_at,
        "expires_at": expires_at,
        "schema_version": version,
        "disclosure_text_sha256": disclosure_sha,
    }


def _verify_signature(document, base, trust):
    """Verify the v2 signature block. Returns provenance kwargs."""
    block = document["signature"]
    if not isinstance(block, dict) or set(block) != _SIGNATURE_FIELDS:
        _fail("consent_signature_invalid", "signature block incomplete")
    for name in ("signer_id", "key_id"):
        try:
            validate_asset_id(block[name])
        except ValueError:
            _fail("consent_signature_invalid", f"{name} is invalid")
    if block["algorithm"] not in ALGORITHMS:
        _fail("consent_signature_invalid", "unknown signature algorithm")
    if document["schema"] == SCHEMA_V3 \
            and block["algorithm"] != "ed25519":
        _fail("consent_signature_invalid",
              "consent v3 is ed25519-only (HMAC refused)")
    signed_at = _parse_time(block["signed_at"], "signed_at")
    if not base["granted_at"] <= signed_at <= base["expires_at"]:
        _fail("consent_signature_invalid",
              "signed_at outside consent validity window")
    if trust is None:
        _fail("consent_signer_untrusted",
              "no consent trust store configured; refusing consent")
    if base["consent_id"] in trust.revoked_consent_ids:
        _fail("consent_revoked", "consent has been revoked")
    if block["key_id"] in trust.revoked_key_ids:
        _fail("consent_revoked", "signing key has been revoked")
    signer = trust.signer_for(block["key_id"])
    if signer is None:
        _fail("consent_signer_untrusted", "signing key is not trusted")
    # Algorithm/signer are pinned by the trust store, not the document.
    if signer.algorithm != block["algorithm"]:
        _fail("consent_signature_invalid",
              "algorithm does not match trusted key")
    if signer.signer_id != block["signer_id"]:
        _fail("consent_signature_invalid",
              "signer does not match trusted key")
    if signer.subject_id is not None and \
            signer.subject_id != base["subject_id"]:
        _fail("consent_signature_invalid",
              "signing key is bound to a different subject")
    if signer.not_after is not None and signed_at > signer.not_after:
        _fail("consent_signer_untrusted", "signing key had expired")
    unsigned = {k: v for k, v in document.items() if k != "signature"}
    meta = {name: block[name] for name in
            ("algorithm", "signer_id", "key_id", "signed_at")}
    payload = _signed_payload(unsigned, meta)
    signature = _b64decode(block["signature"])
    if signer.algorithm == "ed25519":
        valid = _ed25519_verify(signer.key, payload, signature)
    else:
        expected = _hmac.new(signer.key, payload, hashlib.sha256).digest()
        valid = _hmac.compare_digest(expected, signature)
    if not valid:
        _fail("consent_signature_invalid", "signature verification failed")
    return {
        "authenticated": True,
        "legacy": False,
        "signer_id": block["signer_id"],
        "key_id": block["key_id"],
        "algorithm": block["algorithm"],
        "signed_at": signed_at,
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
    }


def parse_consent(document, *, trust=None):
    """Parse + structurally validate. Raises ConsentError on any defect.

    Accepts dict, str or bytes (JSON). v2 documents additionally need
    a valid signature from a signer in ``trust`` (ConsentTrust);
    without it they are refused. v1 documents parse read-only with
    ``authenticated=False`` for migration and never authorize.
    Scope/expiry checks against a concrete job happen in
    :func:`authorize`.
    """
    if document is None:
        _fail("consent_missing",
              "pocket cloning requires a complete consent JSON")
    if isinstance(document, (str, bytes)):
        if len(document.encode("utf-8") if isinstance(document, str)
               else document) > MAX_DOCUMENT_BYTES:
            _fail("consent_malformed", "consent document too large")
        try:
            document = json.loads(document,
                                  object_pairs_hook=_no_duplicate_keys)
        except ConsentError:
            raise
        except (ValueError, UnicodeDecodeError):
            _fail("consent_malformed", "consent is not valid JSON")
    if not isinstance(document, dict):
        _fail("consent_malformed", "consent must be a JSON object")
    try:
        if len(_canonical(document)) > MAX_DOCUMENT_BYTES:
            _fail("consent_malformed", "consent document too large")
    except (TypeError, ValueError):
        _fail("consent_malformed", "consent is not JSON-serializable")

    schema = document.get("schema")
    if schema == LEGACY_SCHEMA:
        required = _BASE_REQUIRED
    elif schema == SCHEMA:
        required = _BASE_REQUIRED | {"signature"}
    elif schema == SCHEMA_V3:
        required = _BASE_REQUIRED | _V3_EXTRA | {"signature"}
    else:
        _fail("consent_incomplete",
              f"schema must be {SCHEMA_V3} or {SCHEMA} (legacy "
              f"{LEGACY_SCHEMA} is read-only, unauthenticated)")
    if schema == SCHEMA and trust is not None \
            and getattr(trust, "min_version", 2) >= 3:
        _fail("consent_version_too_old",
              "host requires consent v3; v2 refused (fail-closed), "
              "the signer must re-sign as yourcut.voice-consent/3")
    keys = set(document)
    if keys != required:
        missing = sorted(required - keys)
        unknown = sorted(keys - required)
        detail = []
        if missing:
            detail.append("missing: " + ",".join(missing))
        if unknown:
            detail.append("unknown: " + ",".join(unknown))
        _fail("consent_incomplete",
              "consent fields incomplete (" + "; ".join(detail) + ")")

    base = _validate_base(document)
    provenance = {}
    if schema in (SCHEMA, SCHEMA_V3):
        provenance = _verify_signature(document, base, trust)
    elif trust is not None and \
            base["consent_id"] in trust.revoked_consent_ids:
        _fail("consent_revoked", "consent has been revoked")
    return ConsentRecord(
        **base,
        document_sha256=hashlib.sha256(_canonical(document)).hexdigest(),
        **provenance,
    )


def authorize(record, *, voice_profile_id, reference_sha256, purpose,
              language, commercial_use, now=None,
              revoked_consent_ids=(), revoked_key_ids=()):
    """Check a parsed consent against one concrete job. Blocking.

    Unauthenticated (legacy v1) records are refused here even though
    they parse: cloning requires a valid signature, no exceptions.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if not record.authenticated or record.legacy:
        _fail("consent_unauthenticated",
              "legacy/unsigned consent cannot authorize cloning; "
              "the signer must re-sign it as yourcut.voice-consent/3")
    if record.consent_id in revoked_consent_ids:
        _fail("consent_revoked", "consent has been revoked")
    if record.key_id in revoked_key_ids:
        _fail("consent_revoked", "signing key has been revoked")
    if record.signed_at is not None and \
            record.signed_at > now + CLOCK_SKEW:
        _fail("consent_not_yet_valid", "consent signature is future-dated")
    if record.voice_profile_id != voice_profile_id:
        _fail("consent_profile_mismatch",
              "consent covers a different voice profile")
    if record.reference_audio_sha256 != reference_sha256:
        _fail("consent_reference_mismatch",
              "consent does not cover this reference recording")
    if purpose not in record.purposes:
        _fail("consent_scope", "purpose not covered by consent")
    if language not in record.languages:
        _fail("consent_scope", "language not covered by consent")
    if commercial_use and not record.commercial_use:
        _fail("consent_scope", "commercial use not covered by consent")
    if record.granted_at > now + CLOCK_SKEW:
        _fail("consent_not_yet_valid", "consent is not yet in force")
    if record.expires_at <= now:
        _fail("consent_expired", "consent has expired")
    return record
