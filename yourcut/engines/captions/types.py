"""Contrat typé captions : l'IA fournit des asset_id, jamais un
chemin, un filtre ou un modèle libre. Transcription faster-whisper
(processus séparé, venv dédié provisionné par l'hôte) puis burn-in
ffmpeg/libass au style du skill captions (majuscules, 2-3 mots,
71,5 % de la hauteur, zone sûre Shorts)."""
import re
from dataclasses import dataclass, field

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
_MODELS = ("tiny", "base", "small", "medium", "large-v3")
STYLES = ("shorts-quantum", "broadcast")


def validate_asset_id(value):
    if not isinstance(value, str) or not _ASSET_ID.match(value) \
            or ".." in value:
        raise ValueError("asset_id invalide")
    return value


def _bounded_int(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise ValueError(f"{name} hors bornes [{lo}, {hi}]")
    return value


@dataclass(frozen=True)
class CaptionSpan:
    start_ms: int
    end_ms: int
    text: str

    def __post_init__(self):
        _bounded_int("start_ms", self.start_ms, 0, 24 * 3600 * 1000)
        _bounded_int("end_ms", self.end_ms, 1, 24 * 3600 * 1000)
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms doit dépasser start_ms")
        if not isinstance(self.text, str) or not self.text.strip() \
                or len(self.text) > 500 or "\x00" in self.text:
            raise ValueError("texte de caption invalide")

    def to_dict(self):
        return {"start_ms": self.start_ms, "end_ms": self.end_ms,
                "text": self.text}


@dataclass(frozen=True)
class TranscribeJob:
    asset_id: str                       # audio/vidéo confiné
    language: str = "fr"
    model: str = "small"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    script_asset_id: str | None = None  # script exact (orthographe)
    keep_phrases: tuple = ()            # phrases jamais coupées
    offset_ms: int = 0                  # recalage timeline

    def __post_init__(self):
        validate_asset_id(self.asset_id)
        if self.script_asset_id is not None:
            validate_asset_id(self.script_asset_id)
        if not isinstance(self.language, str) \
                or not _LANGUAGE.match(self.language):
            raise ValueError("language invalide")
        if self.model not in _MODELS:
            raise ValueError(f"model hors catalogue fermé {_MODELS}")
        _bounded_int("width", self.width, 16, 16384)
        _bounded_int("height", self.height, 16, 16384)
        _bounded_int("fps", self.fps, 1, 240)
        _bounded_int("offset_ms", self.offset_ms, 0, 24 * 3600 * 1000)
        keeps = tuple(self.keep_phrases)
        if len(keeps) > 50 or any(
                not isinstance(k, str) or not k.strip() or len(k) > 80
                or "\n" in k for k in keeps):
            raise ValueError("keep_phrases invalides")
        object.__setattr__(self, "keep_phrases", keeps)


@dataclass(frozen=True)
class BurnInJob:
    video_asset_id: str
    captions: tuple                     # tuple[CaptionSpan]
    output_name: str = "burnin"
    style: str = "shorts-quantum"

    def __post_init__(self):
        validate_asset_id(self.video_asset_id)
        if self.style not in STYLES:
            raise ValueError(f"style hors catalogue fermé {STYLES}")
        if not isinstance(self.output_name, str) \
                or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$",
                                self.output_name):
            raise ValueError("output_name invalide")
        captions = tuple(self.captions)
        if not captions or len(captions) > 10000:
            raise ValueError("captions: 1..10000 spans requis")
        if any(not isinstance(c, CaptionSpan) for c in captions):
            raise ValueError("captions doit contenir des CaptionSpan")
        ordered = sorted(captions, key=lambda c: c.start_ms)
        for prev, cur in zip(ordered, ordered[1:]):
            if cur.start_ms < prev.end_ms:
                raise ValueError("captions chevauchantes")
        object.__setattr__(self, "captions", tuple(ordered))


@dataclass
class TranscribeResult:
    asset_id: str
    language: str
    captions: list                      # list[CaptionSpan]
    qa: dict
    output_dir: str                     # dossier de job isolé (hôte)
    files: dict                         # words/captions/srt/vtt
    duration_ms: int = 0
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)

    def operations(self, id_prefix="cap"):
        """Lot caption.set pour le plan approuvé (timeline)."""
        from yourcut.core.operations import Operation
        return tuple(
            Operation("caption.set", {
                "caption_id": f"{id_prefix}_{i + 1:04d}",
                "start_ms": c.start_ms, "end_ms": c.end_ms,
                "text": c.text})
            for i, c in enumerate(self.captions))

    def to_dict(self):
        return {"asset_id": self.asset_id, "language": self.language,
                "caption_count": len(self.captions),
                "captions": [c.to_dict() for c in self.captions],
                "qa": self.qa, "files": sorted(self.files),
                "duration_ms": self.duration_ms,
                "warnings": list(self.warnings),
                "unverified": list(self.unverified)}


@dataclass
class BurnInResult:
    video_asset_id: str
    output_path: str                    # chemin hôte du MP4 produit
    width: int
    height: int
    duration_s: float
    caption_count: int
    size_bytes: int
    output_sha256: str
    duration_ms: int = 0
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)

    def to_dict(self):
        return {"video_asset_id": self.video_asset_id,
                "width": self.width, "height": self.height,
                "duration_s": round(self.duration_s, 3),
                "caption_count": self.caption_count,
                "size_bytes": self.size_bytes,
                "output_sha256": self.output_sha256,
                "duration_ms": self.duration_ms,
                "warnings": list(self.warnings),
                "unverified": list(self.unverified)}
