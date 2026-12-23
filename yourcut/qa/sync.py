"""QA sync YourCut : cuts planifiés vs beats vs cuts réels du rendu.

P0-3 (edit Gojo 2026-12-22, ``PROBLEMES-YOURCUT-A-CORRIGER.md`` §3) :
la vérification cuts réels vs beats se faisait hors YourCut. Ce module
la ramène dans YourCut, sans réseau ni publication :

- :func:`qa_sync` — cuts planifiés confrontés à la grille beats
  (``music_offset_s`` = temps musique à l'instant 0 de la timeline,
  demi-beats optionnels) et, si un rendu est fourni, aux cuts réels
  détectés par ``select='gt(scene,…)'`` appariés au plus proche
  (appariement global par écart croissant, jamais un cut volé par un
  voisin). Écarts en ms et en frames, verdict ±1 frame par défaut.
- :func:`freeze_check` — ``freezedetect`` exposé directement.
- :func:`contact_sheet` — planche-contact via
  ``yourcut.mcp.previews.Previews`` (même fabrique que les aperçus
  QA), artefact en cache local seulement, aucun projet modifié.

Confinement identique à ``yourcut.qa.analyze`` : manifests imbriqués
refusés avant décodage, ``-protocol_whitelist file`` partout, runner
borné sans shell. Les détections extra (flash interne, shake) sont
rapportées, jamais masquées ni comptées comme cuts planifiés.
"""
from __future__ import annotations

import bisect
import json
import math
import os
import re
from fractions import Fraction
from pathlib import Path
from typing import Any, Optional, Sequence

from ..engines._confinement import reject_nested_manifest
from .runner import QaError, Runner

__all__ = ["QaSyncError", "qa_sync", "freeze_check", "contact_sheet",
           "match_cuts", "compare_to_beats", "detect_scene_cuts",
           "detect_audio_onsets", "measure_av_sync"]

SCHEMA = "yourcut.qa_sync/1"
MAX_CUTS = 2000
MAX_BEATS = 10000


class QaSyncError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR honnête."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise QaSyncError("invalid_argument",
                          f"{name} : nombre fini dans [{lo}, {hi}] requis.")
    return float(value)


def _times(values: Any, name: str, cap: int) -> list[float]:
    if not isinstance(values, (list, tuple)) or not values:
        raise QaSyncError("invalid_argument",
                          f"{name} : liste non vide de temps (s) requise.")
    if len(values) > cap:
        raise QaSyncError("invalid_argument",
                          f"{name} : {cap} temps maximum.")
    out = [_num(v, f"{name}[{i}]", 0, 86400)
           for i, v in enumerate(values)]
    return sorted(out)


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _stats(errors_ms: list[float], fps: float) -> dict[str, Any]:
    if not errors_ms:
        return {"count": 0, "max_abs_ms": None, "mean_abs_ms": None,
                "max_abs_frames": None, "mean_abs_frames": None}
    abs_ms = [abs(e) for e in errors_ms]
    return {
        "count": len(abs_ms),
        "max_abs_ms": _r(max(abs_ms), 1),
        "mean_abs_ms": _r(sum(abs_ms) / len(abs_ms), 1),
        "max_abs_frames": _r(max(abs_ms) / 1000.0 * fps, 3),
        "mean_abs_frames": _r(
            sum(abs_ms) / len(abs_ms) / 1000.0 * fps, 3),
    }


