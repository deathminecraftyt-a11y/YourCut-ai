"""Rendu des paramètres fins d'effets Short (P0-4, 2026-12-22).

Traduit les paramètres validés par ``core.operations``
(``resolve_effect_params``) en filtres FFmpeg déterministes :
shake (amplitude/fréquence/decay/seed, overscan proportionnel),
punch_zoom (pic %/decay), velocity_curve (graph U/ease par segments
linéaires de vitesse, inverse quadratique exacte par segment, audio
segmenté atempo), reframe_fill fond flou (graphe split/overlay).

Velocity : le profil de vitesse v(u), u=t/D, est échantillonné en
``_SEGMENTS`` segments ; sur chaque segment la vitesse est linéaire
entre les échantillons, donc le temps source s(t) est quadratique et
son inverse (pour ``setpts``) est exacte par segment. La durée source
consommée est l'intégrale trapézoïdale du profil échantillonné —
c'est elle qui borne l'entrée FFmpeg, jamais une autre formule.
Courbes : linear (a→b), u (quadratique par moitié a/mid/b : rapide,
lent au centre, rapide), ease_in/out/in_out (v = a+(b-a)·ease(u)).
"""
from __future__ import annotations

import math
from typing import Mapping

from yourcut.core.operations import resolve_effect_params

__all__ = [
    "shake_filters", "punch_filters", "velocity_profile",
    "velocity_source_duration", "velocity_setpts",
    "velocity_audio_graph", "reframe_blur_graph",
    "velocity_params",
]

_SEGMENTS = 8


