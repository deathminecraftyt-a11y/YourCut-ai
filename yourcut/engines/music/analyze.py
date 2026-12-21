"""Analyse complète d'une musique pour montage IA, économe en tokens.

But (demande Nlox 2026-12-21) : une IA ne doit pas écouter/décrire une
musique entière dans son contexte. YourCut décode localement (ffmpeg,
borné), calcule BPM/grille de beats/drop/accents/sections/énergie/
loudness/waveform, puis renvoie un JSON compact avec des
recommandations de montage directement actionnables (cuts quantifiés
à la frame, shakes, velocity, placements texte translucide au centre).

Aucune dépendance lourde : ffmpeg + numpy seulement (pas de librosa).
Aucun réseau, aucun envoi de la musique. Les seuils sont des
heuristiques mesurées, jamais présentées comme certitudes : chaque
sortie porte ``conf`` (confiance) et ``warn``.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:  # annotations seulement ; import réel ci-dessous
    import numpy as np

__all__ = ["MusicAnalyzeError", "analyze_music", "analyze_samples"]

SR = 22050
HOP = 512            # ~23 ms : résolution des accents
WIN = 2048
MAX_DURATION_S = 600.0
SCHEMA = "yourcut.music_analyze/1"
#: En dessous de ce pic (~-80 dBFS), le signal est traité comme silence :
#: aucune section « drop » ni recommandation ne doit en sortir.
SILENCE_PEAK = 1e-4


class MusicAnalyzeError(Exception):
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
        raise MusicAnalyzeError(
            "music_dependency_missing",
            "numpy absent de l'environnement : analyse musique "
            "indisponible (installer numpy).")


def _finite_number(value: Any) -> bool:
    return (not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(value))


def _validate_params(fps: Any, detail: Any, max_accents: Any) -> int:
    """Valide les paramètres publics ; retourne max_accents borné."""
    if detail not in ("compact", "full"):
        raise MusicAnalyzeError("invalid_argument",
                                "detail : compact ou full.")
    if not _finite_number(fps) or not 1 <= fps <= 240:
        raise MusicAnalyzeError("invalid_argument",
                                "fps hors bornes [1, 240].")
    if isinstance(max_accents, bool) \
            or not isinstance(max_accents, int):
        raise MusicAnalyzeError("invalid_argument",
                                "max_accents : entier requis.")
    return max(1, min(300, max_accents))


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _decode(path: Path, start_s: float, duration_s: Optional[float],
            ffmpeg: str) -> np.ndarray:
    if not path.is_file() or path.is_symlink():
        raise MusicAnalyzeError("music_not_found",
                                "Fichier musique introuvable.")
    dur = min(duration_s or MAX_DURATION_S, MAX_DURATION_S)
    cmd = [ffmpeg, "-v", "error", "-nostdin"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-i", str(path), "-t", f"{dur:.3f}", "-vn",
            "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MusicAnalyzeError("music_decode_failed",
                                f"Décodage impossible : {exc}") from exc
    if proc.returncode != 0 or len(proc.stdout) < SR // 2 * 4:
        raise MusicAnalyzeError(
            "music_decode_failed",
            "Aucun audio décodable (fichier sans piste audio ?).")
    return np.frombuffer(proc.stdout, dtype=np.float32).astype(np.float64)


def _loudness(path: Path, start_s: float, duration_s: Optional[float],
              ffmpeg: str) -> dict[str, Any]:
    """LUFS/true peak via loudnorm (mesure seule, aucun rendu)."""
    cmd = [ffmpeg, "-v", "info", "-nostdin"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.3f}"]
    if duration_s:
        cmd += ["-t", f"{duration_s:.3f}"]
    cmd += ["-i", str(path), "-vn", "-af",
            "loudnorm=print_format=json", "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120,
                              text=True)
        blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr)
        data = json.loads(blocks[-1]) if blocks else {}
        return {"lufs": _r(float(data["input_i"]), 2),
                "true_peak_dbtp": _r(float(data["input_tp"]), 2),
                "lra": _r(float(data.get("input_lra", 0)), 2)}
    except Exception:
        return {"lufs": None, "true_peak_dbtp": None, "lra": None}


def _frames(x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """RMS, flux spectral, énergie grave par frame (hop ~23 ms)."""
    n = max(1, (len(x) - WIN) // HOP + 1)
    window = np.hanning(WIN)
    freqs = np.fft.rfftfreq(WIN, 1 / SR)
    low = (freqs >= 20) & (freqs <= 160)
    rms = np.empty(n); flux = np.empty(n); bass = np.empty(n)
    prev = None
    for i in range(n):
        seg = x[i * HOP:i * HOP + WIN]
        if len(seg) < WIN:
            seg = np.pad(seg, (0, WIN - len(seg)))
        rms[i] = math.sqrt(float(np.mean(seg ** 2)) + 1e-12)
        mag = np.abs(np.fft.rfft(seg * window))
        bass[i] = float(np.mean(mag[low] ** 2))
        flux[i] = 0.0 if prev is None else float(
            np.sum(np.maximum(mag - prev, 0.0)))
        prev = mag
    return rms, flux, bass


def _norm(v: np.ndarray) -> np.ndarray:
    hi = float(np.percentile(v, 99)) if len(v) else 0.0
    return np.clip(v / hi, 0, 1.5) if hi > 0 else np.zeros_like(v)


def _bpm(onset: np.ndarray) -> tuple[float, float, list[dict]]:
    """Autocorrélation de l'enveloppe d'onsets, 40–200 BPM."""
    env = onset - np.mean(onset)
    corr = np.correlate(env, env, mode="full")[len(env) - 1:]
    fps = SR / HOP
    lags = range(int(fps * 60 / 200), int(fps * 60 / 40) + 1)
    scored = []
    for lag in lags:
        if lag >= len(corr):
            break
        # Pondération douce vers 70–160 BPM (funk/Shorts), sans exclure.
        bpm = 60 * fps / lag
        weight = 1.0 if 65 <= bpm <= 165 else 0.72
        scored.append((float(corr[lag]) * weight, lag))
    scored.sort(reverse=True)
    best_score, best_lag = scored[0]
    # Raffinement parabolique du lag.
    lag_f = float(best_lag)
    if 0 < best_lag < len(corr) - 1:
        a, b, c = corr[best_lag - 1], corr[best_lag], corr[best_lag + 1]
        denom = a - 2 * b + c
        if denom != 0:
            lag_f += 0.5 * (a - c) / denom
    bpm = 60 * fps / lag_f
    conf = float(np.clip(best_score / (corr[0] + 1e-12) * 2.2, 0, 1))
    candidates, seen = [], []
    for score, lag in scored:
        cand = 60 * fps / lag
        if any(abs(cand - s) < 3 or abs(cand / s - 2) < 0.04
               or abs(s / cand - 2) < 0.04 for s in seen):
            continue
        seen.append(cand)
        candidates.append({"bpm": _r(cand, 1),
                           "score": _r(score / (best_score + 1e-12), 3)})
        if len(candidates) >= 4:
            break
    return bpm, conf, candidates


def _beat_grid(onset: np.ndarray, bass: np.ndarray, bpm: float,
               duration: float) -> tuple[list[float], list[float], float]:
    """Phase maximisant onsets+grave sur les beats ; downbeat /4."""
    period = 60.0 / bpm
    fps = SR / HOP
    best_phase, best_score = 0.0, -1.0
    for step in range(48):
        phase = period * step / 48
        idx = [int((phase + k * period) * fps)
               for k in range(int(duration / period) + 1)]
        idx = [i for i in idx if 0 <= i < len(onset)]
        score = float(np.mean(onset[idx] + 0.7 * bass[idx])) if idx else 0
        if score > best_score:
            best_phase, best_score = phase, score
    beats, t = [], best_phase
    while t < duration:
        beats.append(_r(t)); t += period
    # Downbeat : position mod 4 avec le plus de grave.
    scores = []
    for mod in range(4):
        idx = [int(beats[i] * fps) for i in range(mod, len(beats), 4)]
        idx = [i for i in idx if i < len(bass)]
        scores.append(float(np.mean(bass[idx])) if idx else 0.0)
    mod = int(np.argmax(scores))
    downbeats = beats[mod::4]
    return beats, downbeats, best_phase


def _accents(onset: np.ndarray, bass: np.ndarray, duration: float,
             limit: int) -> list[list[Any]]:
    """Pics d'onset+grave, distance min 0,18 s. [t, force 0..1, type]."""
    score = _norm(onset) + 0.8 * _norm(bass)
    fps = SR / HOP
    peaks = []
    for i in range(2, len(score) - 2):
        if score[i] == max(score[i - 2:i + 3]) and score[i] > 0.35:
            peaks.append((float(score[i]), i))
    peaks.sort(reverse=True)
    chosen: list[int] = []
    for _s, i in peaks:
        if all(abs(i - j) >= int(0.18 * fps) for j in chosen):
            chosen.append(i)
        if len(chosen) >= limit:
            break
    chosen.sort()
    hi = max((score[i] for i in chosen), default=1.0)
    out = []
    for i in chosen:
        strength = float(score[i] / hi)
        kind = ("kick" if bass[i] >= np.percentile(bass, 80)
                else "accent")
        out.append([_r(i / fps), _r(strength, 2), kind])
    return out


