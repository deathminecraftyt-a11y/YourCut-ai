"""Texte / captions / templates — cœur vague 2 (agent 8/15, 2026-12-23).

Comble les manques relevés en vague 1 (agent 12) **dans la zone
texte/captions/templates**, sans toucher aux fichiers partagés
(registre gelé, scopes, serveur, CLI, ``registry_tools``) que
d'autres agents modifient en parallèle :

1. ``text_list_from_doc`` / ``text_get_from_doc`` : relecture dédiée
   de la section ``texts`` du bundle (équivalent de
   ``captions_get`` pour les titres). Purs, lecture seule, champs
   en liste blanche (aucun chemin/secret du bundle ne fuit),
   erreurs typées. **Non branchés MCP** : l'exposition
   ``yourcut.text_list`` / ``yourcut.text_get`` exige une entrée au
   registre gelé + scopes + serveur + CLI (intégrateur, voir
   ``INTEGRATION_SPECS`` ci-dessous et le rapport vague 2).
   En attendant, ``timeline_get`` expose déjà ``texts`` (lot A).
2. ``render_captions_export`` : export captions séparé du skill
   ``captions`` — fond vert ``#00FF00`` (MP4 H.264, incrustation
   After Effects) ou alpha ProRes 4444 (MOV ``yuva444p10le``),
   mots-clés jaunes optionnels. Rendu réel ffmpeg/libass, style
   fermé (centre des capitales à 71,5 %, police 3,2 % de la
   hauteur, pop 1,06), aucune réécriture du texte/timing des cues.
3. ``render_template_animation`` : animation des 6 templates du
   catalogue fermé (avant : PNG statique état final seulement,
   animation déclarée non rendue). Ressorts ``enter``/``exit``
   (damping/stiffness/mass du template, solution analytique
   sous-amortie), ``idle`` bob, caméra zoom/pan/rotation,
   ``reduced_motion`` fondu seul (sans caméra/idle/orbes, comme
   déclaré dans chaque template). Sortie MP4 H.264 opaque, en
   parité avec le PNG statique (le fond du template est plein
   cadre ; ce n'est **pas** un overlay alpha).

Aucune de ces fonctions n'est exposée au MCP Quantum unique tant
que l'intégrateur n'a pas fait le câblage registre/scopes/serveur/
CLI + approbation écriture pour les rendus. Ne pas annoncer ces
outils comme branchés (dispatch reste 83, matrice inchangée).
"""
from __future__ import annotations

import hashlib
import math
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "TextCaptionError", "text_list_from_doc", "text_get_from_doc",
    "build_captions_ass", "render_captions_export",
    "render_template_animation", "INTEGRATION_SPECS",
    "TEMPLATE_IDS", "CAPTION_EXPORT_MODES",
]

TEMPLATE_IDS = (
    "title-royal-center", "title-royal-chapter",
    "lower-third-royal-glass", "lower-third-royal-pill",
    "outro-royal-cta", "outro-royal-credits")
_POSITIONS = frozenset({"center", "lower_third", "top"})
_REVEALS = frozenset({"word_by_word", "pop"})
_TICKS_PER_MS = 254_016_000  # 254 016 000 000 ticks/s (bundle)
_MAX_TEXTS = 200
_MAX_CUES = 2000
CAPTION_EXPORT_MODES = ("green", "alpha")


