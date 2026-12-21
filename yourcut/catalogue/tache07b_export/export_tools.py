"""Exports réels via ffmpeg (processus séparé) — tâche 7b, lot P0 catalogue.

Ids matrice couverts :
- 589 Export ASS (écriture .ass validée, échappée, atomique)
- 591 Sous-titres incrustés (filtre libass, irréversible, opt-in explicite)
- 804 Export 720p (1280x720 exact, letterbox si besoin, H.264/AAC)
- 832 Exportation MOV (ProRes 422 HQ + PCM 24 bits)
- 835 Exportation GIF (palette 2 passes en un graphe, plafonds 960px/30fps/30s)
- 884 Export avec filigrane (opt-in utilisateur uniquement, jamais imposé)

Garde-fous : pas de shell, timeouts, refus d'écrasement par défaut,
écriture dans un fichier temporaire voisin puis renommage atomique,
sortie vérifiée non vide et sondée par ffprobe avant retour.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
_TIMEOUT = 600


@dataclass(frozen=True)
class Cue:
    start: float  # secondes
    end: float
    text: str


def _check_dst(dst: Path, overwrite: bool) -> None:
    if dst.exists() and not overwrite:
        raise FileExistsError(f"refus d'écraser sans overwrite=True : {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)


def _atomic_replace(tmp: Path, dst: Path) -> None:
    if not tmp.exists() or tmp.stat().st_size == 0:
        raise RuntimeError(f"sortie ffmpeg vide ou absente : {tmp}")
    os.replace(tmp, dst)


def probe(path: str | Path) -> dict:
    """Sonde ffprobe réelle ; lève si le fichier n'est pas un média lisible."""
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe a échoué sur {path} : {out.stderr.strip()[:300]}")
    data = json.loads(out.stdout)
    if not data.get("streams"):
        raise RuntimeError(f"aucun flux média dans {path}")
    return data


def _summary(path: Path) -> dict:
    data = probe(path)
    streams = [
        {k: s.get(k) for k in ("codec_type", "codec_name", "width", "height")}
        for s in data["streams"]
    ]
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "duration": float(data.get("format", {}).get("duration") or 0),
        "streams": streams,
    }


def _run_ffmpeg(args: list[str], dst: Path, overwrite: bool,
                cwd: str | None = None) -> dict:
    """Exécute ffmpeg vers un temporaire voisin de dst, puis renomme."""
    _check_dst(dst, overwrite)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(dst.parent), prefix=dst.stem + ".", suffix=dst.suffix)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               *args, str(tmp)]
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=_TIMEOUT, cwd=cwd, check=False)
        if out.returncode != 0:
            raise RuntimeError(
                f"ffmpeg a échoué ({out.returncode}) : {out.stderr.strip()[:500]}")
        _atomic_replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return _summary(dst)


def _require_file(path: str | Path, label: str) -> Path:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"{label} introuvable : {p}")
    return p


# ---------------------------------------------------------------- 589 ASS
def _ass_time(seconds: float) -> str:
    if seconds < 0:
        raise ValueError("temps négatif interdit")
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    # Neutralise les override tags ASS ({...}) et les retours ligne.
    cleaned = text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")
    return cleaned.replace("\r\n", "\\N").replace("\n", "\\N").strip()


def export_ass(cues: list[Cue], dst: str | Path, *,
               play_res: tuple[int, int] = (1280, 720),
               font: str = "Arial", font_size: int = 48,
               overwrite: bool = False) -> dict:
    """Écrit un fichier .ass valide (styles + dialogues), de façon atomique."""
    if not cues:
        raise ValueError("aucun cue à exporter")
    lines = [
        "[Script Info]",
        "Title: YourCut export ASS",
        "ScriptType: v4.00+",
        f"PlayResX: {play_res[0]}",
        f"PlayResY: {play_res[1]}",
        "WrapStyle: 0",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font},{font_size},&H00FFFFFF,&H000000FF,"
        "&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,40,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text",
    ]
    for cue in cues:
        if cue.end <= cue.start:
            raise ValueError(f"cue invalide (end <= start) : {cue}")
        text = _ass_escape(cue.text)
        if not text:
            raise ValueError("cue au texte vide")
        lines.append(
            f"Dialogue: 0,{_ass_time(cue.start)},{_ass_time(cue.end)},"
            f"Default,,0,0,0,,{text}")
    dst = Path(dst)
    _check_dst(dst, overwrite)
    fd, tmp_name = tempfile.mkstemp(dir=str(dst.parent),
                                     prefix=dst.stem + ".", suffix=".ass")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        _atomic_replace(Path(tmp_name), dst)
    finally:
        Path(tmp_name).unlink(missing_ok=True)
    return {"path": str(dst), "bytes": dst.stat().st_size, "cues": len(cues)}


