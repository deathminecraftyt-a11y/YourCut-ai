"""FilmCraft timeline — vague 2, agent 05 (module disjoint, nouveau).

Contexte (rapport agent-05, 2026-12-23) : le montage MCP passe par le
bundle ``yourcut/core`` + rendu FFmpeg ``jobs_render``, pas par le
moteur FilmCraft Rust. Trois manques traités ici SANS toucher aux
fichiers partagés (``registry*``, ``scopes``, ``server``, manifeste) :

1. Description d'outil périmée : ``server.py`` affirme encore que
   « le rendu local n'applique pas encore les transitions » alors que
   le xfade est branché depuis ``601e5ba`` (prouvé par
   ``test_transition_render`` et re-prouvé ici). Ce module porte le
   texte corrigé, prêt à coller par le coordinateur dans
   ``server.py`` (zone partagée, non touchée par cet agent), plus un
   garde-fou qui détecte les phrases périmées.
2. ``timeline_get`` aveugle : il ne renvoie ni transitions, ni textes,
   ni effets (``core/read_tools.py:464``). ``timeline_snapshot``
   ci-dessous lit le même document bundle et renvoie ces sections,
   filtrées sur la timeline demandée. Branchement dans
   ``read_tools``/``server`` = coordinateur (fichiers partagés).
3. Ripple/roll absents du catalogue core (17 opérations) :
   ``ripple_trim_operations`` et ``roll_trim_operations`` construisent
   des lots d'opérations existantes (``clip.trim``/``clip.move``)
   applicables tels quels par ``AtomicHistory.apply_batch`` — donc
   par le chemin plan approuvé existant, sans nouvelle opération.

Aucun faux succès : toute entrée illisible ou tout dépassement de
borne média est un refus explicite (``TimelineOpsError``), jamais une
troncature silencieuse. La validation finale reste celle de
``yourcut.core.operations`` (état final du lot).
"""

from __future__ import annotations

import copy
from fractions import Fraction
from typing import Any, Mapping

from yourcut.core.operations import Operation

TICKS_PER_SECOND = 254_016_000_000

# Texte corrigé pour yourcut.transition_set (à poser dans server.py
# par le coordinateur ; véridique au HEAD 3564f4c, cf. jobs_render
# _plan_transitions + test_filmcraft_timeline_vague2).
TRANSITION_TOOL_DESCRIPTION_FR = (
    "Pose/modifie (upsert par transition_id) une transition entre "
    "deux clips adjacents de la même piste (transition.set ; "
    "direction requise ssi wipe/slide, cut => duration_ms 0, durée "
    "≤ plus petit clip). Rendu local : transition appliquée en "
    "xfade FFmpeg, fenêtre centrée sur le cut, durée de timeline "
    "préservée, handles = frames clonées (pas de média au-delà du "
    "cut), fondu audio symétrique. dip_to_color et kind inconnu : "
    "refus explicite au rendu (warning + transitions.refused), "
    "coupe franche, jamais silencieux."
)

# Phrases qui décrivent un état dépassé du rendu local. Si l'une
# réapparaît dans une description d'outil, une IA distante conclura
# à tort que transitions/titres ne sont pas rendus.
STALE_DESCRIPTION_PHRASES = (
    "n'applique pas encore les transitions",
    "n'incruste pas encore les titres",
)


class TimelineOpsError(ValueError):
    """Refus explicite d'une opération timeline de ce module."""


def find_stale_descriptions(
        descriptions: Mapping[str, str]) -> dict[str, list[str]]:
    """{outil: [phrases périmées]} pour les descriptions fournies."""
    found: dict[str, list[str]] = {}
    for name, text in descriptions.items():
        hits = [p for p in STALE_DESCRIPTION_PHRASES if p in text]
        if hits:
            found[name] = hits
    return found


# ----------------------------------------------------------------------
# 1. Snapshot timeline complet (transitions/textes/effets inclus)
# ----------------------------------------------------------------------

def _strip_paths(value: Any) -> Any:
    """Copie profonde sans aucune clé de chemin (jamais d'info disque)."""
    if isinstance(value, dict):
        return {k: _strip_paths(v) for k, v in value.items()
                if "path" not in str(k).lower()}
    if isinstance(value, list):
        return [_strip_paths(v) for v in value]
    return copy.deepcopy(value)


def _section(doc: Mapping[str, Any], name: str) -> list[dict[str, Any]]:
    raw = doc.get(name)
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(
            isinstance(e, dict) for e in raw):
        raise TimelineOpsError(
            f"section {name!r} illisible : liste d'objets requise")
    return raw


