"""Closed, versioned preset catalogue. No free-form parameters reach FFmpeg."""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Preset:
    id: str
    version: int
    extension: str
    width: int | None
    height: int | None
    fps: int | None
    video_codec: str | None
    crf: int | None
    encoder_preset: str | None
    audio_codec: str | None
    audio_bitrate_kbps: int | None
    loudness_lufs: float | None
    true_peak_dbtp: float | None
    faststart: bool = False


_PRESETS = {
    "shorts-1080x1920": Preset("shorts-1080x1920", 1, "mp4", 1080, 1920, 30,
                               "libx264", 18, "medium", "aac", 192, -14.0, -1.0, True),
    "youtube-1080p": Preset("youtube-1080p", 1, "mp4", 1920, 1080, 30,
                            "libx264", 18, "medium", "aac", 192, -14.0, -1.0, True),
    "youtube-4k": Preset("youtube-4k", 1, "mp4", 3840, 2160, 30,
                         "libx264", 18, "slow", "aac", 256, -14.0, -1.0, True),
    "av1-libre": Preset("av1-libre", 1, "mkv", 1920, 1080, 30,
                        "libsvtav1", 30, "8", "libopus", 160, -14.0, -1.0),
    "proxy-540p": Preset("proxy-540p", 1, "mp4", 960, 540, 30,
                         "libx264", 23, "veryfast", "aac", 96, None, None, True),
    "audio-wav": Preset("audio-wav", 1, "wav", None, None, None,
                        None, None, None, "pcm_s16le", None, None, None),
}

PRESETS = MappingProxyType(_PRESETS)


def get_preset(preset_id: str) -> Preset:
    try:
        return PRESETS[preset_id]
    except KeyError:
        raise ValueError(f"unknown preset: {preset_id!r} (closed catalogue)") from None
