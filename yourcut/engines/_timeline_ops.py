"""Application timeline partagée (silences/scènes) : ranges source ->
lot d'opérations typées ``yourcut.core.operations``.

Ce module ne mute rien : il *calcule* le lot atomique (clip.split /
clip.remove / clip.trim / clip.move) qu'un plan approuvé appliquera.
Le ripple décale aussi les clips suivants de la même piste.

Le point d'entrée source est porté par l'état (``source_in_ms``,
tâche 8b) : ``clip.split`` calcule celui de chaque segment et le
trim de tête l'avance explicitement, donc le lot appliqué rend les
plages de ``segment_map`` sans que le rendu ait à la consommer.
``source_offset_ms=None`` (défaut) lit l'offset de l'état ; un offset
explicite différent de l'état est refusé plutôt que silencieusement
faux.
"""
from dataclasses import dataclass, field

from yourcut.core.operations import MAX_OPERATIONS, Operation


class TimelineApplyError(ValueError):
    """Refus typé, fail-closed : aucun lot partiel n'est produit."""


@dataclass(frozen=True)
class TimelineApplyResult:
    operations: tuple          # tuple[Operation], lot atomique
    segment_map: tuple         # dicts: clip_id, source_start_ms, ...
    removed_ms: int
    warnings: tuple = ()
    unverified: tuple = ()

    def operations_as_dicts(self):
        """Format MCP/plan : [{"op": kind, "params": {...}}, ...]."""
        return [{"op": op.kind, "params": dict(op.params)}
                for op in self.operations]


def _clip(state, clip_id):
    try:
        clips = state["clips"]
    except (TypeError, KeyError):
        raise TimelineApplyError("état timeline invalide") from None
    if clip_id not in clips:
        raise TimelineApplyError(f"clip inconnu: {clip_id}")
    return clips[clip_id]


def _source_offset(clip, source_offset_ms):
    """Offset source du clip : état, ou explicite concordant."""
    state_in = clip.get("source_in_ms", 0)
    if isinstance(state_in, bool) or not isinstance(state_in, int) \
            or state_in < 0:
        raise TimelineApplyError("source_in_ms du clip invalide")
    if source_offset_ms is None:
        return state_in
    if isinstance(source_offset_ms, bool) \
            or not isinstance(source_offset_ms, int) \
            or source_offset_ms < 0:
        raise TimelineApplyError("source_offset_ms invalide")
    if source_offset_ms != state_in:
        raise TimelineApplyError(
            f"source_offset_ms {source_offset_ms} != source_in_ms "
            f"de l'état {state_in} : refus plutôt qu'offset faux")
    return source_offset_ms


def _validate_ranges(ranges_ms, window_start, window_end):
    ranges = []
    for item in ranges_ms:
        try:
            start, end = item
        except (TypeError, ValueError):
            raise TimelineApplyError("range invalide") from None
        if (isinstance(start, bool) or isinstance(end, bool)
                or not isinstance(start, int)
                or not isinstance(end, int) or not start < end):
            raise TimelineApplyError("range ms invalide (entiers, début<fin)")
        if start < window_start or end > window_end:
            raise TimelineApplyError(
                "range hors de la fenêtre source du clip")
        ranges.append((start, end))
    ranges.sort()
    for (_, prev_end), (start, _) in zip(ranges, ranges[1:]):
        if start < prev_end:
            raise TimelineApplyError("ranges chevauchantes")
    # Fusionner les ranges contiguës : une seule coupe par bloc.
    merged = []
    for start, end in ranges:
        if merged and start == merged[-1][1]:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    if merged == [(window_start, window_end)]:
        raise TimelineApplyError(
            "refus: la coupe couvrirait tout le clip (rien à conserver)")
    return merged


