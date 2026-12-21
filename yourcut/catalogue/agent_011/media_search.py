"""Recherche média YourCut (agent 011, ids 89-96) — logique pure stdlib.

Opère uniquement sur des métadonnées déjà indexées, référencées par
``asset_id``. Aucun chemin, aucun shell, aucun secret, aucun modèle :
l'extraction (couleur dominante, transcription, scènes, embeddings
visuels, présence de personnes) relève de moteurs séparés qui
remplissent ces champs. La recherche par personne utilise des
étiquettes ``person_id`` manuelles/consenties, jamais de gabarit
biométrique ni d'identification faciale.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timezone

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_LIMIT = 200


def _check_asset(rec: dict) -> str:
    if not isinstance(rec, dict):
        raise ValueError("record_not_object")
    aid = rec.get("asset_id")
    if not isinstance(aid, str) or not _ASSET_ID.match(aid):
        raise ValueError("invalid_asset_id")
    return aid


def _limit(limit: int) -> int:
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError("invalid_limit")
    return limit


def _parse_dt(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))


def search_by_date(records, *, date_from=None, date_to=None, limit=50):
    """89 — filtre imported_at/captured_at ISO-8601, bornes incluses."""
    lo, hi = _parse_dt(date_from), _parse_dt(date_to)
    if (date_from and lo is None) or (date_to and hi is None) or (lo and hi and lo > hi):
        raise ValueError("invalid_date_range")
    out = []
    for rec in records:
        aid = _check_asset(rec)
        dt = _parse_dt(rec.get("captured_at") or rec.get("imported_at"))
        if dt and (lo is None or dt >= lo) and (hi is None or dt <= hi):
            out.append({"asset_id": aid, "date": dt.isoformat()})
    out.sort(key=lambda r: r["date"], reverse=True)
    return out[:_limit(limit)]


def search_by_resolution(records, *, min_width=None, min_height=None,
                         max_width=None, max_height=None, orientation=None, limit=50):
    """90 — filtre probe.width/height déjà sondés."""
    if orientation not in (None, "landscape", "portrait", "square"):
        raise ValueError("invalid_orientation")
    for v in (min_width, min_height, max_width, max_height):
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v <= 0):
            raise ValueError("invalid_resolution")
    out = []
    for rec in records:
        aid = _check_asset(rec)
        probe = rec.get("probe") or {}
        w, h = probe.get("width"), probe.get("height")
        if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
            continue
        if min_width and w < min_width or min_height and h < min_height:
            continue
        if max_width and w > max_width or max_height and h > max_height:
            continue
        orient = "landscape" if w > h else "portrait" if h > w else "square"
        if orientation and orient != orientation:
            continue
        out.append({"asset_id": aid, "width": w, "height": h, "orientation": orient})
    return out[:_limit(limit)]


def search_by_dominant_color(records, *, rgb, max_distance=60.0, limit=50):
    """91 — distance euclidienne sur dominant_rgb indexé (extraction = moteur)."""
    if (not isinstance(rgb, (list, tuple)) or len(rgb) != 3
            or any(not isinstance(c, int) or isinstance(c, bool) or not 0 <= c <= 255 for c in rgb)):
        raise ValueError("invalid_rgb")
    if not isinstance(max_distance, (int, float)) or not 0 <= max_distance <= 441.7:
        raise ValueError("invalid_max_distance")
    out = []
    for rec in records:
        aid = _check_asset(rec)
        dom = rec.get("dominant_rgb")
        if not (isinstance(dom, (list, tuple)) and len(dom) == 3
                and all(isinstance(c, int) and 0 <= c <= 255 for c in dom)):
            continue
        dist = math.dist(rgb, dom)
        if dist <= max_distance:
            out.append({"asset_id": aid, "dominant_rgb": list(dom),
                        "distance": round(dist, 2)})
    out.sort(key=lambda r: r["distance"])
    return out[:_limit(limit)]


def search_by_person(records, *, person_id, limit=50):
    """92 — étiquette person_id consentie uniquement, aucune biométrie."""
    if not isinstance(person_id, str) or not _SLUG.match(person_id):
        raise ValueError("invalid_person_id")
    out = []
    for rec in records:
        aid = _check_asset(rec)
        spans = [s for s in rec.get("person_spans") or []
                 if isinstance(s, dict) and s.get("person_id") == person_id]
        if person_id in (rec.get("person_ids") or []) or spans:
            out.append({"asset_id": aid, "person_id": person_id,
                        "spans": [{"start_s": s.get("start_s"), "end_s": s.get("end_s")}
                                  for s in spans]})
    return out[:_limit(limit)]


def search_by_visual_content(records, *, query_tags, match="any", limit=50):
    """93 — tags visuels indexés par un moteur d'embedding/étiquetage séparé."""
    if match not in ("any", "all") or not query_tags:
        raise ValueError("invalid_query_tags")
    wanted = {_fold(t) for t in query_tags if isinstance(t, str) and t.strip()}
    if not wanted or len(wanted) > 20:
        raise ValueError("invalid_query_tags")
    out = []
    for rec in records:
        aid = _check_asset(rec)
        tags = {_fold(t) for t in rec.get("visual_tags") or [] if isinstance(t, str)}
        hit = wanted & tags
        if hit and (match == "any" or hit == wanted):
            out.append({"asset_id": aid, "matched_tags": sorted(hit),
                        "score": round(len(hit) / len(wanted), 3)})
    out.sort(key=lambda r: -r["score"])
    return out[:_limit(limit)]