def timeline_snapshot(doc: Mapping[str, Any],
                      timeline_id: str | None = None) -> dict[str, Any]:
    """Vue complète d'une timeline du document bundle.

    Contrairement à ``ReadTools.timeline_get`` (clips seuls), renvoie
    aussi ``transitions`` (les deux clips dans la timeline),
    ``effects`` (clip dans la timeline) et ``texts``, pour qu'une IA
    relise son montage sans rendre. Lecture pure, aucune mutation.
    """
    if not isinstance(doc, Mapping):
        raise TimelineOpsError("document bundle illisible : objet requis")
    timelines = _section(doc, "timelines")
    if not timelines:
        raise TimelineOpsError("aucune timeline dans le projet")
    timeline = next((t for t in timelines
                     if t.get("id") == timeline_id), None) \
        if timeline_id else timelines[0]
    if timeline is None:
        raise TimelineOpsError(f"timeline introuvable : {timeline_id}")
    raw_clips = timeline.get("clips")
    if raw_clips is None:
        raw_clips = []
    if not isinstance(raw_clips, list) or not all(
            isinstance(c, dict) for c in raw_clips):
        raise TimelineOpsError("clips de la timeline illisibles")
    clips = sorted(
        raw_clips,
        key=lambda c: (str(c.get("track", "")),
                       c.get("start_ticks") or 0,
                       str(c.get("id", ""))))
    clip_ids = {c.get("id") for c in clips}
    duration = 0
    tracks: dict[str, int] = {}
    for clip in clips:
        start = clip.get("start_ticks") or 0
        end = start + (clip.get("duration_ticks") or 0)
        if isinstance(end, (int, float)) and not isinstance(end, bool):
            duration = max(duration, int(end))
        track = str(clip.get("track", "?"))
        tracks[track] = tracks.get(track, 0) + 1
    transitions = [
        t for t in _section(doc, "transitions")
        if t.get("from_clip") in clip_ids
        and t.get("to_clip") in clip_ids]
    effects = [
        e for e in _section(doc, "effects")
        if (e.get("clip") or e.get("clip_id")) in clip_ids]
    texts = _section(doc, "texts")
    return {
        "project_id": doc.get("project_id"),
        "revision": doc.get("revision"),
        "timeline_id": timeline.get("id"),
        "name": timeline.get("name"),
        "duration_ticks": duration,
        "duration_s": duration / TICKS_PER_SECOND,
        "tracks": [{"track": t, "clips": n}
                   for t, n in sorted(tracks.items())],
        "clips": _strip_paths(clips),
        "transitions": _strip_paths(transitions),
        "effects": _strip_paths(effects),
        "texts": _strip_paths(texts),
        "counts": {"clips": len(clips),
                   "transitions": len(transitions),
                   "effects": len(effects),
                   "texts": len(texts)},
    }


# ----------------------------------------------------------------------
# 2. Ripple / roll en opérations existantes
# ----------------------------------------------------------------------

def _state_clip(state: Mapping[str, Any], clip_id: str) -> dict[str, Any]:
    clips = state.get("clips") if isinstance(state, Mapping) else None
    if not isinstance(clips, Mapping) or clip_id not in clips:
        raise TimelineOpsError(f"clip inconnu : {clip_id}")
    clip = clips[clip_id]
    if not isinstance(clip, Mapping):
        raise TimelineOpsError(f"clip illisible : {clip_id}")
    return dict(clip)


def _speed_of(clip: Mapping[str, Any]) -> Fraction:
    speed = clip.get("speed") or {"num": 1, "den": 1}
    return Fraction(int(speed["num"]), int(speed["den"]))


def source_span_ms(clip: Mapping[str, Any]) -> Fraction:
    """Span source consommé, exact : durée timeline × vitesse."""
    return Fraction(int(clip["duration_ms"])) * _speed_of(clip)


def _check_source_bound(clip_id: str, clip: Mapping[str, Any],
                        duration_ms: int,
                        source_in_ms: int | None = None) -> None:
    bound = clip.get("source_duration_ms")
    if bound is None:
        return  # borne jamais inventée : sans probe, pas de refus ici
    start = clip.get("source_in_ms", 0) if source_in_ms is None \
        else source_in_ms
    end = Fraction(int(start)) + Fraction(duration_ms) * _speed_of(clip)
    if end > int(bound):
        raise TimelineOpsError(
            f"clip {clip_id} au-delà du média source : fin {end} ms "
            f"> source_duration_ms {bound} ms")


def _check_transition_fit(state: Mapping[str, Any],
                          durations: Mapping[str, int]) -> None:
    """Refuse si une transition dépasse le plus petit clip après trim."""
    transitions = state.get("transitions") or {}
    if not isinstance(transitions, Mapping):
        raise TimelineOpsError("section transitions illisible")
    clips = state["clips"]
    for tid, tr in transitions.items():
        src, dst = tr.get("from_clip_id"), tr.get("to_clip_id")
        if src not in durations and dst not in durations:
            continue
        src_d = durations.get(src, clips[src]["duration_ms"])
        dst_d = durations.get(dst, clips[dst]["duration_ms"])
        if int(tr.get("duration_ms", 0)) > min(src_d, dst_d):
            raise TimelineOpsError(
                f"transition {tid} ({tr.get('duration_ms')} ms) plus "
                f"longue que le plus petit clip après trim "
                f"({min(src_d, dst_d)} ms) : la raccourcir d'abord")


