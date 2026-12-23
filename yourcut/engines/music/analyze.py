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

Datation des accents (P0-1, edit Gojo 2026-12-22) : le pic grossier
flux + niveau de grave est biaisé selon le type de son (cowbell daté
20-43 ms trop tôt, kick 77-103 ms trop tard sur le fichier Gojo :
le niveau de grave culmine après l'onset, le flux médium avant).
La sélection/force des accents garde ce score (calibration des
recommandations), mais le temps est raffiné par bande : début de
montée de la dérivée d'enveloppe (grave 20-160 Hz pour les kicks,
médium 160-4000 Hz sinon), latence de bande compensée, puis recalage
sur la grille en double-croches (beat/4) si BPM/phase sont confiants
et que les accents forts épousent la grille. Chaque accent sort en
``[t, force, type, t_brut, t_grille, ecart_ms, conf]`` : ``t`` est le
temps à utiliser (recalé si appliqué, sinon brut), ``t_brut`` l'onset
corrigé avant recalage, ``t_grille`` le point de grille appliqué ou
``null``, ``ecart_ms`` = t_brut - point de grille le plus proche,
``conf`` la confiance du recalage. Rien n'est masqué : un accent
hors grille (syncopation, swing) garde un écart et une conf basse.

Puissance réelle (edit officiel, 2026-12-22) : la force d'accent
historique sert à détecter/classer les cuts, mais elle ne suffit
pas à doser un shake. ``beat_power`` mesure chaque beat et
``accent_power_top`` classe les accents avec flux d'onset, grave,
montée large bande, pic/RMS et contraste local, mesurés au temps
d'accent réel (jamais au début du mini-clip). ``rec.shakes`` ne
garde que les plus puissants (environ 10 sur un Short, séparation
minimale, amplitude/rotation/punch proportionnels, impact bref) :
jamais les 40 premiers accents au-dessus d'un seuil.

SFX large bande (démo musique 2, 2026-12-22) : ``sfx`` liste les
événements type impact/tir/boom/pop/whoosh déjà présents dans le
mix, détectés par onset spectral large bande outlier vs pattern
musical (voir sfx.py), en ``[t, force, type, conf, dur_s]``. Ils
sont strictement séparés des beats/accents : grille et cuts
recommandés sont identiques avec ou sans détection (``sfx=False``
pour la couper, ``max_sfx`` pour borner la sortie).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from .._confinement import reject_nested_manifest
from .._proc import ProcError, run_bounded

if TYPE_CHECKING:  # annotations seulement ; import réel ci-dessous
    import numpy as np

__all__ = ["MusicAnalyzeError", "analyze_music", "analyze_samples"]

from .cut_recommendations import recommend_cuts
from .sfx import SFX_LEGEND, detect_sfx

SR = 22050
HOP = 512            # ~23 ms : résolution des accents
WIN = 2048
MAX_DURATION_S = 600.0
SCHEMA = "yourcut.music_analyze/1"
#: Garde-fous d'exécution ffmpeg (P1 audit sécurité 2026-12-23) :
#: même régime que les autres moteurs — refus des manifests
#: imbriqués, ``-protocol_whitelist file`` et lanceur borné
#: ``run_bounded`` (env minimal sans secrets, timeout dur avec kill
#: du groupe, caps stdout/stderr streamés pendant l'exécution).
FFMPEG_TIMEOUT_S = 120.0
#: Marge au-delà du PCM exact attendu (durée × SR × 4 octets f32le).
_DECODE_STDOUT_MARGIN_BYTES = 1024 * 1024
_DECODE_STDERR_CAP_BYTES = 1024 * 1024
_LOUDNESS_STDOUT_CAP_BYTES = 1024 * 1024
_LOUDNESS_STDERR_CAP_BYTES = 4 * 1024 * 1024
#: En dessous de ce pic (~-80 dBFS), le signal est traité comme silence :
#: aucune section « drop » ni recommandation ne doit en sortir.
SILENCE_PEAK = 1e-4
#: Datation P0-1, constantes mesurées sur l'edit Gojo 2026-12-22
#: (96,1 BPM, phase 0,078 s, grille vérifiée au flux) et contrôlées
#: sur bursts synthétiques kick/cowbell. Biais du pic grossier en
#: mix dense : kick daté tard (niveau de grave), accent médium daté
#: tôt (flux) ; sert à pondérer le choix du pic de dérivée voisin.
COARSE_BIAS_S = {"kick": 0.060, "accent": -0.025}
#: Latence résiduelle du début de montée d'enveloppe par bande
#: (attaque grave plus lente que l'attaque médium).
BAND_LATENCY_S = {"kick": 0.015, "accent": 0.002}
ONSET_SEARCH_S = 0.09     # fenêtre de recherche autour du pic grossier
ONSET_SIGMA_S = 0.055     # pondération gaussienne du pic de dérivée
GRID_SUBDIVISION = 4      # recalage en double-croches (beat/4)
GRID_MIN_BPM_CONF = 0.5
GRID_MIN_FIT = 0.6        # part des accents forts à <= 35 ms de la grille
GRID_FIT_TOL_S = 0.035
GRID_MAX_SNAP_S = 0.09    # au-delà, l'accent reste à son temps brut
ACCENTS_LEGEND = ("accents=[t,force,type,t_brut,t_grille,ecart_ms,conf] "
                  "t=t_grille si recalé sinon t_brut ; ecart_ms="
                  "t_brut-grille la plus proche")