def search_by_spoken_words(records, *, query, limit=50):
    """94 — recherche accent-insensible dans les cues de transcription indexées."""
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
        raise ValueError("invalid_query")
    needle = _fold(query.strip())
    out = []
    for rec in records:
        aid = _check_asset(rec)
        for cue in rec.get("transcript_cues") or []:
            if isinstance(cue, dict) and needle in _fold(str(cue.get("text", ""))):
                out.append({"asset_id": aid, "start_s": cue.get("start_s"),
                            "end_s": cue.get("end_s"), "text": cue.get("text")})
    return out[:_limit(limit)]


def search_by_scene(records, *, min_duration_s=None, max_duration_s=None,
                    scene_index=None, limit=50):
    """95 — scènes indexées par le moteur scenes (PySceneDetect/FFmpeg)."""
    out = []
    for rec in records:
        aid = _check_asset(rec)
        for scene in rec.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            dur = scene.get("duration_s")
            if scene_index is not None and scene.get("index") != scene_index:
                continue
            if min_duration_s is not None and not (isinstance(dur, (int, float)) and dur >= min_duration_s):
                continue
            if max_duration_s is not None and not (isinstance(dur, (int, float)) and dur <= max_duration_s):
                continue
            out.append({"asset_id": aid, "scene_index": scene.get("index"),
                        "start_s": scene.get("start_s"), "end_s": scene.get("end_s"),
                        "duration_s": dur})
    return out[:_limit(limit)]


def assign_folder(records, *, asset_ids, folder_id):
    """96 — classement logique par dossier (folder_id slug, jamais un chemin)."""
    if not isinstance(folder_id, str) or not _SLUG.match(folder_id):
        raise ValueError("invalid_folder_id")
    wanted = set()
    for aid in asset_ids:
        if not isinstance(aid, str) or not _ASSET_ID.match(aid):
            raise ValueError("invalid_asset_id")
        wanted.add(aid)
    updated = []
    for rec in records:
        aid = _check_asset(rec)
        copy = dict(rec)
        if aid in wanted:
            copy["folder_id"] = folder_id
            updated.append(aid)
    missing = sorted(wanted - set(updated))
    if missing:
        raise ValueError("asset_not_found:" + ",".join(missing))
    return {"folder_id": folder_id, "asset_ids": sorted(updated)}


def search_by_folder(records, *, folder_id=None, limit=50):
    """96 — liste par folder_id, ou compteurs par dossier si folder_id absent."""
    if folder_id is not None and not _SLUG.match(folder_id):
        raise ValueError("invalid_folder_id")
    counts, out = {}, []
    for rec in records:
        aid = _check_asset(rec)
        fid = rec.get("folder_id")
        if isinstance(fid, str) and _SLUG.match(fid):
            counts[fid] = counts.get(fid, 0) + 1
            if fid == folder_id:
                out.append({"asset_id": aid, "folder_id": fid})
    if folder_id is None:
        return [{"folder_id": k, "count": v} for k, v in sorted(counts.items())]
    return out[:_limit(limit)]
