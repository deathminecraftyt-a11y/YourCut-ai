"""Agent 068 — livraison de sous-titres (590/591/592) et validation de
requêtes de génération vidéo (594-598). Pure logique stdlib, aucun shell,
aucune exécution : produit des plans typés (argv en données) à exécuter
par le moteur ffmpeg séparé après approbation. asset_id seulement.
Style par défaut : skill captions (majuscules optionnelles, capitales à
71,5 % de la hauteur, police 3,2 %, zone sûre Shorts).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
LANG_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,8})?$")


@dataclass(frozen=True)
class Cue:
    start_ms: int
    end_ms: int
    text: str

    def validate(self) -> None:
        if not isinstance(self.start_ms, int) or not isinstance(self.end_ms, int):
            raise ValueError("cue times must be int ms")
        if self.start_ms < 0 or self.end_ms <= self.start_ms:
            raise ValueError("cue end_ms must be > start_ms >= 0")
        if not self.text.strip():
            raise ValueError("cue text empty")


def validate_cues(cues: list[Cue]) -> list[Cue]:
    if not cues:
        raise ValueError("no cues")
    prev_end = -1
    for c in cues:
        c.validate()
        if c.start_ms < prev_end:
            raise ValueError("cues overlap or unsorted")
        prev_end = c.end_ms
    return cues


def _ts(ms: int, sep: str) -> str:
    h, r = divmod(ms, 3_600_000)
    m, r = divmod(r, 60_000)
    s, milli = divmod(r, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{milli:03d}"


def to_srt(cues: list[Cue]) -> str:
    validate_cues(cues)
    return "\n".join(
        f"{i}\n{_ts(c.start_ms, ',')} --> {_ts(c.end_ms, ',')}\n{c.text.strip()}\n"
        for i, c in enumerate(cues, 1))


def to_vtt(cues: list[Cue]) -> str:
    validate_cues(cues)
    return "WEBVTT\n\n" + "\n".join(
        f"{_ts(c.start_ms, '.')} --> {_ts(c.end_ms, '.')}\n{c.text.strip()}\n"
        for c in cues)


def to_ass(cues: list[Cue], width: int = 1080, height: int = 1920,
           uppercase: bool = True) -> str:
    """ASS pour incrustation (591) : ancrage bas-centre, marge verticale
    plaçant le milieu des capitales vers 71,5 % de la hauteur."""
    validate_cues(cues)
    if width <= 0 or height <= 0:
        raise ValueError("bad frame size")
    font_px = max(12, round(height * 0.032))
    margin_v = max(0, round(height * (1 - 0.715) - font_px / 2))
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, "
        "BackColour, Bold, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
        f"Style: YourCut,Arial Black,{font_px},&H00FFFFFF,&H00000000,"
        f"&H00000000,-1,3,2,2,{round(width*0.08)},{round(width*0.08)},{margin_v}\n\n"
        "[Events]\nFormat: Start, End, Style, Text\n")
    def ats(ms: int) -> str:
        h, r = divmod(ms, 3_600_000); m, r = divmod(r, 60_000)
        s, milli = divmod(r, 1000)
        return f"{h}:{m:02d}:{s:02d}.{milli // 10:02d}"
    lines = []
    for c in cues:
        text = c.text.strip().replace("\n", r"\N")
        if uppercase:
            text = text.upper()
        lines.append(f"Dialogue: {ats(c.start_ms)},{ats(c.end_ms)},YourCut,{text}")
    return head + "\n".join(lines) + "\n"


def _check_asset(asset_id: str) -> str:
    if not ASSET_ID_RE.match(asset_id or ""):
        raise ValueError("asset_id invalide (jamais un chemin)")
    return asset_id


def delivery_plan(mode: str, video_asset_id: str, cues: list[Cue],
                  language: str = "fr", container: str = "mp4") -> dict:
    """Plan typé, non exécuté. mode: embedded|burned|toggleable."""
    _check_asset(video_asset_id)
    validate_cues(cues)
    if not LANG_RE.match(language):
        raise ValueError("language invalide")
    if mode not in ("embedded", "burned", "toggleable"):
        raise ValueError("mode inconnu")
    if container not in ("mp4", "mov", "mkv", "webm"):
        raise ValueError("container inconnu")
    codec = {"mp4": "mov_text", "mov": "mov_text",
             "mkv": "srt", "webm": "webvtt"}[container]
    plan = {"mode": mode, "video_asset_id": video_asset_id,
            "language": language, "container": container,
            "cue_count": len(cues), "approval_required": True,
            "engine": "ffmpeg-separe", "executed": False}
    if mode == "embedded":  # 590 : piste intégrée au conteneur
        plan.update(subtitle_codec=codec, sidecar=None,
                    argv_template=["ffmpeg", "-i", "{video}", "-i", "{srt}",
                                   "-map", "0", "-map", "1",
                                   "-c", "copy", "-c:s", codec,
                                   "-metadata:s:s:0", f"language={language}",
                                   "{output}"])
    elif mode == "burned":  # 591 : incrustés, non désactivables
        plan.update(subtitle_codec=None, sidecar="ass",
                    warning="incrustation irreversible, re-encodage video",
                    argv_template=["ffmpeg", "-i", "{video}",
                                   "-vf", "ass={ass}", "-c:a", "copy",
                                   "{output}"])
    else:  # 592 : activables séparément = piste douce + sidecar SRT/VTT
        plan.update(subtitle_codec=codec, sidecar=["srt", "vtt"],
                    default_enabled=False,
                    argv_template=["ffmpeg", "-i", "{video}", "-i", "{srt}",
                                   "-map", "0", "-map", "1",
                                   "-c", "copy", "-c:s", codec,
                                   "-disposition:s:0", "0",
                                   "-metadata:s:s:0", f"language={language}",
                                   "{output}"])
    return plan


GEN_MODES = ("text_to_video", "image_to_video", "video_to_video",
             "complementary_sequence", "extend_video")


def validate_generation_request(mode: str, prompt: str,
                                source_asset_id: str | None = None,
                                duration_s: float = 5.0,
                                aspect: str = "9:16",
                                cost_acknowledged: bool = False) -> dict:
    """594-598 : aucun moteur local prouvé ; GPU/cloud/compte requis.
    Valide et borne la requête, exige approbation + coût reconnu."""
    if mode not in GEN_MODES:
        raise ValueError("mode de génération inconnu")
    if not prompt or not prompt.strip() or len(prompt) > 2000:
        raise ValueError("prompt vide ou trop long")
    needs_source = mode != "text_to_video"
    if needs_source:
        _check_asset(source_asset_id or "")
    elif source_asset_id is not None:
        _check_asset(source_asset_id)
    if not (1.0 <= float(duration_s) <= 30.0):
        raise ValueError("duration_s hors bornes 1-30")
    if aspect not in ("9:16", "16:9", "1:1", "4:5"):
        raise ValueError("aspect non supporté")
    if not cost_acknowledged:
        raise ValueError("cost_acknowledged requis (GPU/cloud/payant possible)")
    return {"mode": mode, "prompt": prompt.strip(),
            "source_asset_id": source_asset_id,
            "duration_s": float(duration_s), "aspect": aspect,
            "approval_required": True, "engine": "gpu_ou_cloud_externe",
            "status": "blocked_no_engine", "executed": False}