POWER_LEGEND = ("beat_power aligné sur beats ; "
                "accent_power_top=[t,puissance]")
#: Bandes de puissance : sub, grave, bas-médium, médium, présence, haut.
POWER_BANDS = ((20, 80), (80, 160), (160, 500), (500, 2000),
               (2000, 6000), (6000, 10500))
# Force d'accent dominante : elle contient déjà flux+grave, les
# autres traits départagent sans double-compter le grave au point
# d'écraser un accent mélodique fort (9,420 s, force 1,0).
POWER_WEIGHTS = (0.50, 0.15, 0.08, 0.08, 0.04, 0.10, 0.05)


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


def _validate_params(fps: Any, detail: Any, max_accents: Any,
                     sfx: Any = True, max_sfx: Any = 24,
                     max_shakes: Any = None
                     ) -> tuple[int, int, Optional[int]]:
    """Valide les paramètres publics ; retourne les bornes."""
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
    if not isinstance(sfx, bool):
        raise MusicAnalyzeError("invalid_argument",
                                "sfx : booléen requis.")
    if isinstance(max_sfx, bool) or not isinstance(max_sfx, int):
        raise MusicAnalyzeError("invalid_argument",
                                "max_sfx : entier requis.")
    if max_shakes is not None and (
            isinstance(max_shakes, bool)
            or not isinstance(max_shakes, int)
            or not 0 <= max_shakes <= 100):
        raise MusicAnalyzeError(
            "invalid_argument",
            "max_shakes : entier entre 0 et 100, ou absent (auto).")
    return (max(1, min(300, max_accents)),
            max(1, min(100, max_sfx)), max_shakes)


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _guard_media_file(path: Path) -> None:
    """Refus avant tout ffmpeg : absent, symlink, manifest imbriqué.

    Un playlist/manifest (HLS/DASH/ffconcat/cue/SDP…) déguisé en
    média, même confiné dans la racine par l'appelant, ferait ouvrir
    à ffmpeg des segments ``../``, absolus ou distants (http) :
    lecture hors racine + egress réseau depuis un outil lecture
    seule. Même refus que les autres moteurs
    (``engines/_confinement.py``), par suffixe et par sniff du
    contenu. Le message d'erreur ne porte aucun chemin serveur.
    """
    if not path.is_file() or path.is_symlink():
        raise MusicAnalyzeError("music_not_found",
                                "Fichier musique introuvable.")
    try:
        reject_nested_manifest(path)
    except ValueError:
        raise MusicAnalyzeError(
            "music_manifest_refused",
            "Playlist/manifest refusé : les références imbriquées "
            "sortiraient du fichier analysé.") from None


def _decode(path: Path, start_s: float, duration_s: Optional[float],
            ffmpeg: str) -> np.ndarray:
    _guard_media_file(path)
    dur = min(duration_s or MAX_DURATION_S, MAX_DURATION_S)
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-nostats",
           "-protocol_whitelist", "file"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-i", str(path), "-t", f"{dur:.3f}", "-vn",
            "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    # Cap stdout calculé sur le PCM exact attendu : un décodeur qui
    # produit plus (fichier hostile/pathologique) est tué pendant
    # l'exécution par run_bounded, pas bufferisé sans borne.
    stdout_cap = int(dur * SR * 4) + _DECODE_STDOUT_MARGIN_BYTES
    try:
        proc = run_bounded(cmd, timeout_s=FFMPEG_TIMEOUT_S,
                           max_stdout_bytes=stdout_cap,
                           max_stderr_bytes=_DECODE_STDERR_CAP_BYTES,
                           binary=True)
    except (OSError, ProcError) as exc:
        raise MusicAnalyzeError("music_decode_failed",
                                f"Décodage impossible : {exc}") from exc
    if proc.returncode != 0 or len(proc.stdout) < SR // 2 * 4:
        raise MusicAnalyzeError(
            "music_decode_failed",
            "Aucun audio décodable (fichier sans piste audio ?).")
    return np.frombuffer(proc.stdout, dtype=np.float32).astype(np.float64)