def _sections(rms: np.ndarray, duration: float) -> list[list[Any]]:
    """Sections par énergie moyenne 1 s + nouveauté. [début, fin, label, E]."""
    fps = SR / HOP
    per_sec = []
    for s in range(max(1, int(math.ceil(duration)))):
        seg = rms[int(s * fps):int((s + 1) * fps)]
        per_sec.append(float(np.mean(seg)) if len(seg) else 0.0)
    energy = _norm(np.array(per_sec))
    labels = []
    for i, e in enumerate(energy):
        prev = energy[i - 1] if i else e
        if e >= 0.72:
            label = "drop"
        elif e - prev >= 0.22:
            label = "build"
        elif e <= 0.28:
            label = "break"
        elif i < 2:
            label = "intro"
        elif i >= len(energy) - 2:
            label = "outro"
        else:
            label = "groove"
        labels.append(label)
    sections: list[list[Any]] = []
    for i, label in enumerate(labels):
        if sections and sections[-1][2] == label:
            sections[-1][1] = _r(min(duration, i + 1))
            sections[-1][3] = _r(max(sections[-1][3], float(energy[i])), 2)
        else:
            sections.append([_r(i), _r(min(duration, i + 1)), label,
                             _r(float(energy[i]), 2)])
    return sections


def _drop(rms: np.ndarray, accents: list, duration: float) -> Optional[dict]:
    """Plus forte montée d'énergie soutenue (2 s après vs 2 s avant)."""
    fps = SR / HOP
    best_t, best_gain, best_score = None, 0.0, 0.0
    hi = float(np.percentile(rms, 95)) + 1e-9
    for i in range(int(fps), len(rms) - int(2 * fps)):
        before = float(np.mean(rms[i - int(fps):i]))
        after = float(np.mean(rms[i:i + int(2 * fps)]))
        sustained = float(np.mean(
            rms[i:i + int(min(6 * fps, len(rms) - i))]))
        gain = after / (before + 1e-6)
        # Drop principal = montée + niveau haut durable, pas un simple
        # accent tôt dans l'intro.
        score = gain * (after / hi) * (sustained / hi)
        if score > best_score and after > np.percentile(rms, 75):
            best_score, best_gain, best_t = score, gain, i / fps
    if best_t is None:
        return None
    # Recaler sur l'accent fort le plus proche (±0,35 s).
    near = [a for a in accents if abs(a[0] - best_t) <= 0.35]
    if near:
        best_t = max(near, key=lambda a: a[1])[0]
    return {"t": _r(best_t), "gain": _r(best_gain, 2),
            "conf": _r(float(np.clip((best_gain - 1) / 2, 0.15, 0.95)), 2)}


