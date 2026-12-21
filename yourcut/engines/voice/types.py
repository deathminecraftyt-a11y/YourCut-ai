"""Typed voice job/result contract. The AI supplies ids, never paths.

Two engines, two disjoint contracts:
- Kokoro: predefined voices from the closed catalog only. No reference
  audio, no consent document, no cloning — ever.
- Pocket TTS: voice cloning from a reference recording, allowed only
  with a complete consent JSON (see consent.py) bound to that exact
  recording by SHA-256. Missing/incomplete/expired/revoked consent
  blocks the job before any synthesis is attempted.

No model weights are bundled with YourCut and none are downloaded by
this package: the host supplies an external model directory and a
synthesis runner (separate process / optional dependency).
"""
import re
from dataclasses import dataclass, field
from enum import Enum

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_LANGUAGE = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")
_WINDOWS_RESERVED = ({"CON", "PRN", "AUX", "NUL"}
                     | {f"COM{i}" for i in range(1, 10)}
                     | {f"LPT{i}" for i in range(1, 10)})

MAX_TEXT_CHARS = 10_000
MAX_OUTPUT_BYTES = 512 * 1024**2  # 10k chars cannot need more WAV
MAX_OUTPUT_DURATION_S = 3600.0
BLOCK_CHARS = 2_500  # one synthesis block, cf. voiceover skill


class EngineKind(Enum):
    KOKORO = "kokoro"          # predefined voice, no cloning
    POCKET = "pocket"          # cloning, consent-gated


class Purpose(Enum):
    NARRATION = "narration"
    DIALOGUE = "dialogue"
    PODCAST = "podcast"
    ACCESSIBILITY = "accessibility"


def validate_asset_id(value):
    # Never echo the attacker-supplied value in the error.
    if not isinstance(value, str) or not _ASSET_ID.match(value):
        raise ValueError("invalid asset_id")
    return value


def validate_safe_name(value):
    if (not isinstance(value, str) or not _SAFE_NAME.match(value)
            or value.upper() in _WINDOWS_RESERVED):
        raise ValueError("invalid output_name")
    return value


def validate_language(value):
    if not isinstance(value, str) or not _LANGUAGE.match(value):
        raise ValueError("invalid language")
    return value


def validate_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("text required")
    if len(value) > MAX_TEXT_CHARS:
        raise ValueError("text too long")
    if any(ord(c) < 0x20 and c not in "\n\t" for c in value):
        raise ValueError("text contains control characters")
    return value


def split_blocks(text, limit=BLOCK_CHARS):
    """Split into <=limit-char blocks on paragraph/sentence boundaries."""
    blocks, current = [], ""
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            continue
        while len(para) > limit:  # hard-split an over-long paragraph
            cut = para.rfind(". ", 0, limit)
            cut = cut + 1 if cut > limit // 2 else limit
            if current:
                blocks.append(current)
                current = ""
            blocks.append(para[:cut].strip())
            para = para[cut:].strip()
        if current and len(current) + 1 + len(para) > limit:
            blocks.append(current)
            current = para
        else:
            current = f"{current}\n{para}" if current else para
    if current:
        blocks.append(current)
    return blocks


@dataclass(frozen=True)
class VoiceJob:
    """One typed synthesis job.

    Kokoro: ``voice_id`` from the catalog, ``reference_asset_id`` and
    ``voice_profile_id`` must be None.
    Pocket: ``voice_profile_id`` + ``reference_asset_id`` required,
    ``voice_id`` must be None; consent JSON is passed to ``run()``.
    """
    engine: EngineKind
    text: str
    language: str
    output_name: str
    purpose: Purpose = Purpose.NARRATION
    commercial_use: bool = False
    voice_id: str | None = None            # Kokoro catalog id
    voice_profile_id: str | None = None    # Pocket cloned profile id
    reference_asset_id: str | None = None  # Pocket reference recording
    speed: float = 1.0

    def __post_init__(self):
        if not isinstance(self.engine, EngineKind):
            raise ValueError("engine must be an EngineKind")
        if not isinstance(self.purpose, Purpose):
            raise ValueError("purpose must be a Purpose")
        if not isinstance(self.commercial_use, bool):
            raise ValueError("commercial_use must be a bool")
        validate_text(self.text)
        validate_language(self.language)
        validate_safe_name(self.output_name)
        if isinstance(self.speed, bool) or not isinstance(
                self.speed, (int, float)) or not 0.5 <= self.speed <= 2.0:
            raise ValueError("speed must be within [0.5, 2.0]")
        if self.engine is EngineKind.KOKORO:
            if not self.voice_id or not isinstance(self.voice_id, str):
                raise ValueError("kokoro job requires a catalog voice_id")
            if self.reference_asset_id is not None:
                raise ValueError(
                    "kokoro is predefined-voice only: no reference audio")
            if self.voice_profile_id is not None:
                raise ValueError(
                    "kokoro is predefined-voice only: no cloned profile")
        else:  # POCKET
            if self.voice_id is not None:
                raise ValueError("pocket job takes no catalog voice_id")
            validate_asset_id(self.voice_profile_id)
            validate_asset_id(self.reference_asset_id)

    @property
    def character_count(self):
        return len(self.text)

    @property
    def blocks(self):
        return split_blocks(self.text)


@dataclass(frozen=True)
class VoicePlan:
    """Dry-run result: everything validated, nothing synthesized."""
    engine: EngineKind
    voice_id: str | None
    voice_profile_id: str | None
    language: str
    character_count: int
    block_count: int
    consent_id: str | None       # Pocket only; proves consent was checked
    reference_sha256: str | None
    weights_bundled: bool = False
    warnings: list = field(default_factory=list)


@dataclass
class VoiceResult:
    output_path: str
    engine: EngineKind
    voice_id: str | None
    voice_profile_id: str | None
    consent_id: str | None       # provenance without personal data
    language: str
    character_count: int
    block_count: int
    duration_s: float
    sample_rate: int
    size_bytes: int
    output_sha256: str
    duration_ms: int
    # Voiceover skill target; measured by the mixing/QA stage, not here.
    target_loudness_lufs: float = -16.0
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
