"""Rendu visuel des titres du bundle (section ``texts``) en ASS/libass.

Avant ce module, les titres posés par ``text.set`` (templates fermés
``title-royal-center`` etc., positions ``center``/``lower_third``/
``top``) étaient stockés et validés mais jamais rendus : perte
silencieuse au rendu. Ici ils sont incrustés par le filtre ``ass``
après le concat, ou refusés honnêtement (texte trop long pour la zone
sûre, chevauchement à la même position, titre hors timeline) —
jamais perdus en silence, jamais de style libre.

Style selon le skill ``yourcut-short-edit-pro`` (tutos texte) :
- texte d'importance au milieu seulement : centre exact (50 %/50 %),
  typographie grasse, révélation par opacité + tracking qui se
  resserre (``\\fad`` + ``\\fsp`` animé, recette AE du tuto), sortie
  symétrique en fondu ;
- translucidité prouvée : texte blanc royal à 82 % d'opacité (valeur
  recommandée par ``yourcut.music_analyze`` pour le texte centre) sur
  cartouche verre bleu royal ``#0F172A`` à 45 % (token
  ``glass_panel`` du template, dosé pour laisser voir la vidéo) ;
- aucun texte décoratif improvisé : ni police, ni couleur, ni taille
  libres — taille dérivée du template (104 px à 1080 pour un titre,
  60 px pour un lower-third), casse telle qu'écrite par l'auteur ;
- zones sûres du template portrait : ``top`` à 12 % (sous la barre
  plateforme 8 %), ``lower_third`` à 70 % (au-dessus de la bande
  description/captions plateforme qui commence à 78 %).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

__all__ = ["TitleRenderError", "TitleCue", "parse_bundle_texts",
           "build_titles_ass", "TITLE_TEMPLATES", "TITLE_POSITIONS",
           "TITLE_REVEALS"]

TITLE_TEMPLATES = frozenset({
    "title-royal-center", "title-royal-chapter",
    "lower-third-royal-glass", "lower-third-royal-pill",
    "outro-royal-cta", "outro-royal-credits"})
TITLE_POSITIONS = frozenset({"center", "lower_third", "top"})
_MAX_TEXTS = 200
# Position verticale (fraction de la hauteur) et taille template
# (px pour un petit côté de 1080) par position fermée.
_LAYOUT = {
    "center": {"y": 0.50, "font_px_1080": 104, "max_lines": 3},
    "lower_third": {"y": 0.70, "font_px_1080": 60, "max_lines": 2},
    "top": {"y": 0.12, "font_px_1080": 60, "max_lines": 2},
}
_TEXT_COLOUR, _TEXT_OPACITY = "#F8FAFC", 0.82
_BOX_COLOUR, _BOX_OPACITY = "#0F172A", 0.45
_FADE_MS = 160
_TRACKING_MS = 240
# Texte mot par mot translucide (problème P2-11, skill direction
# 34 techniques) : Range Selector AE 0 -> 100 % en 20 images avec
# lissage, sortie symétrique. Opt-in explicite par titre
# (``reveal: "word_by_word"``) : par défaut aucun texte décoratif,
# le rendu historique (fondu + tracking) est inchangé. Paramètres
# bornés, aucun style libre : ``reveal_frames`` (défaut 20),
# ``opacity`` du mot révélé (défaut 0,82), ``dim_opacity`` du mot
# pas encore révélé (défaut 0,18, translucide fantôme).
TITLE_REVEALS = frozenset({"word_by_word"})
_DEFAULT_REVEAL_FRAMES = 20
_DEFAULT_DIM_OPACITY = 0.18


class TitleRenderError(Exception):
    """Refus typé du rendu titres : ``code`` stable, message FR."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class TitleCue:
    text_id: str
    start_s: float
    end_s: float
    text: str
    position: str
    template: Optional[str] = None
    reveal: Optional[str] = None
    reveal_frames: int = _DEFAULT_REVEAL_FRAMES
    opacity: float = _TEXT_OPACITY
    dim_opacity: float = _DEFAULT_DIM_OPACITY