def _recommendations(beats, downbeats, accents, drop, sections,
                     fps: float, duration: float,
                     bpm: float) -> dict[str, Any]:
    def frame(t: float) -> float:
        return _r(round(t * fps) / fps)
    strong = [a for a in accents if a[1] >= 0.55]
    cuts = sorted({frame(a[0]) for a in strong}
                  | {frame(t) for t in downbeats})
    cuts = [t for t in cuts if 0 < t < duration]
    shakes = []
    for t, strength, _kind in accents:
        if strength >= 0.5:
            shakes.append({
                "t": frame(t),
                "type": "impact" if strength >= 0.85 else "bass",
                "amp_px": int(4 + 14 * strength),
                "rot_deg": _r(0.6 + 1.8 * strength, 1),
                "decay_s": 0.28 if strength >= 0.85 else 0.2})
    rec: dict[str, Any] = {
        "cuts_s": cuts,
        "cut_rule": "changer de plan sur cuts_s, clip fini au drop suivant, "
                    "±1 frame max",
        "shakes": shakes[:40],
        "velocity": [],
        "text": [],
        # Boucle : repartir un beat (au BPM mesuré) avant la fin.
        "loop": {"from_s": frame(max(0.0, duration - 60.0 / bpm)),
                 "note": "dernière frame raccordée au hook frame 0"},
    }
    if drop:
        t = drop["t"]
        rec["velocity"] = [
            {"from_s": frame(max(0, t - 0.54)), "to_s": frame(t),
             "curve": "U", "speed": "1.5->0.55->1.5", "ease": "cubic"},
            {"from_s": frame(t), "to_s": frame(min(duration, t + 0.54)),
             "curve": "punch", "zoom_pct": 145, "rot_deg": 6,
             "ease": "cubic_out"}]
        rec["text"].append({
            "t": frame(t), "place": "centre", "x": 0.5, "y": 0.46,
            "style": "translucide", "opacity": 0.82, "blur_bg": True,
            "role": "importance (pas transcription bas d'écran)"})
    for start, _end, label, energy in sections:
        if label in ("drop", "build") and energy >= 0.6:
            rec["text"].append({
                "t": frame(start), "place": "centre", "x": 0.5, "y": 0.46,
                "style": "translucide", "opacity": 0.78, "blur_bg": True,
                "role": f"accent section {label}"})
    # Dédoublonner les textes trop proches.
    dedup = []
    for item in sorted(rec["text"], key=lambda d: d["t"]):
        if not dedup or item["t"] - dedup[-1]["t"] >= 1.0:
            dedup.append(item)
    rec["text"] = dedup[:12]
    return rec