class TextCaptionError(Exception):
    """Refus typé de la zone texte/captions : ``code`` stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _invalid(message: str) -> TextCaptionError:
    return TextCaptionError("invalid_argument", message)


# ----------------------------------------------------------------------
# 1. text_list / text_get (lecture pure de la section ``texts``)
# ----------------------------------------------------------------------

_TEXT_FIELDS = ("reveal", "reveal_frames", "opacity", "dim_opacity",
                "pop_frames", "pop_scale", "pop_overshoot",
                "pop_easing")


def _normalise_text(entry: Any) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise TextCaptionError(
            "invalid_bundle", "texts : chaque titre doit être un objet")
    tid = entry.get("id")
    if not isinstance(tid, str) or not tid or len(tid) > 128:
        raise TextCaptionError(
            "invalid_bundle", "texts : id de titre manquant ou trop long")
    track = entry.get("track")
    start, end = entry.get("start_ticks"), entry.get("end_ticks")
    text = entry.get("text")
    if not isinstance(track, str) or not track:
        raise TextCaptionError(
            "invalid_bundle", f"Titre {tid} : track manquant")
    if isinstance(start, bool) or isinstance(end, bool) \
            or not isinstance(start, int) or not isinstance(end, int) \
            or not 0 <= start < end:
        raise TextCaptionError(
            "invalid_bundle",
            f"Titre {tid} : 0 ≤ start_ticks < end_ticks requis")
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        raise TextCaptionError(
            "invalid_bundle", f"Titre {tid} : texte non vide ≤ 500 requis")
    template = entry.get("template")
    if template is not None and template not in TEMPLATE_IDS:
        raise TextCaptionError(
            "invalid_bundle",
            f"Titre {tid} : template hors catalogue fermé")
    position = entry.get("position")
    if position is None:
        position = ("lower_third"
                    if template and template.startswith("lower-third")
                    else "center")
    if position not in _POSITIONS:
        raise TextCaptionError(
            "invalid_bundle", f"Titre {tid} : position hors catalogue")
    if entry.get("reveal") is not None \
            and entry["reveal"] not in _REVEALS:
        raise TextCaptionError(
            "invalid_bundle", f"Titre {tid} : reveal hors catalogue")
    out: dict[str, Any] = {
        "text_id": tid, "track_id": track,
        "start_ticks": start, "end_ticks": end,
        # ms exacts seulement si divisibles (jamais d'arrondi muet) :
        # sinon None, les ticks font foi.
        "start_ms": start // _TICKS_PER_MS
        if start % _TICKS_PER_MS == 0 else None,
        "end_ms": end // _TICKS_PER_MS
        if end % _TICKS_PER_MS == 0 else None,
        "text": text, "template_id": template, "position": position,
    }
    for key in _TEXT_FIELDS:
        if key in entry:
            value = entry[key]
            if not isinstance(value, (str, int, float)) \
                    or isinstance(value, bool):
                raise TextCaptionError(
                    "invalid_bundle", f"Titre {tid} : {key} illisible")
            out[key] = value
    return out


def _all_texts(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = doc.get("texts")
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > _MAX_TEXTS:
        raise TextCaptionError(
            "invalid_bundle",
            f"texts : liste de {_MAX_TEXTS} titres max requise")
    texts = [_normalise_text(entry) for entry in raw]
    ids = [t["text_id"] for t in texts]
    if len(set(ids)) != len(ids):
        raise TextCaptionError(
            "invalid_bundle", "texts : id de titre dupliqué")
    texts.sort(key=lambda t: (t["track_id"], t["start_ticks"],
                              t["text_id"]))
    return texts


def text_list_from_doc(doc: Mapping[str, Any], project_id: str, *,
                       track_id: Optional[str] = None,
                       template_id: Optional[str] = None,
                       position: Optional[str] = None,
                       limit: int = 50) -> dict[str, Any]:
    """Liste paginée des titres du bundle (lecture seule).

    Liste vide = ``total: 0`` honnête (contrairement à
    ``captions_get`` qui refuse sans piste : ici l'absence de titre
    est un état normal avant le premier ``text_update``).
    """
    if template_id is not None and template_id not in TEMPLATE_IDS:
        raise _invalid("template_id hors catalogue fermé")
    if position is not None and position not in _POSITIONS:
        raise _invalid("position hors catalogue fermé")
    if isinstance(limit, bool) or not isinstance(limit, int) \
            or not 1 <= limit <= 200:
        raise _invalid("limit entier [1, 200] requis")
    texts = _all_texts(doc)
    if track_id is not None:
        texts = [t for t in texts if t["track_id"] == track_id]
    if template_id is not None:
        texts = [t for t in texts if t["template_id"] == template_id]
    if position is not None:
        texts = [t for t in texts if t["position"] == position]
    return {"project_id": project_id, "texts": texts[:limit],
            "total": len(texts), "limit": limit,
            "truncated": len(texts) > limit}


def text_get_from_doc(doc: Mapping[str, Any], project_id: str,
                      text_id: str) -> dict[str, Any]:
    """Un titre par id ; absent = refus typé ``text_not_found``."""
    if not isinstance(text_id, str) or not text_id:
        raise _invalid("text_id requis")
    for text in _all_texts(doc):
        if text["text_id"] == text_id:
            return {"project_id": project_id, "text": text}
    raise TextCaptionError(
        "text_not_found",
        f"Aucun titre {text_id} dans le bundle du projet.")


# ----------------------------------------------------------------------
# 2. Export captions fond vert / alpha (skill captions)
# ----------------------------------------------------------------------

def _ass_escape(text: str) -> str:
    cleaned = text.replace("\\", "").replace("{", "(").replace("}", ")")
    return re.sub(r"\s+", " ", cleaned).strip()


def _ass_time(seconds: float) -> str:
    total_cs = round(seconds * 100)
    h, rem = divmod(total_cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _cue_span_ms(cue: Mapping[str, Any]) -> tuple[int, int]:
    if "start_ms" in cue or "end_ms" in cue:
        start, end = cue.get("start_ms"), cue.get("end_ms")
        if isinstance(start, bool) or isinstance(end, bool) \
                or not isinstance(start, int) \
                or not isinstance(end, int):
            raise _invalid("cue : start_ms/end_ms entiers requis")
        return start, end
    start_t, end_t = cue.get("start_ticks"), cue.get("end_ticks")
    if isinstance(start_t, bool) or isinstance(end_t, bool) \
            or not isinstance(start_t, int) \
            or not isinstance(end_t, int):
        raise _invalid(
            "cue : start_ms/end_ms ou start_ticks/end_ticks requis")
    if start_t % _TICKS_PER_MS or end_t % _TICKS_PER_MS:
        raise _invalid(
            "cue : ticks non convertibles en ms exacts, refus plutôt "
            "qu'arrondi muet")
    return start_t // _TICKS_PER_MS, end_t // _TICKS_PER_MS


def _normalise_cues(cues: Sequence[Mapping[str, Any]]
                    ) -> list[tuple[int, int, str]]:
    if not cues or len(cues) > _MAX_CUES:
        raise _invalid(f"cues : 1 à {_MAX_CUES} cues requises")
    out = []
    for cue in cues:
        if not isinstance(cue, Mapping):
            raise _invalid("cue : objet requis")
        start, end = _cue_span_ms(cue)
        text = cue.get("text")
        if not 0 <= start < end:
            raise _invalid("cue : 0 ≤ start < end requis")
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 200:
            raise _invalid("cue : texte non vide ≤ 200 requis")
        out.append((start, end, text.strip()))
    out.sort()
    for (_, prev_end, _), (start, _, _) in zip(out, out[1:]):
        if start < prev_end:
            raise _invalid(
                "cues chevauchantes : export séparé illisible, refus")
    return out


def build_captions_ass(cues: Sequence[Mapping[str, Any]], width: int,
                       height: int, *,
                       keywords: Sequence[str] = ()) -> str:
    """ASS captions style fermé du skill : capitales au centre à
    71,5 % de la hauteur, police 3,2 % de la hauteur, contour noir,
    pop 0,90 -> 1,06 -> 1,00, mots-clés jaunes (mot entier,
    insensible à la casse/ponctuation). Texte des cues inchangé
    (pas de majuscules imposées : l'artefact captions les porte
    déjà quand il vient de ``captions_generate``)."""
    if not 16 <= width <= 7680 or not 16 <= height <= 7680:
        raise _invalid("canvas hors [16, 7680]")
    normalised = _normalise_cues(cues)
    keys = {re.sub(r"[^\w']", "", k, flags=re.UNICODE).casefold()
            for k in keywords if isinstance(k, str) and k.strip()}
    font_size = max(18, round(height * 0.032))
    outline = max(2, round(font_size * 0.09))
    x, y = width // 2, round(height * 0.715)
    lines = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding",
        # Blanc opaque, contour noir opaque, alignement centre (5).
        f"Style: YourCutCaptions,Arial,{font_size},&H00FFFFFF,"
        f"&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,"
        f"{outline},0,5,{round(width * 0.08)},{round(width * 0.08)},0,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    for start, end, text in normalised:
        words = []
        for word in _ass_escape(text).split(" "):
            bare = re.sub(r"[^\w']", "", word,
                          flags=re.UNICODE).casefold()
            if bare and bare in keys:
                # Jaune #FFFF00 en ASS (BGR) puis retour au blanc.
                words.append(r"{\c&H0000FFFF&}" + word
                             + r"{\c&H00FFFFFF&}")
            else:
                words.append(word)
        pop_ms = min(200, max(0, (end - start) // 3))
        override = (rf"{{\pos({x},{y})\fscx90\fscy90"
                    rf"\t(0,{pop_ms * 3 // 5},\fscx106\fscy106)"
                    rf"\t({pop_ms * 3 // 5},{pop_ms},"
                    rf"\fscx100\fscy100)}}")
        lines.append(
            f"Dialogue: 0,{_ass_time(start / 1000)},"
            f"{_ass_time(end / 1000)},YourCutCaptions,,0,0,0,,"
            f"{override}{' '.join(words)}")
    return "\n".join(lines) + "\n"


def _check_out_path(out_path: Path, suffix: str) -> Path:
    out_path = Path(out_path)
    if out_path.suffix.lower() != suffix:
        raise _invalid(f"sortie {suffix} requise pour ce mode")
    if out_path.is_symlink():
        raise _invalid("sortie symlink refusée")
    if not out_path.parent.is_dir():
        raise _invalid("dossier de sortie inexistant")
    return out_path


def _run_ffmpeg(cmd: list[str], cwd: Path, produced: Path) -> None:
    from yourcut.engines._proc import ProcError, run_bounded
    if shutil.which("ffmpeg") is None:
        raise TextCaptionError(
            "engine_unavailable", "ffmpeg absent côté serveur local")
    try:
        proc = run_bounded(cmd, timeout_s=600, cwd=cwd,
                           watch_files=[(produced, 2 * 1024**3)])
    except (OSError, ProcError) as exc:
        raise TextCaptionError(
            "engine_failed", f"ffmpeg échoué : {exc}") from exc
    if proc.returncode != 0 or not produced.is_file() \
            or produced.stat().st_size == 0:
        tail = (proc.stderr or "")[-400:]
        raise TextCaptionError(
            "engine_failed", f"ffmpeg échoué : sortie vide. {tail}")


def render_captions_export(cues: Sequence[Mapping[str, Any]],
                           out_path: Path, *, mode: str = "green",
                           width: int = 1080, height: int = 1920,
                           fps: int = 30,
                           duration_ms: Optional[int] = None,
                           keywords: Sequence[str] = ()
                           ) -> dict[str, Any]:
    """Rend le clip captions séparé : ``green`` = fond #00FF00
    MP4 H.264 yuv420p ; ``alpha`` = ProRes 4444 MOV yuva444p10le
    fond transparent. Durée = fin de dernière cue (+200 ms) sauf
    ``duration_ms`` explicite ≥ fin de dernière cue."""
    if mode not in CAPTION_EXPORT_MODES:
        raise _invalid(f"mode hors {CAPTION_EXPORT_MODES}")
    if fps not in (24, 25, 30, 50, 60):
        raise _invalid("fps hors catalogue [24, 25, 30, 50, 60]")
    if width % 2 or height % 2:
        raise _invalid("canvas pair requis (H.264/ProRes)")
    normalised = _normalise_cues(cues)
    last_end = normalised[-1][1]
    total_ms = duration_ms if duration_ms is not None \
        else last_end + 200
    if isinstance(total_ms, bool) or not isinstance(total_ms, int) \
            or not last_end <= total_ms <= 3600_000:
        raise _invalid(
            "duration_ms doit couvrir la dernière cue (≤ 1 h)")
    out_path = _check_out_path(
        out_path, ".mp4" if mode == "green" else ".mov")
    ass = build_captions_ass(cues, width, height, keywords=keywords)
    with tempfile.TemporaryDirectory(prefix="yc-captions-") as tmp:
        work = Path(tmp)
        (work / "captions.ass").write_text(ass, encoding="utf-8")
        produced = work / out_path.name
        if mode == "green":
            source = (f"color=c=0x00FF00:s={width}x{height}:r={fps}:"
                      f"d={total_ms / 1000:.3f}")
            cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
                   "-protocol_whitelist", "file", "-f", "lavfi",
                   "-i", source, "-vf", "ass=captions.ass", "-an",
                   "-c:v", "libx264", "-preset", "veryfast",
                   "-crf", "16", "-pix_fmt", "yuv420p",
                   "-movflags", "+faststart", str(produced)]
        else:
            # Le filtre ass ne préserve pas l'alpha de destination
            # (prouvé : fond transparent -> alpha 0 partout, texte
            # inclus). Matte blanche (même ASS, toutes couleurs
            # blanches, contour inclus) + alphamerge : alpha réel.
            matte = re.sub(r"&H[0-9A-Fa-f]{8}", "&H00FFFFFF", ass)
            (work / "matte.ass").write_text(matte, encoding="utf-8")
            source = (f"color=c=black:s={width}x{height}:r={fps}:"
                      f"d={total_ms / 1000:.3f}")
            cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
                   "-protocol_whitelist", "file", "-f", "lavfi",
                   "-i", source, "-filter_complex",
                   "[0:v]split[a][b];[a]ass=captions.ass[rgb];"
                   "[b]ass=matte.ass,format=gray[alpha];"
                   "[rgb][alpha]alphamerge,format=yuva444p10le[v]",
                   "-map", "[v]", "-an",
                   "-c:v", "prores_ks", "-profile:v", "4",
                   "-pix_fmt", "yuva444p10le", str(produced)]
        _run_ffmpeg(cmd, work, produced)
        shutil.copyfile(produced, out_path)
    data = out_path.read_bytes()
    return {"mode": mode, "width": width, "height": height,
            "fps": fps, "duration_ms": total_ms,
            "cues": len(normalised),
            "keywords": sorted({k for k in keywords
                                if isinstance(k, str)}),
            "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "background": "#00FF00" if mode == "green" else "alpha",
            "codec": "h264" if mode == "green" else "prores_4444"}


# ----------------------------------------------------------------------
# 3. Animation des templates (ressorts du catalogue fermé)
# ----------------------------------------------------------------------

def _spring_progress(frames30: float, spring: Mapping[str, Any]
                     ) -> float:
    """Progression d'un ressort sous-amorti (peut dépasser 1 :
    overshoot réel du template), temps en images à 30 fps."""
    if frames30 <= 0:
        return 0.0
    damping = float(spring.get("damping", 12))
    stiffness = float(spring.get("stiffness", 180))
    mass = float(spring.get("mass", 1.0)) or 1.0
    omega = math.sqrt(stiffness / mass)
    zeta = damping / (2 * math.sqrt(stiffness * mass))
    t = frames30 / 30.0
    if zeta >= 1:
        return 1 - math.exp(-omega * t) * (1 + omega * t)
    wd = omega * math.sqrt(1 - zeta * zeta)
    return 1 - math.exp(-zeta * omega * t) * (
        math.cos(wd * t)
        + zeta / math.sqrt(1 - zeta * zeta) * math.sin(wd * t))


def _element_state(element: Mapping[str, Any], frame30: float,
                   total30: float, reduced_motion: bool
                   ) -> tuple[float, float, float]:
    """(opacity 0..1, translate_y_px@1080, scale) à l'image donnée."""
    animation = element.get("animation") or {}
    enter = animation.get("enter") or {}
    delay = float(enter.get("delay_frames", 0))
    start = enter.get("from") or {}
    progress = _spring_progress(frame30 - delay,
                                enter.get("spring") or {})
    opacity = float(start.get("opacity", 1.0)) + (
        1 - float(start.get("opacity", 1.0))) * progress
    translate = float(start.get("translate_y_px", 0)) * (1 - progress)
    scale = float(start.get("scale", 1.0)) + (
        1 - float(start.get("scale", 1.0))) * progress
    exit_ = animation.get("exit") or {}
    before = float(exit_.get("start_frames_before_end", 0))
    if before and frame30 > total30 - before:
        exit_progress = _spring_progress(
            frame30 - (total30 - before), exit_.get("spring") or {})
        target = exit_.get("to") or {}
        opacity += (float(target.get("opacity", 0.0)) - opacity) \
            * min(1.0, max(0.0, exit_progress))
        translate += float(target.get("translate_y_px", 0)) \
            * exit_progress
    idle = animation.get("idle") or {}
    if idle and not reduced_motion and frame30 > delay:
        period = float(idle.get("period_frames", 72)) or 72
        phase = float(idle.get("phase_frames", 0))
        translate += float(idle.get("bob_px", 0)) * math.sin(
            2 * math.pi * (frame30 + phase) / period)
    if reduced_motion:
        translate, scale = 0.0, 1.0
    return min(1.0, max(0.0, opacity)), translate, max(0.05, scale)


