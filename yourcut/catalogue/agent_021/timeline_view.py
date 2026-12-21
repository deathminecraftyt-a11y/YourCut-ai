"""Agent 21/150 — logique pure timeline (ids 177-184), stdlib uniquement.

Aucun shell, aucun accès fichier/réseau, asset_id seulement.
Les fonctions calculent des plans/affichages ; toute mutation réelle
(fermeture de gaps) reste un plan soumis à approbation, exécuté par
le moteur FilmCraft (sequence.closeGap / sequence.simplify).
"""
from __future__ import annotations
import math

def _pos(x, name):
    if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x < 0:
        raise ValueError(f"{name} doit être un nombre fini >= 0")
    return float(x)

def vertical_scroll(track_heights_px, viewport_h_px, offset_px=0.0, delta_px=0.0):
    """177 Défilement vertical : offset borné + pistes visibles."""
    heights = [_pos(h, "track_height") for h in track_heights_px]
    vp = _pos(viewport_h_px, "viewport_h_px")
    if vp == 0: raise ValueError("viewport_h_px > 0 requis")
    total = sum(heights)
    max_off = max(0.0, total - vp)
    off = min(max(_pos(offset_px, "offset_px") + float(delta_px), 0.0), max_off)
    visible, y = [], 0.0
    for i, h in enumerate(heights):
        if y + h > off and y < off + vp: visible.append(i)
        y += h
    return {"offset_px": off, "max_offset_px": max_off, "total_h_px": total,
            "visible_track_indexes": visible, "can_scroll": max_off > 0}

def fit_timeline(duration_s, viewport_w_px, padding_px=16.0, min_pps=1.0, max_pps=1000.0):
    """178 Ajustement automatique : px/seconde pour voir toute la timeline."""
    d, w = _pos(duration_s, "duration_s"), _pos(viewport_w_px, "viewport_w_px")
    pad = _pos(padding_px, "padding_px")
    if d == 0 or w <= 2 * pad: raise ValueError("durée > 0 et viewport > 2*padding requis")
    pps = min(max((w - 2 * pad) / d, float(min_pps)), float(max_pps))
    return {"px_per_second": pps, "scroll_s": 0.0, "visible_duration_s": (w - 2 * pad) / pps,
            "fits_entirely": (w - 2 * pad) / pps >= d}

def thumbnail_plan(asset_id, clip_start_s, clip_duration_s, px_per_second, tile_w_px=96.0, max_tiles=64):
    """179 Miniatures : instants source à extraire (aucun décodage ici)."""
    if not isinstance(asset_id, str) or not asset_id: raise ValueError("asset_id requis")
    start, dur = _pos(clip_start_s, "clip_start_s"), _pos(clip_duration_s, "clip_duration_s")
    pps, tile = _pos(px_per_second, "px_per_second"), _pos(tile_w_px, "tile_w_px")
    if dur == 0 or pps == 0 or tile == 0: raise ValueError("durée/pps/tile > 0 requis")
    n = max(1, min(int(max_tiles), math.ceil(dur * pps / tile)))
    return {"asset_id": asset_id, "tile_count": n,
            "source_times_s": [round(start + dur * (i + 0.5) / n, 6) for i in range(n)]}

