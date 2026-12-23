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
  description/captions plateforme qui commence à 78 %) ;
- opt-in ``reveal: "pop"`` : apparition instantanée sans fondu
  (opacité pleine dès la première image), échelle paramétrable
  (durée en images, échelle de départ, overshoot, easing) — par
  défaut le fondu historique ci-dessus est inchangé.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

__all__ = ["TitleRenderError", "TitleCue", "parse_bundle_texts",
           "build_titles_ass", "TITLE_TEMPLATES", "TITLE_POSITIONS",
           "TITLE_REVEALS", "POP_EASINGS"]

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
TITLE_REVEALS = frozenset({"word_by_word", "pop"})
_DEFAULT_REVEAL_FRAMES = 20
_DEFAULT_DIM_OPACITY = 0.18
# Titre pop sans fondu (opt-in ``reveal: "pop"``) : apparition
# instantanée à opacité pleine dès la première image (aucun
# ``\fad``, ni entrée ni sortie), seule l'échelle bouge :
# ``pop_scale`` (échelle de départ, défaut 0,6) -> pic
# ``1 ± pop_overshoot`` (défaut 0,08, signe opposé au départ) à
# 70 % de la durée -> 1,0, en ``pop_frames`` images (défaut 6),
# courbe ``pop_easing`` fermée. ``opacity`` (défaut 0,82) est
# l'opacité pleine dès la frame 0. Par défaut (sans reveal) le
# rendu historique fondu + tracking est inchangé ; aucun texte
# décoratif n'est imposé, le pop ne s'applique qu'au titre qui
# le demande explicitement.
POP_EASINGS = frozenset({"linear", "ease_in", "ease_out",
                         "ease_in_out"})
# Vague 26 : style de texte borné par titre (espacement lettres
# 0..40 px ASS Spacing, alignement horizontal fermé, couleur en
# palette fermée, contour/ombre 0..12 px, halo 0..1 = contour
# coloré + flou ASS). Sans aucun de ces champs, le style
# historique (cartouche translucide) est inchangé ; dès qu'un
# champ de style est posé, un style ASS dédié BorderStyle 1 est
# émis pour ce titre (contour/ombre/halo réels, pas de cartouche).
TEXT_ALIGNS = frozenset({"left", "center", "right"})
TEXT_COLORS = {"white": "#F8FAFC", "royal_blue": "#2563EB",
               "yellow": "#FACC15", "red": "#EF4444",
               "black": "#0F172A"}
# Vague 27 : police/taille/graisse bornées par titre (famille
# enum fermé sans/serif/mono mappée sur des familles réelles
# installées, taille 12..160 px ASS Fontsize, graisse
# normal/bold = champ Bold ASS 0/-1 ; défaut historique gras).
FONT_FAMILIES = {"sans": "DejaVu Sans", "serif": "DejaVu Serif",
                 "mono": "DejaVu Sans Mono"}
FONT_WEIGHTS = frozenset({"normal", "bold"})
# Vague 28 : espacement des lignes 0..80 px (événements ASS par
# ligne, pas d'interligne libass natif), dégradés de texte en
# enum fermé (couleur ASS par caractère interpolée entre deux
# bornes du moteur, aucune couleur libre) et reflet 0..1 (copie
# retournée \frx180 sous le titre, alpha+flou bornés).
TEXT_GRADIENTS = {
    "royal_violet": ("#2563EB", "#9333EA"),
    "sunset": ("#F97316", "#EC4899"),
    "gold": ("#FDE68A", "#D97706")}
