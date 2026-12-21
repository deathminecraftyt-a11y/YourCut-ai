"""Contrôle qualité réel via ffmpeg/ffprobe (processus séparé) — tâche 7e.

Ids matrice couverts :
- 1152 Vérification des niveaux vidéo : `signalstats` échantillonné (fps borné),
  min/max Y/U/V mesurés contre les seuils broadcast limités (Y 16-235,
  U/V 16-240) ou pleine plage (0-255) selon la norme demandée.
- 1158 Détection des coupures audio : décodage PCM mono, RMS par fenêtre
  courte (défaut 50 ms) ; un dropout = silence intérieur (borné des deux
  côtés par du signal) d'au moins `min_ms`, ce que silencedetect 0,8 s rate.
  Les silences de début/fin ne sont pas des coupures.
- 1160 Plages de couleurs légales : % de pixels hors plage broadcast
  (`signalstats` BRNG) + `color_range`/`color_space` déclarés lus par ffprobe ;
  verdict sur le pire échantillon, pas seulement la moyenne.
- 1255 Comparaison avec un fichier de référence : diff ffprobe (durée,
  résolution, fps, codecs), volumes moyens/max, SSIM image réel (ffmpeg
  `ssim`, même taille/fps, durée bornée).
- 1256 Contrôle qualité avant export : gate bloquant sur le fichier rendu
  candidat à l'export (résolution, fps, durée, pistes audio/sous-titres
  exigées, niveaux légaux, dropouts, segments noirs, volume moyen) ;
  chaque contrôle nommé passe/échoue, le verdict global exige tout vert.
  Portée honnête : fichier rendu, pas l'état interne d'une timeline.

Garde-fous : pas de shell, arguments en liste, timeouts, échantillonnage et
durées d'analyse bornés, aucune écriture (lecture seule).
"""
from __future__ import annotations

import json
import math
import re
import struct
import subprocess
from pathlib import Path

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
_TIMEOUT = 300

# Seuils broadcast plage limitée 8 bits (BT.601/709 limited range).
LEGAL = {"Y": (16, 235), "U": (16, 240), "V": (16, 240)}


def _check_src(src: Path) -> None:
    if not src.is_file() or src.stat().st_size == 0:
        raise FileNotFoundError(f"source absente ou vide : {src}")


def _bounded(name: str, value: float, lo: float, hi: float) -> float:
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{name} doit être dans [{lo}, {hi}] : {value!r}")
    return float(value)


def probe(path: str | Path) -> dict:
    """Sonde ffprobe réelle ; lève si le fichier n'est pas un média lisible."""
    _check_src(Path(path))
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


def _stream(data: dict, kind: str) -> dict | None:
    for s in data["streams"]:
        if s.get("codec_type") == kind:
            return s
    return None


def _fps(stream: dict) -> float | None:
    raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or ""
    m = re.match(r"(\d+)/(\d+)", str(raw))
    if m and int(m.group(2)):
        return int(m.group(1)) / int(m.group(2))
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _run_ffmpeg(args: list[str]) -> str:
    out = subprocess.run([FFMPEG, "-v", "info", *args],
                         capture_output=True, text=True, timeout=_TIMEOUT,
                         check=False)
    if out.returncode != 0:
        raise RuntimeError(f"ffmpeg a échoué : {out.stderr.strip()[-300:]}")
    return out.stderr


def _signalstats(src: Path, sample_fps: float, max_seconds: float) -> list[dict]:
    """Échantillons signalstats (out=brng) parsés depuis metadata=print."""
    log = _run_ffmpeg([
        "-i", str(src), "-map", "0:v:0", "-t", str(max_seconds),
        "-vf", f"fps={sample_fps},signalstats=out=brng,metadata=print",
        "-f", "null", "-",
    ])
    frames: list[dict] = []
    current: dict = {}
    for key, value in re.findall(r"lavfi\.signalstats\.(\w+)=([\d.]+)", log):
        if key == "YMIN" and current:
            frames.append(current)
            current = {}
        current[key] = float(value)
    if current:
        frames.append(current)
    if not frames:
        raise RuntimeError(f"aucun échantillon signalstats pour {src}")
    return frames