def compare_to_beats(planned_cuts_s: Sequence[float],
                     beats_s: Sequence[float], *, fps: float,
                     music_offset_s: float = 0.0,
                     include_half_beats: bool = False,
                     tolerance_frames: float = 1.0) -> dict[str, Any]:
    """Chaque cut planifié vs beat (ou demi-beat) le plus proche.

    ``beats_s`` sont en temps musique ; le beat tombe sur la timeline
    à ``beat - music_offset_s``. Écart signé = cut - beat timeline.
    """
    grid = [b - music_offset_s for b in beats_s]
    kinds = ["beat"] * len(grid)
    if include_half_beats and len(grid) >= 2:
        halves = [(grid[i] + grid[i + 1]) / 2
                  for i in range(len(grid) - 1)]
        merged = sorted(zip(grid + halves,
                            kinds + ["demi-beat"] * len(halves)))
        grid = [t for t, _k in merged]
        kinds = [k for _t, k in merged]
    rows, errors = [], []
    for cut in planned_cuts_s:
        pos = bisect.bisect_left(grid, cut)
        idx = min((i for i in (pos - 1, pos) if 0 <= i < len(grid)),
                  key=lambda i: abs(grid[i] - cut))
        err_ms = (cut - grid[idx]) * 1000.0
        errors.append(err_ms)
        rows.append({
            "planned_s": _r(cut, 6),
            "nearest_beat_timeline_s": _r(grid[idx], 6),
            "nearest_beat_music_s": _r(grid[idx] + music_offset_s, 6),
            "kind": kinds[idx],
            "error_ms": _r(err_ms, 1),
            "error_frames": _r(err_ms / 1000.0 * fps, 3),
            "within_tolerance": abs(err_ms) / 1000.0 * fps
            <= tolerance_frames + 1e-9,
        })
    within = sum(1 for r in rows if r["within_tolerance"])
    return {
        "rows": rows,
        "stats": _stats(errors, fps),
        "within_tolerance": within,
        "total": len(rows),
        "tolerance_frames": tolerance_frames,
        "verdict": "pass" if within == len(rows) else "warn",
    }


def match_cuts(planned_cuts_s: Sequence[float],
               detected_cuts_s: Sequence[float], *, fps: float,
               match_window_ms: float = 100.0,
               tolerance_frames: float = 1.0) -> dict[str, Any]:
    """Apparie cuts planifiés et détectés, écart global croissant.

    Toutes les paires candidates dans la fenêtre sont triées par
    écart absolu croissant puis attribuées sans réutilisation : un
    cut planifié ne vole jamais la détection d'un voisin plus proche.
    """
    window = match_window_ms / 1000.0
    candidates = sorted(
        (abs(d - p), pi, di)
        for pi, p in enumerate(planned_cuts_s)
        for di, d in enumerate(detected_cuts_s)
        if abs(d - p) <= window)
    used_p: dict[int, int] = {}
    used_d: set[int] = set()
    for _err, pi, di in candidates:
        if pi not in used_p and di not in used_d:
            used_p[pi] = di
            used_d.add(di)
    rows, errors = [], []
    for pi, planned in enumerate(planned_cuts_s):
        if pi in used_p:
            detected = detected_cuts_s[used_p[pi]]
            err_ms = (detected - planned) * 1000.0
            errors.append(err_ms)
            rows.append({
                "planned_s": _r(planned, 6),
                "detected_s": _r(detected, 6),
                "error_ms": _r(err_ms, 1),
                "error_frames": _r(err_ms / 1000.0 * fps, 3),
                "within_tolerance": abs(err_ms) / 1000.0 * fps
                <= tolerance_frames + 1e-9,
            })
        else:
            rows.append({"planned_s": _r(planned, 6),
                         "detected_s": None, "error_ms": None,
                         "error_frames": None,
                         "within_tolerance": False})
    matched = len(errors)
    within = sum(1 for r in rows if r["within_tolerance"])
    extra = [d for di, d in enumerate(detected_cuts_s)
             if di not in used_d]
    if matched < len(planned_cuts_s):
        verdict = "fail"
    elif within < matched:
        verdict = "warn"
    else:
        verdict = "pass"
    return {
        "rows": rows,
        "stats": _stats(errors, fps),
        "matched": matched,
        "within_tolerance": within,
        "total_planned": len(planned_cuts_s),
        "total_detected": len(detected_cuts_s),
        "unmatched_planned_s": [r["planned_s"] for r in rows
                                if r["detected_s"] is None],
        "extra_detected_s": [_r(d, 6) for d in extra],
        "match_window_ms": match_window_ms,
        "tolerance_frames": tolerance_frames,
        "verdict": verdict,
    }