_DEFAULT_POP_FRAMES = 6
_DEFAULT_POP_SCALE = 0.6
_DEFAULT_POP_OVERSHOOT = 0.08
_DEFAULT_POP_EASING = "ease_out"
_POP_PEAK_AT = 0.7  # fraction de la durée où l'overshoot culmine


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
    pop_frames: int = _DEFAULT_POP_FRAMES
    pop_scale: float = _DEFAULT_POP_SCALE
    pop_overshoot: float = _DEFAULT_POP_OVERSHOOT
    pop_easing: str = _DEFAULT_POP_EASING
    letter_spacing_px: int = 0
    text_align: str = "center"
    text_color: str = "white"
    stroke_width_px: int = 0
    shadow_depth_px: int = 0
    glow_strength: float = 0.0
    font_family: str = "sans"
    font_size_px: int = 0
    font_weight: str = "bold"
    line_spacing_px: int = 0
    text_gradient: str = "off"
    reflection_strength: float = 0.0

    @property
    def styled(self) -> bool:
        return bool(self.letter_spacing_px
                    or self.text_align != "center"
                    or self.text_color != "white"
                    or self.stroke_width_px
                    or self.shadow_depth_px
                    or self.glow_strength
                    or self.font_family != "sans"
                    or self.font_size_px
                    or self.font_weight != "bold"
                    or self.line_spacing_px
                    or self.text_gradient != "off"
                    or self.reflection_strength)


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
        pop_frames = entry.get("pop_frames", _DEFAULT_POP_FRAMES)
        if isinstance(pop_frames, bool) \
                or not isinstance(pop_frames, int) \
                or not 1 <= pop_frames <= 120:
            raise _bad(f"Titre {tid} : pop_frames entier "
                       "[1, 120] requis (défaut 6 images)")
        pop_scale = entry.get("pop_scale", _DEFAULT_POP_SCALE)
        if isinstance(pop_scale, bool) \
                or not isinstance(pop_scale, (int, float)) \
                or not 0.1 <= pop_scale <= 2:
            raise _bad(f"Titre {tid} : pop_scale hors [0,1 ; 2] "
                       "(échelle de départ, 1 = taille finale)")
        pop_overshoot = entry.get("pop_overshoot",
                                  _DEFAULT_POP_OVERSHOOT)
        if isinstance(pop_overshoot, bool) \
                or not isinstance(pop_overshoot, (int, float)) \
                or not 0 <= pop_overshoot <= 0.5:
            raise _bad(f"Titre {tid} : pop_overshoot hors "
                       "[0 ; 0,5] (dépassement au-delà de 1,0)")
        pop_easing = entry.get("pop_easing", _DEFAULT_POP_EASING)
        if pop_easing not in POP_EASINGS:
            raise _bad(f"Titre {tid} : pop_easing hors "
                       f"{sorted(POP_EASINGS)}")
        letter_spacing_px = entry.get("letter_spacing_px", 0)
        if isinstance(letter_spacing_px, bool) \
                or not isinstance(letter_spacing_px, int) \
                or not 0 <= letter_spacing_px <= 40:
            raise _bad(f"Titre {tid} : letter_spacing_px entier "
                       "[0, 40] requis")
        text_align = entry.get("text_align", "center")
        if text_align not in TEXT_ALIGNS:
            raise _bad(f"Titre {tid} : text_align hors "
                       f"{sorted(TEXT_ALIGNS)}")
        text_color = entry.get("text_color", "white")
        if text_color not in TEXT_COLORS:
            raise _bad(f"Titre {tid} : text_color hors palette "
                       f"fermée {sorted(TEXT_COLORS)}")
        stroke_width_px = entry.get("stroke_width_px", 0)
        shadow_depth_px = entry.get("shadow_depth_px", 0)
        for _name, _val in (("stroke_width_px", stroke_width_px),
                            ("shadow_depth_px", shadow_depth_px)):
            if isinstance(_val, bool) \
                    or not isinstance(_val, int) \
                    or not 0 <= _val <= 12:
                raise _bad(f"Titre {tid} : {_name} entier "
                           "[0, 12] requis")
        font_family = entry.get("font_family", "sans")
        if font_family not in FONT_FAMILIES:
            raise _bad(f"Titre {tid} : font_family hors "
                       f"{sorted(FONT_FAMILIES)}")
        font_size_px = entry.get("font_size_px", 0)
        if isinstance(font_size_px, bool) \
                or not isinstance(font_size_px, int) \
                or not (font_size_px == 0
                        or 12 <= font_size_px <= 160):
            raise _bad(f"Titre {tid} : font_size_px entier "
                       "[12, 160] requis")
        font_weight = entry.get("font_weight", "bold")
        if font_weight not in FONT_WEIGHTS:
            raise _bad(f"Titre {tid} : font_weight hors "
                       f"{sorted(FONT_WEIGHTS)}")
        line_spacing_px = entry.get("line_spacing_px", 0)
        if isinstance(line_spacing_px, bool) \
                or not isinstance(line_spacing_px, int) \
                or not 0 <= line_spacing_px <= 80:
            raise _bad(f"Titre {tid} : line_spacing_px entier "
                       "[0, 80] requis")
        text_gradient = entry.get("text_gradient", "off")
        if text_gradient not in ("off", *TEXT_GRADIENTS):
            raise _bad(f"Titre {tid} : text_gradient hors "
                       f"{sorted(('off', *TEXT_GRADIENTS))}")
        reflection_strength = entry.get("reflection_strength", 0.0)
        if isinstance(reflection_strength, bool) \
                or not isinstance(reflection_strength, (int, float)) \
                or not 0 <= reflection_strength <= 1:
            raise _bad(f"Titre {tid} : reflection_strength hors "
                       "[0 ; 1]")
        if reveal == "word_by_word" and (line_spacing_px
                or text_gradient != "off" or reflection_strength):
            raise _bad(f"Titre {tid} : espacement des lignes/"
                       "dégradé/reflet non combinés au sélecteur "
                       "mot par mot (refus honnête, pas de rendu "
                       "partiel silencieux)")
        glow_strength = entry.get("glow_strength", 0.0)
        if isinstance(glow_strength, bool) \
                or not isinstance(glow_strength, (int, float)) \
                or not 0 <= glow_strength <= 1:
            raise _bad(f"Titre {tid} : glow_strength hors [0 ; 1]")
        cues.append(TitleCue(
            text_id=tid, start_s=start / ticks_per_second,
            end_s=end / ticks_per_second, text=text.strip(),
            position=position, template=template, reveal=reveal,
            reveal_frames=reveal_frames, opacity=float(opacity),
            dim_opacity=float(dim_opacity), pop_frames=pop_frames,
            pop_scale=float(pop_scale),
            pop_overshoot=float(pop_overshoot),
            pop_easing=pop_easing,
            letter_spacing_px=letter_spacing_px,
            text_align=text_align, text_color=text_color,
            stroke_width_px=stroke_width_px,
            shadow_depth_px=shadow_depth_px,
            glow_strength=float(glow_strength),
            font_family=font_family, font_size_px=font_size_px,
            font_weight=font_weight,
            line_spacing_px=line_spacing_px,
            text_gradient=text_gradient,
            reflection_strength=float(reflection_strength)))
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


