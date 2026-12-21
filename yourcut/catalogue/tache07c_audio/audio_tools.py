"""Traitement audio réel via ffmpeg (processus séparé) — tâche 7c, lot P0 catalogue.

Ids matrice couverts :
- 489 Fusion de pistes : amix (normalize=0, durée = plus longue piste,
  gains par piste bornés), sortie WAV PCM 16 bits.
- 493 Spectrogramme : showspectrumpic, PNG dimensionné, sondé par ffprobe.
- 497 Balance stéréo : gains gauche/droite complémentaires (centre = 1.0/1.0,
  extrêmes = un canal à 0), distincte du panoramique par canal.
- 513 Echo : aecho (délai et décroissance bornés).
- 525 Suppression des résonances : encoches bandreject enchaînées aux
  fréquences fournies (détection automatique non revendiquée).
- 547 Export de stems : un WAV par groupe nommé (voix/musique/effets…),
  pistes du groupe fusionnées, noms assainis, aucun écrasement par défaut.

Garde-fous : pas de shell, timeouts, refus d'écrasement par défaut,
écriture dans un fichier temporaire voisin puis renommage atomique,
sortie vérifiée non vide et sondée par ffprobe avant retour.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
_TIMEOUT = 600
_STEM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _check_dst(dst: Path, overwrite: bool) -> None:
    if dst.exists() and not overwrite:
        raise FileExistsError(f"refus d'écraser sans overwrite=True : {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)


def _check_src(src: Path) -> None:
    if not src.is_file() or src.stat().st_size == 0:
        raise FileNotFoundError(f"source audio absente ou vide : {src}")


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


def _run(args: list[str], dst: Path, overwrite: bool) -> dict:
    """Exécute ffmpeg (args sans la sortie) vers un temporaire, puis renomme."""
    _check_dst(dst, overwrite)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(dst.parent), prefix=dst.stem + ".", suffix=dst.suffix)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        out = subprocess.run(
            [FFMPEG, "-v", "error", "-y", *args, str(tmp)],
            capture_output=True, text=True, timeout=_TIMEOUT, check=False,
        )
        if out.returncode != 0:
            raise RuntimeError(f"ffmpeg a échoué : {out.stderr.strip()[:400]}")
        if not tmp.exists() or tmp.stat().st_size == 0:
            raise RuntimeError(f"sortie ffmpeg vide ou absente : {tmp}")
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            tmp.unlink()
    return _summary(dst)


def _bounded(value: float, lo: float, hi: float, name: str) -> float:
    v = float(value)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} hors bornes [{lo}, {hi}] : {value!r}")
    return v


# ---------------------------------------------------------------- 489 fusion
def merge_tracks(inputs: list[str | Path], dst: str | Path,
                 gains: list[float] | None = None,
                 overwrite: bool = False) -> dict:
    """Fusionne >= 2 pistes en une (amix, sans normalisation automatique)."""
    srcs = [Path(p) for p in inputs]
    if len(srcs) < 2:
        raise ValueError("fusion : au moins 2 pistes requises")
    for s in srcs:
        _check_src(s)
    if gains is None:
        gains = [1.0] * len(srcs)
    if len(gains) != len(srcs):
        raise ValueError("fusion : un gain par piste requis")
    gains = [_bounded(g, 0.0, 4.0, "gain") for g in gains]
    args: list[str] = []
    for s in srcs:
        args += ["-i", str(s)]
    labels = "".join(f"[{i}:a]volume={g:.6g}[a{i}];" for i, g in enumerate(gains))
    mix = "".join(f"[a{i}]" for i in range(len(srcs)))
    graph = (f"{labels}{mix}amix=inputs={len(srcs)}:duration=longest:"
             f"normalize=0[out]")
    args += ["-filter_complex", graph, "-map", "[out]",
             "-c:a", "pcm_s16le"]
    return _run(args, Path(dst), overwrite)


# ----------------------------------------------------------- 493 spectrogramme
def spectrogram(src: str | Path, dst: str | Path, width: int = 1024,
                height: int = 512, overwrite: bool = False) -> dict:
    """Spectrogramme PNG d'un fichier audio (showspectrumpic)."""
    src = Path(src)
    _check_src(src)
    if not (64 <= int(width) <= 4096 and 64 <= int(height) <= 4096):
        raise ValueError("spectrogramme : dimensions hors bornes [64, 4096]")
    dst = Path(dst)
    if dst.suffix.lower() != ".png":
        raise ValueError("spectrogramme : sortie .png requise")
    args = ["-i", str(src), "-lavfi",
            f"showspectrumpic=s={int(width)}x{int(height)}:legend=disabled",
            "-frames:v", "1", "-c:v", "png"]
    return _run(args, dst, overwrite)