def _checked_file(path: Any) -> Path:
    candidate = Path(str(path))
    if candidate.is_symlink() or not candidate.is_file():
        raise QaSyncError("render_not_found",
                          "Fichier rendu introuvable (ou lien "
                          "symbolique refusé).")
    try:
        reject_nested_manifest(candidate)
    except ValueError as exc:
        raise QaSyncError(
            "manifest_refused",
            "Playlist/manifest refusé : ses références imbriquées "
            "échapperaient au fichier analysé.") from exc
    return candidate


def _probe(path: Path, runner: Runner) -> dict[str, Any]:
    proc = runner.run(runner.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file",
        "-show_entries",
        "stream=codec_type,width,height,avg_frame_rate",
        "-show_entries", "format=duration", "-of", "json", str(path)])
    try:
        data = json.loads(proc.stdout.decode("utf-8", "replace"))
        video = next(s for s in data["streams"]
                     if s.get("codec_type") == "video")
        duration = float(data["format"]["duration"])
        fps_frac = Fraction(video.get("avg_frame_rate") or "0/1")
    except (ValueError, KeyError, TypeError, StopIteration,
            ZeroDivisionError) as exc:
        raise QaSyncError("render_unreadable",
                          "ffprobe n'a pas pu lire de piste vidéo "
                          "dans le rendu.") from exc
    return {"duration_s": _r(duration), "width": video.get("width"),
            "height": video.get("height"),
            "fps": float(fps_frac) if fps_frac > 0 else None}


def _crop_filter(crop_center_square: bool) -> str:
    # Zone centrale carrée réduite : méthode prouvée sur l'edit Gojo
    # v2 (letterbox + shake ne polluent pas la détection).
    return ("crop='min(iw,ih)':'min(iw,ih)',scale=180:180,"
            if crop_center_square else "scale=180:-2,")


def detect_scene_cuts(path: Any, *, scene_threshold: float = 0.15,
                      crop_center_square: bool = False,
                      runner: Optional[Runner] = None) -> list[float]:
    """Temps (s) des changements de scène du rendu, triés."""
    threshold = _num(scene_threshold, "scene_threshold", 0.01, 0.99)
    render = _checked_file(path)
    runner = runner or Runner()
    vf = (_crop_filter(crop_center_square)
          + f"select='gt(scene,{threshold})',metadata=print")
    try:
        proc = runner.run(runner.ffmpeg, [
            "-v", "info", "-nostdin", "-protocol_whitelist", "file",
            "-i", str(render), "-vf", vf, "-an", "-f", "null", "-"])
    except QaError as exc:
        raise QaSyncError("scene_detect_failed", str(exc)) from exc
    if proc.returncode != 0:
        raise QaSyncError(
            "scene_detect_failed",
            "Détection de scènes échouée : "
            + proc.stderr.decode("utf-8", "replace")[-300:])
    stderr = proc.stderr.decode("utf-8", "replace")
    times = [float(t) for t in
             re.findall(r"pts_time:\s*(-?[\d.]+)", stderr)]
    return sorted(t for t in times if t > 0)


def detect_audio_onsets(path: Any, *, runner: Optional[Runner] = None,
                        threshold_ratio: float = 0.25,
                        refractory_s: float = 0.25) -> list[float]:
    """Débuts de sons (s) : enveloppe RMS 10 ms du flux audio mono
    8 kHz décodé confiné, franchissement montant de 25 % du pic RMS
    avec période réfractaire. Aucun modèle, mesure déterministe."""
    render = _checked_file(path)
    runner = runner or Runner()
    try:
        proc = runner.run(runner.ffmpeg, [
            "-nostdin", "-protocol_whitelist", "file",
            "-i", str(render), "-vn", "-ac", "1", "-ar", "8000",
            "-f", "s16le", "-"])
    except QaError as exc:
        raise QaSyncError("audio_onset_failed", str(exc)) from exc
    if proc.returncode != 0:
        raise QaSyncError(
            "audio_onset_failed",
            "Décodage audio échoué (piste audio absente ?) : "
            + proc.stderr.decode("utf-8", "replace")[-300:])
    raw = proc.stdout
    n = len(raw) // 2
    if n < 800:
        raise QaSyncError("audio_onset_failed",
                          "Piste audio trop courte ou absente.")
    import struct as _struct
    samples = _struct.unpack(f"<{n}h", raw[:2 * n])
    win = 80  # 10 ms à 8 kHz
    rms = []
    for i in range(0, n - win + 1, win):
        seg = samples[i:i + win]
        rms.append(math.sqrt(sum(v * v for v in seg) / win) / 32768.0)
    peak = max(rms) if rms else 0.0
    if peak < 0.01:
        return []
    seuil = max(0.02, threshold_ratio * peak)
    onsets, last = [], -1e9
    for i, v in enumerate(rms):
        prev = rms[i - 1] if i else 0.0
        t = i * win / 8000.0
        if v >= seuil and prev < seuil and t - last >= refractory_s:
            onsets.append(_r(t, 6))
            last = t
    return onsets


