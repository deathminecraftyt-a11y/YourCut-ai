"""Silences -> timeline : application des propositions APPROUVÉES.

Le moteur de détection ne propose que des coupes
(``pending_approval``). Ici, seules les propositions dont l'id est
explicitement passé dans ``approved_proposal_ids`` (décision humaine
en amont, plan approuvé) deviennent un lot d'opérations timeline
avec ripple. Aucun id approuvé, id inconnu, asset différent de celui
du clip = refus fail-closed, zéro opération.
"""
from .._timeline_ops import TimelineApplyError, ripple_remove_ranges

__all__ = ["TimelineApplyError", "apply_approved_silences"]


def apply_approved_silences(state, clip_id, report, *,
                            approved_proposal_ids,
                            source_offset_ms=None, id_prefix=None):
    """``report`` : SilenceReport (ou dict ``to_dict()``).

    Retourne un TimelineApplyResult (operations + segment_map) à
    soumettre au plan approuvé ; ne mute pas ``state``.
    """
    if not approved_proposal_ids:
        raise TimelineApplyError(
            "aucune proposition approuvée: application refusée "
            "(fail-closed)")
    if hasattr(report, "to_dict"):
        report = report.to_dict()
    if not isinstance(report, dict) or "proposals" not in report:
        raise TimelineApplyError("rapport silences invalide")
    clip = state.get("clips", {}).get(clip_id) \
        if isinstance(state, dict) else None
    if clip is None:
        raise TimelineApplyError(f"clip inconnu: {clip_id}")
    if report.get("asset_id") != clip.get("asset_id"):
        raise TimelineApplyError(
            "rapport silences d'un autre asset que le clip")
    by_id = {p["proposal_id"]: p for p in report["proposals"]}
    ranges = []
    for pid in approved_proposal_ids:
        proposal = by_id.get(pid)
        if proposal is None:
            raise TimelineApplyError(f"proposition inconnue: {pid}")
        if proposal.get("kind") != "remove_silence":
            raise TimelineApplyError(f"proposition non applicable: {pid}")
        ranges.append((int(proposal["start_ms"]),
                       int(proposal["end_ms"])))
    if len(set(approved_proposal_ids)) != len(approved_proposal_ids):
        raise TimelineApplyError("proposition approuvée en double")
    return ripple_remove_ranges(
        state, clip_id, ranges, source_offset_ms=source_offset_ms,
        id_prefix=id_prefix)