def _loudness(path: Path, start_s: float, duration_s: Optional[float],
              ffmpeg: str) -> dict[str, Any]:
    """LUFS/true peak via loudnorm (mesure seule, aucun rendu).

    Même confinement que ``_decode`` (manifest refusé avant ffmpeg,
    whitelist file, lanceur borné) et ``-t`` systématique : sans
    durée demandée, la mesure est bornée à ``MAX_DURATION_S`` comme
    le décodage, jamais au fichier entier. Un échec de mesure reste
    non fatal (loudness ``None``), mais un refus de confinement,
    lui, se propage.
    """
    _guard_media_file(path)
    dur = min(duration_s or MAX_DURATION_S, MAX_DURATION_S)
    cmd = [ffmpeg, "-v", "info", "-nostdin", "-nostats",
           "-protocol_whitelist", "file"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-t", f"{dur:.3f}", "-i", str(path), "-vn", "-af",
            "loudnorm=print_format=json", "-f", "null", "-"]
    try:
        proc = run_bounded(
            cmd, timeout_s=FFMPEG_TIMEOUT_S,
            max_stdout_bytes=_LOUDNESS_STDOUT_CAP_BYTES,
            max_stderr_bytes=_LOUDNESS_STDERR_CAP_BYTES)
        blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr)
        data = json.loads(blocks[-1]) if blocks else {}
        return {"lufs": _r(float(data["input_i"]), 2),
                "true_peak_dbtp": _r(float(data["input_tp"]), 2),
                "lra": _r(float(data.get("input_lra", 0)), 2)}
    except Exception:
        return {"lufs": None, "true_peak_dbtp": None, "lra": None}