def _even(value: float) -> int:
    return max(2, int(round(value)) // 2 * 2)


def shake_filters(params: Mapping, width: int, height: int) -> list[str]:
    """Overscan proportionnel : marge ≥ amplitude de chaque côté."""
    amp = float(params["amplitude_px"])
    freq = float(params["frequency_hz"])
    decay = float(params["decay"])
    seed = int(params.get("seed", 0))
    over = 1 + 2 * amp / min(width, height) + 0.02
    if over > 1.60:
        raise ValueError(
            f"shake amplitude_px={amp:g} trop grande pour "
            f"{width}x{height} (overscan {over:.2f}× > 1,60×) ; "
            "réduire amplitude_px, refus plutôt que bord révélé")
    # Seed = phases déterministes (angle d'or), jamais de hasard :
    # même seed + mêmes paramètres = même rendu, frame pour frame.
    phase_x = (seed * 2.399963) % (2 * math.pi)
    phase_y = (seed * 1.700000 + 0.9) % (2 * math.pi)
    env = f"exp(-{decay:.4f}*t)" if decay else "1"
    return [
        f"scale={_even(width * over)}:{_even(height * over)}",
        f"crop={width}:{height}"
        f":x='(iw-ow)/2+{amp:.2f}*{env}"
        f"*sin(2*PI*{freq:.3f}*t+{phase_x:.4f})'"
        f":y='(ih-oh)/2+{amp * 0.7:.2f}*{env}"
        f"*cos(2*PI*{freq * 1.31:.3f}*t+{phase_y:.4f})'",
    ]


def punch_filters(params: Mapping, width: int, height: int) -> list[str]:
    peak = float(params["peak_pct"]) / 100.0
    decay = float(params["decay"])
    zoom = f"(1+{peak:.4f}*exp(-{decay:.4f}*t))"
    return [
        f"scale=w='trunc({width}*{zoom}/2)*2'"
        f":h='trunc({height}*{zoom}/2)*2':eval=frame",
        f"crop={width}:{height}", "setsar=1",
    ]


def velocity_params(intensity: float, params: Mapping) -> dict:
    return resolve_effect_params("velocity_curve", intensity, params)


def _speed_at(p: Mapping, u: float) -> float:
    a, b, curve = p["speed_from"], p["speed_to"], p["curve"]
    if curve == "u":
        # Graph U : v(0)=a, v(0,5)=mid (lent au centre), v(1)=b.
        m = p["speed_mid"]
        if u < 0.5:
            return m + (a - m) * (1 - 2 * u) ** 2
        return m + (b - m) * (2 * u - 1) ** 2
    if curve == "ease_in":
        e = u * u
    elif curve == "ease_out":
        e = 1 - (1 - u) ** 2
    elif curve == "ease_in_out":
        e = u * u * (3 - 2 * u)
    else:
        e = u
    return a + (b - a) * e


def velocity_profile(p: Mapping, duration_s: float):
    """Segments [(t0, t1, v0, v1, s0, s1)] sortie→source échantillonnés."""
    segments = []
    s = 0.0
    for i in range(_SEGMENTS):
        u0, u1 = i / _SEGMENTS, (i + 1) / _SEGMENTS
        t0, t1 = duration_s * u0, duration_s * u1
        v0, v1 = _speed_at(p, u0), _speed_at(p, u1)
        s1 = s + (v0 + v1) / 2 * (t1 - t0)
        segments.append((t0, t1, v0, v1, s, s1))
        s = s1
    return segments


def velocity_source_duration(p: Mapping, duration_s: float) -> float:
    return velocity_profile(p, duration_s)[-1][5]


def velocity_setpts(p: Mapping, duration_s: float) -> str:
    """Expression setpts : temps source (s) -> temps sortie /TB.

    Inverse quadratique exacte par segment de vitesse linéaire ;
    ``((PTS-STARTPTS)*TB)`` = secondes source (TB jamais inversé,
    régression « suite de photos » du 2026-12-22).
    """
    segments = velocity_profile(p, duration_s)
    src = "((PTS-STARTPTS)*TB)"
    expr = f"{duration_s:.6f}"
    for t0, t1, v0, v1, s0, s1 in reversed(segments):
        dt = t1 - t0
        if abs(v1 - v0) < 1e-9:
            seg = f"({t0:.6f}+({src}-{s0:.6f})/{v0:.6f})"
        else:
            # s-s0 = v0·τ + (v1-v0)·τ²/(2·dt) ; τ = inverse quadratique.
            seg = (f"({t0:.6f}+{dt:.6f}/({v1 - v0:.6f})"
                   f"*(-{v0:.6f}+sqrt(max(0\\,{v0 * v0:.6f}"
                   f"+2*({v1 - v0:.6f})*({src}-{s0:.6f})"
                   f"/{dt:.6f}))))")
        expr = f"if(lt({src},{s1:.6f}),{seg},{expr})"
    return f"setpts='{expr}/TB'"


def _atempo_chain(tempo: float) -> list[str]:
    chain = []
    while tempo > 2.0:
        chain.append("atempo=2.0")
        tempo /= 2.0
    while tempo < 0.5:
        chain.append("atempo=0.5")
        tempo /= 0.5
    chain.append(f"atempo={tempo:.6f}")
    return chain


def velocity_audio_graph(p: Mapping, duration_s: float,
                         label_in: str, label_out: str,
                         tail: list[str]) -> list[str]:
    """Audio segmenté : asplit→atrim/atempo (vitesse moyenne exacte
    par segment, durée totale conservée)→concat→queue (gain/fades)."""
    segments = velocity_profile(p, duration_s)
    n = len(segments)
    parts = [f"[{label_in}]asplit={n}"
             + "".join(f"[{label_out}s{i}]" for i in range(n))]
    for i, (t0, t1, _v0, _v1, s0, s1) in enumerate(segments):
        tempo = (s1 - s0) / (t1 - t0)
        chain = [f"atrim={s0:.6f}:{s1:.6f}", "asetpts=PTS-STARTPTS",
                 *_atempo_chain(tempo)]
        parts.append(f"[{label_out}s{i}]" + ",".join(chain)
                     + f"[{label_out}o{i}]")
    joined = "".join(f"[{label_out}o{i}]" for i in range(n))
    tail_chain = ",".join(tail) if tail else "anull"
    parts.append(f"{joined}concat=n={n}:v=0:a=1,{tail_chain}[{label_out}]")
    return parts


def reframe_blur_graph(params: Mapping, width: int, height: int,
                       label_in: str, label_out: str) -> list[str]:
    """Fond flou plein cadre + sujet fit centré, jamais zoomé/coupé."""
    sigma = float(params.get("blur_sigma", 24.0))
    focal_x = float(params.get("focal_x", 0.5))
    focal_y = float(params.get("focal_y", 0.5))
    return [
        f"[{label_in}]split=2[{label_out}bg][{label_out}fg]",
        f"[{label_out}bg]scale={width}:{height}"
        ":force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
        f":x='(iw-ow)*{focal_x:.4f}':y='(ih-oh)*{focal_y:.4f}',"
        f"gblur=sigma={sigma:.1f},eq=brightness=-0.08[{label_out}blur]",
        f"[{label_out}fg]scale={width}:{height}"
        f":force_original_aspect_ratio=decrease[{label_out}fit]",
        f"[{label_out}blur][{label_out}fit]"
        f"overlay=(W-w)/2:(H-h)/2[{label_out}]",
    ]
