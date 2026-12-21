"""Typed job/result contract. The AI supplies an asset_id, never a path."""
import re
from dataclasses import dataclass, field
from enum import Enum

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


class Detector(Enum):
    AUTO = "auto"                    # PySceneDetect, ffmpeg fallback
    PYSCENEDETECT = "pyscenedetect"  # strict: error if unavailable
    FFMPEG = "ffmpeg"                # ffmpeg scene filter only


def validate_asset_id(value: str) -> str:
    # Never echo the attacker-supplied value in the error.
    if not isinstance(value, str) or not _ASSET_ID.match(value):
        raise ValueError("invalid asset_id")
    return value


def _check_number(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    if not lo <= float(value) <= hi:
        raise ValueError(f"{name} out of range [{lo}, {hi}]")
    return float(value)


@dataclass(frozen=True)
class SceneJob:
    """One scene-detection job on one registered asset.

    content_threshold: PySceneDetect ContentDetector threshold (default 27).
    ffmpeg_threshold: ffmpeg `scene` score in (0, 1) (default 0.4).
    min_scene_len_s: cuts closer than this to the previous kept cut (or to
    the start/end) are merged away.
    """
    asset_id: str
    detector: Detector = Detector.AUTO
    content_threshold: float = 27.0
    ffmpeg_threshold: float = 0.4
    min_scene_len_s: float = 0.5

    def __post_init__(self):
        validate_asset_id(self.asset_id)
        if not isinstance(self.detector, Detector):
            raise ValueError("detector must be a Detector")
        object.__setattr__(self, "content_threshold",
                           _check_number("content_threshold",
                                         self.content_threshold, 1.0, 100.0))
        object.__setattr__(self, "ffmpeg_threshold",
                           _check_number("ffmpeg_threshold",
                                         self.ffmpeg_threshold, 0.05, 0.95))
        object.__setattr__(self, "min_scene_len_s",
                           _check_number("min_scene_len_s",
                                         self.min_scene_len_s, 0.0, 60.0))


@dataclass(frozen=True)
class Scene:
    index: int
    start_s: float
    end_s: float
    start_frame: int | None
    end_frame: int | None

    @property
    def duration_s(self) -> float:
        return round(self.end_s - self.start_s, 6)

    def to_dict(self) -> dict:
        return {"index": self.index,
                "start_s": round(self.start_s, 6),
                "end_s": round(self.end_s, 6),
                "duration_s": self.duration_s,
                "start_frame": self.start_frame,
                "end_frame": self.end_frame}


@dataclass
class SceneResult:
    asset_id: str
    backend: str               # "pyscenedetect" | "ffmpeg-scene"
    output_path: str           # scenes.json inside the isolated job dir
    duration_s: float
    fps: float | None
    scenes: list               # list[Scene]
    fallback_reason: str | None = None
    duration_ms: int = 0
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"schema_version": 1,
                "asset_id": self.asset_id,
                "backend": self.backend,
                "fallback_reason": self.fallback_reason,
                "duration_s": round(self.duration_s, 6),
                "fps": self.fps,
                "scene_count": len(self.scenes),
                "scenes": [s.to_dict() for s in self.scenes],
                "warnings": list(self.warnings),
                "unverified": list(self.unverified)}