def _pop_eased(easing: str, p: float) -> float:
    if easing == "linear":
        return p
    if easing == "ease_in":
        return p ** 3
    if easing == "ease_in_out":
        return 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2
    return 1 - (1 - p) ** 3  # ease_out


def _pop_scale_at(cue: TitleCue, p: float) -> float:
    """Échelle à la fraction ``p`` de la durée pop.

    Départ ``pop_scale`` -> pic ``1 ± pop_overshoot`` (signe
    opposé au départ : départ petit = pic au-dessus de 1, départ
    grand = creux sous 1) à ``_POP_PEAK_AT``, puis retour à 1,0.
    L'opacité n'est jamais animée : apparition instantanée.
    """
    direction = 1.0 if cue.pop_scale <= 1 else -1.0
    peak = 1 + direction * cue.pop_overshoot
    if p <= _POP_PEAK_AT:
        e = _pop_eased(cue.pop_easing, p / _POP_PEAK_AT)
        return cue.pop_scale + (peak - cue.pop_scale) * e
    e = _pop_eased(cue.pop_easing,
                   (p - _POP_PEAK_AT) / (1 - _POP_PEAK_AT))
    return peak + (1 - peak) * e


def _pop_override(cue: TitleCue, x: int, y: int,
                  duration_ms: int, fps: float) -> str:
    """Override ASS pop : aucun ``\\fad`` (instantané), échelle
    échantillonnée en segments ``\\t`` linéaires suivant la courbe
    d'easing/overshoot (libass n'a pas d'easing nommé)."""
    pop_ms = round(cue.pop_frames / fps * 1000)
    if pop_ms > duration_ms:
        raise TitleRenderError(
            "render_not_supported",
            f"Titre {cue.text_id} : pop de {cue.pop_frames} "
            f"images ({pop_ms} ms à {fps:g} fps) plus long que "
            f"le titre ({duration_ms} ms) : allonger le titre ou "
            "réduire pop_frames, aucune échelle coupée en silence.")
    alpha = round((1 - cue.opacity) * 255)
    start_pct = round(_pop_scale_at(cue, 0.0) * 100)
    override = (f"{{\\pos({x},{y})\\1a&H{alpha:02X}&"
                f"\\fscx{start_pct}\\fscy{start_pct}")
    if pop_ms > 0 and (cue.pop_scale != 1 or cue.pop_overshoot):
        segments = max(2, min(cue.pop_frames, 16))
        # Point forcé au pic : l'overshoot exact est atteint,
        # pas seulement approché entre deux segments.
        points = sorted({i / segments
                         for i in range(1, segments + 1)}
                        | {_POP_PEAK_AT})
        prev = 0.0
        for p in points:
            pct = round(_pop_scale_at(cue, p) * 100)
            t0, t1 = round(pop_ms * prev), round(pop_ms * p)
            override += (f"\\t({t0},{t1},\\fscx{pct}\\fscy{pct})")
            prev = p
    return override + "}"