# ------------------------------------------------------------- 497 balance
def stereo_balance(src: str | Path, dst: str | Path, balance: float,
                   overwrite: bool = False) -> dict:
    """Balance stéréo : -1 = tout à gauche, 0 = centre (1.0/1.0), +1 = droite.

    Le canal opposé est atténué linéairement jusqu'à 0 à l'extrême ;
    ce n'est pas un panoramique (aucun signal n'est déplacé d'un canal
    vers l'autre).
    """
    src = Path(src)
    _check_src(src)
    b = _bounded(balance, -1.0, 1.0, "balance")
    gain_l = 1.0 - max(0.0, b)
    gain_r = 1.0 - max(0.0, -b)
    args = ["-i", str(src), "-af",
            f"pan=stereo|c0={gain_l:.6g}*c0|c1={gain_r:.6g}*c1",
            "-c:a", "pcm_s16le"]
    return _run(args, Path(dst), overwrite)


# ------------------------------------------------------------------ 513 écho
def echo(src: str | Path, dst: str | Path, delay_ms: float = 250.0,
         decay: float = 0.4, overwrite: bool = False) -> dict:
    """Écho simple (aecho) : délai 10–5000 ms, décroissance 0.05–0.9."""
    src = Path(src)
    _check_src(src)
    delay = _bounded(delay_ms, 10.0, 5000.0, "delay_ms")
    dec = _bounded(decay, 0.05, 0.9, "decay")
    args = ["-i", str(src), "-af",
            f"aecho=0.8:0.9:{delay:.6g}:{dec:.6g}", "-c:a", "pcm_s16le"]
    return _run(args, Path(dst), overwrite)


# ------------------------------------------------------ 525 résonances (notch)
def suppress_resonances(src: str | Path, dst: str | Path,
                        frequencies: list[float], width_octaves: float = 0.5,
                        overwrite: bool = False) -> dict:
    """Supprime des résonances aux fréquences fournies (encoches bandreject).

    La détection automatique des pics n'est pas revendiquée : l'appelant
    fournit les fréquences (mesurées, ex. via spectrogramme).
    """
    src = Path(src)
    _check_src(src)
    if not frequencies or len(frequencies) > 16:
        raise ValueError("résonances : 1 à 16 fréquences requises")
    freqs = [_bounded(f, 20.0, 20000.0, "fréquence") for f in frequencies]
    width = _bounded(width_octaves, 0.05, 2.0, "width_octaves")
    chain = ",".join(
        f"bandreject=f={f:.6g}:width_type=o:width={width:.6g}" for f in freqs)
    args = ["-i", str(src), "-af", chain, "-c:a", "pcm_s16le"]
    return _run(args, Path(dst), overwrite)


# ----------------------------------------------------------------- 547 stems
def export_stems(groups: dict[str, list[str | Path]], out_dir: str | Path,
                 overwrite: bool = False) -> dict[str, dict]:
    """Exporte un stem WAV par groupe ; les pistes d'un groupe sont fusionnées.

    Un groupe à une seule piste est converti en WAV PCM 16 bits sans
    altération de niveau. Noms de groupes strictement assainis (aucun
    séparateur de chemin). Tout est validé avant la première écriture.
    """
    if not groups:
        raise ValueError("stems : au moins un groupe requis")
    out_dir = Path(out_dir)
    plan: list[tuple[str, list[Path], Path]] = []
    for name, inputs in groups.items():
        if not _STEM_NAME.match(name):
            raise ValueError(f"stems : nom de groupe invalide : {name!r}")
        srcs = [Path(p) for p in inputs]
        if not srcs:
            raise ValueError(f"stems : groupe {name!r} sans piste")
        for s in srcs:
            _check_src(s)
        dst = out_dir / f"{name}.wav"
        if dst.exists() and not overwrite:
            raise FileExistsError(f"refus d'écraser sans overwrite=True : {dst}")
        plan.append((name, srcs, dst))
    results: dict[str, dict] = {}
    for name, srcs, dst in plan:
        if len(srcs) == 1:
            results[name] = _run(
                ["-i", str(srcs[0]), "-c:a", "pcm_s16le"], dst, overwrite)
        else:
            results[name] = merge_tracks(srcs, dst, overwrite=overwrite)
    return results
