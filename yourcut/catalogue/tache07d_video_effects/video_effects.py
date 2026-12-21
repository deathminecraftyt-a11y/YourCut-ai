"""Effets vidéo réels via ffmpeg (processus séparé) — tâche 7d, lot P0 catalogue.

Ids matrice couverts :
- 215 Correction de perspective : filtre `perspective` (4 coins normalisés
  fournis par l'appelant ; aucune détection automatique revendiquée).
- 221 Écran partagé : 2 à 4 sources, dispositions horizontal/vertical/grille
  2×2 (`hstack`/`vstack`/`xstack`), chaque source mise à l'échelle de sa cellule.
- 230 Adaptation au format carré : recadrage centré ou letterbox (pad) vers
  une taille carrée paire bornée.
- 249 Aberration chromatique : `rgbashift` (rouge/bleu décalés en sens opposés).
- 252 Bloom : copie floutée (`gblur`) fusionnée en mode screen (`blend`),
  intensité bornée.
- 266 VHS : décalage chroma (`chromashift`) + bruit temporel (`noise`) +
  désaturation partielle + lignes de balayage (`drawgrid`), intensité bornée.

Garde-fous : pas de shell, arguments en liste, timeouts, refus d'écrasement
par défaut, écriture temporaire voisine puis renommage atomique, sortie
sondée par ffprobe avant retour. Audio de la première source conservé s'il
existe (AAC), sinon vidéo seule.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
_TIMEOUT = 600


def _check_dst(dst: Path, overwrite: bool) -> None:
    if dst.exists() and not overwrite:
        raise FileExistsError(f"refus d'écraser sans overwrite=True : {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)


def _check_src(src: Path) -> None:
    if not src.is_file() or src.stat().st_size == 0:
        raise FileNotFoundError(f"source vidéo absente ou vide : {src}")


def _bounded(name: str, value: float, lo: float, hi: float) -> float:
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{name} doit être dans [{lo}, {hi}] : {value!r}")
    return float(value)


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


def _video_size(path: Path) -> tuple[int, int]:
    for s in probe(path)["streams"]:
        if s.get("codec_type") == "video" and s.get("width"):
            return int(s["width"]), int(s["height"])
    raise RuntimeError(f"aucun flux vidéo dans {path}")


def _summary(path: Path) -> dict:
    data = probe(path)
    streams = [
        {k: s.get(k) for k in ("codec_type", "codec_name", "width", "height",
                                "channels", "sample_rate")}
        for s in data["streams"]
    ]
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "duration": float(data.get("format", {}).get("duration") or 0),
        "streams": streams,
    }


def _run(inputs: list[Path], filter_complex: str, dst: Path, overwrite: bool) -> dict:
    """Exécute ffmpeg vers un temporaire voisin, sonde, puis renomme."""
    _check_dst(dst, overwrite)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(dst.parent), prefix=dst.stem + ".", suffix=dst.suffix)
    os.close(fd)
    tmp = Path(tmp_name)
    args = [FFMPEG, "-v", "error", "-y"]
    for src in inputs:
        args += ["-i", str(src)]
    args += [
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        str(tmp),
    ]
    try:
        out = subprocess.run(args, capture_output=True, text=True,
                             timeout=_TIMEOUT, check=False)
        if out.returncode != 0 or tmp.stat().st_size == 0:
            raise RuntimeError(
                f"ffmpeg a échoué (code {out.returncode}) : {out.stderr.strip()[:400]}")
        probe(tmp)  # sortie réellement lisible avant de la livrer
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return _summary(dst)


def perspective_correction(src, dst, corners, *, overwrite=False) -> dict:
    """215 — Redresse selon 4 coins normalisés [(x,y) haut-gauche, haut-droit,
    bas-gauche, bas-droit], chaque coordonnée dans [-0.5, 1.5]."""
    src, dst = Path(src), Path(dst)
    _check_src(src)
    pts = list(corners)
    if len(pts) != 4:
        raise ValueError("corners doit contenir exactement 4 points (x, y)")
    flat = []
    for x, y in pts:
        flat.append(_bounded("coin x", float(x), -0.5, 1.5))
        flat.append(_bounded("coin y", float(y), -0.5, 1.5))
    w, h = _video_size(src)
    px = [flat[i] * (w if i % 2 == 0 else h) for i in range(8)]
    names = ("x0", "y0", "x1", "y1", "x2", "y2", "x3", "y3")
    filt = "perspective=" + ":".join(
        f"{n}={v:.2f}" for n, v in zip(names, px)) + ":interpolation=linear:sense=destination"
    return _run([src], f"[0:v]{filt}[vout]", dst, overwrite)


def split_screen(sources, dst, *, layout="horizontal", cell=(320, 180),
                 overwrite=False) -> dict:
    """221 — Écran partagé 2 à 4 sources (grille 2×2 exige 4 sources)."""
    srcs = [Path(s) for s in sources]
    dst = Path(dst)
    if not 2 <= len(srcs) <= 4:
        raise ValueError("split_screen exige 2 à 4 sources")
    if layout not in ("horizontal", "vertical", "grid"):
        raise ValueError(f"layout inconnu : {layout!r}")
    if layout == "grid" and len(srcs) != 4:
        raise ValueError("layout grid exige exactement 4 sources")
    cw, ch = int(cell[0]), int(cell[1])
    # Cellule paire exigée : une hauteur impaire est tronquée par le
    # sous-échantillonnage chroma yuv420 avant empilement (mesuré : 45 -> 44).
    if not (16 <= cw <= 3840 and 16 <= ch <= 2160) or cw % 2 or ch % 2:
        raise ValueError(f"cellule paire bornée requise : {cell!r}")
    for s in srcs:
        _check_src(s)
    parts = [
        f"[{i}:v]scale={cw}:{ch}:force_original_aspect_ratio=increase,"
        f"crop={cw}:{ch},setsar=1[c{i}]"
        for i in range(len(srcs))
    ]
    labels = "".join(f"[c{i}]" for i in range(len(srcs)))
    if layout == "horizontal":
        stack = f"{labels}hstack=inputs={len(srcs)}[vout]"
    elif layout == "vertical":
        stack = f"{labels}vstack=inputs={len(srcs)}[vout]"
    else:
        stack = (f"{labels}xstack=inputs=4:"
                 f"layout=0_0|{cw}_0|0_{ch}|{cw}_{ch}[vout]")
    return _run(srcs, ";".join(parts + [stack]), dst, overwrite)


def square_format(src, dst, *, size=720, mode="crop", pad_color="black",
                  overwrite=False) -> dict:
    """230 — Format carré size×size : recadrage centré ou letterbox."""
    src, dst = Path(src), Path(dst)
    _check_src(src)
    size = int(size)
    if not 16 <= size <= 4320 or size % 2:
        raise ValueError(f"size pair dans [16, 4320] requis : {size}")
    if mode not in ("crop", "pad"):
        raise ValueError(f"mode inconnu : {mode!r}")
    if pad_color not in ("black", "white"):
        raise ValueError(f"pad_color non pris en charge : {pad_color!r}")
    if mode == "crop":
        filt = (f"scale={size}:{size}:force_original_aspect_ratio=increase,"
                f"crop={size}:{size}")
    else:
        filt = (f"scale={size}:{size}:force_original_aspect_ratio=decrease,"
                f"pad={size}:{size}:(ow-iw)/2:(oh-ih)/2:color={pad_color}")
    return _run([src], f"[0:v]{filt},setsar=1[vout]", dst, overwrite)


def chromatic_aberration(src, dst, *, shift_px=4, overwrite=False) -> dict:
    """249 — Décalage rouge/bleu opposés de shift_px pixels (1 à 32)."""
    src, dst = Path(src), Path(dst)
    _check_src(src)
    shift = int(shift_px)
    if not 1 <= shift <= 32:
        raise ValueError(f"shift_px doit être dans [1, 32] : {shift}")
    filt = f"rgbashift=rh={-shift}:bh={shift}:rv=0:bv=0"
    return _run([src], f"[0:v]{filt}[vout]", dst, overwrite)


def bloom(src, dst, *, strength=0.6, sigma=12.0, overwrite=False) -> dict:
    """252 — Halo lumineux : copie floutée fusionnée en screen."""
    src, dst = Path(src), Path(dst)
    _check_src(src)
    strength = _bounded("strength", float(strength), 0.05, 1.0)
    sigma = _bounded("sigma", float(sigma), 1.0, 100.0)
    filt = (f"[0:v]split[a][b];[b]gblur=sigma={sigma:.2f}[blur];"
            f"[a][blur]blend=all_mode=screen:all_opacity={strength:.3f}[vout]")
    return _run([src], filt, dst, overwrite)


def vhs(src, dst, *, intensity=0.6, overwrite=False) -> dict:
    """266 — Rendu VHS : chroma décalée, bruit temporel, désaturation,
    lignes de balayage. Intensité dans [0.05, 1]."""
    src, dst = Path(src), Path(dst)
    _check_src(src)
    intensity = _bounded("intensity", float(intensity), 0.05, 1.0)
    chroma = max(1, round(6 * intensity))
    noise = max(1, round(40 * intensity))
    saturation = 1.0 - 0.45 * intensity
    filt = (f"chromashift=cbh={chroma}:crh={-chroma},"
            f"eq=saturation={saturation:.3f},"
            f"noise=alls={noise}:allf=t,"
            f"drawgrid=w=iw:h=3:t=1:color=black@0.18")
    return _run([src], f"[0:v]{filt}[vout]", dst, overwrite)