def _gradient_lines(cue: TitleCue, wrapped: list[str]) -> list[str]:
    """Dégradé de texte (vague 28) : couleur ASS par caractère,
    interpolée entre les deux bornes fermées du dégradé choisi,
    en continu sur toutes les lignes (espaces non colorés).
    Sans dégradé, lignes inchangées."""
    if cue.text_gradient == "off":
        return list(wrapped)
    start_hex, end_hex = TEXT_GRADIENTS[cue.text_gradient]
    def _rgb(hex_rgb):
        return tuple(int(hex_rgb[i:i + 2], 16) for i in (1, 3, 5))
    start, end = _rgb(start_hex), _rgb(end_hex)
    total = sum(len(line.replace(" ", "")) for line in wrapped)
    out: list[str] = []
    index = 0
    for line in wrapped:
        parts = []
        for char in line:
            if char == " ":
                parts.append(" ")
                continue
            ratio = index / max(1, total - 1)
            index += 1
            r, g, b = (round(start[i] + (end[i] - start[i]) * ratio)
                       for i in range(3))
            parts.append(f"{{\\1c&H{b:02X}{g:02X}{r:02X}&}}{char}")
        out.append("".join(parts))
    return out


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
    # Vague 26 : un style dédié par titre stylé (BorderStyle 1 :
    # contour/ombre réels ; halo = contour de la couleur du texte
    # + flou \blur dans l'override ; alignement = ancre ASS
    # 4/5/6 milieu-gauche/centre/droite).
    for cue in cues:
        if not cue.styled:
            continue
        font_size, _pad = styles[cue.position]
        if cue.font_size_px:
            font_size = cue.font_size_px
        colour = TEXT_COLORS[cue.text_color]
        outline = (max(cue.stroke_width_px,
                       round(6 * cue.glow_strength))
                   if cue.glow_strength else cue.stroke_width_px)
        outline_colour = (colour if cue.glow_strength
                          else "#000000")
        align = {"left": 4, "center": 5,
                 "right": 6}[cue.text_align]
        lines.append(
            f"Style: YourCutTitle-{cue.text_id},"
            f"{FONT_FAMILIES[cue.font_family]},{font_size},"
            f"{_ass_colour(colour, cue.opacity)},"
            f"{_ass_colour(colour, _DEFAULT_DIM_OPACITY)},"
            f"{_ass_colour(outline_colour, 0.9)},"
            f"{_ass_colour('#000000', 0.8)},"
            f"{-1 if cue.font_weight == 'bold' else 0},0,0,0,"
            f"100,100,{cue.letter_spacing_px},0,1,"
            f"{outline},{cue.shadow_depth_px},{align},"
            f"{round(width * 0.08)},{round(width * 0.08)},0,1")
    lines += ["", "[Events]",
              "Format: Layer, Start, End, Style, Name, MarginL, "
              "MarginR, MarginV, Effect, Text"]
    for cue in cues:
        font_size, _ = styles[cue.position]
        if cue.font_size_px:
            font_size = cue.font_size_px
        wrapped = _wrap(cue, width, font_size)
        duration_ms = round((cue.end_s - cue.start_s) * 1000)
        x, y = width // 2, round(height * _LAYOUT[cue.position]["y"])
        if cue.styled and cue.text_align == "left":
            x = round(width * 0.08)
        elif cue.styled and cue.text_align == "right":
            x = width - round(width * 0.08)
        style_name = (f"YourCutTitle-{cue.text_id}" if cue.styled
                      else f"YourCutTitle-{cue.position}")
        glow = (f"\\blur{round(2 + 8 * cue.glow_strength)}"
                if cue.glow_strength else "")
        if cue.reveal == "word_by_word":
            text, reveal_ms = _word_by_word_text(cue, wrapped, fps)
            # Sortie symétrique (skill : copier les keyframes
            # +20 images), bornée au quart de la durée.
            fade_out = min(reveal_ms, max(0, duration_ms // 4))
            alpha = round((1 - cue.opacity) * 255)
            dim_alpha = round((1 - cue.dim_opacity) * 255)
            override = (f"{{\\pos({x},{y})\\fad(0,{fade_out})"
                        f"\\1a&H{alpha:02X}&\\2a&H{dim_alpha:02X}&"
                        f"{glow}}}")
            lines.append(
                f"Dialogue: 0,{_ass_time(cue.start_s)},"
                f"{_ass_time(cue.end_s)},{style_name},,"
                f"0,0,0,,{override}{text}")
            continue
        # Vague 28 : dégradé par caractère, espacement des lignes
        # (événement par ligne décalé du pas + line_spacing_px),
        # reflet retourné sous le titre. Sans ces champs, un seul
        # événement historique inchangé.
        rendered = _gradient_lines(cue, wrapped)
        pitch = round(font_size * 1.25) + cue.line_spacing_px
        spaced = bool(cue.line_spacing_px and len(wrapped) > 1)
        offsets = [(i - (len(wrapped) - 1) / 2) * pitch
                   if spaced else 0.0
                   for i in range(len(wrapped))]
        refl_alpha = round(
            (1 - cue.opacity * cue.reflection_strength * 0.55)
            * 255)
        fade = min(_FADE_MS, max(0, duration_ms // 4))

        def _override(yy: float, reflection: bool = False) -> str:
            if cue.reveal == "pop":
                base = _pop_override(cue, x, round(yy),
                                     duration_ms, fps)
                extra = glow
                if reflection:
                    extra += (f"\\frx180\\1a&H{refl_alpha:02X}&"
                              "\\blur2")
                return base[:-1] + extra + "}" if extra else base
            base = f"{{\\pos({x},{round(yy)})\\fad({fade},{fade})"
            if reflection:
                return (base + f"\\frx180\\1a&H{refl_alpha:02X}&"
                        "\\blur2}")
            tracking = min(_TRACKING_MS, max(0, duration_ms // 3))
            # Révélation tuto : opacité + tracking large -> resserré.
            if tracking and not cue.letter_spacing_px:
                spread = max(2, round(font_size * 0.08))
                base += f"\\fsp{spread}\\t(0,{tracking},\\fsp0)"
            return base + glow + "}"

        def _event(yy: float, text: str,
                   reflection: bool = False) -> str:
            return (f"Dialogue: 0,{_ass_time(cue.start_s)},"
                    f"{_ass_time(cue.end_s)},{style_name},,"
                    f"0,0,0,,{_override(yy, reflection)}{text}")

        if spaced:
            for offset, line_text in zip(offsets, rendered):
                lines.append(_event(y + offset, line_text))
        else:
            lines.append(_event(y, r"\N".join(rendered)))
        if cue.reflection_strength:
            # Axe miroir juste sous la dernière ligne ; chaque
            # ligne espacée est reflétée à sa position miroir,
            # sinon le bloc entier est retourné d'un bloc.
            axis = (y + (len(wrapped) - 1) * pitch / 2
                    + font_size * 0.62)
            if spaced:
                for offset, line_text in zip(offsets, rendered):
                    lines.append(_event(2 * axis - (y + offset),
                                        line_text, reflection=True))
            else:
                lines.append(_event(2 * axis - y,
                                    r"\N".join(rendered),
                                    reflection=True))
    return "\n".join(lines) + "\n"
