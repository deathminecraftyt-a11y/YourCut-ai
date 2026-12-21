"""Pocket TTS cloning consent: complete JSON or the job is blocked.

A consent document (schema ``yourcut.voice-consent/1``) must state, in
one JSON object with no missing and no unknown fields:

- who consented (``subject_id``, ``signed_name``) and to which cloned
  profile (``voice_profile_id``);
- the exact reference recording it covers, by SHA-256 — consent for
  one recording never authorizes cloning from another;
- the scope: ``purposes``, ``languages``, ``commercial_use``;
- validity: ``granted_at`` / ``expires_at`` (perpetual consent is
  refused) and ``status``/``revoked_at``;
- attestations: the signer is the voice owner or is authorized by
  them, understands this creates a synthetic clone, and acknowledges
  AI-voice disclosure duties.

Any defect raises ConsentError with a stable machine-readable ``code``
before synthesis. Error messages never echo personal data from the
document. See consent.schema.json / README.md for an example.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .types import Purpose, validate_asset_id, validate_language

SCHEMA = "yourcut.voice-consent/1"
STATEMENT_VERSION = 1
MAX_VALIDITY = timedelta(days=5 * 366)
CLOCK_SKEW = timedelta(minutes=5)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")

_REQUIRED = {
    "schema", "consent_id", "subject_id", "signed_name",
    "voice_profile_id", "reference_audio_sha256",
    "purposes", "languages", "commercial_use",
    "granted_at", "expires_at", "status", "revoked_at",
    "statement_version", "attestations",
}
_ATTESTATIONS = {
    "is_voice_owner_or_authorized",
    "understands_synthetic_cloning",
    "acknowledges_ai_disclosure",
}


class ConsentError(ValueError):
    """Blocking consent refusal. ``code`` is stable for UI/MCP mapping."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _fail(code, message):
    raise ConsentError(code, message)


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


def parse_consent(document):
    """Parse + structurally validate. Raises ConsentError on any defect.

    Accepts dict, str or bytes (JSON). Scope/expiry checks against a
    concrete job happen in :func:`authorize`.
    """
    if document is None:
        _fail("consent_missing",
              "pocket cloning requires a complete consent JSON")
    if isinstance(document, (str, bytes)):
        try:
            document = json.loads(document,
                                  object_pairs_hook=_no_duplicate_keys)
        except ConsentError:
            raise
        except (ValueError, UnicodeDecodeError):
            _fail("consent_malformed", "consent is not valid JSON")
    if not isinstance(document, dict):
        _fail("consent_malformed", "consent must be a JSON object")

    keys = set(document)
    if keys != _REQUIRED:
        missing = sorted(_REQUIRED - keys)
        unknown = sorted(keys - _REQUIRED)
        detail = []
        if missing:
            detail.append("missing: " + ",".join(missing))
        if unknown:
            detail.append("unknown: " + ",".join(unknown))
        _fail("consent_incomplete",
              "consent fields incomplete (" + "; ".join(detail) + ")")
    if document["schema"] != SCHEMA:
        _fail("consent_incomplete", f"schema must be {SCHEMA}")
    if document["statement_version"] != STATEMENT_VERSION or isinstance(
            document["statement_version"], bool):
        _fail("consent_incomplete", "unsupported statement_version")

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
            or len(set(map(str, purposes_raw))) != len(purposes_raw)):
        _fail("consent_incomplete", "purposes must be a non-empty list")
    try:
        purposes = frozenset(Purpose(p) for p in purposes_raw)
    except (ValueError, TypeError):
        _fail("consent_incomplete", "purposes contains an unknown purpose")

    languages_raw = document["languages"]
    if (not isinstance(languages_raw, list) or not languages_raw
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
    if not isinstance(attestations, dict) or set(attestations) != _ATTESTATIONS:
        _fail("consent_incomplete", "attestations incomplete")
    for name in sorted(_ATTESTATIONS):
        if attestations[name] is not True:
            _fail("consent_incomplete", f"attestation not given: {name}")

    canonical = json.dumps(document, sort_keys=True,
                           ensure_ascii=False).encode("utf-8")
    return ConsentRecord(
        consent_id=document["consent_id"],
        subject_id=document["subject_id"],
        voice_profile_id=document["voice_profile_id"],
        reference_audio_sha256=digest,
        purposes=purposes,
        languages=frozenset(languages_raw),
        commercial_use=document["commercial_use"],
        granted_at=granted_at,
        expires_at=expires_at,
        document_sha256=hashlib.sha256(canonical).hexdigest(),
    )


def authorize(record, *, voice_profile_id, reference_sha256, purpose,
              language, commercial_use, now=None):
    """Check a parsed consent against one concrete job. Blocking."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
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