def _bad(message: str) -> TitleRenderError:
    return TitleRenderError("invalid_bundle", message)


def parse_bundle_texts(doc: Mapping[str, Any],
                       ticks_per_second: int) -> list[TitleCue]:
    """Section ``texts`` du bundle -> cues validées, triées.

    Toute entrée invalide refuse le rendu (plutôt qu'un titre perdu).
    """
    raw = doc.get("texts")
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > _MAX_TEXTS:
        raise _bad(f"texts : liste de {_MAX_TEXTS} titres max requise")
    cues: list[TitleCue] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise _bad("texts : chaque titre doit être un objet")
        tid = entry.get("id")
        if not isinstance(tid, str) or not tid:
            raise _bad("texts : id de titre manquant")
        start, end = entry.get("start_ticks"), entry.get("end_ticks")
        if isinstance(start, bool) or isinstance(end, bool) \
                or not isinstance(start, int) \
                or not isinstance(end, int) or not 0 <= start < end:
            raise _bad(f"Titre {tid} : 0 ≤ start_ticks < end_ticks "
                       "requis")
        text = entry.get("text")
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 500 or any(
                    ord(c) < 32 and c not in "\n\r\t" for c in text):
            raise _bad(f"Titre {tid} : texte non vide ≤ 500 requis")
        template = entry.get("template")
        if template is not None and template not in TITLE_TEMPLATES:
            raise _bad(f"Titre {tid} : template hors catalogue fermé "
                       f"{sorted(TITLE_TEMPLATES)}")
        position = entry.get("position")
        if position is None:
            position = ("lower_third"
                        if template and template.startswith("lower-third")
                        else "center")
        if position not in TITLE_POSITIONS:
            raise _bad(f"Titre {tid} : position hors "
                       f"{sorted(TITLE_POSITIONS)}")
        reveal = entry.get("reveal")
        if reveal is not None and reveal not in TITLE_REVEALS:
            raise _bad(f"Titre {tid} : reveal hors "
                       f"{sorted(TITLE_REVEALS)}")
        reveal_frames = entry.get("reveal_frames",
                                  _DEFAULT_REVEAL_FRAMES)
        if isinstance(reveal_frames, bool) \
                or not isinstance(reveal_frames, int) \
                or not 1 <= reveal_frames <= 120:
            raise _bad(f"Titre {tid} : reveal_frames entier "
                       "[1, 120] requis (défaut 20 images)")
        opacity = entry.get("opacity", _TEXT_OPACITY)
        dim_opacity = entry.get("dim_opacity", _DEFAULT_DIM_OPACITY)
        for name, value in (("opacity", opacity),
                            ("dim_opacity", dim_opacity)):
            if isinstance(value, bool) \
                    or not isinstance(value, (int, float)) \
                    or not 0.05 <= value <= 1:
                raise _bad(f"Titre {tid} : {name} hors [0,05 ; 1]")
        if dim_opacity >= opacity:
            raise _bad(f"Titre {tid} : dim_opacity doit rester "
                       "sous opacity (mot fantôme translucide)")
        cues.append(TitleCue(
            text_id=tid, start_s=start / ticks_per_second,
            end_s=end / ticks_per_second, text=text.strip(),
            position=position, template=template, reveal=reveal,
            reveal_frames=reveal_frames, opacity=float(opacity),
            dim_opacity=float(dim_opacity)))
    cues.sort(key=lambda c: (c.start_s, c.end_s, c.text_id))
    # Deux titres simultanés à la même position se recouvriraient :
    # refus honnête plutôt qu'un titre illisible.
    for prev, cur in zip(cues, cues[1:]):
        if cur.position == prev.position and cur.start_s < prev.end_s:
            raise TitleRenderError(
                "render_not_supported",
                f"Titres {prev.text_id} et {cur.text_id} se "
                f"chevauchent à la position {cur.position} : décaler "
                "ou changer de position.")
    return cues