def _frames(x: np.ndarray) -> tuple[np.ndarray, np.ndarray,
                                     np.ndarray, np.ndarray]:
    """RMS, flux, grave et niveaux multi-bandes par frame.

    STFT vectorisée par blocs (mémoire bornée) : l'ancienne boucle
    Python frame par frame coûtait plusieurs secondes et ne donnait
    qu'une bande grave, insuffisante pour mesurer la puissance
    réelle d'un beat (kick, accent médium et impact large bande
    n'ont pas le même spectre).
    """
    n = max(1, (len(x) - WIN) // HOP + 1)
    window = np.hanning(WIN)
    freqs = np.fft.rfftfreq(WIN, 1 / SR)
    masks = [(freqs >= lo) & (freqs < hi) for lo, hi in POWER_BANDS]
    rms = np.empty(n); flux = np.empty(n)
    bands = np.empty((n, len(POWER_BANDS)))
    prev = None
    chunk = 2048
    for start in range(0, n, chunk):
        count = min(chunk, n - start)
        idx = (np.arange(WIN)[None, :]
               + HOP * np.arange(start, start + count)[:, None])
        idx = np.minimum(idx, len(x) - 1)
        seg = x[idx]
        rms[start:start + count] = np.sqrt(
            np.mean(seg ** 2, axis=1) + 1e-12)
        mag = np.abs(np.fft.rfft(seg * window, axis=1))
        power = mag ** 2
        for b, mask in enumerate(masks):
            bands[start:start + count, b] = np.mean(
                power[:, mask], axis=1)
        if prev is None:
            flux[start] = 0.0
            if count > 1:
                flux[start + 1:start + count] = np.sum(
                    np.maximum(np.diff(mag, axis=0), 0.0), axis=1)
        else:
            flux[start:start + count] = np.sum(
                np.maximum(mag - np.vstack([prev, mag[:-1]]), 0.0),
                axis=1)
        prev = mag[-1]
    # Grave historique (20-160 Hz) pour garder la calibration des
    # accents/cuts : moyenne pondérée par le nombre de bins, pas
    # moyenne simple des bandes (le sub écraserait le reste).
    counts = np.array([int(mask.sum()) for mask in masks[:2]],
                      dtype=np.float64)
    bass = (bands[:, :2] @ counts) / counts.sum()
    return rms, flux, bass, bands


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


def _power_features(x: np.ndarray, rms: np.ndarray,
                    flux: np.ndarray, bands: np.ndarray,
                    times: list[float],
                    strengths: Optional[list[float]] = None
                    ) -> np.ndarray:
    """Traits de puissance mesurés à chaque temps réel d'accent/beat.

    Fenêtres asymétriques autour de l'onset : contraste court
    (~90 ms), grave/RMS sur ~180 ms, pic dans les 120 premières ms.
    Mesurer au début du mini-clip (erreur v6) décalait le shake de
    100 ms et attribuait la force du mauvais événement.
    """
    fps = SR / HOP
    log_bands = np.log10(bands + 1e-12)
    log_rms = np.log10(rms + 1e-12)
    track_peak = float(np.max(np.abs(x))) + 1e-12
    rows = []
    strengths = strengths or [0.0] * len(times)
    for t, strength in zip(times, strengths):
        i = min(len(rms) - 1, max(0, int(round(t * fps))))
        # Contraste court : en pattern dense, 180 ms avant contient
        # l'accent précédent et pénalise à tort l'accent courant.
        pre = slice(max(0, i - 4), max(1, i))
        post = slice(i, min(len(rms), i + 8))
        post_short = slice(i, min(len(rms), i + 4))
        near = slice(max(0, i - 1), min(len(flux), i + 3))
        start = max(0, int(t * SR))
        seg = x[start:start + int(0.12 * SR)]
        peak = float(np.max(np.abs(seg))) / track_peak if len(seg) \
            else 0.0
        band_rise = np.maximum(
            np.mean(log_bands[post_short], axis=0)
            - np.mean(log_bands[pre], axis=0), 0.0)
        # Large bande : la montée la plus faible des extrêmes compte
        # autant que la moyenne (un impact monte partout, un kick
        # seulement dans le grave).
        broadband = float(0.55 * np.mean(band_rise)
                          + 0.45 * np.min(band_rise[[0, 4, 5]]))
        rows.append([
            float(strength),
            math.log10(float(np.max(flux[near])) + 1e-9),
            float(np.mean(log_bands[post, :2])),
            broadband,
            peak,
            float(np.mean(log_rms[post])),
            float(np.mean(log_rms[post_short])
                  - np.mean(log_rms[pre])),
        ])
    return np.array(rows, dtype=np.float64)


def _power_scores(features: np.ndarray,
                  reference: np.ndarray) -> np.ndarray:
    """Puissance 0..1, échelle robuste apprise sur les accents.

    Chaque trait est ramené par ses percentiles 20/90 : un trait
    saturé (pic limité à 1,0 par le mastering) ne peut pas écraser
    les autres, et le classement reste comparable entre accents et
    beats de la même musique. Jamais présenté comme une mesure
    absolue inter-morceaux.
    """
    if len(features) == 0:
        return np.empty(0)
    ref = reference if len(reference) >= 4 else features
    lo = np.percentile(ref, 20, axis=0)
    hi = np.percentile(ref, 90, axis=0)
    span = np.maximum(hi - lo, 1e-9)
    scaled = np.clip((features - lo) / span, 0.0, 1.25)
    raw = scaled @ np.array(POWER_WEIGHTS)
    # Recentrer sur la distribution des accents : le plus puissant
    # approche 1, un accent médian reste nettement en dessous.
    ref_raw = np.clip((ref - lo) / span, 0.0, 1.25) \
        @ np.array(POWER_WEIGHTS)
    base = float(np.percentile(ref_raw, 10))
    top = float(np.max(ref_raw))
    if top <= base:
        return np.clip(raw, 0.0, 1.0)
    return np.clip((raw - base) / (top - base), 0.0, 1.0)


def _moving_average(v: np.ndarray, width: int) -> np.ndarray:
    """Moyenne glissante centrée (zéro phase), O(n) par sommes cumulées."""
    if width <= 1 or len(v) == 0:
        return v.astype(np.float64, copy=True)
    pad = width // 2
    padded = np.pad(v, (pad, width - 1 - pad), mode="edge")
    csum = np.concatenate(([0.0], np.cumsum(padded, dtype=np.float64)))
    return (csum[width:] - csum[:-width]) / width


def _band_derivatives(x: np.ndarray) -> dict[str, np.ndarray]:
    """Dérivée d'enveloppe par bande : grave (kick) et médium (accent).

    Filtrage FFT zéro phase (Butterworth ordre 2 en magnitude) :
    aucune latence de filtre à compenser, seule l'attaque du son
    reste (BAND_LATENCY_S). Traitement par blocs avec recouvrement
    pour borner la mémoire sur les longues durées.
    """
    chunk = 120 * SR
    overlap = 2 * SR
    low = np.empty(len(x)); mid = np.empty(len(x))
    starts = list(range(0, len(x), chunk)) or [0]
    for start in starts:
        lo = max(0, start - overlap)
        hi = min(len(x), start + chunk + overlap)
        seg = x[lo:hi]
        spec = np.fft.rfft(seg)
        freqs = np.fft.rfftfreq(len(seg), 1 / SR)

        def lowpass(fc: float) -> np.ndarray:
            resp = 1.0 / np.sqrt(1.0 + (freqs / fc) ** 4)
            return np.fft.irfft(spec * resp, len(seg))

        low_seg = lowpass(160.0)
        mid_seg = lowpass(4000.0) - low_seg
        keep_lo = start - lo
        keep_hi = keep_lo + min(chunk, len(x) - start)
        low[start:start + (keep_hi - keep_lo)] = low_seg[keep_lo:keep_hi]
        mid[start:start + (keep_hi - keep_lo)] = mid_seg[keep_lo:keep_hi]
    out = {}
    for name, sig in (("kick", low), ("accent", mid)):
        env = _moving_average(np.abs(sig), max(1, int(0.004 * SR)))
        deriv = np.maximum(np.gradient(
            _moving_average(env, max(1, int(0.003 * SR)))) * SR, 0.0)
        # float32 : borne la mémoire sur les longues durées.
        out[name] = _moving_average(
            deriv, max(1, int(0.003 * SR))).astype(np.float32)
    return out


def _refine_onset(coarse_t: float, kind: str,
                  deriv: np.ndarray) -> float:
    """Début de montée d'enveloppe près du pic grossier biaisé.

    Le pic de dérivée retenu maximise dérivée x gaussienne centrée
    sur le temps attendu (pic grossier corrigé du biais de bande) :
    en pattern dense, un voisin en double-croche plus fort ne vole
    pas l'accent. Puis retour arrière jusqu'à 20 % du pic de
    dérivée (début de la montée, pas le pic), latence de bande
    soustraite.
    """
    expected = coarse_t - COARSE_BIAS_S[kind]
    centre = int(round(coarse_t * SR))
    lo = max(1, centre - int(ONSET_SEARCH_S * SR))
    hi = min(len(deriv) - 1, centre + int(ONSET_SEARCH_S * SR))
    if hi <= lo or float(np.max(deriv[lo:hi])) <= 0:
        return max(0.0, expected)
    best_i, best_score = lo, -1.0
    for i in range(lo, hi):
        if deriv[i] >= deriv[i - 1] and deriv[i] >= deriv[i + 1] \
                and deriv[i] > 0:
            dist = (i / SR - expected) / ONSET_SIGMA_S
            score = float(deriv[i]) * math.exp(-0.5 * dist * dist)
            if score > best_score:
                best_i, best_score = i, score
    if best_score < 0:
        best_i = lo + int(np.argmax(deriv[lo:hi]))
    threshold = 0.2 * float(deriv[best_i])
    j = best_i
    floor = max(0, best_i - int(0.07 * SR))
    while j > floor and deriv[j] > threshold:
        j -= 1
    if j + 1 < len(deriv) and deriv[j + 1] > deriv[j]:
        frac = (threshold - deriv[j]) / (deriv[j + 1] - deriv[j])
        onset = (j + float(frac)) / SR
    else:
        onset = j / SR
    return max(0.0, onset - BAND_LATENCY_S[kind])


def _date_accents(x: np.ndarray, coarse: list[list[Any]],
                  beats: list[float], downbeats: list[float],
                  phase: float, period: float, bpm_conf: float,
                  duration: float, silent: bool
                  ) -> tuple[list[list[Any]], list[float], list[float],
                             float, dict[str, Any]]:
    """Temps brut corrigé + recalage grille confiante, par accent.

    Retourne (accents étendus, beats, downbeats, phase, période,
    info grille). Si la grille issue de l'autocorrélation est
    décalée (médiane des écarts bruts > 12 ms : la phase par
    maximisation d'onsets échantillonnés au début de fenêtre STFT
    peut biaiser de quelques dizaines de ms), phase et période sont
    réajustées par régression robuste sur les onsets bruts assignés
    à leurs double-croches. Une grille déjà juste (Gojo : médiane
    +2 ms) n'est pas churnée. Recalage seulement si bpm_conf et
    l'ajustement des accents forts à la grille le justifient ;
    sinon t = t_brut, t_grille = null, conf basse.
    """
    if silent or not coarse:
        accents = [[a[0], a[1], a[2], a[0], None, None, 0.0]
                   for a in coarse]
        return accents, beats, downbeats, phase, period, {
            "subdivision": GRID_SUBDIVISION, "fit": 0.0,
            "snapped": 0, "merged": 0, "phase_shift_ms": 0,
            "fitted": False}
    derivs = _band_derivatives(x)
    raw = [min(duration, _refine_onset(a[0], a[2], derivs[a[2]]))
           for a in coarse]
    step = period / GRID_SUBDIVISION

    def deltas(ph: float, st: float) -> list[float]:
        return [t - (ph + round((t - ph) / st) * st) for t in raw]

    strong = [i for i, a in enumerate(coarse) if a[1] >= 0.5]
    phase_shift = 0.0
    fitted = False
    ds0 = deltas(phase, step)
    if bpm_conf >= GRID_MIN_BPM_CONF and len(raw) >= 8 \
            and float(np.median(np.abs(ds0))) > 0.012:
        idx = np.array([round((t - phase) / step) for t in raw],
                       dtype=np.float64)
        times = np.array(raw)
        weights = np.array([a[1] for a in coarse])
        coef = None
        for _ in range(4):  # IRLS Huber : les composites pèsent peu
            design = np.vstack([np.ones_like(idx), idx]).T
            root = np.sqrt(weights)
            coef, *_ = np.linalg.lstsq(design * root[:, None],
                                       times * root, rcond=None)
            resid = times - (coef[0] + coef[1] * idx)
            weights = np.array([a[1] for a in coarse]) * np.minimum(
                1.0, 0.025 / np.maximum(np.abs(resid), 1e-9))
        new_phase, new_step = float(coef[0]), float(coef[1])
        resid = times - (new_phase + new_step * idx)
        mad = float(np.median(np.abs(resid - np.median(resid))))
        if abs(new_step / step - 1.0) <= 0.02 \
                and abs(new_phase - phase) <= 0.5 * step \
                and mad <= 0.02 \
                and float(np.median(np.abs(resid))) \
                < float(np.median(np.abs(ds0))):
            fitted = True
            phase_shift = new_phase - phase
            down_mod = 0
            if beats and downbeats:
                down_mod = min(range(len(beats)),
                               key=lambda i: abs(beats[i]
                                                 - downbeats[0])) % 4
            phase, step = new_phase, new_step
            period = step * GRID_SUBDIVISION
            beats, beat_nums = [], []
            beat = 0
            while phase + beat * period < duration:
                if phase + beat * period >= 0:
                    beats.append(_r(phase + beat * period))
                    beat_nums.append(beat)
                beat += 1
            downbeats = [t for n, t in zip(beat_nums, beats)
                         if n % 4 == down_mod]
            phase = phase % period
    ds = deltas(phase, step)
    fit = (float(np.mean([abs(ds[i]) <= GRID_FIT_TOL_S for i in strong]))
           if strong else 0.0)
    confident = (bpm_conf >= GRID_MIN_BPM_CONF and len(strong) >= 4
                 and fit >= GRID_MIN_FIT)
    max_snap = min(0.45 * step, GRID_MAX_SNAP_S)
    accents: list[list[Any]] = []
    snapped = 0
    for a, t_raw, delta in zip(coarse, raw, ds):
        grid_t = t_raw - delta
        conf = bpm_conf * fit * max(
            0.0, 1.0 - abs(delta) / (0.5 * step)) if step > 0 else 0.0
        if confident and abs(delta) <= max_snap and 0 <= grid_t <= duration:
            t_final, t_grid = _r(grid_t), _r(grid_t)
            snapped += 1
        else:
            t_final, t_grid = _r(t_raw), None
            conf = min(conf, 0.25)
        accents.append([t_final, a[1], a[2], _r(t_raw), t_grid,
                        int(round(delta * 1000)), _r(conf, 2)])
    # Deux accents recalés sur le même point de grille = un seul
    # événement musical : garder le plus fort, compter la fusion.
    merged = 0
    dedup: dict[float, list[Any]] = {}
    rest: list[list[Any]] = []
    for a in accents:
        if a[4] is None:
            rest.append(a)
        elif a[4] in dedup:
            merged += 1
            if a[1] > dedup[a[4]][1]:
                dedup[a[4]] = a
        else:
            dedup[a[4]] = a
    accents = sorted(rest + list(dedup.values()), key=lambda a: a[0])
    info = {"subdivision": GRID_SUBDIVISION, "fit": _r(fit, 2),
            "snapped": snapped - merged, "merged": merged,
            "phase_shift_ms": int(round(phase_shift * 1000)),
            "fitted": fitted}
    return accents, beats, downbeats, phase, period, info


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


def _drop(rms: np.ndarray, accents: list, duration: float,
          beats: Optional[list[float]] = None) -> Optional[dict]:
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
    # Recaler sur l'accent fort le plus proche (±0,35 s). a[0] est le
    # temps final daté P0-1 (recalé grille si confiante) : le drop
    # tombe sur le beat, pas sur le pic grossier biaisé.
    near = [a for a in accents if abs(a[0] - best_t) <= 0.35]
    if near:
        best_t = max(near, key=lambda a: a[1])[0]
    out = {"t": _r(best_t), "gain": _r(best_gain, 2),
           "conf": _r(float(np.clip((best_gain - 1) / 2, 0.15, 0.95)), 2)}
    if beats:
        beat = min(range(len(beats)), key=lambda i: abs(beats[i] - best_t))
        if abs(beats[beat] - best_t) <= 0.35:
            out["beat"] = beat
    return out


def _recommendations(beats, downbeats, accents, drop, sections,
                     fps: float, duration: float,
                     bpm: float, accent_power=None,
                     max_shakes: Optional[int] = None
                     ) -> dict[str, Any]:
    def frame(t: float) -> float:
        return _r(round(t * fps) / fps)
    # P0-2 : classement beat par beat (cut_recommendations.py),
    # remplace la sélection gloutonne accents forts + downbeats.
    beat_rec = recommend_cuts(beats, downbeats, accents, drop,
                              sections, fps=fps, duration=duration,
                              bpm=bpm)
    cuts = beat_rec.pop("cuts_s")
    # Shakes : seulement les accents réellement les plus puissants.
    # L'ancien code prenait les 40 premiers accents >= 0,5 dans
    # l'ordre chronologique : sur l'edit officiel, les plus forts
    # de la fin étaient omis et la rotation (jusqu'à 2,4°) dépassait
    # très largement la recette validée (±0,55° moyen).
    powers = list(accent_power) if accent_power is not None else \
        [float(a[1]) for a in accents]
    if max_shakes is None:
        # ~10 sur un Short de 16 s, densité bornée sur les longs.
        max_shakes = int(max(5, min(40, round(duration / 1.6))))
    period = 60.0 / bpm if bpm > 0 else 0.5
    min_gap = min(0.40, max(0.24, 0.85 * period))
    ranked = sorted(
        ((float(p), float(a[0]), float(a[1]), str(a[2]))
         for a, p in zip(accents, powers)
         if a[1] >= 0.45 and p >= 0.45
         and a[0] <= duration - 0.45
         and not any(label == "outro" and start <= a[0] < end
                     for start, end, label, _e in sections)),
        reverse=True)
    chosen: list[tuple[float, float, float, str]] = []
    for item in ranked if max_shakes > 0 else []:
        if all(abs(item[1] - c[1]) >= min_gap for c in chosen):
            chosen.append(item)
        if len(chosen) >= max_shakes:
            break
    shakes = []
    for rank, (power, t, strength, kind) in enumerate(
            sorted(chosen, key=lambda c: -c[0]), start=1):
        # Amplitude visible mais proportionnelle : 5 px était
        # invisible (v4), 32 px puissant (v5) ; rotation dans la
        # recette Gojo validée, jamais 2,4°.
        shakes.append({
            "t": frame(t), "t_exact": _r(t),
            "power": _r(power, 2), "rank": rank,
            "type": "impact" if power >= 0.8 else "bass",
            "amp_px": int(round(16 + 20 * power)),
            "rot_deg": _r(0.28 + 0.37 * power, 2),
            "punch_pct": _r(3.5 + 5.5 * power, 1),
            "attack_s": 0.0,
            "decay_s": _r(0.15 + 0.09 * power, 2)})
    shakes.sort(key=lambda s: s["t_exact"])
    rec: dict[str, Any] = {
        "cuts_s": cuts,
        **beat_rec,
        "cut_rule": "changer de plan sur cuts_s (beats classés dans "
                    "beat_cuts + demi-beats forts), ±1 frame max ; "
                    "anticipations_16e signalées sans clip flash, "
                    "alerts = trous > 1,5 beat assumés",
        "shakes": shakes,
        "shake_rule": "plus puissants seulement, t_exact, "
                      "impact bref, amplitude proportionnelle",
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
                    max_accents: int = 80, sfx: bool = True,
                    max_sfx: int = 24,
                    max_shakes: Optional[int] = None
                    ) -> dict[str, Any]:
    _require_numpy()
    max_accents, max_sfx, max_shakes = _validate_params(
        fps, detail, max_accents, sfx, max_sfx, max_shakes)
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
    rms, flux, bass_raw, bands = _frames(x)
    onset = _norm(flux)
    bass = _norm(bass_raw)
    bpm, conf, candidates = _bpm(onset + 0.6 * bass)
    beats, downbeats, phase = _beat_grid(onset, bass, bpm, duration)
    coarse = _accents(flux, bass_raw, duration, max_accents)
    # P0-1 : datation corrigée par bande + recalage grille confiante.
    accents, beats, downbeats, phase, period, grid = _date_accents(
        x, coarse, beats, downbeats, phase, 60.0 / bpm, conf,
        duration, silent)
    if grid["fitted"]:
        bpm = 60.0 / period  # grille réajustée : BPM cohérent
    # Puissance réelle par accent et par beat, mesurée au temps
    # brut corrigé de l'accent (l'événement), pas au cut/clip.
    if silent or not accents:
        accent_power = np.zeros(len(accents))
        beat_power = [0.0 for _t in beats]
        accent_power_top: list[list[Any]] = []
    else:
        accent_features = _power_features(
            x, rms, flux, bands, [float(a[3]) for a in accents],
            [float(a[1]) for a in accents])
        accent_power = _power_scores(accent_features, accent_features)
        beat_strengths = []
        for t in beats:
            nearest = min(accents, key=lambda a: abs(a[0] - t))
            dist = abs(nearest[0] - t)
            beat_strengths.append(float(nearest[1]) * max(
                0.0, 1.0 - dist / max(period, 1e-9)))
        beat_features = _power_features(
            x, rms, flux, bands, [float(t) for t in beats],
            beat_strengths)
        beat_scores = _power_scores(beat_features, accent_features)
        beat_power = [_r(float(p), 2) for p in beat_scores]
        order = np.argsort(-accent_power)[:12]
        accent_power_top = [
            [accents[i][0], _r(float(accent_power[i]), 2)]
            for i in order]
    if silent:
        # Énergie relative d'un silence = 1 partout : sans ce garde,
        # _sections étiquetait « drop » et la rec proposait du texte.
        sections = [[0.0, _r(duration), "break", 0.0]]
        drop = None
    else:
        sections = _sections(rms, duration)
        drop = _drop(rms, accents, duration, beats)
    buckets = 120
    wave = []
    for i in range(buckets):
        seg = x[int(i * len(x) / buckets):int((i + 1) * len(x) / buckets)]
        wave.append(int(round(100 * float(np.max(np.abs(seg)))
                              if len(seg) else 0)))
    rec = _recommendations(beats, downbeats, accents, drop,
                           sections, fps, duration, bpm,
                           accent_power=accent_power,
                           max_shakes=max_shakes)
    if silent:
        rec["cuts_s"] = []
        rec["beat_cuts"] = []
        rec["half_beat_cuts"] = []
        rec["anticipations_16e"] = []
        rec["suppressed"] = []
        rec["build"] = None
        rec["alerts"] = []
        rec["shakes"] = []
        rec["velocity"] = []
        rec["text"] = []
    # SFX large bande : séparé, ne pollue ni grille ni cuts.
    sfx_events = detect_sfx(x, duration=duration,
                            max_sfx=max_sfx) if sfx and not silent \
        else []
    warn = []
    if silent:
        warn.append("silence (pic <= -80 dBFS) : BPM/drop non fiables")
    elif conf < 0.35:
        warn.append("bpm_conf faible : vérifier à l'oreille")
    if not silent and accents and grid["snapped"] == 0:
        warn.append("grille non confiante : accents au temps brut "
                    "corrigé, pas recalés (voir ecart_ms/conf)")
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "dur_s": _r(duration),
        "bpm": _r(bpm, 1), "bpm_conf": _r(conf, 2),
        "beat_s": _r(60 / bpm), "phase_s": _r(phase),
        "beats": beats, "downbeats": downbeats,
        "accents": accents,  # [t, force, type, t_brut, t_grille, ms, conf]
        "accents_legend": ACCENTS_LEGEND,
        "beat_power": beat_power,  # aligné sur beats
        "accent_power_top": accent_power_top,
        "power_legend": POWER_LEGEND,
        "sfx": sfx_events,           # [t, force, type, conf, dur_s]
        "sfx_legend": SFX_LEGEND,
        "grid": grid,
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
        result["method"] = (
            "flux spectral + grave 20-160 Hz, autocorrélation "
            "40-200 BPM, phase par maximisation onsets, accents "
            "datés au début de montée d'enveloppe par bande "
            "(latence compensée) puis recalés grille "
            "double-croches si confiante, drop par montée "
            "d'énergie soutenue recalée sur accent daté ; "
            "puissance par beat/accent (flux, grave, montée "
            "large bande, pic, RMS, contraste au temps réel) "
            "et shakes limités aux plus puissants ; sfx par "
            "onset spectral large bande outlier vs pattern "
            "(sub+présence+haut, platitude) et rampe de bruit "
            "lente whoosh/riser, hors grille et hors cuts")
    return result


def analyze_music(path: str | Path, *, start_s: float = 0.0,
                  duration_s: Optional[float] = None, fps: float = 30.0,
                  detail: str = "compact", max_accents: int = 80,
                  sfx: bool = True, max_sfx: int = 24,
                  max_shakes: Optional[int] = None,
                  ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    _require_numpy()
    max_accents, max_sfx, max_shakes = _validate_params(
        fps, detail, max_accents, sfx, max_sfx, max_shakes)
    if not _finite_number(start_s) or start_s < 0 or (
            duration_s is not None and (
                not _finite_number(duration_s)
                or not 0 < duration_s <= MAX_DURATION_S)):
        raise MusicAnalyzeError("invalid_argument",
                                "start_s/duration_s hors bornes.")
    file = Path(path)
    x = _decode(file, start_s, duration_s, ffmpeg)
    result = analyze_samples(x, fps=fps, detail=detail,
                             max_accents=max_accents, sfx=sfx,
                             max_sfx=max_sfx,
                             max_shakes=max_shakes)
    result["loud"] = _loudness(file, start_s, duration_s, ffmpeg)
    result["src"] = {"start_s": _r(start_s),
                     "exact_music_kept": True,
                     "note": "analyse seule, musique jamais modifiée"}
    return result
