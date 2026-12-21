"""Typed job/result contract. The AI supplies ids, never paths or filters."""
import re
from dataclasses import dataclass, field
from enum import Enum

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class JobKind(Enum):
    ENCODE = "encode"
    PROXY = "proxy"
    AUDIO = "audio"


_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def validate_asset_id(value: str) -> str:
    # Never echo the attacker-supplied value in the error.
    if not isinstance(value, str) or not _ASSET_ID.match(value):
        raise ValueError("invalid asset_id")
    return value


def validate_safe_name(value: str) -> str:
    if not isinstance(value, str) or not _SAFE_NAME.match(value) or value.upper() in _WINDOWS_RESERVED:
        raise ValueError("invalid output_name")
    return value


@dataclass(frozen=True)
class FfmpegJob:
    kind: JobKind
    input_asset_id: str
    preset_id: str
    output_name: str

    def __post_init__(self):
        if not isinstance(self.kind, JobKind):
            raise ValueError("kind must be a JobKind")
        validate_asset_id(self.input_asset_id)
        validate_safe_name(self.output_name)
        if not isinstance(self.preset_id, str) or not self.preset_id:
            raise ValueError("preset_id required")


@dataclass
class ProbeReport:
    duration_s: float
    width: int | None
    height: int | None
    fps: float | None
    video_codec: str | None
    audio_codec: str | None


@dataclass
class FfmpegResult:
    output_path: str
    preset_id: str
    preset_version: int
    probe: ProbeReport
    loudness_lufs: float | None
    true_peak_dbtp: float | None
    duration_ms: int
    size_bytes: int
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
    encoder: str | None = None  # concrete encoder the route resolved to
