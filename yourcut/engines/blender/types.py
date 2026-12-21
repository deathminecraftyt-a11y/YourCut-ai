"""Typed job/result contract. The AI supplies ids and bounded text only.

Never a script, never a path, never a .blend file, never a free colour:
template, palette and resolution come from closed catalogues below.
"""
import re
import unicodedata
from dataclasses import dataclass, field

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}

# Closed catalogues. Values are resolved by the engine into the params
# file; the bpy template never receives an id it could reinterpret.
PALETTES = {
    # id: (face RGB, accent RGB, text-on-face RGB), linear-ish 0..1
    "royal-blue": ((0.11, 0.30, 0.85), (0.55, 0.75, 1.00), (1.0, 1.0, 1.0)),
    "blanc": ((0.95, 0.95, 0.97), (0.11, 0.30, 0.85), (0.05, 0.05, 0.08)),
    "noir": ((0.04, 0.04, 0.06), (0.11, 0.30, 0.85), (1.0, 1.0, 1.0)),
    "or": ((0.85, 0.62, 0.15), (1.00, 0.85, 0.40), (0.10, 0.07, 0.02)),
}
RESOLUTIONS = {
    "preview-320x180": (320, 180),
    "360p": (640, 360),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "vertical-1080x1920": (1080, 1920),
    "square-1080": (1080, 1080),
}
ALLOWED_FPS = (24, 25, 30, 60)
MAX_FRAMES = 240          # 8 s at 30 fps: titles, not scenes
MAX_TITLE_CHARS = 60
MAX_SUBTITLE_CHARS = 80


def _validate_text(value, field_name, max_chars, required):
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be text")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field_name} required")
    if len(value) > max_chars:
        raise ValueError(f"{field_name} too long")
    for ch in value:
        # No control/format chars (newlines, bidi overrides, zero-width):
        # they have no place in a rendered title and break text layout.
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co"):
            raise ValueError(f"{field_name} contains forbidden characters")
    return value


def validate_output_name(value: str) -> str:
    if (not isinstance(value, str) or not _SAFE_NAME.match(value)
            or value.upper() in _WINDOWS_RESERVED):
        raise ValueError("invalid output_name")
    return value


@dataclass(frozen=True)
class BlenderJob:
    template_id: str
    title: str
    output_name: str
    subtitle: str = ""
    palette_id: str = "royal-blue"
    resolution_id: str = "720p"
    frames: int = 48
    fps: int = 30

    def __post_init__(self):
        if not isinstance(self.template_id, str) or not self.template_id:
            raise ValueError("template_id required")
        object.__setattr__(self, "title", _validate_text(
            self.title, "title", MAX_TITLE_CHARS, required=True))
        object.__setattr__(self, "subtitle", _validate_text(
            self.subtitle, "subtitle", MAX_SUBTITLE_CHARS, required=False))
        validate_output_name(self.output_name)
        if self.palette_id not in PALETTES:
            raise ValueError("unknown palette_id")
        if self.resolution_id not in RESOLUTIONS:
            raise ValueError("unknown resolution_id")
        if isinstance(self.frames, bool) or not isinstance(self.frames, int) \
                or not 1 <= self.frames <= MAX_FRAMES:
            raise ValueError("frames out of range")
        if self.fps not in ALLOWED_FPS:
            raise ValueError("fps not allowed")

    def params(self) -> dict:
        """Resolved, bounded parameters handed to the template as JSON."""
        face, accent, on_face = PALETTES[self.palette_id]
        width, height = RESOLUTIONS[self.resolution_id]
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "face_rgb": list(face),
            "accent_rgb": list(accent),
            "on_face_rgb": list(on_face),
            "width": width,
            "height": height,
            "frames": self.frames,
            "fps": self.fps,
        }


@dataclass
class BlenderResult:
    output_dir: str
    frame_files: list
    template_id: str
    template_version: int
    blender_version: str
    width: int
    height: int
    frames: int
    alpha_min: int
    alpha_max: int
    duration_ms: int
    size_bytes: int
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
