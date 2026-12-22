"""Recommandations de cuts beat par beat (P0-2, edit Gojo 2026-12-22).

Remplace la sélection gloutonne « accents forts + downbeats » qui
laissait un accent faible bloquer des kicks plus forts 200-300 ms plus
tard et ignorait les beats faibles du build (clip mou de 2,93 s avant
le drop sur le fichier Gojo). Ici, CHAQUE beat de la grille est classé
couper / ne pas couper avec une raison explicite, les demi-beats forts
sont proposés, les anticipations en double-croche (16e) sont signalées
sans proposer de clip flash, et aucun trou > 1 beat ne passe sans
alerte. Un kick fort est toujours préféré à l'accent faible qui le
précède de peu.

Module pur (aucun numpy, aucun décodage) : il consomme la sortie de
``analyze.py`` (beats/downbeats/accents/drop/sections) et ne touche
pas à la datation des accents (zone P0-1). Coordination avec P0-1 :
un accent peut être ``[t, force, type]`` (format actuel) ou un dict
``{"t": ..., "t_grid": ..., "strength"/"force": ..., "kind"/"type":
...}`` ; quand ``t_grid`` (temps recalé sur la grille) est présent,
c'est lui qui sert à l'assignation, jamais le temps brut biaisé.
"""

from __future__ import annotations

import math
from typing import Any, Optional

__all__ = ["recommend_cuts", "REASON_LEGEND"]

#: Légende des codes raison (sortie compacte : codes, pas de phrases
#: répétées à chaque beat — économie de tokens pour l'IA).
REASON_LEGEND = {
    "drop": "beat du drop : cut obligatoire",
    "downbeat": "downbeat (temps 1 de la mesure)",
    "kick_fort": "kick fort sur le beat",
    "accent_fort": "accent fort sur le beat",
    "accent": "accent suffisant sur le beat",
    "build": "build avant drop : cut même si l'accent est faible "
             "(évite le clip mou pré-drop)",
    "anti_trou": "cut forcé : sinon trou > 1 beat (clip trop long)",
    "hook": "premier beat : accroche",
    "faible": "accent trop faible sur ce beat : pas de cut",
    "break_faible": "section break faible : pas de cut",
    "outro_faible": "outro en décroissance : dernier clip tenu, "
                    "pas de cut",
    "demi_beat_fort": "demi-beat fort proposé en cut",
    "anticipation_16e": "anticipation double-croche signalée, "
                        "pas de clip flash proposé",
    "kick_fort_prefere": "accent faible écarté : un kick plus fort "
                         "suit de peu, c'est lui qu'on coupe",
}

# Seuils (heuristiques mesurées sur l'edit Gojo, forces normalisées
# 0..1 par l'analyseur ; voir PROBLEME §2).
CUT_STRENGTH = 0.35        # accent suffisant pour couper un beat
BREAK_CUT_STRENGTH = 0.55  # en section break, exiger plus fort
STRONG_STRENGTH = 0.75     # accent/kick « fort »
HALF_BEAT_STRENGTH = 0.70  # demi-beat proposé seulement s'il est fort
ANTICIPATION_STRENGTH = 0.55
BUILD_MIN_STRENGTH = 0.20  # dans le build, même faible on coupe
KICK_PREFER_WINDOW_S = 0.35
KICK_PREFER_MARGIN = 0.15


def _r(x: float, n: int = 3) -> float:
    return round(float(x), n)


def _accent_fields(accent: Any) -> Optional[tuple[float, float, str]]:
    """(temps grille, force, type) depuis les deux formats d'accent."""
    if isinstance(accent, dict):
        t = accent.get("t_grid", accent.get("t"))
        strength = accent.get("strength", accent.get("force", 0.0))
        kind = accent.get("kind", accent.get("type", "accent"))
    elif isinstance(accent, (list, tuple)) and len(accent) >= 2:
        t, strength = accent[0], accent[1]
        kind = accent[2] if len(accent) > 2 else "accent"
    else:
        return None
    if not (isinstance(t, (int, float)) and math.isfinite(t)
            and isinstance(strength, (int, float))
            and math.isfinite(strength)):
        return None
    return float(t), float(strength), str(kind)


def _section_at(sections: list, t: float) -> tuple[str, float]:
    for start, end, label, energy in sections or []:
        if start <= t < end:
            return str(label), float(energy)
    return "groove", 0.0


