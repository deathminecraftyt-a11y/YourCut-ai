"""7 presets de livraison YourCut (audit étape 10, §2).

Catalogue fermé et versionné, dérivé des presets Craft prouvés dans
``docs/audit-craft/etape10-export-publication.md``. Aucun paramètre libre :
l'appelant choisit un id, tout le reste est figé ici.

Règles de l'audit encodées dans chaque preset :
- ``fps_policy == "sequence"`` : le fps de la séquence est conservé,
  jamais forcé en silence ;
- ``qa_required`` : rapport QA obligatoire après export (ffprobe,
  loudness, images début/milieu/fin, noir/silence, hash) ;
- ``watermark == False`` : aucun filigrane ni mention imposée.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from types import MappingProxyType
from typing import Mapping, Optional

__all__ = ["DeliveryPreset", "PRESETS", "get_preset", "list_presets"]


@dataclass(frozen=True)
class DeliveryPreset:
    id: str
    name: str
    version: int
    base: str  # preset Craft d'origine (audit étape 10)
    container: str
    width: Optional[int]   # None = dérivé de la séquence (aperçu, scale)
    height: Optional[int]
    scale: Optional[float]  # facteur d'échelle si width/height sont None
    video_codec: str
    video_profile: Optional[str]
    video_bitrate_mbps: Optional[float]  # None = codec intra (ProRes)
    audio_codec: str
    audio_bitrate_kbps: Optional[int]    # None = PCM
    audio_sample_rate_hz: int
    audio_bit_depth: Optional[int]       # PCM uniquement
    loudness_lufs: Optional[float]       # None = pas de normalisation
    true_peak_dbtp: Optional[float]
    subtitles: str  # "sidecar_srt" | "burned_optional" | "none"
    safe_zones_check: bool
    fps_policy: str = "sequence"
    qa_required: bool = True
    watermark: bool = False

    def __post_init__(self) -> None:
        if self.fps_policy != "sequence":
            raise ValueError("fps_policy doit rester 'sequence' (audit §2)")
        if self.watermark:
            raise ValueError("aucun filigrane imposé (audit §4)")
        if (self.width is None) != (self.height is None):
            raise ValueError("width/height vont ensemble")
        if self.width is None and not (self.scale and 0 < self.scale <= 1):
            raise ValueError("sans dimensions fixes, scale dans (0, 1] requis")
        if self.subtitles not in ("sidecar_srt", "burned_optional", "none"):
            raise ValueError(f"subtitles inconnu: {self.subtitles!r}")

    def to_dict(self) -> dict:
        return asdict(self)


def _p(**kw) -> DeliveryPreset:
    kw.setdefault("version", 1)
    kw.setdefault("scale", None)
    kw.setdefault("video_profile", None)
    kw.setdefault("audio_bit_depth", None)
    kw.setdefault("true_peak_dbtp", -1.0 if kw.get("loudness_lufs") else None)
    kw.setdefault("subtitles", "none")
    kw.setdefault("safe_zones_check", False)
    return DeliveryPreset(**kw)


_PRESETS = {
    "yourcut-youtube-1080p": _p(
        id="yourcut-youtube-1080p", name="YourCut YouTube 1080p",
        base="YouTube 1080p Full HD", container="mp4",
        width=1920, height=1080, video_codec="h264", video_profile="high",
        video_bitrate_mbps=16.0, audio_codec="aac", audio_bitrate_kbps=320,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="sidecar_srt"),
    "yourcut-youtube-4k": _p(
        id="yourcut-youtube-4k", name="YourCut YouTube 4K",
        base="YouTube 2160p 4K Ultra HD", container="mp4",
        width=3840, height=2160, video_codec="h264", video_profile="high",
        video_bitrate_mbps=45.0, audio_codec="aac", audio_bitrate_kbps=320,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="sidecar_srt"),
    "yourcut-shorts": _p(
        id="yourcut-shorts", name="YourCut Shorts",
        base="YouTube Shorts 1080×1920", container="mp4",
        width=1080, height=1920, video_codec="h264", video_profile="high",
        video_bitrate_mbps=12.0, audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="burned_optional", safe_zones_check=True),
    "yourcut-tiktok": _p(
        id="yourcut-tiktok", name="YourCut TikTok",
        base="TikTok 1080×1920", container="mp4",
        width=1080, height=1920, video_codec="h264", video_profile="high",
        video_bitrate_mbps=10.0, audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="burned_optional", safe_zones_check=True),
    "yourcut-reels": _p(
        id="yourcut-reels", name="YourCut Reels",
        base="Instagram Reels 1080×1920", container="mp4",
        width=1080, height=1920, video_codec="h264", video_profile="high",
        video_bitrate_mbps=8.0, audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="burned_optional", safe_zones_check=True),
    "yourcut-master-prores": _p(
        id="yourcut-master-prores", name="YourCut Master ProRes",
        base="Apple ProRes 422 HQ", container="mov",
        width=None, height=None, scale=1.0, video_codec="prores_422_hq",
        video_bitrate_mbps=None, audio_codec="pcm_s24le",
        audio_bitrate_kbps=None, audio_sample_rate_hz=48000,
        audio_bit_depth=24, loudness_lufs=None, subtitles="sidecar_srt"),
    "yourcut-apercu-rapide": _p(
        id="yourcut-apercu-rapide", name="YourCut Aperçu rapide",
        base="Match Source Low / scale 0.5", container="mp4",
        width=None, height=None, scale=0.5, video_codec="h264",
        video_profile="high", video_bitrate_mbps=2.0, audio_codec="aac",
        audio_bitrate_kbps=96, audio_sample_rate_hz=48000,
        loudness_lufs=None, subtitles="burned_optional"),
}

PRESETS: Mapping[str, DeliveryPreset] = MappingProxyType(_PRESETS)


def get_preset(preset_id: str) -> DeliveryPreset:
    try:
        return PRESETS[preset_id]
    except KeyError:
        raise ValueError(
            f"preset inconnu: {preset_id!r} (catalogue fermé de 7)") from None


def list_presets() -> list[DeliveryPreset]:
    """Les 7 presets, dans l'ordre du tableau de l'audit §2."""
    return list(PRESETS.values())
