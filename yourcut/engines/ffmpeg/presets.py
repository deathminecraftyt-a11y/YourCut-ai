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
    # Codec family routed by encoders.py; video_codec is the preferred
    # encoder of that family (fallback candidates live in encoders.py).
    codec_family: str | None = None


_PRESETS = {
    "shorts-1080x1920": Preset("shorts-1080x1920", 1, "mp4", 1080, 1920, 30,
                               "libx264", 18, "medium", "aac", 192, -14.0, -1.0, True, codec_family="h264"),
    "youtube-1080p": Preset("youtube-1080p", 1, "mp4", 1920, 1080, 30,
                            "libx264", 18, "medium", "aac", 192, -14.0, -1.0, True, codec_family="h264"),
    "youtube-4k": Preset("youtube-4k", 1, "mp4", 3840, 2160, 30,
                         "libx264", 18, "slow", "aac", 256, -14.0, -1.0, True, codec_family="h264"),
    "av1-libre": Preset("av1-libre", 1, "mkv", 1920, 1080, 30,
                        "libsvtav1", 30, "8", "libopus", 160, -14.0, -1.0,
                        codec_family="av1"),
    # HEVC (H.265): ~40 % smaller than H.264 at equal quality; hvc1 tag
    # in MP4 for Apple/Windows playback. CRF 24 ~ x264 CRF 18 visually.
    "hevc-1080p": Preset("hevc-1080p", 1, "mp4", 1920, 1080, 30,
                         "libx265", 24, "medium", "aac", 192, -14.0, -1.0,
                         True, codec_family="hevc"),
    "hevc-4k": Preset("hevc-4k", 1, "mp4", 3840, 2160, 30,
                      "libx265", 22, "slow", "aac", 256, -14.0, -1.0,
                      True, codec_family="hevc"),
    "hevc-shorts-1080x1920": Preset("hevc-shorts-1080x1920", 1, "mp4",
                                    1080, 1920, 30, "libx265", 24, "medium",
                                    "aac", 192, -14.0, -1.0, True,
                                    codec_family="hevc"),
    # AV1 in MP4/AAC for platform upload (av1-libre stays MKV/Opus).
    "av1-shorts-1080x1920": Preset("av1-shorts-1080x1920", 1, "mp4",
                                   1080, 1920, 30, "libsvtav1", 30, "8",
                                   "aac", 192, -14.0, -1.0, True,
                                   codec_family="av1"),
    "av1-4k": Preset("av1-4k", 1, "mp4", 3840, 2160, 30,
                     "libsvtav1", 32, "8", "aac", 256, -14.0, -1.0,
                     True, codec_family="av1"),
    # Proxies adaptatifs (986) : trois échelons fermés, choisis
    # selon la source et la charge mesurée (asset_proxy_status).
    "proxy-360p": Preset("proxy-360p", 1, "mp4", 640, 360, 30,
                         "libx264", 25, "veryfast", "aac", 64, None, None, True, codec_family="h264"),
    "proxy-540p": Preset("proxy-540p", 1, "mp4", 960, 540, 30,
                         "libx264", 23, "veryfast", "aac", 96, None, None, True, codec_family="h264"),
    "proxy-720p": Preset("proxy-720p", 1, "mp4", 1280, 720, 30,
                         "libx264", 22, "veryfast", "aac", 128, None, None, True, codec_family="h264"),
    "audio-wav": Preset("audio-wav", 1, "wav", None, None, None,
                        None, None, None, "pcm_s16le", None, None, None),
}

PRESETS = MappingProxyType(_PRESETS)


def get_preset(preset_id: str) -> Preset:
    try:
        return PRESETS[preset_id]
    except KeyError:
        raise ValueError(f"unknown preset: {preset_id!r} (closed catalogue)") from None
