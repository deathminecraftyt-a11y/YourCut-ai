"""Détection de scènes / meilleurs segments pour montage IA (P2-9).

But (problèmes edit Gojo 2026-12-22, §9) : une IA ne doit pas sortir
de YourCut pour choisir ses mini-clips. YourCut décode localement
(ffmpeg borné, échantillonnage gris basse résolution), détecte les
cuts, puis qualifie chaque scène : durée, mouvement, freeze,
texte/UI suspect, popup de fin exclu, et propose les meilleurs
segments animés directement actionnables (source_in/out + score).

Aucune dépendance lourde : ffmpeg + numpy seulement (comme
``music_analyze``). Aucun réseau, source jamais modifiée. Les seuils
sont des heuristiques mesurées, jamais des certitudes : la sortie
porte ``conf`` et ``warn``, et chaque exclusion donne sa raison.

Règle de sécurité héritée du pack Gojo : la scène immédiatement
avant un segment UI/popup exclu est marquée ``ui_truncated_safety``
et non comptée utilisable par défaut (sa fin réelle est inconnue,
un fondu/overlay peut précéder le cut franc ; le pack gardait cette
marge). ``include_ui_truncated=True`` la réintègre, bornée par
``ui_safety_s`` avant le popup.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    import numpy as np

__all__ = ["ScenesAnalyzeError", "analyze_scenes", "analyze_frames"]

SCHEMA = "yourcut.asset_scenes/1"
MAX_DURATION_S = 600.0
SAMPLE_W = 96
#: En dessous, deux frames échantillonnées sont « gelées » (MAD gris).
FREEZE_MAD = 0.0015
#: Un segment UI/popup doit durer au moins ceci pour exclure.
UI_MIN_S = 0.8


class ScenesAnalyzeError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


try:
    import numpy as np
except ImportError:  # packaging sans numpy : erreur typée, pas de crash
    np = None  # type: ignore[assignment]


def _require_numpy() -> None:
    if np is None:
        raise ScenesAnalyzeError(
            "scenes_dependency_missing",
            "numpy absent de l'environnement : analyse scènes "
            "indisponible (installer numpy).")


def _finite(value: Any) -> bool:
    return (not isinstance(value, bool)
            and isinstance(value, (int, float)) and math.isfinite(value))


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _validate(sample_fps, threshold, min_scene_len_s, min_usable_s,
              target_segment_s, ui_safety_s, max_segments) -> int:
    checks = [
        ("sample_fps", sample_fps, 2.0, 30.0),
        ("threshold", threshold, 0.05, 0.95),
        ("min_scene_len_s", min_scene_len_s, 0.1, 10.0),
        ("min_usable_s", min_usable_s, 0.1, 30.0),
        ("target_segment_s", target_segment_s, 0.2, 30.0),
        ("ui_safety_s", ui_safety_s, 0.0, 5.0),
    ]
    for name, value, lo, hi in checks:
        if not _finite(value) or not lo <= float(value) <= hi:
            raise ScenesAnalyzeError(
                "invalid_argument", f"{name} hors bornes [{lo}, {hi}].")
    if isinstance(max_segments, bool) or not isinstance(max_segments, int):
        raise ScenesAnalyzeError("invalid_argument",
                                 "max_segments : entier requis.")
    return max(1, min(300, max_segments))


def _probe(path: Path, ffprobe: str) -> dict:
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-protocol_whitelist", "file",
             "-show_format", "-show_streams", "-of", "json", str(path)],
            capture_output=True, timeout=60, text=True)
        data = json.loads(proc.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise ScenesAnalyzeError(
            "scenes_probe_failed", f"ffprobe impossible : {exc}") from exc
    video = next((s for s in data.get("streams", [])
                  if s.get("codec_type") == "video"), None)
    if video is None:
        raise ScenesAnalyzeError("scenes_no_video",
                                 "Aucune piste vidéo décodable.")
    duration = float(data.get("format", {}).get("duration", 0) or 0)
    if duration <= 0 and video.get("duration"):
        duration = float(video["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ScenesAnalyzeError("scenes_probe_failed",
                                 "Durée source inconnue.")
    fps = None
    rate = str(video.get("avg_frame_rate", ""))
    if "/" in rate:
        num, den = rate.split("/", 1)
        if int(den):
            fps = int(num) / int(den)
    return {"duration_s": duration, "fps": fps,
            "width": int(video.get("width") or 0),
            "height": int(video.get("height") or 0)}


def _decode(path: Path, start_s: float, duration_s: float,
            sample_fps: float, height: int, ffmpeg: str):
    cmd = [ffmpeg, "-v", "error", "-nostdin",
           "-protocol_whitelist", "file"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-i", str(path), "-t", f"{duration_s:.3f}", "-an",
            "-vf", f"fps={sample_fps:g},scale={SAMPLE_W}:{height}",
            "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScenesAnalyzeError(
            "scenes_decode_failed", f"Décodage impossible : {exc}") from exc
    frame_bytes = SAMPLE_W * height
    n = len(proc.stdout) // frame_bytes
    if proc.returncode != 0 or n < 2:
        raise ScenesAnalyzeError(
            "scenes_decode_failed",
            "Aucune image décodable (fichier sans vidéo ?).")
    frames = np.frombuffer(proc.stdout[:n * frame_bytes], dtype=np.uint8)
    return frames.reshape(n, height, SAMPLE_W).astype(np.float32)


def _runs(mask, min_len: int):
    """Intervalles [a, b) d'indices True d'au moins min_len."""
    out, start = [], None
    for i, value in enumerate(mask):
        if value and start is None:
            start = i
        elif not value and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    if start is not None and len(mask) - start >= min_len:
        out.append((start, len(mask)))
    return out


def analyze_frames(frames, *, sample_fps: float = 10.0,
                   threshold: float = 0.35, min_scene_len_s: float = 0.5,
                   min_usable_s: float = 0.5, target_segment_s: float = 1.5,
                   ui_safety_s: float = 0.3,
                   include_ui_truncated: bool = False,
                   max_segments: int = 60,
                   start_offset_s: float = 0.0) -> dict[str, Any]:
    """Analyse pure sur frames grises échantillonnées (testable).

    ``frames`` : tableau (n, h, w) 0-255. Temps de sortie décalés de
    ``start_offset_s`` (fenêtre analysée dans la source).
    """
    _require_numpy()
    max_segments = _validate(sample_fps, threshold, min_scene_len_s,
                             min_usable_s, target_segment_s, ui_safety_s,
                             max_segments)
    x = np.asarray(frames, dtype=np.float32)
    if x.ndim != 3 or x.shape[0] < 2 or x.shape[1] < 8 or x.shape[2] < 8:
        raise ScenesAnalyzeError(
            "invalid_argument", "frames : tableau (n>=2, h>=8, w>=8) requis.")
    n, h, _w = x.shape
    fps = float(sample_fps)
    duration_s = n / fps

    # Différences frame à frame : globale, bandes haut/bas, centre.
    diff = np.abs(np.diff(x, axis=0)) / 255.0
    mad = diff.mean(axis=(1, 2))
    band = max(2, h // 6)
    mad_top = diff[:, :band].mean(axis=(1, 2))
    mad_bot = diff[:, -band:].mean(axis=(1, 2))
    mad_mid = diff[:, band:-band].mean(axis=(1, 2)) if h > 2 * band else mad
    # Alignées sur les frames : mad_f[i] = écart frame i-1 -> i.
    mad_f = np.concatenate([[0.0], mad])
    freeze_f = mad_f < FREEZE_MAD
    freeze_f[0] = False

    black = (x < 16).mean(axis=(1, 2))
    flat = (np.abs(x - x.mean(axis=(1, 2), keepdims=True)) < 8).mean(
        axis=(1, 2))
    grad = np.zeros_like(x)
    grad[:, :, 1:] = np.abs(np.diff(x, axis=2))
    grad[:, 1:] = np.maximum(grad[:, 1:], np.abs(np.diff(x, axis=1)))
    edge = (grad > 40).mean(axis=(1, 2))
    edge_bot = (grad[:, -band:] > 40).mean(axis=(1, 2))
    edge_top = (grad[:, :band] > 40).mean(axis=(1, 2))

    # Frame UI/popup : fond noir/plat dominant + arêtes de dialogue
    # dans une bande + image gelée. Un plan noir de film animé ou un
    # fondu ne coche pas les trois à la fois durablement.
    ui_look = (((black >= 0.5) | (flat >= 0.65))
               & (np.maximum(edge_bot, edge_top) >= 0.008))
    # Le run inclut la frame d'arrivée du popup (son MAD est le cut) ;
    # on exige le gel sur la majorité du run, pas sur chaque frame.
    ui_runs = [(a, b) for a, b in
               _runs(ui_look, max(2, round(UI_MIN_S * fps)))
               if float((mad_f[a:b] < 0.004).mean()) >= 0.7]
    excluded = [{"s": _r(start_offset_s + a / fps),
                 "e": _r(start_offset_s + b / fps),
                 "reason": "ui_popup",
                 "black": _r(float(black[a:b].mean()), 2)}
                for a, b in ui_runs]
    in_ui = np.zeros(n, dtype=bool)
    for a, b in ui_runs:
        in_ui[a:b] = True

    # Cuts : score MAD normalisé, pic local, plus fort dans la fenêtre
    # min_scene_len (jamais le premier venu d'un fondu/flash).
    score = mad * 2.2
    min_gap = max(1, round(min_scene_len_s * fps))
    candidates = [i + 1 for i, s in enumerate(score) if s > threshold]
    cuts: list[int] = []
    for cand in sorted(candidates, key=lambda c: -score[c - 1]):
        if all(abs(cand - kept) >= min_gap for kept in cuts):
            cuts.append(cand)
    cuts = sorted(c for c in cuts if 0 < c < n)
    bounds = [0, *cuts, n]

    # Texte/UI incrusté suspect : bande quasi statique et riche en
    # arêtes pendant que le centre bouge (bandeau, sous-titre figé,
    # watermark) — signalé, jamais bloquant seul.
    def _band_static(a: int, b: int) -> float:
        if b - a < 3:
            return 0.0
        seg = slice(a, max(a, b - 1))
        mid = float(mad_mid[seg].mean()) if b - 1 > a else 0.0
        if mid < 0.004:
            return 0.0
        best = 0.0
        for band_mad, band_edge in ((mad_top, edge_top),
                                    (mad_bot, edge_bot)):
            bm = float(band_mad[seg].mean()) if b - 1 > a else 0.0
            be = float(band_edge[a:b].mean())
            if be >= 0.02:
                best = max(best, min(1.0, be * 8) * max(
                    0.0, 1.0 - bm / max(mid, 1e-6)))
        return best

    scenes = []
    best_segments = []
    for idx in range(len(bounds) - 1):
        a, b = bounds[idx], bounds[idx + 1]
        dur = (b - a) / fps
        seg_mad = mad[a:max(a, b - 1)]
        motion = float(seg_mad.mean()) if len(seg_mad) else 0.0
        motion_peak = float(seg_mad.max()) if len(seg_mad) else 0.0
        freeze_ratio = float(freeze_f[a:b].mean())
        ui_ratio = float(in_ui[a:b].mean())
        text_score = _band_static(a, b)
        flags: list[str] = []
        if ui_ratio >= 0.3:
            flags.append("ui_popup")
        if freeze_ratio >= 0.6:
            flags.append("freeze")
        elif freeze_ratio >= 0.25:
            flags.append("partial_freeze")
        if motion < 0.002 and "freeze" not in flags:
            flags.append("static")
        if text_score >= 0.5:
            flags.append("text_ui_suspect")
        if dur < min_usable_s:
            flags.append("too_short")
        # Scène tronquée par un segment UI exclu qui la suit.
        ui_truncated = any(a < ua <= b + 1 for ua, _ub in ui_runs)
        if ui_truncated and ui_ratio < 0.3:
            flags.append("ui_truncated_safety")
        usable = not ({"ui_popup", "freeze", "static", "too_short"}
                      & set(flags))
        if "ui_truncated_safety" in flags and not include_ui_truncated:
            usable = False

        # Meilleur sous-segment animé : fenêtre cible (poignées 0,15 s
        # si la scène le permet) maximisant le mouvement hors freeze/UI.
        usable_end = b
        if ui_truncated:
            usable_end = max(a, min(b, round(
                (min(ua for ua, _ in ui_runs if ua >= a)
                 / fps - ui_safety_s) * fps)))
        best = None
        win = max(2, round(min(target_segment_s, dur) * fps))
        handle = round(0.15 * fps) if dur >= target_segment_s + 0.3 else 0
        lo, hi = a + handle, max(a + handle, usable_end - handle - win)
        if usable_end - a >= 2:
            quality = mad_f.copy()
            quality[freeze_f | in_ui] = 0.0
            quality[[c for c in bounds if c < n]] = 0.0  # cuts != mouvement
            csum = np.concatenate([[0.0], np.cumsum(quality)])
            starts = range(lo, hi + 1)
            best_start = max(
                starts, key=lambda s: csum[min(n, s + win)] - csum[s])
            seg_score = float(
                (csum[min(n, best_start + win)] - csum[best_start])
                / max(1, win))
            best = {"s": _r(start_offset_s + best_start / fps),
                    "e": _r(start_offset_s + (best_start + win) / fps),
                    "score": _r(min(1.0, seg_score / 0.04), 3)}
        if {"ui_popup", "freeze"} & set(flags):
            best = None  # jamais de segment proposé dans un popup/gel
        scene = {
            "i": idx,
            "s": _r(start_offset_s + a / fps),
            "e": _r(start_offset_s + b / fps),
            "d": _r(dur),
            "mot": _r(min(1.0, motion / 0.04), 3),
            "mot_peak": _r(min(1.0, motion_peak / 0.15), 3),
            "frz": _r(freeze_ratio, 2),
            "ui": _r(ui_ratio, 2),
            "txt": _r(text_score, 2),
            "use": usable,
            "flags": flags,
            "best": best,
        }
        scenes.append(scene)
        if usable and best is not None:
            best_segments.append({"scene": idx, **best,
                                  "mot": scene["mot"],
                                  "flags": [f for f in flags
                                            if f == "text_ui_suspect"]})

    best_segments.sort(key=lambda s: -s["score"])
    best_segments = best_segments[:max_segments]
    usable_count = sum(1 for s in scenes if s["use"])
    warn = []
    if excluded:
        warn.append("segment(s) UI/popup exclu(s) : ne jamais monter "
                    "ces plages (voir excluded).")
    if any("text_ui_suspect" in s["flags"] for s in scenes):
        warn.append("texte/UI incrusté suspect sur certaines scènes "
                    "(heuristique bande statique, à vérifier visuellement).")
    if usable_count == 0:
        warn.append("aucune scène utilisable aux seuils demandés.")
    return {
        "schema": SCHEMA,
        "dur_s": _r(start_offset_s + duration_s),
        "sample_fps": fps,
        "params": {"threshold": threshold,
                   "min_scene_len_s": min_scene_len_s,
                   "min_usable_s": min_usable_s,
                   "target_segment_s": target_segment_s,
                   "ui_safety_s": ui_safety_s,
                   "include_ui_truncated": include_ui_truncated},
        "counts": {"scenes": len(scenes), "usable": usable_count,
                   "excluded": len(excluded)},
        "scenes": scenes,
        "best_segments": best_segments,
        "excluded": excluded,
        "conf": 0.8 if scenes else 0.3,
        "warn": warn,
        "method": ("MAD gris échantillonné (cuts, mouvement, freeze) + "
                   "fond noir/plat et arêtes de bande (UI/popup) + "
                   "bande statique (texte/UI suspect) ; heuristiques, "
                   "source jamais modifiée"),
    }


def analyze_scenes(path: str | Path, *, start_s: float = 0.0,
                   duration_s: Optional[float] = None,
                   sample_fps: float = 10.0, threshold: float = 0.35,
                   min_scene_len_s: float = 0.5, min_usable_s: float = 0.5,
                   target_segment_s: float = 1.5, ui_safety_s: float = 0.3,
                   include_ui_truncated: bool = False,
                   max_segments: int = 60,
                   ffmpeg: str = "ffmpeg",
                   ffprobe: str = "ffprobe") -> dict[str, Any]:
    _require_numpy()
    _validate(sample_fps, threshold, min_scene_len_s, min_usable_s,
              target_segment_s, ui_safety_s, max_segments)
    if not _finite(start_s) or start_s < 0 or (
            duration_s is not None and (
                not _finite(duration_s)
                or not 0 < duration_s <= MAX_DURATION_S)):
        raise ScenesAnalyzeError("invalid_argument",
                                 "start_s/duration_s hors bornes.")
    file = Path(path)
    if not file.is_file() or file.is_symlink():
        raise ScenesAnalyzeError("scenes_not_found",
                                 "Fichier vidéo introuvable.")
    meta = _probe(file, ffprobe)
    window = min(duration_s or MAX_DURATION_S,
                 MAX_DURATION_S, meta["duration_s"] - start_s)
    if window <= 0:
        raise ScenesAnalyzeError("invalid_argument",
                                 "start_s au-delà de la durée source.")
    width, height = meta["width"], meta["height"]
    scaled_h = (max(16, round(SAMPLE_W * height / width / 2) * 2)
                if width and height else SAMPLE_W)
    scaled_h = min(scaled_h, 192)
    frames = _decode(file, start_s, window, sample_fps, scaled_h, ffmpeg)
    result = analyze_frames(
        frames, sample_fps=sample_fps, threshold=threshold,
        min_scene_len_s=min_scene_len_s, min_usable_s=min_usable_s,
        target_segment_s=target_segment_s, ui_safety_s=ui_safety_s,
        include_ui_truncated=include_ui_truncated,
        max_segments=max_segments, start_offset_s=float(start_s))
    result["src"] = {"duration_s": _r(meta["duration_s"]),
                     "fps": _r(meta["fps"], 3) if meta["fps"] else None,
                     "width": width, "height": height,
                     "start_s": _r(start_s),
                     "note": "analyse seule, source jamais modifiée"}
    return result