def measure_av_sync(video_events_s: Sequence[float],
                    audio_events_s: Sequence[float], *,
                    tolerance_ms: float = 80.0,
                    match_window_ms: float = 1000.0) -> dict[str, Any]:
    """Offset A/V médian + dérive (régression linéaire des offsets)
    entre événements vidéo (cuts/flashs) et débuts de sons appariés
    au plus proche, sans réutilisation. Offset signé = audio - vidéo
    (positif : le son arrive après l'image)."""
    tol = _num(tolerance_ms, "av_tolerance_ms", 1, 2000)
    window = _num(match_window_ms, "match_window_ms", 1, 5000) / 1000.0
    candidates = sorted(
        (abs(a - v), vi, ai)
        for vi, v in enumerate(video_events_s)
        for ai, a in enumerate(audio_events_s)
        if abs(a - v) <= window)
    used_v: dict[int, int] = {}
    used_a: set[int] = set()
    for _e, vi, ai in candidates:
        if vi not in used_v and ai not in used_a:
            used_v[vi] = ai
            used_a.add(ai)
    rows = []
    for vi in sorted(used_v):
        v, a = video_events_s[vi], audio_events_s[used_v[vi]]
        rows.append({"video_s": _r(v, 6), "audio_s": _r(a, 6),
                     "offset_ms": _r((a - v) * 1000.0, 1)})
    offsets = sorted(r["offset_ms"] for r in rows)
    if not offsets:
        return {"rows": [], "matched": 0, "median_offset_ms": None,
                "drift_ms_per_min": None, "tolerance_ms": tol,
                "verdict": "fail",
                "unmatched_video_s": [_r(v, 6)
                                      for v in video_events_s],
                "extra_audio_s": [_r(a, 6) for a in audio_events_s]}
    mid = len(offsets) // 2
    median = (offsets[mid] if len(offsets) % 2
              else (offsets[mid - 1] + offsets[mid]) / 2)
    drift = None
    if len(rows) >= 2:
        xs = [r["video_s"] / 60.0 for r in rows]
        ys = [r["offset_ms"] for r in rows]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        den = sum((x - mx) ** 2 for x in xs)
        drift = (_r(sum((x - mx) * (y - my) for x, y in zip(xs, ys))
                    / den, 2) if den > 0 else 0.0)
    ecart_max = max(abs(o - median) for o in offsets)
    if abs(median) <= tol and ecart_max <= tol:
        verdict = "pass"
    elif abs(median) <= 2 * tol:
        verdict = "warn"
    else:
        verdict = "fail"
    return {"rows": rows, "matched": len(rows),
            "median_offset_ms": _r(median, 1),
            "max_deviation_from_median_ms": _r(ecart_max, 1),
            "drift_ms_per_min": drift,
            "tolerance_ms": tol, "verdict": verdict,
            "unmatched_video_s": [_r(v, 6) for vi, v
                                  in enumerate(video_events_s)
                                  if vi not in used_v],
            "extra_audio_s": [_r(a, 6) for ai, a
                              in enumerate(audio_events_s)
                              if ai not in used_a]}