def check_video_levels(path: str | Path, *, standard: str = "broadcast",
                       sample_fps: float = 5.0,
                       max_seconds: float = 120.0) -> dict:
    """1152 — niveaux vidéo mesurés vs seuils de la norme demandée."""
    src = Path(path)
    _check_src(src)
    if standard not in ("broadcast", "full"):
        raise ValueError(f"standard inconnu : {standard!r} (broadcast|full)")
    _bounded("sample_fps", sample_fps, 0.1, 30.0)
    _bounded("max_seconds", max_seconds, 0.1, 3600.0)
    if _stream(probe(src), "video") is None:
        raise RuntimeError(f"aucun flux vidéo dans {src}")
    frames = _signalstats(src, sample_fps, max_seconds)
    levels = {}
    for ch in "YUV":
        levels[ch] = {
            "min": min(f[f"{ch}MIN"] for f in frames),
            "max": max(f[f"{ch}MAX"] for f in frames),
        }
    limits = LEGAL if standard == "broadcast" else {c: (0, 255) for c in "YUV"}
    violations = [
        f"{ch} {levels[ch]['min']:.0f}-{levels[ch]['max']:.0f} hors "
        f"{limits[ch][0]}-{limits[ch][1]}"
        for ch in "YUV"
        if levels[ch]["min"] < limits[ch][0] or levels[ch]["max"] > limits[ch][1]
    ]
    return {
        "standard": standard,
        "frames_sampled": len(frames),
        "levels": levels,
        "limits": {c: list(limits[c]) for c in "YUV"},
        "violations": violations,
        "legal": not violations,
    }


def check_legal_color_ranges(path: str | Path, *, sample_fps: float = 5.0,
                             max_seconds: float = 120.0,
                             max_out_of_range_ratio: float = 0.001) -> dict:
    """1160 — % pixels hors plage broadcast (BRNG) + métadonnées déclarées."""
    src = Path(path)
    _check_src(src)
    _bounded("sample_fps", sample_fps, 0.1, 30.0)
    _bounded("max_seconds", max_seconds, 0.1, 3600.0)
    _bounded("max_out_of_range_ratio", max_out_of_range_ratio, 0.0, 1.0)
    video = _stream(probe(src), "video")
    if video is None:
        raise RuntimeError(f"aucun flux vidéo dans {src}")
    frames = _signalstats(src, sample_fps, max_seconds)
    brng = [f.get("BRNG", 0.0) for f in frames]
    worst = max(brng)
    return {
        "declared_color_range": video.get("color_range"),
        "declared_color_space": video.get("color_space"),
        "pix_fmt": video.get("pix_fmt"),
        "frames_sampled": len(frames),
        "out_of_range_ratio_max": worst,
        "out_of_range_ratio_mean": sum(brng) / len(brng),
        "frames_over_threshold": sum(
            1 for b in brng if b > max_out_of_range_ratio),
        "max_out_of_range_ratio": max_out_of_range_ratio,
        "legal": worst <= max_out_of_range_ratio,
    }


