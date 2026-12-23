"""Fenêtres de mesure audio honnêtes (ducking / dialogue), hors SoundCraft.

Constat agent-04 (2026-12-23) : côté MCP, la fenêtre de mesure du
ducking était codée en dur à ``(0, min(1 s, durée voix))`` — une voix
commençant après 1 s donnait une réduction mesurée dans le silence
(≈ 0 dB, warning « weak ducking » mensonger) et ``quiet_change_db``
n'était jamais exposé. Ce module mesure les fenêtres sur la durée
réelle de l'asset voix :

- RMS par tranche de 100 ms sur tout le fichier (décodage borné,
  manifeste imbriqué refusé, ``-protocol_whitelist file`` — même
  régime que les autres moteurs) ;
- fenêtre voix = segment vocal réel (tranches au-dessus du seuil,
  trous < 1 s fusionnés ; si plusieurs segments, le plus énergique
  en puissance moyenne × durée), bornée à 60 s (limite des moteurs
  ducking/dialogue) avec warning explicite si tronquée ;
- fenêtre calme = plus longue plage sous le seuil hors segment
  voix (≥ 0,3 s), plafonnée à 2 s ; absente (``None`` + warning)
  si la voix remplit tout le fichier — jamais inventée.

Calcul pur (``plan_measure_windows``) séparé du décodage
(``detect_measure_windows``) pour être testable sans ffmpeg.
Aucun chemin n'est renvoyé dans les résultats.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Optional, Sequence

HOP_S = 0.1
MAX_WINDOW_S = 60.0          # limite _validate_window des moteurs
QUIET_MAX_S = 2.0
QUIET_MIN_S = 0.3
GAP_MERGE_S = 1.0            # pauses vocales fusionnées dans un segment
SILENCE_DB = -55.0           # plancher absolu du seuil voix
RELATIVE_DB = 35.0           # seuil = max(plancher, pic tranche - 35 dB)
_DECODE_SR = 8000            # RMS voix : 8 kHz mono suffit
_DECODE_MAX_S = 3600.0
_FFMPEG_TIMEOUT_S = 120.0


def _check_series(rms_db: Sequence[Optional[float]], hop_s: float) -> list:
    if isinstance(hop_s, bool) or not isinstance(hop_s, (int, float)) \
            or not math.isfinite(hop_s) or hop_s <= 0:
        raise ValueError("hop_s > 0 requis")
    if isinstance(rms_db, (str, bytes)) or not rms_db:
        raise ValueError("rms_db : série non vide requise")
    powers = []
    for value in rms_db:
        if value is None:
            powers.append(0.0)
        elif isinstance(value, bool) \
                or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or value > 0:
            raise ValueError("rms_db : dBFS <= 0 ou None requis")
        else:
            powers.append(10.0 ** (float(value) / 10.0))
    return powers


def plan_measure_windows(rms_db: Sequence[Optional[float]], *,
                         hop_s: float = HOP_S) -> dict:
    """Fenêtres voix/calme depuis une série RMS dBFS par tranche.

    Retourne ``voice_window``/``quiet_window`` en ``(start_s,
    duration_s)`` (ou ``None``), les moyennes dB des fenêtres, le
    seuil utilisé, le nombre de segments vocaux et des warnings
    honnêtes. Ne code jamais ``(0, 1)`` par défaut : sans voix
    mesurable, ``voice_window`` vaut ``None``.
    """
    powers = _check_series(rms_db, hop_s)
    n = len(powers)
    total_s = round(n * hop_s, 3)
    peak_power = max(powers)
    if peak_power <= 0:
        return {"voice_window": None, "quiet_window": None,
                "voice_mean_db": None, "quiet_mean_db": None,
                "threshold_db": SILENCE_DB, "voice_segments": 0,
                "duration_s": total_s,
                "warnings": ["voix silencieuse : aucune fenêtre de "
                             "mesure honnête, ducking non prouvable"]}
    peak_db = 10.0 * math.log10(peak_power)
    threshold_db = max(SILENCE_DB, peak_db - RELATIVE_DB)
    if peak_db <= SILENCE_DB:
        return {"voice_window": None, "quiet_window": None,
                "voice_mean_db": round(peak_db, 2),
                "quiet_mean_db": None,
                "threshold_db": round(threshold_db, 2),
                "voice_segments": 0, "duration_s": total_s,
                "warnings": ["voix sous -55 dBFS : aucune fenêtre de "
                             "mesure honnête, ducking non prouvable"]}
    threshold = 10.0 ** (threshold_db / 10.0)
    active = [p >= threshold for p in powers]

    # Segments vocaux : plages actives, trous < GAP_MERGE_S fusionnés.
    gap = max(1, round(GAP_MERGE_S / hop_s))
    segments: list[list[int]] = []
    i = 0
    while i < n:
        if not active[i]:
            i += 1
            continue
        start = last = i
        j = i + 1
        while j < n:
            if active[j]:
                last = j
            elif j - last > gap:
                break
            j += 1
        segments.append([start, last + 1])  # [début, fin) en tranches
        i = last + 1

    def seg_score(seg) -> float:
        # Énergie totale du segment : favorise le segment vocal réel
        # le plus substantiel, pas un pic isolé d'une tranche.
        return sum(powers[seg[0]:seg[1]])

    warnings: list[str] = []
    best = max(segments, key=seg_score)
    v_start, v_end = best
    max_frames = max(1, round(MAX_WINDOW_S / hop_s))
    if v_end - v_start > max_frames:
        # Sous-fenêtre la plus énergique de 60 s dans le segment.
        width = max_frames
        csum = [0.0]
        for p in powers[v_start:v_end]:
            csum.append(csum[-1] + p)
        idx = max(range(len(csum) - width),
                  key=lambda k: csum[k + width] - csum[k])
        warnings.append(
            f"segment voix {(v_end - v_start) * hop_s:.1f} s > "
            f"{MAX_WINDOW_S:.0f} s : mesure sur la sous-fenêtre de "
            f"{MAX_WINDOW_S:.0f} s la plus énergique")
        v_start, v_end = v_start + idx, v_start + idx + width
    voice_window = (round(v_start * hop_s, 3),
                    round((v_end - v_start) * hop_s, 3))
    voice_mean = sum(powers[v_start:v_end]) / (v_end - v_start)
    voice_mean_db = round(10.0 * math.log10(voice_mean), 2) \
        if voice_mean > 0 else None

    # Fenêtre calme : plus longue plage inactive hors segment choisi
    # (avant ou après), plafonnée à QUIET_MAX_S, centrée dans la plage
    # pour éviter les transitoires d'attaque/release aux bords.
    quiet_window = None
    quiet_mean_db = None
    runs: list[tuple[int, int]] = []
    i = 0
    while i < n:
        if active[i] or v_start <= i < v_end:
            i += 1
            continue
        start = i
        while i < n and not active[i] and not (v_start <= i < v_end):
            i += 1
        runs.append((start, i))
    min_frames = max(1, round(QUIET_MIN_S / hop_s))
    usable = [r for r in runs if r[1] - r[0] >= min_frames]
    if usable:
        run = max(usable, key=lambda r: r[1] - r[0])
        width = min(run[1] - run[0], max(1, round(QUIET_MAX_S / hop_s)))
        q_start = run[0] + (run[1] - run[0] - width) // 2
        q_end = q_start + width
        quiet_window = (round(q_start * hop_s, 3),
                        round(width * hop_s, 3))
        q_mean = sum(powers[q_start:q_end]) / width
        quiet_mean_db = round(10.0 * math.log10(q_mean), 2) \
            if q_mean > 0 else None
    else:
        warnings.append("pas de fenêtre calme >= 0,3 s hors voix : "
                        "preuve hors-voix (quiet_change_db) "
                        "indisponible")
    if len(segments) > 1:
        warnings.append(
            f"{len(segments)} segments vocaux détectés : mesure sur "
            f"le plus énergique ({voice_window[0]:.1f}-"
            f"{voice_window[0] + voice_window[1]:.1f} s)")
    return {"voice_window": voice_window,
            "quiet_window": quiet_window,
            "voice_mean_db": voice_mean_db,
            "quiet_mean_db": quiet_mean_db,
            "threshold_db": round(threshold_db, 2),
            "voice_segments": len(segments),
            "duration_s": total_s,
            "warnings": warnings}


def rms_db_series(path: Path, *, duration_s: Optional[float] = None,
                  hop_s: float = HOP_S) -> list:
    """RMS dBFS par tranche de ``hop_s`` sur la durée réelle du fichier.

    Décodage mono 8 kHz borné (timeout, caps, env minimal via
    ``run_bounded``), manifeste imbriqué et symlink refusés avant
    ffmpeg, ``-protocol_whitelist file``. Lève ``ValueError`` avec
    un message sans chemin serveur si le fichier est refusé/illisible.
    """
    from .._confinement import reject_nested_manifest
    from .._proc import ProcError, run_bounded
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("fichier audio introuvable ou lien refusé")
    try:
        reject_nested_manifest(path)
    except ValueError:
        raise ValueError(
            "playlist/manifest refusé : références imbriquées") from None
    dur = min(duration_s or _DECODE_MAX_S, _DECODE_MAX_S)
    if not math.isfinite(dur) or dur <= 0:
        raise ValueError("durée invalide")
    stdout_cap = int(dur * _DECODE_SR * 4) + 1024 * 1024
    try:
        proc = run_bounded(
            ["ffmpeg", "-v", "error", "-nostdin", "-nostats",
             "-protocol_whitelist", "file", "-i", str(path),
             "-t", f"{dur:.3f}", "-vn", "-map", "0:a:0",
             "-ac", "1", "-ar", str(_DECODE_SR), "-f", "f32le", "-"],
            timeout_s=_FFMPEG_TIMEOUT_S, binary=True,
            max_stdout_bytes=stdout_cap,
            max_stderr_bytes=1024 * 1024)
    except (OSError, ProcError) as exc:
        raise ValueError(f"décodage RMS impossible : {exc}") from exc
    raw = proc.stdout or b""
    count = len(raw) // 4
    if proc.returncode != 0 or count < int(_DECODE_SR * hop_s):
        raise ValueError("décodage RMS impossible (piste audio ?)")
    samples = struct.unpack(f"<{count}f", raw[:count * 4])
    frame = max(1, int(round(_DECODE_SR * hop_s)))
    series: list = []
    for start in range(0, count, frame):
        seg = samples[start:start + frame]
        if len(seg) < frame // 2:
            break
        mean_sq = sum(s * s for s in seg) / len(seg)
        series.append(round(10.0 * math.log10(mean_sq), 2)
                      if mean_sq > 0 else None)
    if not series:
        raise ValueError("décodage RMS vide")
    return series


def detect_measure_windows(path: Path, *,
                           duration_s: Optional[float] = None) -> dict:
    """``plan_measure_windows`` sur le fichier réel (durée complète)."""
    series = rms_db_series(path, duration_s=duration_s)
    return plan_measure_windows(series, hop_s=HOP_S)