def freeze_check(path: Any, *, noise_db: float = -50.0,
                 min_duration_s: float = 0.4,
                 crop_center_square: bool = False,
                 runner: Optional[Runner] = None) -> dict[str, Any]:
    """``freezedetect`` direct sur un rendu : intervalles gelés."""
    noise = _num(noise_db, "noise_db", -90, 0)
    min_dur = _num(min_duration_s, "min_duration_s", 0.05, 60)
    render = _checked_file(path)
    runner = runner or Runner()
    probe = _probe(render, runner)
    vf = (_crop_filter(crop_center_square)
          + f"freezedetect=n={noise}dB:d={min_dur}")
    try:
        proc = runner.run(runner.ffmpeg, [
            "-nostdin", "-protocol_whitelist", "file",
            "-i", str(render), "-vf", vf, "-an", "-f", "null", "-"])
    except QaError as exc:
        raise QaSyncError("freeze_detect_failed", str(exc)) from exc
    if proc.returncode != 0:
        raise QaSyncError(
            "freeze_detect_failed",
            "freezedetect échoué : "
            + proc.stderr.decode("utf-8", "replace")[-300:])
    stderr = proc.stderr.decode("utf-8", "replace")
    starts = [float(x) for x in
              re.findall(r"freeze_start:\s*(-?[\d.]+)", stderr)]
    ends = [float(x) for x in
            re.findall(r"freeze_end:\s*(-?[\d.]+)", stderr)]
    intervals = []
    for i, start in enumerate(starts):
        end = ends[i] if i < len(ends) else probe["duration_s"]
        intervals.append({"start_s": _r(start), "end_s": _r(end),
                          "duration_s": _r(max(end - start, 0.0))})
    return {
        "schema": "yourcut.qa_freeze_check/1",
        "file": render.name,
        "probe": probe,
        "noise_db": noise,
        "min_duration_s": min_dur,
        "crop_center_square": bool(crop_center_square),
        "freeze_intervals": intervals,
        "freeze_count": len(intervals),
        "status": "warn" if intervals else "pass",
        "unverified": ["Gel intentionnel éventuel non déclaré",
                       "Visionnage complet du rendu"],
    }


def contact_sheet(path: Any, out_dir: Any, *,
                  interval_s: float = 1.0, max_tiles: int = 60,
                  columns: Optional[int] = None,
                  tile_width: int = 270) -> dict[str, Any]:
    """Planche-contact d'un rendu, artefact en cache QA local.

    Réutilise la fabrique d'aperçus QA existante (timestamps exacts,
    plafond 60 vignettes, ``unverified`` obligatoire). Seul le cache
    ``out_dir`` est écrit : aucun projet/bundle n'est modifié.
    """
    render = _checked_file(path)
    from ..mcp.previews import PreviewError, Previews
    try:
        bundle = Previews(str(out_dir)).contact_sheet(
            str(render), interval_s=interval_s, max_tiles=max_tiles,
            columns=columns, tile_width=tile_width)
    except PreviewError as exc:
        raise QaSyncError("contact_sheet_failed", str(exc)) from exc
    result = dict(bundle.result)
    sheet_id = result["sheet"]["id"]
    produced = Path(bundle.paths[sheet_id])
    result["schema"] = "yourcut.qa_contact_sheet_generate/1"
    result["file"] = render.name
    # Nom d'artefact dans le cache QA (pas de chemin absolu exposé).
    result["artifact_file"] = produced.name
    result["cache_dir"] = os.path.basename(
        os.path.abspath(str(out_dir)))
    return result