def check_titles_within(cues: Sequence[TitleCue],
                        duration_s: float) -> list[str]:
    """Titre commençant après la fin = invisible : refus. Dépassement
    de fin : avertissement (le fondu de sortie est tronqué)."""
    warnings = []
    for cue in cues:
        if cue.start_s >= duration_s:
            raise TitleRenderError(
                "render_not_supported",
                f"Titre {cue.text_id} commence à {cue.start_s:.2f}s, "
                f"après la fin de la timeline ({duration_s:.2f}s) : "
                "il serait invisible, rendu refusé.")
        if cue.end_s > duration_s:
            warnings.append(
                f"Titre {cue.text_id} dépasse la fin de la timeline "
                f"({cue.end_s:.2f}s > {duration_s:.2f}s) : fondu de "
                "sortie tronqué.")
    return warnings


def _ass_colour(hex_rgb: str, opacity: float) -> str:
    alpha = round((1 - opacity) * 255)
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ass_time(seconds: float) -> str:
    total_cs = round(seconds * 100)
    h, rem = divmod(total_cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    # Neutralise les overrides ASS : le texte auteur ne peut ni
    # injecter de style libre ni casser la ligne Dialogue.
    cleaned = text.replace("\\", "").replace("{", "(").replace("}", ")")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _wrap(cue: TitleCue, width: int, font_size: int) -> list[str]:
    """Retour à la ligne par mots dans la zone sûre (84 % de la
    largeur) ; trop de lignes = refus, pas de débordement décoratif."""
    max_chars = max(4, int(0.84 * width / (0.55 * font_size)))
    lines: list[str] = []
    for paragraph in cue.text.split("\n"):
        current = ""
        for word in _ass_escape(paragraph).split(" "):
            if not word:
                continue
            if len(word) > max_chars:
                raise TitleRenderError(
                    "render_not_supported",
                    f"Titre {cue.text_id} : mot de {len(word)} "
                    f"caractères trop large pour la zone sûre "
                    f"({max_chars} max à cette taille) : raccourcir.")
            candidate = f"{current} {word}".strip()
            if len(candidate) <= max_chars:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
    limit = _LAYOUT[cue.position]["max_lines"]
    if not lines or len(lines) > limit:
        raise TitleRenderError(
            "render_not_supported",
            f"Titre {cue.text_id} : {len(lines)} lignes à la "
            f"position {cue.position} (max {limit} dans la zone "
            "sûre) : raccourcir le texte, aucun débordement rendu.")
    return lines


def _word_by_word_text(cue: TitleCue, wrapped: list[str],
                       fps: float) -> tuple[str, int]:
    """Sélecteur 0 -> 100 % en ``reveal_frames`` images, mot par mot.

    Équivalent ASS du Range Selector AE (skill direction) : chaque
    mot passe du fantôme translucide (SecondaryColour, alpha
    ``dim_opacity``) au texte révélé (PrimaryColour, alpha
    ``opacity``) en fondu lissé ``\\kf``, durée proportionnelle à
    la longueur du mot, total = reveal_frames/fps. Retourne le
    texte ASS et la durée du sélecteur en ms (sortie symétrique).
    """
    duration_ms = round((cue.end_s - cue.start_s) * 1000)
    reveal_ms = round(cue.reveal_frames / fps * 1000)
    if reveal_ms > duration_ms * 0.8:
        raise TitleRenderError(
            "render_not_supported",
            f"Titre {cue.text_id} : sélecteur mot par mot de "
            f"{cue.reveal_frames} images ({reveal_ms} ms à "
            f"{fps:g} fps) trop long pour un titre de "
            f"{duration_ms} ms : allonger le titre ou réduire "
            "reveal_frames, aucun mot coupé en silence.")
    words = [word for line in wrapped for word in line.split(" ")]
    weights = [len(word) + 1 for word in words]
    total_cs = max(len(words), round(reveal_ms / 10))
    parts: list[str] = []
    used = 0
    index = 0
    for line_no, line in enumerate(wrapped):
        if line_no:
            parts.append(r"\N")
        for word in line.split(" "):
            if index == len(words) - 1:
                cs = max(1, total_cs - used)
            else:
                cs = max(1, round(total_cs * weights[index]
                                  / sum(weights)))
                used += cs
            index += 1
            parts.append(f"{{\\kf{cs}}}{word} ")
    return "".join(parts).strip(), reveal_ms


def build_titles_ass(cues: Sequence[TitleCue], width: int,
                     height: int, fps: float = 30.0) -> str:
    """Document ASS complet des titres (un style par position).

    ``fps`` convertit ``reveal_frames`` du texte mot par mot en
    durée du sélecteur (20 images par défaut, recette du skill).
    """
    if not cues:
        raise ValueError("aucun titre à rendre")
    if width < 16 or height < 16:
        raise ValueError("canvas trop petit pour des titres")
    if not 1 <= fps <= 240:
        raise ValueError("fps hors [1, 240]")
    scale = min(width, height) / 1080
    styles = {}
    for position, layout in _LAYOUT.items():
        font_size = max(12, round(layout["font_px_1080"] * scale))
        box_pad = max(4, round(font_size * 0.30))
        styles[position] = (font_size, box_pad)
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
    ]
    for position in ("center", "lower_third", "top"):
        font_size, box_pad = styles[position]
        # BorderStyle 3 : cartouche translucide derrière le texte.
        lines.append(
            f"Style: YourCutTitle-{position},Arial,{font_size},"
            f"{_ass_colour(_TEXT_COLOUR, _TEXT_OPACITY)},"
            # SecondaryColour = mot pas encore révélé (fantôme
            # translucide du sélecteur mot par mot) ; alpha ajusté
            # par titre via \2a quand reveal est actif.
            f"{_ass_colour(_TEXT_COLOUR, _DEFAULT_DIM_OPACITY)},"
            f"{_ass_colour(_BOX_COLOUR, _BOX_OPACITY)},"
            f"{_ass_colour(_BOX_COLOUR, _BOX_OPACITY)},"
            f"-1,0,0,0,100,100,0,0,3,{box_pad},0,5,"
            f"{round(width * 0.08)},{round(width * 0.08)},0,1")
    lines += ["", "[Events]",
              "Format: Layer, Start, End, Style, Name, MarginL, "
              "MarginR, MarginV, Effect, Text"]
    for cue in cues:
        font_size, _ = styles[cue.position]
        wrapped = _wrap(cue, width, font_size)
        duration_ms = round((cue.end_s - cue.start_s) * 1000)
        x, y = width // 2, round(height * _LAYOUT[cue.position]["y"])
        if cue.reveal == "word_by_word":
            text, reveal_ms = _word_by_word_text(cue, wrapped, fps)
            # Sortie symétrique (skill : copier les keyframes
            # +20 images), bornée au quart de la durée.
            fade_out = min(reveal_ms, max(0, duration_ms // 4))
            alpha = round((1 - cue.opacity) * 255)
            dim_alpha = round((1 - cue.dim_opacity) * 255)
            override = (f"{{\\pos({x},{y})\\fad(0,{fade_out})"
                        f"\\1a&H{alpha:02X}&\\2a&H{dim_alpha:02X}&}}")
        else:
            text = r"\N".join(wrapped)
            fade = min(_FADE_MS, max(0, duration_ms // 4))
            tracking = min(_TRACKING_MS, max(0, duration_ms // 3))
            # Révélation tuto : opacité + tracking large -> resserré.
            override = f"{{\\pos({x},{y})\\fad({fade},{fade})"
            if tracking:
                spread = max(2, round(font_size * 0.08))
                override += f"\\fsp{spread}\\t(0,{tracking},\\fsp0)"
            override += "}"
        lines.append(
            f"Dialogue: 0,{_ass_time(cue.start_s)},"
            f"{_ass_time(cue.end_s)},YourCutTitle-{cue.position},,"
            f"0,0,0,,{override}{text}")
    return "\n".join(lines) + "\n"