def _render_element_layer(element, doc, fmt, values, out_w, out_h,
                          reduced_motion):
    """Calque RGBA plein cadre d'un élément à l'état final."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    from yourcut.mcp.registry_tools import _font_path, _parse_color
    layer = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    layout = (element.get("layouts") or {}).get(fmt)
    if not layout:
        return layer
    tokens = (doc.get("theme") or {}).get("tokens") or {}
    scale = min(out_w, out_h) / 1080.0
    x, y = layout["x"] * out_w, layout["y"] * out_h
    w, h = layout["w"] * out_w, layout["h"] * out_h
    style = element.get("style") or {}
    draw = ImageDraw.Draw(layer, "RGBA")
    if element.get("kind") == "shape" \
            and element.get("role") == "background":
        top = _parse_color(style.get("fill"), tokens)
        bottom = _parse_color(style.get("gradient_to"), tokens, top)
        for row in range(out_h):
            ratio = row / max(1, out_h - 1)
            draw.line([(0, row), (out_w, row)], fill=tuple(
                round(top[i] + (bottom[i] - top[i]) * ratio)
                for i in range(3)) + (255,))
        if not reduced_motion:
            orbs = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
            orb_draw = ImageDraw.Draw(orbs)
            for idx, token in enumerate(style.get("orbs") or []):
                cx = out_w * (0.18 + 0.32 * idx)
                cy = out_h * (0.22 + 0.18 * idx)
                radius = min(out_w, out_h) * 0.28
                color = _parse_color(token, tokens)
                orb_draw.ellipse(
                    [cx - radius, cy - radius, cx + radius,
                     cy + radius], fill=(*color[:3], 70))
            layer.alpha_composite(orbs.filter(ImageFilter.GaussianBlur(
                max(8, int(style.get("orb_blur_px", 60) * scale)))))
        return layer
    if element.get("kind") == "shape":
        fill = _parse_color(style.get("fill"), tokens, (0, 0, 0, 0))
        border = _parse_color(style.get("border"), tokens, (0, 0, 0, 0))
        radius = min(int(style.get("radius_px", 0) * scale),
                     max(0, int(min(w, h) / 2) - 1))
        if radius <= 0 or min(w, h) < 8:
            draw.rectangle([x, y, x + w, y + h], fill=fill,
                           outline=border if border[3] else None)
        else:
            draw.rounded_rectangle(
                [x, y, x + w, y + h], radius=radius, fill=fill,
                outline=border if border[3] else None,
                width=max(1, int(style.get("border_width_px", 1)
                                 * scale)))
        return layer
    if element.get("kind") == "text":
        text = values.get(element.get("prop") or "",
                          element.get("fixed_text") or "")
        if not str(text).strip():
            return layer
        text = str(text)
        if style.get("uppercase"):
            text = text.upper()
        size = max(10, int(style.get("font_size_px_1080", 40) * scale))
        bold = int(style.get("font_weight", 500)) >= 600
        font_file = _font_path(bold) or _font_path(False)
        align = style.get("align", "left")
        color = _parse_color(style.get("color"), tokens,
                             (248, 250, 252, 255))
        lines: list[str] = []
        while size > 10:
            font = ImageFont.truetype(str(font_file), size)
            lines, current = [], ""
            for word in text.split():
                trial = f"{current} {word}".strip()
                if draw.textlength(trial, font=font) <= w \
                        or not current:
                    current = trial
                else:
                    lines.append(current)
                    current = word
            if current:
                lines.append(current)
            line_h = size * float(style.get("line_height", 1.2))
            if len(lines) * line_h <= h * 1.15 and all(
                    draw.textlength(line, font=font) <= w
                    for line in lines):
                break
            size = int(size * 0.9)
        font = ImageFont.truetype(str(font_file), size)
        line_h = size * float(style.get("line_height", 1.2))
        ty = y + max(0.0, (h - len(lines) * line_h) / 2)
        for line in lines:
            line_w = draw.textlength(line, font=font)
            tx = (x + (w - line_w) / 2 if align == "center"
                  else x + w - line_w if align == "right" else x)
            draw.text((tx, ty), line, font=font, fill=color)
            ty += line_h
    return layer


def render_template_animation(template_id: str,
                              texts: Sequence[Mapping[str, Any]],
                              out_path: Path, *,
                              fmt: str = "landscape_16_9",
                              width: Optional[int] = None,
                              fps: int = 30,
                              duration_frames: Optional[int] = None,
                              reduced_motion: bool = False
                              ) -> dict[str, Any]:
    """Rend l'animation complète d'un template du catalogue fermé
    en MP4 H.264 (enter/idle/exit + caméra, ou fondu seul si
    ``reduced_motion``). ``duration_frames`` est en images à
    30 fps (unité du template), borné par son min/max déclaré."""
    from PIL import Image
    from yourcut.mcp.registry_tools import (
        CanonicalToolError, _check_template_engine, _parse_color,
        _template_doc, _template_texts)
    if template_id not in TEMPLATE_IDS:
        raise _invalid("template_id hors catalogue fermé")
    if fmt not in ("landscape_16_9", "portrait_9_16", "square_1_1"):
        raise _invalid("format hors catalogue fermé")
    if fps not in (24, 25, 30, 50, 60):
        raise _invalid("fps hors catalogue [24, 25, 30, 50, 60]")
    out_path = _check_out_path(out_path, ".mp4")
    try:
        _check_template_engine()
        doc = _template_doc(template_id)
        values = _template_texts(
            doc, [{"name": t["name"], "value": t["value"]}
                  for t in texts])
    except CanonicalToolError as exc:
        raise TextCaptionError(exc.code, exc.message) from exc
    except (KeyError, TypeError) as exc:
        raise _invalid("texts : [{name, value}] requis") from exc
    canvas = (doc.get("formats") or {}).get(fmt, {}).get("canvas_px")
    if not canvas:
        raise _invalid(f"format {fmt} absent du template")
    base_w, base_h = int(canvas[0]), int(canvas[1])
    out_w = int(width or base_w)
    if not 320 <= out_w <= 3840 or out_w % 2:
        raise _invalid("width pair [320, 3840] requis")
    out_h = max(2, round(base_h * out_w / base_w))
    out_h += out_h % 2
    durations = doc.get("duration_frames_at_30fps") or {}
    total30 = int(duration_frames or durations.get("default", 105))
    if not int(durations.get("min", 1)) <= total30 \
            <= int(durations.get("max", 600)):
        raise _invalid(
            f"duration_frames hors [{durations.get('min')}, "
            f"{durations.get('max')}] déclaré par le template")
    total_frames = max(2, round(total30 * fps / 30))
    tokens = (doc.get("theme") or {}).get("tokens") or {}
    bg = _parse_color("bg", tokens, (6, 10, 20, 255))
    scale = min(out_w, out_h) / 1080.0
    layers = []
    for element in doc["elements"]:
        layout = (element.get("layouts") or {}).get(fmt)
        if not layout:
            continue
        layer = _render_element_layer(
            element, doc, fmt, values, out_w, out_h, reduced_motion)
        cx = (layout["x"] + layout["w"] / 2) * out_w
        cy = (layout["y"] + layout["h"] / 2) * out_h
        layers.append((element, layer, cx, cy))
    camera = doc.get("camera") or {}
    with tempfile.TemporaryDirectory(prefix="yc-template-") as tmp:
        work = Path(tmp)
        for frame in range(total_frames):
            frame30 = frame * 30 / fps
            image = Image.new("RGBA", (out_w, out_h), bg)
            for element, layer, cx, cy in layers:
                opacity, translate, elem_scale = _element_state(
                    element, frame30, total30, reduced_motion)
                if opacity <= 0:
                    continue
                current = layer
                if elem_scale != 1.0:
                    new_w = max(2, round(out_w * elem_scale))
                    new_h = max(2, round(out_h * elem_scale))
                    current = layer.resize((new_w, new_h),
                                           Image.LANCZOS)
                    offset = (round(cx - cx * elem_scale),
                              round(cy - cy * elem_scale
                                    + translate * scale))
                else:
                    offset = (0, round(translate * scale))
                if opacity < 1:
                    alpha = current.getchannel("A").point(
                        lambda a, o=opacity: round(a * o))
                    current = current.copy()
                    current.putalpha(alpha)
                image.alpha_composite(current, offset)
            if not reduced_motion and camera:
                progress = frame / max(1, total_frames - 1)
                zoom = float(camera.get("zoom_from", 1.0)) + (
                    float(camera.get("zoom_to", 1.0))
                    - float(camera.get("zoom_from", 1.0))) * progress
                rotation = float(
                    camera.get("rotation_deg_max", 0)) * progress
                if rotation:
                    image = image.rotate(
                        rotation, resample=Image.BICUBIC,
                        fillcolor=bg)
                if zoom != 1.0:
                    zoomed = image.resize(
                        (round(out_w * zoom), round(out_h * zoom)),
                        Image.LANCZOS)
                    pan = float(camera.get("pan_x_px", 0)) \
                        * scale * progress
                    left = round((zoomed.width - out_w) / 2 + pan)
                    top = round((zoomed.height - out_h) / 2)
                    left = min(max(0, left), zoomed.width - out_w)
                    top = min(max(0, top), zoomed.height - out_h)
                    image = zoomed.crop(
                        (left, top, left + out_w, top + out_h))
            image.convert("RGB").save(
                work / f"frame_{frame:05d}.png", format="PNG")
        produced = work / out_path.name
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
               "-protocol_whitelist", "file", "-framerate", str(fps),
               "-i", "frame_%05d.png", "-an", "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "18",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart",
               str(produced)]
        _run_ffmpeg(cmd, work, produced)
        shutil.copyfile(produced, out_path)
    data = out_path.read_bytes()
    return {"template_id": template_id, "format": fmt,
            "width": out_w, "height": out_h, "fps": fps,
            "frames": total_frames,
            "duration_frames_at_30fps": total30,
            "duration_ms": round(total_frames * 1000 / fps),
            "reduced_motion": reduced_motion,
            "animation": "fade-only" if reduced_motion
            else "spring enter/idle/exit + camera",
            "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "codec": "h264", "background": "opaque template bg"}


# ----------------------------------------------------------------------
# Specs prêtes pour l'intégrateur (NON branchées : registre gelé,
# scopes, serveur, CLI et dispatch MCP Quantum à câbler par lui ;
# les rendus sont des écritures à approbation renforcée, comme
# template_render_create / captions_generate).
# ----------------------------------------------------------------------

_ID = {"type": "string", "minLength": 1, "maxLength": 128,
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$"}
INTEGRATION_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "yourcut.text_list", "scope": "read",
     "approval": "none", "handler": "text_list_from_doc",
     "input": {"project_id": _ID, "track_id": _ID,
               "template_id": {"enum": list(TEMPLATE_IDS)},
               "position": {"enum": sorted(_POSITIONS)},
               "limit": {"type": "integer", "minimum": 1,
                         "maximum": 200, "default": 50}},
     "required": ["project_id"]},
    {"name": "yourcut.text_get", "scope": "read",
     "approval": "none", "handler": "text_get_from_doc",
     "input": {"project_id": _ID, "text_id": _ID},
     "required": ["project_id", "text_id"]},
    {"name": "yourcut.captions_export_create", "scope": "write",
     "approval": "enhanced", "handler": "render_captions_export",
     "input": {"project_id": _ID,
               "mode": {"enum": list(CAPTION_EXPORT_MODES)},
               "width": {"type": "integer", "minimum": 320,
                         "maximum": 3840},
               "height": {"type": "integer", "minimum": 320,
                          "maximum": 3840},
               "fps": {"enum": [24, 25, 30, 50, 60]},
               "keywords": {"type": "array", "maxItems": 64,
                            "items": {"type": "string",
                                      "maxLength": 64}}},
     "required": ["project_id", "mode"],
     "note_fr": "Cues lues dans la section captions du bundle "
                "(track_id à ajouter par l'intégrateur), artefact "
                "publié dans le bundle comme template_render_create."},
    {"name": "yourcut.template_animation_create", "scope": "write",
     "approval": "enhanced", "handler": "render_template_animation",
     "input": {"project_id": _ID,
               "template_id": {"enum": list(TEMPLATE_IDS)},
               "format": {"enum": ["landscape_16_9", "portrait_9_16",
                                   "square_1_1"]},
               "width": {"type": "integer", "minimum": 320,
                         "maximum": 3840},
               "fps": {"enum": [24, 25, 30, 50, 60]},
               "duration_frames": {"type": "integer", "minimum": 1,
                                   "maximum": 600},
               "reduced_motion": {"type": "boolean", "default": False},
               "texts": {"type": "array", "maxItems": 12}},
     "required": ["project_id", "template_id"],
     "note_fr": "Alternative acceptée : étendre "
                "template_render_create avec animated=true plutôt "
                "qu'un nouvel outil (décision intégrateur/registre)."},
)