def qa_sync(planned_cuts_s: Any, *, beats_s: Any = None,
            render_path: Any = None, fps: Optional[float] = None,
            music_offset_s: float = 0.0,
            include_half_beats: bool = False,
            tolerance_frames: float = 1.0,
            match_window_ms: float = 100.0,
            scene_threshold: float = 0.15,
            crop_center_square: bool = False,
            av_sync: bool = False,
            av_tolerance_ms: float = 80.0,
            runner: Optional[Runner] = None) -> dict[str, Any]:
    """Verdict sync complet : planifié vs beats et vs rendu réel.

    Au moins un de ``beats_s`` / ``render_path`` est requis. Sans
    ``fps`` explicite, le fps du rendu sondé fait foi (défaut 30).
    """
    planned = _times(planned_cuts_s, "planned_cuts_s", MAX_CUTS)
    if av_sync and render_path is None:
        raise QaSyncError(
            "invalid_argument",
            "qa_sync : av_sync exige render_file (mesure offset/"
            "dérive A/V sur le rendu réel).")
    if beats_s is None and render_path is None:
        raise QaSyncError(
            "invalid_argument",
            "qa_sync : beats_s et/ou render_path requis (sinon rien "
            "à confronter aux cuts planifiés).")
    offset = _num(music_offset_s, "music_offset_s", -3600, 3600)
    tolerance = _num(tolerance_frames, "tolerance_frames", 0, 30)
    window = _num(match_window_ms, "match_window_ms", 1, 5000)
    runner = runner or Runner()
    probe = None
    render = None
    if render_path is not None:
        render = _checked_file(render_path)
        probe = _probe(render, runner)
    effective_fps = (_num(fps, "fps", 1, 240) if fps is not None
                     else (probe or {}).get("fps") or 30.0)
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "fps": _r(effective_fps, 3),
        "planned_cuts_s": [_r(c, 6) for c in planned],
        "music_offset_s": offset,
        "tolerance_frames": tolerance,
        "warnings": [],
        "unverified": [
            "Sync perçue à l'écoute (verdict = mesures, pas oreille)",
            "Visionnage complet du rendu sur l'appareil de Nlox"],
    }
    verdicts = []
    if beats_s is not None:
        beats = _times(beats_s, "beats_s", MAX_BEATS)
        section = compare_to_beats(
            planned, beats, fps=effective_fps, music_offset_s=offset,
            include_half_beats=bool(include_half_beats),
            tolerance_frames=tolerance)
        result["planned_vs_beats"] = section
        verdicts.append(section["verdict"])
        if section["verdict"] != "pass":
            result["warnings"].append(
                f"{section['total'] - section['within_tolerance']} "
                f"cut(s) planifié(s) à plus de {tolerance} frame(s) "
                "du beat/demi-beat le plus proche.")
    if render is not None:
        detected = detect_scene_cuts(
            render, scene_threshold=scene_threshold,
            crop_center_square=crop_center_square, runner=runner)
        section = match_cuts(
            planned, detected, fps=effective_fps,
            match_window_ms=window, tolerance_frames=tolerance)
        section["detected_cuts_s"] = [_r(d, 6) for d in detected]
        section["scene_threshold"] = scene_threshold
        section["crop_center_square"] = bool(crop_center_square)
        result["file"] = render.name
        result["probe"] = probe
        result["planned_vs_render"] = section
        verdicts.append(section["verdict"])
        if section["extra_detected_s"]:
            result["warnings"].append(
                f"{len(section['extra_detected_s'])} détection(s) "
                "extra sans cut planifié (flash/shake interne "
                "possible) : "
                + ", ".join(f"{d:.3f}s"
                            for d in section["extra_detected_s"]))
            if "warn" not in verdicts and "fail" not in verdicts:
                verdicts.append("warn")
        if av_sync:
            onsets = detect_audio_onsets(render, runner=runner)
            av = measure_av_sync(
                detected, onsets,
                tolerance_ms=av_tolerance_ms,
                match_window_ms=max(window, 1000.0))
            av["video_events_s"] = [_r(d, 6) for d in detected]
            av["audio_onsets_s"] = onsets
            result["av_sync"] = av
            verdicts.append(av["verdict"])
            if av["verdict"] != "pass":
                result["warnings"].append(
                    "Sync A/V : offset médian "
                    f"{av['median_offset_ms']} ms, dérive "
                    f"{av['drift_ms_per_min']} ms/min "
                    f"(tolérance {av['tolerance_ms']} ms).")
        if section["unmatched_planned_s"]:
            result["warnings"].append(
                f"{len(section['unmatched_planned_s'])} cut(s) "
                "planifié(s) sans détection dans le rendu "
                "(scènes visuellement proches ou cut absent).")
    result["status"] = ("fail" if "fail" in verdicts else
                        "warn" if "warn" in verdicts else "pass")
    return result