def detect_audio_dropouts(path: str | Path, *, window_ms: int = 50,
                          threshold_db: float = -60.0, min_ms: int = 100,
                          max_seconds: float = 600.0) -> dict:
    """1158 — coupures audio courtes : silences intérieurs au RMS par fenêtre."""
    src = Path(path)
    _check_src(src)
    if not 10 <= window_ms <= 500:
        raise ValueError(f"window_ms doit être dans [10, 500] : {window_ms}")
    if not window_ms <= min_ms <= 10000:
        raise ValueError(f"min_ms doit être dans [{window_ms}, 10000] : {min_ms}")
    _bounded("threshold_db", threshold_db, -120.0, -10.0)
    _bounded("max_seconds", max_seconds, 0.1, 1800.0)
    if _stream(probe(src), "audio") is None:
        raise RuntimeError(f"aucun flux audio dans {src}")
    rate = 16000
    out = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(src), "-map", "0:a:0",
         "-t", str(max_seconds), "-ac", "1", "-ar", str(rate),
         "-f", "s16le", "-"],
        capture_output=True, timeout=_TIMEOUT, check=False,
    )
    if out.returncode != 0 or len(out.stdout) < 2:
        raise RuntimeError(
            f"décodage audio échoué sur {src} : "
            f"{out.stderr.decode(errors='replace').strip()[:300]}")
    samples = struct.unpack(f"<{len(out.stdout) // 2}h",
                            out.stdout[: len(out.stdout) // 2 * 2])
    win = max(1, rate * window_ms // 1000)
    threshold = 32768.0 * 10 ** (threshold_db / 20.0)
    silent = []
    for i in range(0, len(samples) - win + 1, win):
        chunk = samples[i:i + win]
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        silent.append(rms < threshold)
    dropouts = []
    i = 0
    while i < len(silent):
        if not silent[i]:
            i += 1
            continue
        j = i
        while j < len(silent) and silent[j]:
            j += 1
        # Intérieur seulement : signal avant ET après (pas début/fin).
        if i > 0 and j < len(silent) and (j - i) * window_ms >= min_ms:
            dropouts.append({
                "start_s": round(i * window_ms / 1000.0, 3),
                "end_s": round(j * window_ms / 1000.0, 3),
                "duration_s": round((j - i) * window_ms / 1000.0, 3),
            })
        i = j
    return {
        "duration_analyzed_s": round(len(silent) * window_ms / 1000.0, 3),
        "window_ms": window_ms,
        "threshold_db": threshold_db,
        "dropouts": dropouts,
        "dropout_count": len(dropouts),
        "longest_dropout_s": max((d["duration_s"] for d in dropouts),
                                 default=0.0),
    }


def _volume(path: Path) -> dict | None:
    if _stream(probe(path), "audio") is None:
        return None
    log = _run_ffmpeg(["-i", str(path), "-map", "0:a:0",
                       "-af", "volumedetect", "-f", "null", "-"])
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", log)
    peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", log)
    if not mean or not peak:
        raise RuntimeError(f"volumedetect illisible pour {path}")
    return {"mean_db": float(mean.group(1)), "max_db": float(peak.group(1))}


def _summary(path: Path) -> dict:
    data = probe(path)
    video, audio = _stream(data, "video"), _stream(data, "audio")
    return {
        "duration_s": float(data["format"].get("duration") or 0.0),
        "video": None if video is None else {
            "codec": video.get("codec_name"),
            "width": video.get("width"), "height": video.get("height"),
            "fps": _fps(video),
        },
        "audio": None if audio is None else {
            "codec": audio.get("codec_name"),
            "channels": audio.get("channels"),
            "sample_rate": audio.get("sample_rate"),
        },
        "volume": _volume(path),
    }


def compare_with_reference(path: str | Path, reference: str | Path, *,
                           max_seconds: float = 60.0) -> dict:
    """1255 — comparaison fichier vs référence : probe, volumes, SSIM réel."""
    src, ref = Path(path), Path(reference)
    _check_src(src)
    _check_src(ref)
    _bounded("max_seconds", max_seconds, 0.1, 600.0)
    a, b = _summary(src), _summary(ref)
    if a["video"] is None or b["video"] is None:
        raise RuntimeError("comparaison SSIM : flux vidéo requis des deux côtés")
    w = min(a["video"]["width"], b["video"]["width"]) // 2 * 2
    h = min(a["video"]["height"], b["video"]["height"]) // 2 * 2
    log = _run_ffmpeg([
        "-i", str(src), "-i", str(ref), "-t", str(max_seconds),
        "-lavfi",
        f"[0:v]fps=10,scale={w}:{h}[a];[1:v]fps=10,scale={w}:{h}[b];[a][b]ssim",
        "-f", "null", "-",
    ])
    m = re.findall(r"SSIM .*All:([\d.]+)", log)
    if not m:
        raise RuntimeError("SSIM illisible dans la sortie ffmpeg")
    ssim = float(m[-1])
    return {
        "file": a,
        "reference": b,
        "duration_delta_s": round(a["duration_s"] - b["duration_s"], 3),
        "same_resolution": (a["video"]["width"], a["video"]["height"])
                           == (b["video"]["width"], b["video"]["height"]),
        "same_video_codec": a["video"]["codec"] == b["video"]["codec"],
        "ssim": ssim,
        "visually_identical": ssim >= 0.999,
    }


def _black_segments(src: Path, max_seconds: float) -> list[dict]:
    log = _run_ffmpeg([
        "-i", str(src), "-map", "0:v:0", "-t", str(max_seconds),
        "-vf", "blackdetect=d=0.5:pix_th=0.10", "-f", "null", "-",
    ])
    return [
        {"start_s": float(s), "end_s": float(e), "duration_s": float(d)}
        for s, e, d in re.findall(
            r"black_start:([\d.]+) black_end:([\d.]+) black_duration:([\d.]+)",
            log)
    ]


_PRESET_KEYS = {"width", "height", "fps", "max_duration_s", "require_audio",
                "require_subtitles", "max_black_ratio",
                "mean_volume_db_range", "max_seconds"}


def pre_export_gate(path: str | Path, preset: dict) -> dict:
    """1256 — gate QC bloquant avant export sur le fichier rendu candidat."""
    src = Path(path)
    _check_src(src)
    if not isinstance(preset, dict) or not preset:
        raise ValueError("preset doit être un dict non vide")
    unknown = set(preset) - _PRESET_KEYS
    if unknown:
        raise ValueError(f"clés preset inconnues : {sorted(unknown)}")
    max_seconds = _bounded("max_seconds", preset.get("max_seconds", 120.0),
                           0.1, 3600.0)
    data = probe(src)
    video = _stream(data, "video")
    if video is None:
        raise RuntimeError(f"aucun flux vidéo dans {src}")
    duration = float(data["format"].get("duration") or 0.0)
    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    if "width" in preset or "height" in preset:
        add("resolution",
            video.get("width") == preset.get("width", video.get("width"))
            and video.get("height") == preset.get("height", video.get("height")),
            f"{video.get('width')}x{video.get('height')} vs preset "
            f"{preset.get('width')}x{preset.get('height')}")
    if "fps" in preset:
        fps = _fps(video)
        add("fps", fps is not None and abs(fps - preset["fps"]) <= 0.5,
            f"{fps} vs preset {preset['fps']}")
    if "max_duration_s" in preset:
        add("duration", duration <= preset["max_duration_s"],
            f"{duration:.2f}s <= {preset['max_duration_s']}s")
    has_audio = _stream(data, "audio") is not None
    if preset.get("require_audio"):
        add("audio_present", has_audio, "piste audio exigée")
    if preset.get("require_subtitles"):
        add("subtitles_present", _stream(data, "subtitle") is not None,
            "piste sous-titres exigée")
    levels = check_video_levels(src, max_seconds=max_seconds)
    add("video_levels_legal", levels["legal"],
        "; ".join(levels["violations"]) or "niveaux dans les seuils broadcast")
    if has_audio:
        drops = detect_audio_dropouts(src, max_seconds=max_seconds)
        add("no_audio_dropouts", drops["dropout_count"] == 0,
            f"{drops['dropout_count']} coupure(s), plus longue "
            f"{drops['longest_dropout_s']}s")
    black = _black_segments(src, max_seconds)
    black_ratio = (sum(s["duration_s"] for s in black) / duration
                   if duration > 0 else 0.0)
    add("black_segments",
        black_ratio <= preset.get("max_black_ratio", 0.5),
        f"{len(black)} segment(s) noir(s), ratio {black_ratio:.2f}")
    if "mean_volume_db_range" in preset:
        lo, hi = preset["mean_volume_db_range"]
        vol = _volume(src)
        add("mean_volume",
            vol is not None and lo <= vol["mean_db"] <= hi,
            f"mean {None if vol is None else vol['mean_db']} dB dans [{lo}, {hi}]")
    return {
        "passed": all(c["passed"] for c in checks),
        "checks": checks,
        "failed": [c["name"] for c in checks if not c["passed"]],
        "duration_s": duration,
    }
