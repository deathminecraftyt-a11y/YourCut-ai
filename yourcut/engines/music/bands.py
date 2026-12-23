"""Puissance par bande + types kick/snare/hat exposés (agent-04 P1).

``analyze.py`` calcule déjà 6 bandes de puissance en interne
(``POWER_BANDS``) mais ne les expose pas : l'IA reçoit un scalaire
``beat_power``/``accent_power_top`` et un type ``kick``/``accent``
seulement — impossible de distinguer une snare d'un hat, donc de
doser un shake « bass » ou un cut sur snare. Ce module, séparé
d'``analyze.py`` (zone sécurité agent 5, non touchée), mesure le
profil spectral aux temps d'accents déjà datés et classifie :

- ``kick``  : énergie concentrée 20-160 Hz (sub + grave) ;
- ``hat``   : énergie concentrée 6-10,5 kHz, peu de grave ;
- ``snare`` : bruit présence/haut (2-10,5 kHz) + corps 160-500 Hz ;
- ``accent``: le reste (mélodique, cowbell, impact large bande…).

Parts d'énergie intégrée par bande (somme des puissances FFT dans
la bande / total 20-10,5 kHz), fenêtre 2048 échantillons à
22 050 Hz posée sur l'onset, décroissance RMS 0-60 ms vs
120-240 ms en appui. ``conf`` = marge du critère gagnant, bornée
[0, 1] — heuristique transparente, pas une vérité perceptuelle :
un mix dense au même instant peut mélanger les profils.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Sequence

# Mêmes bandes que analyze.POWER_BANDS (copie locale pour ne pas
# coupler ce module aux internes d'analyze.py) :
# sub, grave, bas-médium, médium, présence, haut.
BANDS = ((20, 80), (80, 160), (160, 500), (500, 2000),
         (2000, 6000), (6000, 10500))
BAND_LEGEND = ("band_power_top=[t,[parts 20-80,80-160,160-500,"
               "500-2000,2000-6000,6000-10500 Hz],type,conf] "
               "type=kick|snare|hat|accent, parts d'énergie "
               "0..1 mesurées sur l'onset")
SR = 22050
WIN = 2048
_DECODE_MAX_S = 600.0
_FFMPEG_TIMEOUT_S = 120.0


def _clip01(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 2)


def classify_shares(shares: Sequence[float],
                    decay_db: Optional[float] = None) -> tuple:
    """(type, conf) depuis les 6 parts d'énergie d'un accent.

    ``decay_db`` : RMS 120-240 ms moins RMS 0-60 ms (négatif =
    décroissance rapide, typique hat/kick sec). Critères explicites,
    conf = marge normalisée du critère gagnant.
    """
    if len(shares) != len(BANDS):
        raise ValueError("6 parts de bande requises")
    sub, grave, corps, medium, presence, haut = (
        max(0.0, float(s)) for s in shares)
    low = sub + grave
    bruit = presence + haut
    # Scores continus par type, seuils = points de bascule.
    scores = {
        "kick": (low - 0.45) / 0.55,
        "hat": (haut - 0.40) / 0.50 + (0.10 if low < 0.15 else 0.0),
        "snare": (bruit - 0.35) / 0.65
                 + (0.15 if corps >= 0.08 else -0.35)
                 + (-0.20 if low >= 0.45 else 0.0),
    }
    if decay_db is not None and decay_db <= -12.0:
        scores["hat"] += 0.10   # décroissance très courte
        scores["kick"] += 0.05
    best = max(scores, key=lambda k: scores[k])
    if scores[best] <= 0:
        # Aucun critère franchi : accent générique ; conf d'autant
        # plus haute que le meilleur score est loin sous son seuil.
        return "accent", _clip01(
            0.55 + 0.45 * min(1.0, -scores[best]))
    conf = 0.55 + 0.45 * min(1.0, scores[best])
    return best, _clip01(conf)


def band_profiles(samples, times: Sequence[float], *,
                  sr: int = SR) -> list:
    """[[t, [6 parts], type, conf], ...] aux temps d'onset donnés.

    ``samples`` : mono float (numpy ou séquence), ``times`` en
    secondes relatives au début de ``samples``.
    """
    import numpy as np
    x = np.asarray(samples, dtype=np.float64)
    if x.ndim != 1 or len(x) == 0:
        raise ValueError("échantillons mono 1D requis")
    window = np.hanning(WIN)
    freqs = np.fft.rfftfreq(WIN, 1 / sr)
    masks = [(freqs >= lo) & (freqs < hi) for lo, hi in BANDS]
    out = []
    for t in times:
        start = max(0, int(round(float(t) * sr)))
        seg = x[start:start + WIN]
        if len(seg) < WIN:
            seg = np.pad(seg, (0, WIN - len(seg)))
        power = np.abs(np.fft.rfft(seg * window)) ** 2
        band_power = [float(power[mask].sum()) for mask in masks]
        total = sum(band_power)
        shares = [round(p / total, 3) if total > 0 else 0.0
                  for p in band_power]
        # Décroissance : RMS tardif (120-240 ms) vs attaque (0-60 ms).
        def rms_db(a_s: float, b_s: float):
            seg2 = x[start + int(a_s * sr):start + int(b_s * sr)]
            if len(seg2) < sr // 100:
                return None
            mean_sq = float(np.mean(seg2 ** 2))
            return 10.0 * math.log10(mean_sq) if mean_sq > 0 else None
        early, late = rms_db(0.0, 0.06), rms_db(0.12, 0.24)
        decay = (late - early) if early is not None \
            and late is not None else None
        kind, conf = classify_shares(shares, decay)
        out.append([round(float(t), 3), shares, kind, conf])
    return out


def decode_mono(path: Path, *, start_s: float = 0.0,
                duration_s: Optional[float] = None):
    """Décodage mono 22 050 Hz borné (même régime qu'analyze.py).

    Manifeste imbriqué/symlink refusés avant ffmpeg, whitelist
    file, caps stdout/stderr, timeout dur. Lève ``ValueError``
    sans chemin serveur.
    """
    import numpy as np
    from .._confinement import reject_nested_manifest
    from .._proc import ProcError, run_bounded
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("fichier musique introuvable ou lien refusé")
    try:
        reject_nested_manifest(path)
    except ValueError:
        raise ValueError(
            "playlist/manifest refusé : références imbriquées") from None
    dur = min(duration_s or _DECODE_MAX_S, _DECODE_MAX_S)
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-nostats",
           "-protocol_whitelist", "file"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.3f}"]
    cmd += ["-i", str(path), "-t", f"{dur:.3f}", "-vn",
            "-map", "0:a:0", "-ac", "1", "-ar", str(SR),
            "-f", "f32le", "-"]
    try:
        proc = run_bounded(
            cmd, timeout_s=_FFMPEG_TIMEOUT_S, binary=True,
            max_stdout_bytes=int(dur * SR * 4) + 1024 * 1024,
            max_stderr_bytes=1024 * 1024)
    except (OSError, ProcError) as exc:
        raise ValueError(f"décodage bandes impossible : {exc}") from exc
    raw = proc.stdout or b""
    if proc.returncode != 0 or len(raw) < SR // 2 * 4:
        raise ValueError("décodage bandes impossible (piste audio ?)")
    return np.frombuffer(raw[:len(raw) // 4 * 4],
                         dtype="<f4").astype(np.float64)


def enrich_result(result: dict, path: Path, *, start_s: float = 0.0,
                  duration_s: Optional[float] = None) -> dict:
    """Ajoute ``band_power_top``/``band_legend`` à un résultat
    music_analyze (aligné sur ``accent_power_top``). Échec de
    décodage = liste vide + warning explicite, jamais de faux type.
    """
    top = result.get("accent_power_top") or []
    result["band_legend"] = BAND_LEGEND
    if not top:
        result["band_power_top"] = []
        return result
    try:
        samples = decode_mono(path, start_s=start_s,
                              duration_s=duration_s)
        result["band_power_top"] = band_profiles(
            samples, [float(entry[0]) for entry in top])
    except Exception as exc:  # honnête : bandes absentes, dit pourquoi
        result["band_power_top"] = []
        warn = result.setdefault("warn", [])
        warn.append(f"bandes kick/snare/hat non mesurées : {exc}")
    return result
