"""Scènes -> timeline : découper un clip aux frontières de plans,
ou retirer des plans choisis avec ripple.

Comme les silences : calcul d'un lot d'opérations pour plan
approuvé, aucune mutation ici. Le retrait exige des index de scènes
explicitement choisis (décision humaine) ; index inconnu, asset
différent, retrait de toutes les scènes = refus fail-closed.
"""
from .._timeline_ops import (TimelineApplyError, ripple_remove_ranges,
                             split_at_boundaries)

__all__ = ["TimelineApplyError", "apply_scenes_split",
           "apply_scenes_remove"]


def _scenes_of(state, clip_id, result):
    if hasattr(result, "to_dict"):
        result = result.to_dict()
    if not isinstance(result, dict) or "scenes" not in result:
        raise TimelineApplyError("résultat scènes invalide")
    clip = state.get("clips", {}).get(clip_id) \
        if isinstance(state, dict) else None
    if clip is None:
        raise TimelineApplyError(f"clip inconnu: {clip_id}")
    if result.get("asset_id") != clip.get("asset_id"):
        raise TimelineApplyError(
            "résultat scènes d'un autre asset que le clip")
    scenes = sorted(result["scenes"], key=lambda s: s["index"])
    if not scenes:
        raise TimelineApplyError("aucune scène détectée")
    return scenes


def _ms(seconds):
    return int(round(float(seconds) * 1000))


def apply_scenes_split(state, clip_id, result, *,
                       source_offset_ms=None, id_prefix=None):
    """Un clip par plan détecté, positions timeline inchangées."""
    scenes = _scenes_of(state, clip_id, result)
    boundaries = [_ms(s["start_s"]) for s in scenes[1:]]
    if not boundaries:
        raise TimelineApplyError(
            "une seule scène: aucune découpe à appliquer")
    return split_at_boundaries(
        state, clip_id, boundaries,
        source_offset_ms=source_offset_ms, id_prefix=id_prefix)


def apply_scenes_remove(state, clip_id, result, *,
                        remove_scene_indexes,
                        source_offset_ms=None, id_prefix=None):
    """Retire les plans choisis et ripple la piste."""
    if not remove_scene_indexes:
        raise TimelineApplyError(
            "aucune scène choisie: retrait refusé (fail-closed)")
    scenes = _scenes_of(state, clip_id, result)
    by_index = {s["index"]: s for s in scenes}
    if len(set(remove_scene_indexes)) != len(remove_scene_indexes):
        raise TimelineApplyError("scène choisie en double")
    if len(remove_scene_indexes) >= len(scenes):
        raise TimelineApplyError(
            "refus: retrait de toutes les scènes du clip")
    ranges = []
    for index in remove_scene_indexes:
        scene = by_index.get(index)
        if scene is None:
            raise TimelineApplyError(f"scène inconnue: {index}")
        ranges.append((_ms(scene["start_s"]), _ms(scene["end_s"])))
    return ripple_remove_ranges(
        state, clip_id, ranges, source_offset_ms=source_offset_ms,
        id_prefix=id_prefix)
