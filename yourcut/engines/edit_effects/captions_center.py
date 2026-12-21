"""Captions centrées translucides (ASS/libass).

Style distinct du ``shorts-quantum`` existant (71,5 % de la hauteur,
contour opaque) : ici le texte est au centre exact (Alignment 5,
position 50 %/50 %), sur un cartouche translucide (BorderStyle 3,
BackColour avec alpha). Le texte lui-même peut aussi être translucide.
Aucun chemin de police ne vient de l'appelant : nom de police validé
par charset fermé, résolution par fontconfig/libass côté hôte.
"""
import re
from dataclasses import dataclass

from .effects import _canvas, _num

_FONT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-]{0,63}$")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _ass_colour(hex_rgb, opacity):
    """#RRGGBB + opacité [0,1] -> &HAABBGGRR (alpha ASS : 00=opaque)."""
    if not isinstance(hex_rgb, str) or not _HEX.match(hex_rgb):
        raise ValueError("couleur doit être #RRGGBB")
    alpha = round((1 - opacity) * 255)
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ass_time(ms):
    total_cs = round(ms / 10)
    h, rem = divmod(total_cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text):
    # Neutralise les overrides ASS et les sauts de ligne bruts
    # (\r seul compris : il casserait la ligne Dialogue).
    cleaned = text.replace("\\", "").replace("{", "(").replace("}", ")")
    cleaned = (cleaned.replace("\r\n", r"\N").replace("\r", r"\N")
               .replace("\n", r"\N"))
    # Autres caractères de contrôle C0 (tabulation -> espace).
    return "".join(" " if ch == "\t" else ch for ch in cleaned
                   if ch == "\t" or ord(ch) >= 0x20)


@dataclass(frozen=True)
class CaptionCue:
    start_ms: int
    end_ms: int
    text: str

    def __post_init__(self):
        for name, value in (("start_ms", self.start_ms),
                            ("end_ms", self.end_ms)):
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 0 <= value <= 24 * 3600 * 1000:
                raise ValueError(f"{name} hors bornes")
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms doit dépasser start_ms")
        if not isinstance(self.text, str) or not self.text.strip() \
                or len(self.text) > 200 or "\x00" in self.text:
            raise ValueError("texte de caption invalide")


@dataclass(frozen=True)
class CenterCaptionStyle:
    font_name: str = "Arial"
    font_size_ratio: float = 0.045    # fraction de la hauteur du canvas
    text_colour: str = "#FFFFFF"
    text_opacity: float = 0.95
    box_colour: str = "#000000"
    box_opacity: float = 0.45         # cartouche translucide
    bold: bool = True
    fade_ms: int = 80
    uppercase: bool = False

    def __post_init__(self):
        if not isinstance(self.font_name, str) \
                or not _FONT.match(self.font_name):
            raise ValueError("font_name invalide")
        object.__setattr__(self, "font_size_ratio", _num(
            "font_size_ratio", self.font_size_ratio, 0.015, 0.12))
        object.__setattr__(self, "text_opacity", _num(
            "text_opacity", self.text_opacity, 0.1, 1.0))
        object.__setattr__(self, "box_opacity", _num(
            "box_opacity", self.box_opacity, 0.0, 0.95))
        _ass_colour(self.text_colour, 1.0)   # valide le format
        _ass_colour(self.box_colour, 1.0)
        if isinstance(self.fade_ms, bool) \
                or not isinstance(self.fade_ms, int) \
                or not 0 <= self.fade_ms <= 1000:
            raise ValueError("fade_ms hors bornes [0, 1000]")
        for name in ("bold", "uppercase"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} doit être un booléen")


def build_center_ass(cues, width, height, style=None):
    """Document ASS complet, cues triées, chevauchements refusés."""
    _canvas(width, height)
    if style is None:
        style = CenterCaptionStyle()
    if not isinstance(style, CenterCaptionStyle):
        raise ValueError("style doit être un CenterCaptionStyle")
    cues = tuple(cues)
    if not cues or len(cues) > 10000 \
            or any(not isinstance(c, CaptionCue) for c in cues):
        raise ValueError("cues: 1..10000 CaptionCue requis")
    ordered = sorted(cues, key=lambda c: c.start_ms)
    for prev, cur in zip(ordered, ordered[1:]):
        if cur.start_ms < prev.end_ms:
            raise ValueError("captions chevauchantes")
    font_size = max(12, round(height * style.font_size_ratio))
    # BorderStyle 3 : Outline = épaisseur du cartouche autour du texte.
    box_pad = max(4, round(font_size * 0.28))
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding",
        f"Style: YourCutCenter,{style.font_name},{font_size},"
        f"{_ass_colour(style.text_colour, style.text_opacity)},"
        f"{_ass_colour(style.text_colour, style.text_opacity)},"
        f"{_ass_colour(style.box_colour, style.box_opacity)},"
        f"{_ass_colour(style.box_colour, style.box_opacity)},"
        f"{-1 if style.bold else 0},0,0,0,100,100,0,0,"
        f"3,{box_pad},0,5,{round(width * 0.08)},{round(width * 0.08)},0,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    pos = f"{{\\pos({width // 2},{height // 2})"
    if style.fade_ms:
        pos += f"\\fad({style.fade_ms},{style.fade_ms})"
    pos += "}"
    for cue in ordered:
        text = _ass_escape(cue.text.strip())
        if style.uppercase:
            text = text.upper()
        lines.append(
            f"Dialogue: 0,{_ass_time(cue.start_ms)},{_ass_time(cue.end_ms)}"
            f",YourCutCenter,,0,0,0,,{pos}{text}")
    return "\n".join(lines) + "\n"
