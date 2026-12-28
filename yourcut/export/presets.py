"""13 presets de livraison YourCut (audit étape 10, §2 ;
+ preset 8K lot wave2-z11, rendu 7680x4320 prouvé z02 id 810 ;
+ 5 presets plateforme wave6 publication 894/896/897/898/899 :
Instagram fil 1080x1350, Facebook 1920x1080, Facebook Reels
1080x1920, X 1280x720, LinkedIn 1920x1080 — paquets locaux
seulement, aucun envoi, limites à revérifier avant connecteur).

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
    # Vague 14 : mode de débit fermé. "vbr" = historique (CRF x264
    # + plafond VBV, ou débit plafond libvpx) ; "cbr" = débit
    # constant strict (b:v=minrate=maxrate, bufsize 1 s, nal-hrd=cbr
    # x264). passes=2 = encodage x264 deux passes réel (passlog
    # confiné au dossier de travail du rendu), exige cbr + h264 :
    # un deux-passes CRF n'a pas de sémantique x264.
    bitrate_mode: str = "vbr"
    passes: int = 1
    # Lot36 (848 profils perso + 865 HDR) : mode HDR fermé porté par
    # le profil utilisateur. off = SDR historique ; hdr10 = BT.2020
    # PQ (SMPTE ST 2084) 10 bits + mastering display/MaxCLL ;
    # hlg = BT.2020 HLG (ARIB STD-B67) 10 bits. Exige hevc (libx265
    # Main10) : jamais un simple tag sur du 8 bits.
    hdr_mode: str = "off"
    max_cll_nits: int = 1000
    max_fall_nits: int = 400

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
        if self.bitrate_mode not in ("vbr", "cbr"):
            raise ValueError(
                f"bitrate_mode inconnu: {self.bitrate_mode!r} "
                "(vbr|cbr, catalogue fermé)")
        if isinstance(self.passes, bool) \
                or not isinstance(self.passes, int) \
                or self.passes not in (1, 2):
            raise ValueError(
                f"passes inconnu: {self.passes!r} (1|2, borné)")
        if self.bitrate_mode == "cbr":
            if self.video_codec == "prores_422_hq":
                raise ValueError(
                    "bitrate_mode=cbr incompatible avec "
                    "prores_422_hq (codec intra, pas de débit cible)")
            if not self.video_bitrate_mbps:
                raise ValueError(
                    "bitrate_mode=cbr exige video_bitrate_mbps "
                    "(débit constant cible borné)")
        if self.passes == 2 and not (
                self.bitrate_mode == "cbr"
                and self.video_codec == "h264"):
            raise ValueError(
                "passes=2 exige bitrate_mode=cbr et "
                "video_codec=h264 (deux passes x264 réel ; "
                "vp9/vp8/prores non exposés en multipasse)")
        if self.hdr_mode not in ("off", "hdr10", "hlg"):
            raise ValueError(
                f"hdr_mode inconnu: {self.hdr_mode!r} "
                "(off|hdr10|hlg, catalogue fermé)")
        if self.hdr_mode != "off" and self.video_codec != "hevc":
            raise ValueError(
                "hdr_mode hdr10/hlg exige video_codec=hevc "
                "(10 bits Main10 réel, pas un tag HDR sur 8 bits)")
        if self.hdr_mode != "off" and self.container not in (
                "mp4", "mkv", "mov"):
            raise ValueError(
                "hdr_mode hdr10/hlg exige container mp4|mkv|mov")
        for field_name, value, hi in (
                ("max_cll_nits", self.max_cll_nits, 10000),
                ("max_fall_nits", self.max_fall_nits, 10000)):
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 1 <= value <= hi:
                raise ValueError(
                    f"{field_name} hors bornes [1, {hi}]: {value!r}")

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
    "yourcut-youtube-8k": _p(
        id="yourcut-youtube-8k", name="YourCut YouTube 8K",
        base="YouTube 4320p 8K Ultra HD", container="mp4",
        width=7680, height=4320, video_codec="h264", video_profile="high",
        video_bitrate_mbps=100.0, audio_codec="aac", audio_bitrate_kbps=320,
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
    # Wave6 publication (894/896/897/898/899) : presets dédiés
    # par plateforme, dimensions cibles du paquet local.
    "yourcut-instagram": _p(
        id="yourcut-instagram", name="YourCut Instagram",
        base="Instagram fil 1080×1350 (4:5)", container="mp4",
        width=1080, height=1350, video_codec="h264",
        video_profile="high", video_bitrate_mbps=8.0,
        audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="burned_optional", safe_zones_check=True),
    "yourcut-facebook": _p(
        id="yourcut-facebook", name="YourCut Facebook",
        base="Facebook 1920×1080", container="mp4",
        width=1920, height=1080, video_codec="h264",
        video_profile="high", video_bitrate_mbps=12.0,
        audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="sidecar_srt"),
    "yourcut-facebook-reels": _p(
        id="yourcut-facebook-reels", name="YourCut Facebook Reels",
        base="Facebook Reels 1080×1920", container="mp4",
        width=1080, height=1920, video_codec="h264",
        video_profile="high", video_bitrate_mbps=8.0,
        audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="burned_optional", safe_zones_check=True),
    "yourcut-x": _p(
        id="yourcut-x", name="YourCut X",
        base="X 1280×720", container="mp4",
        width=1280, height=720, video_codec="h264",
        video_profile="high", video_bitrate_mbps=8.0,
        audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="burned_optional"),
    "yourcut-linkedin": _p(
        id="yourcut-linkedin", name="YourCut LinkedIn",
        base="LinkedIn 1920×1080", container="mp4",
        width=1920, height=1080, video_codec="h264",
        video_profile="high", video_bitrate_mbps=10.0,
        audio_codec="aac", audio_bitrate_kbps=192,
        audio_sample_rate_hz=48000, loudness_lufs=-14.0,
        subtitles="sidecar_srt"),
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
            f"preset inconnu: {preset_id!r} (catalogue fermé de 13)") from None


def list_presets() -> list[DeliveryPreset]:
    """Les 13 presets (audit §2 + 8K z11 + 5 plateforme wave6)."""
    return list(PRESETS.values())