def ripple_trim_operations(state: Mapping[str, Any], clip_id: str,
                           new_duration_ms: int) -> list[Operation]:
    """Trim ripple : change la durée d'un clip et décale d'autant
    tous les clips suivants de la MÊME piste (adjacence et
    transitions préservées). Les autres pistes ne bougent pas —
    dit explicitement : pas de ripple multi-pistes silencieux.

    Retourne les ``Operation`` à appliquer en un lot atomique
    (``AtomicHistory.apply_batch`` / plan approuvé). ``[]`` si la
    durée est déjà celle demandée.
    """
    if isinstance(new_duration_ms, bool) \
            or not isinstance(new_duration_ms, int) \
            or new_duration_ms <= 0:
        raise TimelineOpsError(
            f"new_duration_ms entier > 0 requis : {new_duration_ms!r}")
    clip = _state_clip(state, clip_id)
    delta = new_duration_ms - int(clip["duration_ms"])
    if delta == 0:
        return []
    _check_source_bound(clip_id, clip, new_duration_ms)
    _check_transition_fit(state, {clip_id: new_duration_ms})
    old_end = int(clip["start_ms"]) + int(clip["duration_ms"])
    ops = [Operation("clip.trim", {"clip_id": clip_id,
                                   "duration_ms": new_duration_ms})]
    followers = sorted(
        ((int(c["start_ms"]), cid) for cid, c in state["clips"].items()
         if cid != clip_id
         and c.get("track_id") == clip.get("track_id")
         and int(c["start_ms"]) >= old_end),
        key=lambda item: (item[0], item[1]))
    for start, cid in followers:
        ops.append(Operation("clip.move", {
            "clip_id": cid, "track_id": clip["track_id"],
            "start_ms": start + delta}))
    return ops


def roll_trim_operations(state: Mapping[str, Any], clip_id: str,
                         next_clip_id: str,
                         delta_ms: int) -> list[Operation]:
    """Trim roll : déplace le cut entre deux clips adjacents de
    ``delta_ms`` (> 0 : le premier s'allonge, le second raccourcit
    et avance dans sa source de ``delta × sa vitesse``, exact —
    produit non entier = refus, jamais d'arrondi silencieux).
    Durée totale de la piste inchangée.
    """
    if isinstance(delta_ms, bool) or not isinstance(delta_ms, int) \
            or delta_ms == 0:
        raise TimelineOpsError(
            f"delta_ms entier non nul requis : {delta_ms!r}")
    clip = _state_clip(state, clip_id)
    nxt = _state_clip(state, next_clip_id)
    if clip.get("track_id") != nxt.get("track_id"):
        raise TimelineOpsError("roll : clips sur des pistes différentes")
    if int(clip["start_ms"]) + int(clip["duration_ms"]) \
            != int(nxt["start_ms"]):
        raise TimelineOpsError(
            f"roll : clips non adjacents ({clip_id} finit à "
            f"{int(clip['start_ms']) + int(clip['duration_ms'])}, "
            f"{next_clip_id} commence à {nxt['start_ms']})")
    new_dur = int(clip["duration_ms"]) + delta_ms
    next_dur = int(nxt["duration_ms"]) - delta_ms
    if new_dur <= 0 or next_dur <= 0:
        raise TimelineOpsError(
            f"roll de {delta_ms} ms : durées résultantes "
            f"{new_dur}/{next_dur} ms, toutes deux > 0 requises")
    offset = Fraction(delta_ms) * _speed_of(nxt)
    if offset.denominator != 1:
        raise TimelineOpsError(
            f"roll de {delta_ms} ms : offset source du clip suivant "
            f"{offset} ms non entier à vitesse {_speed_of(nxt)} ; "
            "choisir un delta aligné")
    next_source_in = int(nxt.get("source_in_ms", 0)) + int(offset)
    if next_source_in < 0:
        raise TimelineOpsError(
            f"roll de {delta_ms} ms : source_in du clip suivant "
            f"négatif ({next_source_in} ms)")
    _check_source_bound(clip_id, clip, new_dur)
    _check_source_bound(next_clip_id, nxt, next_dur,
                        source_in_ms=next_source_in)
    _check_transition_fit(state, {clip_id: new_dur,
                                  next_clip_id: next_dur})
    return [
        Operation("clip.trim", {"clip_id": clip_id,
                                "duration_ms": new_dur}),
        Operation("clip.trim", {
            "clip_id": next_clip_id,
            "start_ms": int(nxt["start_ms"]) + delta_ms,
            "duration_ms": next_dur,
            "source_in_ms": next_source_in}),
    ]


__all__ = [
    "STALE_DESCRIPTION_PHRASES",
    "TRANSITION_TOOL_DESCRIPTION_FR",
    "TimelineOpsError",
    "find_stale_descriptions",
    "ripple_trim_operations",
    "roll_trim_operations",
    "source_span_ms",
    "timeline_snapshot",
]