def analyze_samples(x: np.ndarray, *, fps: float = 30.0,
                    detail: str = "compact",
                    max_accents: int = 80) -> dict[str, Any]:
    _require_numpy()
    max_accents = _validate_params(fps, detail, max_accents)
    try:
        x = np.asarray(x, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise MusicAnalyzeError(
            "invalid_argument",
            "Échantillons audio numériques requis.") from exc
    if x.ndim != 1 or not np.all(np.isfinite(x)):
        raise MusicAnalyzeError(
            "invalid_argument",
            "Échantillons mono 1D finis requis (pas de NaN/inf).")
    duration = len(x) / SR
    if duration < 1.0:
        raise MusicAnalyzeError("music_too_short",
                                "Musique trop courte (< 1 s).")
    peak = float(np.max(np.abs(x)))
    silent = peak <= SILENCE_PEAK
    rms, flux, bass_raw = _frames(x)
    onset = _norm(flux)
    bass = _norm(bass_raw)
    bpm, conf, candidates = _bpm(onset + 0.6 * bass)
    beats, downbeats, phase = _beat_grid(onset, bass, bpm, duration)
    accents = _accents(flux, bass_raw, duration, max_accents)
    if silent:
        # Énergie relative d'un silence = 1 partout : sans ce garde,
        # _sections étiquetait « drop » et la rec proposait du texte.
        sections = [[0.0, _r(duration), "break", 0.0]]
        drop = None
    else:
        sections = _sections(rms, duration)
        drop = _drop(rms, accents, duration)
    buckets = 120
    wave = []
    for i in range(buckets):
        seg = x[int(i * len(x) / buckets):int((i + 1) * len(x) / buckets)]
        wave.append(int(round(100 * float(np.max(np.abs(seg)))
                              if len(seg) else 0)))
    rec = _recommendations(beats, downbeats, accents, drop,
                           sections, fps, duration, bpm)
    if silent:
        rec["cuts_s"] = []
        rec["shakes"] = []
        rec["velocity"] = []
        rec["text"] = []
    warn = []
    if silent:
        warn.append("silence (pic <= -80 dBFS) : BPM/drop non fiables")
    elif conf < 0.35:
        warn.append("bpm_conf faible : vérifier à l'oreille")
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "dur_s": _r(duration),
        "bpm": _r(bpm, 1), "bpm_conf": _r(conf, 2),
        "beat_s": _r(60 / bpm), "phase_s": _r(phase),
        "beats": beats, "downbeats": downbeats,
        "accents": accents,          # [t, force, type]
        "drop": drop,
        "sections": sections,        # [début, fin, label, énergie]
        "energy": 0.0 if silent else _r(float(np.mean(_norm(rms))), 2),
        "wave": wave,                # 120 pics 0..100
        "peak_dbfs": _r(20 * math.log10(peak + 1e-12), 2),
        "rms_dbfs": _r(20 * math.log10(
            float(np.sqrt(np.mean(x ** 2))) + 1e-12), 2),
        "rec": rec,
        "warn": warn,
    }
    if detail == "full":
        result["bpm_candidates"] = candidates
        result["method"] = ("flux spectral + grave 20-160 Hz, "
                            "autocorrélation 40-200 BPM, phase par "
                            "maximisation onsets, drop par montée "
                            "d'énergie soutenue recalée sur accent")
    return result


def analyze_music(path: str | Path, *, start_s: float = 0.0,
                  duration_s: Optional[float] = None, fps: float = 30.0,
                  detail: str = "compact", max_accents: int = 80,
                  ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    _require_numpy()
    max_accents = _validate_params(fps, detail, max_accents)
    if not _finite_number(start_s) or start_s < 0 or (
            duration_s is not None and (
                not _finite_number(duration_s)
                or not 0 < duration_s <= MAX_DURATION_S)):
        raise MusicAnalyzeError("invalid_argument",
                                "start_s/duration_s hors bornes.")
    file = Path(path)
    x = _decode(file, start_s, duration_s, ffmpeg)
    result = analyze_samples(x, fps=fps, detail=detail,
                             max_accents=max_accents)
    result["loud"] = _loudness(file, start_s, duration_s, ffmpeg)
    result["src"] = {"start_s": _r(start_s),
                     "exact_music_kept": True,
                     "note": "analyse seule, musique jamais modifiée"}
    return result