# ---------------------------------------------------------------- 804 720p
def export_720p(src: str | Path, dst: str | Path, *,
                overwrite: bool = False) -> dict:
    """1280x720 exact (mise à l'échelle + letterbox), H.264 + AAC si audio."""
    src = _require_file(src, "source")
    vf = ("scale=1280:720:force_original_aspect_ratio=decrease,"
          "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30")
    return _run_ffmpeg(
        ["-i", str(src), "-map", "0:v:0", "-map", "0:a?",
         "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart"],
        Path(dst), overwrite)


# ---------------------------------------------------------------- 832 MOV
def export_mov_prores(src: str | Path, dst: str | Path, *,
                      overwrite: bool = False) -> dict:
    """MOV ProRes 422 HQ (profil 3) + PCM 24 bits."""
    src = _require_file(src, "source")
    return _run_ffmpeg(
        ["-i", str(src), "-map", "0:v:0", "-map", "0:a?",
         "-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le",
         "-c:a", "pcm_s24le"],
        Path(dst), overwrite)


# ---------------------------------------------------------------- 835 GIF
def export_gif(src: str | Path, dst: str | Path, *,
               width: int = 480, fps: int = 15, max_seconds: float = 30.0,
               overwrite: bool = False) -> dict:
    """GIF palette optimisée, plafonds durs 960px / 30fps / 30s, boucle infinie."""
    if not 16 <= width <= 960:
        raise ValueError("largeur GIF hors plafond (16..960)")
    if not 1 <= fps <= 30:
        raise ValueError("fps GIF hors plafond (1..30)")
    if not 0 < max_seconds <= 30:
        raise ValueError("durée GIF hors plafond (0..30s)")
    src = _require_file(src, "source")
    graph = (f"fps={fps},scale={width}:-2:flags=lanczos,split[a][b];"
             "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer")
    return _run_ffmpeg(
        ["-t", str(max_seconds), "-i", str(src),
         "-filter_complex", graph, "-loop", "0", "-an"],
        Path(dst), overwrite)


# ---------------------------------------------------------------- 591 burn
def burn_subtitles(src: str | Path, ass: str | Path, dst: str | Path, *,
                   overwrite: bool = False) -> dict:
    """Incruste les sous-titres ASS dans l'image (irréversible, opt-in).

    Le fichier ASS est copié sous un nom simple dans un dossier temporaire
    et ffmpeg y est lancé : aucun échappement de chemin dans le filtre.
    """
    src = _require_file(src, "source")
    ass = _require_file(ass, "fichier ASS")
    with tempfile.TemporaryDirectory(prefix="yourcut-burn-") as tmpdir:
        (Path(tmpdir) / "subs.ass").write_bytes(ass.read_bytes())
        return _run_ffmpeg(
            ["-i", str(src), "-map", "0:v:0", "-map", "0:a?",
             "-vf", "subtitles=subs.ass",
             "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k"],
            Path(dst), overwrite, cwd=tmpdir)


# ---------------------------------------------------------------- 884 filigrane
_POSITIONS = {
    "top-left": "10:10",
    "top-right": "W-w-10:10",
    "bottom-left": "10:H-h-10",
    "bottom-right": "W-w-10:H-h-10",
    "center": "(W-w)/2:(H-h)/2",
}


def export_watermark(src: str | Path, watermark_png: str | Path,
                     dst: str | Path, *, position: str = "bottom-right",
                     opacity: float = 0.7, width: int = 160,
                     overwrite: bool = False) -> dict:
    """Filigrane image opt-in de l'utilisateur (jamais imposé par YourCut)."""
    if position not in _POSITIONS:
        raise ValueError(f"position inconnue : {position} "
                         f"(choix : {sorted(_POSITIONS)})")
    if not 0 < opacity <= 1:
        raise ValueError("opacité hors (0, 1]")
    if not 16 <= width <= 1920:
        raise ValueError("largeur filigrane hors (16..1920)")
    src = _require_file(src, "source")
    wm = _require_file(watermark_png, "filigrane PNG")
    graph = (f"[1:v]scale={width}:-1,format=rgba,"
             f"colorchannelmixer=aa={opacity}[wm];"
             f"[0:v][wm]overlay={_POSITIONS[position]}[v]")
    return _run_ffmpeg(
        ["-i", str(src), "-i", str(wm),
         "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k"],
        Path(dst), overwrite)