def ripple_remove_ranges(state, clip_id, ranges_ms, *,
                         source_offset_ms=None, id_prefix=None):
    """Supprime des plages source d'un clip, avec ripple de la piste.

    ``state`` : snapshot ``{"clips": {...}, "captions": {}, "effects":
    {}}`` (lecture seule ici). ``ranges_ms`` : plages dans le temps
    *source* de l'asset ; le clip couvre la fenêtre source
    ``[source_in_ms, source_in_ms + duration_ms)``.
    Fail-closed : ranges vides/hors fenêtre/chevauchantes, clip
    inconnu, id généré déjà présent -> TimelineApplyError, zéro op.
    """
    if not ranges_ms:
        raise TimelineApplyError(
            "aucune plage approuvée: rien à appliquer (fail-closed)")
    clip = _clip(state, clip_id)
    source_offset_ms = _source_offset(clip, source_offset_ms)
    clip_start = int(clip["start_ms"])
    clip_dur = int(clip["duration_ms"])
    clip_end = clip_start + clip_dur
    track_id = clip["track_id"]
    win_start = source_offset_ms
    win_end = source_offset_ms + clip_dur
    cuts_src = _validate_ranges(ranges_ms, win_start, win_end)
    # Coordonnées timeline d'origine.
    cuts = [(clip_start + (s - win_start), clip_start + (e - win_start))
            for s, e in cuts_src]

    prefix = id_prefix or clip_id
    existing = set(state["clips"])
    tail_ids = {}   # index de coupe -> clip_id du segment suivant
    for i, (cs, ce) in enumerate(cuts):
        # Pas de tail pour une coupe de bord: le clip d'origine, trimmé,
        # devient le premier segment conservé (coupe de début) ou le
        # dernier (coupe de fin, ce == clip_end).
        if ce < clip_end and cs > clip_start:
            tail = f"{prefix}_t{i + 1:03d}"
            if tail in existing or tail in tail_ids.values():
                raise TimelineApplyError(f"id généré déjà présent: {tail}")
            tail_ids[i] = tail
    cut_seg_ids = {}
    for i, (cs, ce) in enumerate(cuts):
        if cs > clip_start and ce < clip_end:
            seg = f"{prefix}_x{i + 1:03d}"
            if seg in existing:
                raise TimelineApplyError(f"id généré déjà présent: {seg}")
            cut_seg_ids[i] = seg

    later = sorted(
        (c["start_ms"], cid) for cid, c in state["clips"].items()
        if cid != clip_id and c["track_id"] == track_id
        and c["start_ms"] >= clip_end)
    later_start = {cid: start for start, cid in later}

    ops = []
    warnings = []
    if any(e.get("clip_id") == clip_id
           for e in state.get("effects", {}).values()):
        warnings.append(
            "effets du clip: ils restent sur le premier segment "
            "conservé, pas dupliqués sur les segments suivants")
    tail_start = {}          # tail_id -> start timeline courant
    original_dur = clip_dur  # durée courante du clip d'origine
    removed = 0
    for i in range(len(cuts) - 1, -1, -1):
        cs, ce = cuts[i]
        length = ce - cs
        removed += length
        # 1. Isoler le segment suivant la coupe (sauf coupe de fin).
        if i in tail_ids:
            # at_ms en coordonnées d'origine: les coupes déjà traitées
            # sont à droite et n'ont pas déplacé le clip d'origine.
            ops.append(Operation("clip.split", {
                "clip_id": clip_id, "new_clip_id": tail_ids[i],
                "at_ms": ce}))
            tail_start[tail_ids[i]] = ce
        # 2. Retirer la plage coupée du clip d'origine.
        if cs == clip_start or ce == clip_end:
            # Coupe de bord: trim de la durée (positions conservées).
            # Coupe de tête : avancer aussi le point d'entrée source,
            # sinon le rendu rejoue la plage coupée (tâche 8b).
            original_dur -= length
            params = {"clip_id": clip_id, "duration_ms": original_dur}
            if cs == clip_start:
                params["source_in_ms"] = win_start + length
            ops.append(Operation("clip.trim", params))
        else:
            ops.append(Operation("clip.split", {
                "clip_id": clip_id, "new_clip_id": cut_seg_ids[i],
                "at_ms": cs}))
            original_dur = cs - clip_start
            ops.append(Operation("clip.remove",
                                 {"clip_id": cut_seg_ids[i]}))
        # 3. Ripple: segments suivants + clips ultérieurs de la piste.
        for tail, start in list(tail_start.items()):
            new_start = start - length
            tail_start[tail] = new_start
            ops.append(Operation("clip.move", {
                "clip_id": tail, "track_id": track_id,
                "start_ms": new_start}))
        for cid in list(later_start):
            later_start[cid] -= length
            ops.append(Operation("clip.move", {
                "clip_id": cid, "track_id": track_id,
                "start_ms": later_start[cid]}))
    if len(ops) > MAX_OPERATIONS:
        raise TimelineApplyError(
            f"lot trop grand: {len(ops)} > {MAX_OPERATIONS}")

    # Carte des segments conservés (source -> timeline finale).
    keeps = []
    cursor_src, cursor_tl = win_start, clip_start
    keep_clip_ids = [clip_id] + [tail_ids[i] for i in sorted(tail_ids)]
    segments_src = []
    for s, e in cuts_src:
        if s > cursor_src:
            segments_src.append((cursor_src, s))
        cursor_src = max(cursor_src, e)
    if cursor_src < win_end:
        segments_src.append((cursor_src, win_end))
    if len(segments_src) != len(keep_clip_ids):
        raise TimelineApplyError("carte de segments incohérente")
    for (s, e), cid in zip(segments_src, keep_clip_ids):
        keeps.append({
            "clip_id": cid, "asset_id": clip["asset_id"],
            "source_start_ms": s, "source_end_ms": e,
            "timeline_start_ms": cursor_tl,
            "duration_ms": e - s})
        cursor_tl += e - s
    return TimelineApplyResult(
        operations=tuple(ops), segment_map=tuple(keeps),
        removed_ms=removed, warnings=tuple(warnings))