def waveform_peaks(peaks, buckets):
    """180 Formes d'onde : downsample min/max par bucket (données d'affichage)."""
    vals = []
    for p in peaks:
        if not isinstance(p, (int, float)) or isinstance(p, bool) or not math.isfinite(p):
            raise ValueError("peaks numériques finis requis")
        vals.append(max(-1.0, min(1.0, float(p))))
    b = int(buckets)
    if b <= 0: raise ValueError("buckets > 0 requis")
    if not vals: return {"buckets": [], "peak": 0.0}
    out = []
    for i in range(b):
        seg = vals[i * len(vals) // b:(i + 1) * len(vals) // b] or [vals[min(i, len(vals) - 1)]]
        out.append({"min": min(seg), "max": max(seg)})
    return {"buckets": out, "peak": max(abs(v) for v in vals)}

def format_timecode(seconds, fps=25):
    """181 Timecode HH:MM:SS:FF (non-drop-frame)."""
    s = _pos(seconds, "seconds"); f = int(fps)
    if f <= 0: raise ValueError("fps > 0 requis")
    total_frames = int(round(s * f))
    ff, total_s = total_frames % f, total_frames // f
    return f"{total_s//3600:02d}:{(total_s//60)%60:02d}:{total_s%60:02d}:{ff:02d}"

def clip_info(clip):
    """182 Informations de clip : résumé typé, asset_id seulement."""
    if not isinstance(clip, dict): raise ValueError("clip dict requis")
    for k in ("clip_id", "asset_id", "track_id"):
        if not isinstance(clip.get(k), str) or not clip[k]: raise ValueError(f"{k} requis")
    start, dur = _pos(clip.get("start_s"), "start_s"), _pos(clip.get("duration_s"), "duration_s")
    return {"clip_id": clip["clip_id"], "asset_id": clip["asset_id"], "track_id": clip["track_id"],
            "start_s": start, "duration_s": dur, "end_s": start + dur,
            "start_timecode": format_timecode(start, clip.get("fps", 25)),
            "name": str(clip.get("name", ""))[:200], "enabled": bool(clip.get("enabled", True))}

def _sorted_clips(clips):
    out = []
    for c in clips:
        info = clip_info(c); out.append(info)
    return sorted(out, key=lambda c: (c["track_id"], c["start_s"], c["clip_id"]))

def detect_gaps(clips, min_gap_s=0.001, include_leading=False):
    """183 Détection des espaces vides, par piste ; chevauchements signalés."""
    gaps, overlaps, prev = [], [], {}
    for c in _sorted_clips(clips):
        p = prev.get(c["track_id"])
        if p is None:
            if include_leading and c["start_s"] > min_gap_s:
                gaps.append({"track_id": c["track_id"], "start_s": 0.0, "end_s": c["start_s"],
                             "duration_s": c["start_s"], "before_clip_id": None, "after_clip_id": c["clip_id"]})
        elif c["start_s"] > p["end_s"] + min_gap_s:
            gaps.append({"track_id": c["track_id"], "start_s": p["end_s"], "end_s": c["start_s"],
                         "duration_s": c["start_s"] - p["end_s"],
                         "before_clip_id": p["clip_id"], "after_clip_id": c["clip_id"]})
        elif c["start_s"] < p["end_s"] - min_gap_s:
            overlaps.append({"track_id": c["track_id"], "clip_id": c["clip_id"],
                             "overlaps_clip_id": p["clip_id"], "overlap_s": p["end_s"] - c["start_s"]})
        if p is None or c["end_s"] > p["end_s"]: prev[c["track_id"]] = c
    return {"gaps": gaps, "overlaps": overlaps, "gap_count": len(gaps),
            "total_gap_s": sum(g["duration_s"] for g in gaps)}

def plan_close_gaps(clips, min_gap_s=0.001):
    """184 Plan (sans mutation) de suppression des espaces vides, par piste.

    Critique (critic-loop) : refuse si chevauchement ; le plan exige une
    approbation explicite avant exécution par le moteur FilmCraft.
    """
    det = detect_gaps(clips, min_gap_s)
    if det["overlaps"]: raise ValueError(f"chevauchements présents, fermeture refusée: {det['overlaps']}")
    moves, shift, prev_end = [], {}, {}
    for c in _sorted_clips(clips):
        t = c["track_id"]; s = shift.get(t, 0.0)
        if t in prev_end:
            gap = c["start_s"] - prev_end[t]
            if gap > min_gap_s: s += gap
        shift[t] = s; prev_end[t] = c["end_s"]
        if s > 0: moves.append({"clip_id": c["clip_id"], "track_id": t,
                                 "from_start_s": c["start_s"], "to_start_s": c["start_s"] - s,
                                 "shift_s": s})
    return {"requires_approval": True, "engine": "filmcraft:sequence.closeGap",
            "moves": moves, "gaps_closed": det["gap_count"], "total_removed_s": det["total_gap_s"]}
