"""Détection SFX large bande dans une musique, distincte des beats.

Contexte (démo SFX musique 2, 2026-12-22) : un impact/tir déjà
présent dans le mix avait été vu comme un simple accent/kick de
force 1,0, sans être identifié comme SFX. Ce module cherche donc
des événements *large bande* : montée simultanée grave (20-80 Hz),
présence (2-6 kHz) et haut (6-10,5 kHz), niveau absolu élevé dans
toutes les bandes et spectre plat (bruit), là où un kick n'a que le
grave, un cowbell que le médium et un hi-hat que le haut.

Distinction d'avec les accents musicaux : un événement qui se
répète à l'identique à chaque beat (kick+hat de batterie) est le
pattern musical, pas un SFX. Un candidat n'est retenu que s'il est
un outlier par rapport au pattern des candidats du morceau (score
nettement au-dessus de la médiane) ou si son profil est nouveau
(excès de sub et de platitude spectrale vs pattern), ou si le
morceau est épars (peu d'événements : SFX seul). Limite honnête :
un SFX répété à l'identique sur chaque beat d'un pattern dense est
indistinguable du pattern et sera absorbé dedans.

Types heuristiques (jamais une identification certaine dans un
mix) : ``impact`` (montée sub+présence+haut, type tir/boom
superposé), ``boom`` (sub dominant, decay grave long), ``pop``
(bruit large bande très court), ``whoosh``/``riser`` (rampe de
bruit lente, détecteur séparé), ``broadband`` (repli).

La détection est strictement séparée : elle ne touche ni à la
grille de beats, ni aux accents, ni aux cuts recommandés. Elle
sert à synchroniser un texte/shake sur le SFX déjà présent (ne
jamais ajouter un doublon par-dessus) ou à le signaler à l'IA.

Sortie compacte : ``[t, force, type, conf, dur_s]`` par événement,
``t`` = onset raffiné (début de montée), sauf whoosh/riser où
``t`` = pic de la rampe (point de synchronisation usuel).
"""

from __future__ import annotations

from typing import Any

import numpy as np

# SR doit rester celui d'analyze.py (décodage 22 050 Hz) ; pas
# d'import croisé pour éviter le cycle analyze <-> sfx.
SR = 22050


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _moving_average(v: np.ndarray, width: int) -> np.ndarray:
    if width <= 1 or len(v) == 0:
        return v.astype(np.float64, copy=True)
    pad = width // 2
    padded = np.pad(v, (pad, width - 1 - pad), mode="edge")
    csum = np.concatenate(([0.0], np.cumsum(padded, dtype=np.float64)))
    return (csum[width:] - csum[:-width]) / width

__all__ = ["detect_sfx", "SFX_LEGEND"]

SFX_LEGEND = ("sfx=[t,force,type,conf,dur_s] événements large bande "
              "distincts des beats/accents (cuts inchangés) ; "
              "t=onset, whoosh/riser t=pic de rampe ; type probable, "
              "pas une identification certaine dans un mix")

_WIN = 1024               # ~46 ms
_HOP = 256                # ~11,6 ms
_BANDS = ((20, 80), (80, 250), (250, 2000), (2000, 6000),
          (6000, 10500))
_MIN_DIST_S = 0.22
_SCORE_FLOOR = 0.42       # en dessous : pas un SFX large bande
_POOL_FLOOR = 0.30        # candidats du pattern musical
_POOL_MAX = 600