def recommend_cuts(beats: list, downbeats: list, accents: list,
                   drop: Optional[dict], sections: list,
                   *, fps: float, duration: float,
                   bpm: float) -> dict[str, Any]:
    """Classe chaque beat et propose les cuts (quantifiés à la frame).

    Retourne un dict prêt à fusionner dans ``rec`` de music_analyze :
    ``cuts_s`` (beats + demi-beats forts retenus), ``beat_cuts``
    ([beat, t, cut 0/1, code raison, force] pour CHAQUE beat),
    ``half_beat_cuts``, ``anticipations_16e``, ``suppressed``
    (accents faibles écartés au profit d'un kick fort), ``build``
    (fenêtre pré-drop signalée ou None), ``alerts`` (trous > 1 beat
    non comblés, jamais silencieux) et ``reason_legend``.
    """
    def frame(t: float) -> float:
        return _r(round(t * fps) / fps)

    period = 60.0 / bpm if bpm and bpm > 0 else 0.5
    beats = [float(t) for t in beats or []]
    downbeat_set = {round(float(t), 3) for t in downbeats or []}
    parsed = [a for a in (_accent_fields(x) for x in accents or [])
              if a is not None]
    parsed.sort()

    # Beat du drop : beat de grille le plus proche du drop mesuré
    # (le drop brut peut être daté après le kick, cf. P0-1).
    drop_beat = None
    if drop and beats:
        drop_beat = min(range(len(beats)),
                        key=lambda i: abs(beats[i] - float(drop["t"])))
        if abs(beats[drop_beat] - float(drop["t"])) > period:
            drop_beat = None

    # Fenêtre build : les 4 beats avant le drop, signalée quand les
    # accents y sont nettement plus faibles qu'après le drop (cas
    # Gojo : 0,28-0,47 contre kicks 0,84-1,0) ou quand une section
    # « build » la recouvre. C'est là que la sélection gloutonne
    # laissait le trou de 2,93 s.
    build = None
    if drop_beat is not None and drop_beat >= 1:
        lo = max(0, drop_beat - 4)
        t_lo, t_hi = beats[lo], beats[drop_beat]
        in_win = [s for t, s, _k in parsed if t_lo - period / 2 <= t < t_hi]
        after = [s for t, s, _k in parsed
                 if t_hi <= t < t_hi + 4 * period]
        labelled = any(label == "build" and start < t_hi and end > t_lo
                       for start, end, label, _e in sections or [])
        weaker = bool(in_win and after
                      and max(in_win) < max(after) - 0.2)
        if labelled or weaker:
            build = {"from_s": frame(t_lo), "to_s": frame(t_hi),
                     "beats": [lo, drop_beat - 1],
                     "reason": "build pré-drop : accents faibles, "
                               "couper chaque beat quand même"}

    def in_build(i: int) -> bool:
        return build is not None and build["beats"][0] <= i <= build["beats"][1]

    # Force « sur le beat » : accent le plus fort à ±1/2 beat, pondéré
    # par la distance (un accent de double-croche voisin compte, mais
    # moins qu'un accent pile sur le beat). On prend le MAX, jamais le
    # premier venu : un faible ne bloque plus un kick fort proche.
    def beat_strength(i: int) -> tuple[float, str]:
        best, kind = 0.0, "accent"
        for t, s, k in parsed:
            dist = abs(t - beats[i])
            if dist <= period / 2:
                weighted = s * (1.0 - 0.5 * dist / (period / 2))
                if weighted > best:
                    best, kind = weighted, k
        return best, kind

    beat_cuts: list[list[Any]] = []

    for i, t in enumerate(beats):
        label, _energy = _section_at(sections, t)
        strength, kind = beat_strength(i)
        is_down = round(t, 3) in downbeat_set
        is_last = i == len(beats) - 1
        outro_like = label in ("outro", "break") and (
            drop_beat is None or i > drop_beat)

        if i == drop_beat:
            cut, reason = True, "drop"
        elif i == 0:
            cut, reason = True, "hook"
        elif outro_like and (strength < CUT_STRENGTH or is_last):
            # Fin de musique en décroissance : tenir le dernier clip
            # est un choix, mais le trou éventuel sera alerté.
            cut = False
            reason = ("outro_faible" if label == "outro" or is_last
                      or t >= duration - period else "break_faible")
        elif in_build(i) and strength >= BUILD_MIN_STRENGTH:
            cut, reason = True, "build"
        elif strength >= STRONG_STRENGTH:
            cut = True
            reason = "kick_fort" if kind == "kick" else "accent_fort"
        elif is_down and strength >= BUILD_MIN_STRENGTH:
            cut, reason = True, "downbeat"
        elif label == "break" and strength < BREAK_CUT_STRENGTH:
            cut, reason = False, "break_faible"
        elif strength >= CUT_STRENGTH:
            cut, reason = True, "accent"
        else:
            cut = False
            reason = "break_faible" if label == "break" else "faible"

        beat_cuts.append([i, frame(t), 1 if cut else 0, reason,
                          _r(strength, 2)])

    # Accents hors beat : assignés à la subdivision de grille la plus
    # proche (demi-beat = +1/2, double-croches = +1/4 et +3/4).
    half_beat_cuts: list[list[Any]] = []
    anticipations: list[list[Any]] = []
    suppressed: list[list[Any]] = []
    if beats:
        phase = beats[0]
        for t, s, k in parsed:
            pos = (t - phase) / period
            nearest_beat = round(pos)
            # Sur un beat : déjà classé ci-dessus. Tolérance élargie
            # pour les kicks : leur datation brute peut accuser
            # ~100 ms de retard (biais P0-1) sans être une
            # anticipation double-croche.
            tol = 0.22 if k == "kick" else 0.13
            if abs(pos - nearest_beat) <= tol:
                continue
            frac = pos - math.floor(pos)
            beat_idx = math.floor(pos)
            # Kick fort qui suit de peu : il gagne, l'accent faible
            # qui le précède ne propose aucun cut (anti-glouton).
            stronger_kick = next(
                (kt for kt, ks, kk in parsed
                 if kk == "kick" and 0 < kt - t <= KICK_PREFER_WINDOW_S
                 and ks >= s + KICK_PREFER_MARGIN), None)
            if stronger_kick is not None and s < STRONG_STRENGTH:
                suppressed.append([frame(t), _r(s, 2),
                                   "kick_fort_prefere",
                                   frame(stronger_kick)])
                continue
            if abs(frac - 0.5) <= 0.13:
                if s >= HALF_BEAT_STRENGTH:
                    half_t = phase + (beat_idx + 0.5) * period
                    if 0 < half_t < duration:
                        half_beat_cuts.append(
                            [_r(beat_idx + 0.5, 1), frame(half_t),
                             _r(s, 2), "demi_beat_fort"])
            elif s >= ANTICIPATION_STRENGTH:
                # Double-croche (1/4 ou 3/4) : signalée pour que l'IA
                # sache qu'elle existe, jamais proposée en cut
                # (clip flash d'1/4 de beat).
                anticipations.append([frame(t), _r(s, 2),
                                      "anticipation_16e"])

    # Dédoublonner les demi-beats (deux accents sur le même demi-beat :
    # garder le plus fort).
    by_half: dict[float, list] = {}
    for entry in half_beat_cuts:
        if entry[0] not in by_half or entry[2] > by_half[entry[0]][2]:
            by_half[entry[0]] = entry
    half_beat_cuts = [by_half[k] for k in sorted(by_half)]

    # Réparation anti-trou : aucun clip > 1,5 beat en section active.
    # Si un trou subsiste (beats faibles sautés, demi-beat absent), on
    # rallume le beat intermédiaire le plus fort avec la raison
    # anti_trou. Les trous non réparables (break/outro assumés)
    # deviennent des alertes explicites, jamais silencieux.
    alerts: list[dict[str, Any]] = []

    def cut_points() -> list[float]:
        return sorted({e[1] for e in beat_cuts
                       if e[2] and 0 < e[1] < duration}
                      | {e[1] for e in half_beat_cuts})

    for _ in range(len(beat_cuts) + 1):
        points = [0.0] + cut_points() + [duration]
        repaired = False
        for a, b in zip(points, points[1:]):
            if b - a <= period * 1.51:
                continue
            candidates = [
                e for e in beat_cuts
                if not e[2] and a < e[1] < b
                and _section_at(sections, e[1])[0]
                not in ("outro", "break")]
            if candidates:
                best = max(candidates, key=lambda e: e[4])
                best[2], best[3] = 1, "anti_trou"
                repaired = True
                break
            alerts.append({
                "type": "trou_sans_cut",
                "from_s": frame(a), "to_s": frame(b),
                "beats": _r((b - a) / period, 2),
                "reason": "clip > 1,5 beat sans cut (break/outro) : "
                          "assumé ou à corriger, jamais silencieux"})
        if not repaired:
            break
    # Dédoublonner les alertes (la boucle peut revoir le même trou).
    seen = set()
    alerts = [a for a in alerts
              if not ((a["from_s"], a["to_s"]) in seen
                      or seen.add((a["from_s"], a["to_s"])))]

    cuts = cut_points()

    return {
        "cuts_s": cuts,
        "beat_cuts": beat_cuts,
        "half_beat_cuts": half_beat_cuts,
        "anticipations_16e": anticipations,
        "suppressed": suppressed,
        "build": build,
        "alerts": alerts,
        "reason_legend": REASON_LEGEND,
    }