def split_at_boundaries(state, clip_id, boundaries_ms, *,
                        source_offset_ms=None, id_prefix=None):
    """Découpe un clip aux frontières source (scènes), sans ripple.

    Chaque segment résultant garde sa position timeline d'origine.
    Frontières hors fenêtre ou trop proches (<1 ms de segment) =
    refus fail-closed.
    """
    clip = _clip(state, clip_id)
    source_offset_ms = _source_offset(clip, source_offset_ms)
    clip_start, clip_dur = int(clip["start_ms"]), int(clip["duration_ms"])
    win_start, win_end = source_offset_ms, source_offset_ms + clip_dur
    bounds = sorted(set(boundaries_ms))
    for b in bounds:
        if isinstance(b, bool) or not isinstance(b, int) \
                or not win_start < b < win_end:
            raise TimelineApplyError(
                "frontière hors de la fenêtre source du clip")
    points = [win_start, *bounds, win_end]
    if any(b - a < 1 for a, b in zip(points, points[1:])):
        raise TimelineApplyError("segment résultant < 1 ms")
    prefix = id_prefix or clip_id
    ops, segment_map = [], []
    seg_ids = [clip_id]
    for i in range(1, len(points) - 1):
        seg = f"{prefix}_s{i:03d}"
        if seg in state["clips"] or seg in seg_ids:
            raise TimelineApplyError(f"id généré déjà présent: {seg}")
        seg_ids.append(seg)
    # Splits descendants: le clip d'origine garde ses coordonnées.
    for i in range(len(bounds) - 1, -1, -1):
        ops.append(Operation("clip.split", {
            "clip_id": clip_id, "new_clip_id": seg_ids[i + 1],
            "at_ms": clip_start + (bounds[i] - win_start)}))
    for i, (s, e) in enumerate(zip(points, points[1:])):
        segment_map.append({
            "clip_id": seg_ids[i], "asset_id": clip["asset_id"],
            "source_start_ms": s, "source_end_ms": e,
            "timeline_start_ms": clip_start + (s - win_start),
            "duration_ms": e - s})
    return TimelineApplyResult(
        operations=tuple(ops), segment_map=tuple(segment_map),
        removed_ms=0)