def _sfx_frames(x: np.ndarray):
    """Niveaux de bandes (dB), platitude spectrale, centroïde.

    STFT par blocs : mémoire bornée même sur 600 s.
    """
    n = max(1, (len(x) - _WIN) // _HOP + 1)
    window = np.hanning(_WIN)
    freqs = np.fft.rfftfreq(_WIN, 1 / SR)
    band_masks = [(freqs >= a) & (freqs < b) for a, b in _BANDS]
    flat_mask = (freqs >= 100) & (freqs <= 10000)
    levels = np.empty((n, len(_BANDS)))
    flat = np.empty(n)
    cent = np.empty(n)
    chunk = 2048
    for start in range(0, n, chunk):
        count = min(chunk, n - start)
        idx = (np.arange(_WIN)[None, :]
               + _HOP * np.arange(start, start + count)[:, None])
        idx = np.minimum(idx, len(x) - 1)
        mag = np.abs(np.fft.rfft(x[idx] * window, axis=1))
        power = mag ** 2
        for b, mask in enumerate(band_masks):
            levels[start:start + count, b] = 10 * np.log10(
                np.mean(power[:, mask], axis=1) + 1e-12)
        sp = mag[:, flat_mask] + 1e-9
        flat[start:start + count] = (
            np.exp(np.mean(np.log(sp), axis=1))
            / np.mean(sp, axis=1))
        cent[start:start + count] = (
            (mag * freqs).sum(axis=1) / (mag.sum(axis=1) + 1e-9))
    return levels, flat, cent


def _breadth(v: np.ndarray) -> np.ndarray:
    """Largeur de bande : moyenne + minimum des bandes extrêmes.

    Les extrêmes (sub, présence, haut) décident : un kick n'a pas
    de haut, un hi-hat n'a pas de sub, un impact a les trois.
    """
    ext = v[:, [0, 3, 4]]
    return 0.4 * v.mean(axis=1) + 0.6 * (
        0.5 * ext.mean(axis=1) + 0.5 * ext.min(axis=1))


def _peaks(score: np.ndarray, floor: float,
           min_dist: int) -> list[int]:
    """Pics locaux >= floor, distance minimale, plus forts d'abord."""
    cand = [i for i in range(2, len(score) - 2)
            if score[i] >= floor
            and score[i] == max(score[i - 2:i + 3])]
    cand.sort(key=lambda i: -score[i])
    blocked = np.zeros(len(score), dtype=bool)
    chosen = []
    for i in cand:
        if blocked[i]:
            continue
        chosen.append(i)
        lo = max(0, i - min_dist + 1)
        hi = min(len(score), i + min_dist)
        blocked[lo:hi] = True
        if len(chosen) >= _POOL_MAX:
            break
    return sorted(chosen)


def _decay_s(level_db: np.ndarray, i: int, drop_db: float = 15.0,
             max_s: float = 1.2) -> float:
    """Temps pour chuter de drop_db après le pic (plafonné)."""
    fps = SR / _HOP
    peak = float(np.max(level_db[i:i + 4])) if i < len(level_db) \
        else float(level_db[i])
    limit = min(len(level_db), i + int(max_s * fps))
    for j in range(i + 1, limit):
        if level_db[j] <= peak - drop_db:
            return (j - i) / fps
    return max_s


def _refine_onset(x: np.ndarray, frame_t: float) -> float:
    """Début de montée près du frame STFT (biais ~15 ms corrigé).

    Enveloppe passe-haut (différence) + niveau : le pic de dérivée
    dans [t-10 ms, t+60 ms], retour arrière à 25 % du pic.
    """
    lo = max(0, int((frame_t - 0.01) * SR))
    hi = min(len(x), int((frame_t + 0.08) * SR))
    if hi - lo < int(0.02 * SR):
        return max(0.0, frame_t + 0.012)
    seg = x[lo:hi]
    hp = np.abs(np.diff(seg, prepend=seg[0]))
    env = _moving_average(hp, max(1, int(0.002 * SR))) \
        + 0.5 * _moving_average(np.abs(seg), max(1, int(0.002 * SR)))
    deriv = np.maximum(np.gradient(
        _moving_average(env, max(1, int(0.003 * SR)))), 0.0)
    search_hi = min(len(deriv), int(0.07 * SR))
    peak = int(np.argmax(deriv[:search_hi]))
    if deriv[peak] <= 0:
        return max(0.0, frame_t + 0.012)
    threshold = 0.25 * deriv[peak]
    j = peak
    while j > 0 and deriv[j] > threshold:
        j -= 1
    return max(0.0, (lo + j) / SR)


def _sharp_sfx(x: np.ndarray, levels: np.ndarray, flat: np.ndarray,
               duration: float) -> list[list[Any]]:
    """Impacts/booms/pops : onset spectral large bande + outlier."""
    fps = SR / _HOP
    ref = float(np.percentile(levels, 99.9))
    nl = np.clip(1.0 - (ref - levels) / 45.0, 0.0, 1.0)
    rise = np.zeros_like(levels)
    rise[2:] = np.maximum(levels[2:] - levels[:-2], 0.0)
    nr = np.clip(rise / 12.0, 0.0, 1.0)
    lvl = _breadth(nl)
    score = 0.55 * lvl + 0.25 * _breadth(nr) + 0.20 * flat
    pool = _peaks(score, _POOL_FLOOR, int(_MIN_DIST_S * fps))
    if not pool:
        return []
    pool_scores = np.array([score[i] for i in pool])
    # Pattern = moitié supérieure des candidats (les événements
    # musicaux forts répétés) ; la médiane totale serait tirée vers
    # le bas par les accents faibles entre beats.
    strong = [i for i in pool
              if score[i] >= np.median(pool_scores)]
    strong_scores = np.array([score[i] for i in strong])
    baseline = float(np.median(strong_scores))
    mad = float(np.median(np.abs(strong_scores - baseline)))
    med_profile = np.median(nl[strong], axis=0)
    med_flat = float(np.median(flat[strong]))
    sparse = len(pool) < 8
    track_peak = float(np.max(np.abs(x))) + 1e-12
    hi_level = _moving_average(levels[:, 3:].mean(axis=1), 3)
    sub_level = _moving_average(levels[:, 0], 3)
    out: list[list[Any]] = []
    for i in pool:
        s = float(score[i])
        # Large bande réel : niveau dans le sub ET le haut, pas
        # seulement une montée depuis le silence.
        if s < _SCORE_FLOOR or lvl[i] < 0.30 or nl[i, 0] < 0.25 \
                or max(nl[i, 3], nl[i, 4]) < 0.15:
            continue
        novelty = 0.5 * max(0.0, float(nl[i, 0] - med_profile[0])) \
            + 0.5 * max(0.0, float(flat[i] - med_flat))
        margin = s - (baseline + max(0.09, 3.0 * mad))
        if not sparse and margin < 0 and not (
                novelty >= 0.12 and s >= 0.55
                and s >= baseline - 0.02):
            continue  # pattern musical régulier, pas un SFX
        if sparse:
            margin = s - _SCORE_FLOOR + 0.05
        dur_hi = _decay_s(hi_level, i)
        dur_sub = _decay_s(sub_level, i)
        rise_sub, rise_pres, rise_high = (float(rise[i, 0]),
                                          float(rise[i, 3]),
                                          float(rise[i, 4]))
        if dur_hi <= 0.13 and rise_sub < 6.0 \
                and nl[i, 0] < nl[i, 3] + 0.35:
            kind = "pop"
            dur = dur_hi
        elif nl[i, 0] - nl[i, 3] >= 0.5 and dur_sub >= 0.5 \
                and dur_hi <= 0.2:
            # Boom cinématique : clic bref + sub très long. Un
            # impact dans un mix garde présence/haut soutenus.
            kind = "boom"
            dur = dur_sub
        elif nl[i, 0] >= 0.55 and nl[i, 0] - nl[i, 3] >= 0.38 \
                and not (rise_pres >= 8.0 and rise_high >= 8.0):
            kind = "boom"
            dur = dur_sub
        elif (rise_sub >= 6.0 and rise_pres >= 6.0
                and rise_high >= 5.0) or (
                rise_pres >= 8.0 and rise_high >= 8.0
                and nl[i, 0] >= 0.6):
            kind = "impact"
            dur = max(min(dur_hi, 0.8), min(dur_sub, 0.6))
        elif nl[i, 0] - nl[i, 3] >= 0.38:
            kind = "boom"
            dur = dur_sub
        else:
            kind = "broadband"
            dur = dur_hi
        t = _refine_onset(x, i / fps)
        seg = x[int(t * SR):int(t * SR) + int(0.12 * SR)]
        peak_ratio = float(np.max(np.abs(seg))) / track_peak \
            if len(seg) else 0.0
        force = float(np.clip(
            0.7 * (s - 0.30) / 0.55 + 0.3 * peak_ratio, 0.05, 1.0))
        conf = float(np.clip(
            0.45 + 1.6 * margin + 0.25 * (float(flat[i]) - 0.4)
            + 0.8 * novelty, 0.35, 0.95))
        if novelty >= 0.12:
            conf = max(conf, float(np.clip(
                0.5 + 0.8 * (novelty - 0.12), 0.5, 0.8)))
        out.append([_r(min(t, duration)), _r(force, 2), kind,
                    _r(conf, 2), _r(dur, 2)])
    return out


def _slow_sfx(levels: np.ndarray, flat: np.ndarray,
              cent: np.ndarray, duration: float) -> list[list[Any]]:
    """Whoosh/riser : rampe lente de bruit médium/haut.

    Une montée musicale (build/drop) est franche (< 0,16 s de
    20 % à 80 % du gain) ; un whoosh monte en >= 0,16 s avec un
    spectre plat et un centroïde haut.
    """
    fps = SR / _HOP
    width = max(1, int(0.2 * fps))
    noise = _moving_average(levels[:, 3:].mean(axis=1), width)
    flat_s = _moving_average(flat, width)
    cent_s = _moving_average(cent, width)
    ref = float(np.percentile(levels, 99.9))
    nl_pres = np.clip(1.0 - (ref - levels[:, 3]) / 45.0, 0.0, 1.0)
    half = int(0.4 * fps)
    cand = []
    for i in range(int(1.0 * fps), len(noise) - 2):
        if noise[i] < np.max(noise[max(0, i - half):i + half]):
            continue
        base = float(np.min(noise[i - int(1.0 * fps):
                                   i - int(0.1 * fps)]))
        gain = float(noise[i]) - base
        if gain < 9.0 or flat_s[i] < 0.38 or cent_s[i] < 1400 \
                or nl_pres[i] < 0.12:
            continue
        lo_t = base + 0.2 * gain
        hi_t = base + 0.8 * gain
        j80 = i
        while j80 > 0 and noise[j80] > hi_t:
            j80 -= 1
        j20 = j80
        while j20 > 0 and noise[j20] > lo_t:
            j20 -= 1
        rise_time = (j80 - j20) / fps
        if rise_time < 0.16 or j20 / fps < 0.3:
            continue
        # Chute après le pic : un build/drop musical reste haut,
        # un whoosh/riser retombe (ou se coupe) après son pic.
        after = noise[i + int(0.4 * fps):i + int(0.7 * fps)]
        if len(after) and float(np.mean(after)) > noise[i] - 4.0:
            continue
        cand.append((gain, i, rise_time, j20))
    # Distance minimale 0,8 s, gains les plus forts d'abord.
    chosen: list[tuple[float, int, float, int]] = []
    for item in sorted(cand, reverse=True):
        if all(abs(item[1] - c[1]) > int(0.8 * fps) for c in chosen):
            chosen.append(item)
    if len(chosen) >= 6:
        # Rampes répétées = builds du pattern ; garder les outliers.
        med_gain = float(np.median([c[0] for c in chosen]))
        chosen = [c for c in chosen if c[0] >= med_gain + 5.0]
    out: list[list[Any]] = []
    for gain, i, rise_time, j20 in chosen:
        cent_start = float(cent_s[max(0, j20)])
        cut = noise[min(len(noise) - 1, i + int(0.15 * fps))] \
            <= noise[i] - 0.5 * gain
        kind = "riser" if cut or (rise_time >= 0.55
                                  and cent_start > 0
                                  and cent_s[i] >= 1.35 * cent_start) \
            else "whoosh"
        dur = rise_time + _decay_s(noise, i, drop_db=0.5 * gain,
                                   max_s=1.5)
        # Gain plafonné : une base quasi silencieuse gonfle le dB
        # sans rendre le whoosh plus certain.
        force = float(np.clip(0.3 + 0.02 * min(gain, 20.0)
                              + 0.4 * float(nl_pres[i]), 0.05, 1.0))
        conf = float(np.clip(0.35 + 0.015 * min(gain, 20.0)
                             + 0.3 * (float(flat_s[i]) - 0.38),
                             0.35, 0.72))
        out.append([_r(min(i / fps, duration)), _r(force, 2), kind,
                    _r(conf, 2), _r(dur, 2)])
    return out


def detect_sfx(x: np.ndarray, *, duration: float,
               max_sfx: int = 24) -> list[list[Any]]:
    """Événements SFX large bande, triés par temps.

    Ne modifie rien d'autre : l'appelant garde beats/accents/cuts
    tels quels, que la détection soit activée ou non.
    """
    if duration < 1.0 or float(np.max(np.abs(x))) <= 1e-4:
        return []
    levels, flat, cent = _sfx_frames(x)
    sharp = _sharp_sfx(x, levels, flat, duration)
    slow = [s for s in _slow_sfx(levels, flat, cent, duration)
            if all(abs(s[0] - h[0]) > 0.35 for h in sharp)]
    events = sorted(sharp + slow, key=lambda s: s[0])
    if len(events) > max_sfx:
        events = sorted(
            sorted(events, key=lambda s: -s[1])[:max_sfx],
            key=lambda s: s[0])
    return events
