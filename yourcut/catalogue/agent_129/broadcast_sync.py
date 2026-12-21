"""Agent 129 — broadcast pro : timecode LTC/externe, multi-enregistreurs,
prises, versions de montage, conformation EDL/XML (ids 1127-1135).

Logique pure, stdlib seule, aucun accès fichier/réseau/matériel.
Ne décode PAS un signal LTC audio réel et ne relie aucun média en ligne :
elle calcule offsets/dérives, classe les prises, diffère les versions et
produit un plan de conformation (matché/non-matché) à approuver.
Skills : video-sound-design (synchroniser sur l'évènement, mesurer plutôt
qu'affirmer), critic-loop (entrées invalides, drop-frame, XXE, doublons).
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

__all__ = ["BroadcastError", "parse_timecode", "format_timecode",
           "ltc_offset", "sync_external", "sync_recorders",
           "Take", "select_best_takes", "compare_versions",
           "conform_edl", "conform_xml"]

MAX_EVENTS = 20_000
MAX_XML_BYTES = 5_000_000
_TC = re.compile(r"^(\d{2}):(\d{2}):(\d{2})[:;](\d{2})$")
_EDL = re.compile(
    r"^(\d{3,})\s+(\S+)\s+([VAB])\s+([CDW])\s+"
    r"(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+"
    r"(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+(\d{2}:\d{2}:\d{2}[:;]\d{2})")


class BroadcastError(ValueError):
    pass


def _fps(fps) -> float:
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) \
            or not math.isfinite(fps) or not (1 <= fps <= 240):
        raise BroadcastError(f"fps invalide: {fps!r}")
    return float(fps)


def _nominal(fps: float) -> int:
    return int(round(fps))


def parse_timecode(tc: str, fps) -> int:
    """SMPTE HH:MM:SS:FF (';' = drop-frame 29.97/59.94) -> frames absolues."""
    fps = _fps(fps)
    if not isinstance(tc, str) or not (m := _TC.match(tc.strip())):
        raise BroadcastError(f"timecode invalide: {tc!r}")
    h, mi, s, f = (int(x) for x in m.groups())
    nom = _nominal(fps)
    if mi > 59 or s > 59 or f >= nom or h > 23:
        raise BroadcastError(f"timecode hors limites: {tc!r} à {fps} fps")
    drop = ";" in tc
    if drop and nom not in (30, 60):
        raise BroadcastError("drop-frame seulement en 29.97/59.94")
    total_minutes = 60 * h + mi
    frames = ((h * 3600 + mi * 60 + s) * nom) + f
    if drop:  # 2 (ou 4) numéros sautés par minute sauf chaque 10e
        drop_n = 2 if nom == 30 else 4
        if s == 0 and f < drop_n and mi % 10 != 0:
            raise BroadcastError(f"numéro drop-frame inexistant: {tc!r}")
        frames -= drop_n * (total_minutes - total_minutes // 10)
    return frames


def format_timecode(frames: int, fps, drop: bool = False) -> str:
    fps = _fps(fps)
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 0:
        raise BroadcastError(f"frames invalides: {frames!r}")
    nom = _nominal(fps)
    if drop:
        if nom not in (30, 60):
            raise BroadcastError("drop-frame seulement en 29.97/59.94")
        drop_n = 2 if nom == 30 else 4
        m = total_min(frames, nom, drop_n)
        frames_adj, sep = frames + drop_n * (m - m // 10), ";"
    else:
        frames_adj, sep = frames, ":"
    f = frames_adj % nom
    total_s = frames_adj // nom
    s, mi, h = total_s % 60, (total_s // 60) % 60, (total_s // 3600) % 24
    return f"{h:02d}:{mi:02d}:{s:02d}{sep}{f:02d}"


def total_min(frames: int, nom: int, drop_n: int) -> int:
    """Minutes d'horloge écoulées pour un compte drop-frame (itératif borné)."""
    m = frames // (nom * 60)
    while True:
        adj = frames + drop_n * (m - m // 10)
        m2 = adj // (nom * 60)
        if m2 == m:
            return m
        m = m2


def ltc_offset(ltc_start_tc: str, timeline_start_tc: str, fps,
               *, drift_ppm: float = 0.0, duration_s: float = 0.0) -> dict:
    """1127 : offset (frames/s) pour aligner un enregistrement LTC sur la
    timeline + dérive estimée sur la durée (à mesurer, jamais supposée nulle
    en silence : rapportée même à 0)."""
    if not math.isfinite(drift_ppm) or abs(drift_ppm) > 10_000:
        raise BroadcastError("drift_ppm hors limites")
    if not math.isfinite(duration_s) or duration_s < 0:
        raise BroadcastError("duration_s invalide")
    fps = _fps(fps)
    off = parse_timecode(timeline_start_tc, fps) \
        - parse_timecode(ltc_start_tc, fps)
    drift_frames = duration_s * fps * drift_ppm / 1e6
    return {"offset_frames": off, "offset_s": off / fps,
            "drift_frames_over_duration": drift_frames,
            "needs_resync": abs(drift_frames) >= 1.0}


def sync_external(clips, reference_tc: str, fps) -> list[dict]:
    """1128 : place chaque clip par son TC source externe relatif à la réf.
    clips: [{id, source_tc, duration_frames}] -> start_frames triés.
    Chevauchements signalés, jamais déplacés en silence."""
    fps = _fps(fps)
    ref = parse_timecode(reference_tc, fps)
    seen, out = set(), []
    for c in clips or []:
        cid = c.get("id")
        if not cid or cid in seen:
            raise BroadcastError(f"id clip absent/dupliqué: {cid!r}")
        seen.add(cid)
        dur = c.get("duration_frames")
        if isinstance(dur, bool) or not isinstance(dur, int) or dur <= 0:
            raise BroadcastError(f"clip {cid}: duration_frames > 0 requis")
        start = parse_timecode(c.get("source_tc", ""), fps) - ref
        out.append({"id": cid, "start_frames": start, "end_frames": start + dur,
                    "before_reference": start < 0})
    out.sort(key=lambda x: (x["start_frames"], x["id"]))
    for a, b in zip(out, out[1:]):
        b["overlaps_previous"] = b["start_frames"] < a["end_frames"]
    if out:
        out[0]["overlaps_previous"] = False
    return out


def sync_recorders(recorders, fps) -> dict:
    """1129 : aligne N enregistreurs sur le premier (référence).
    recorders: [{id, start_tc, duration_frames, drift_ppm?}]"""
    fps = _fps(fps)
    recs = list(recorders or [])
    if len(recs) < 2:
        raise BroadcastError("au moins 2 enregistreurs")
    ids = [r.get("id") for r in recs]
    if len(set(ids)) != len(ids) or not all(ids):
        raise BroadcastError("ids enregistreurs uniques requis")
    base = parse_timecode(recs[0].get("start_tc", ""), fps)
    aligned = []
    for r in recs:
        dur = r.get("duration_frames")
        if isinstance(dur, bool) or not isinstance(dur, int) or dur <= 0:
            raise BroadcastError(f"{r['id']}: duration_frames > 0 requis")
        off = parse_timecode(r.get("start_tc", ""), fps) - base
        drift = dur * float(r.get("drift_ppm", 0.0)) / 1e6
        aligned.append({"id": r["id"], "offset_frames": off,
                        "end_frames": off + dur, "drift_frames": drift,
                        "needs_resync": abs(drift) >= 1.0})
    common_start = max(a["offset_frames"] for a in aligned)
    common_end = min(a["end_frames"] for a in aligned)
    return {"reference": ids[0], "recorders": aligned,
            "common_window": [common_start, common_end],
            "has_common_window": common_end > common_start}


@dataclass(frozen=True)
class Take:
    """1130 : prise gérée (scène/plan/prise, statut, note 0-5)."""
    id: str
    scene: str
    shot: str
    take_no: int
    status: str = "ok"          # ok | circled | reject
    rating: float = 0.0
    duration_s: float = 0.0
    audio_peak_dbfs: float = -60.0

    def __post_init__(self):
        if not self.id or not self.scene or self.take_no < 1:
            raise BroadcastError("prise: id/scene/take_no>=1 requis")
        if self.status not in ("ok", "circled", "reject"):
            raise BroadcastError(f"statut prise invalide: {self.status!r}")
        if not (0 <= self.rating <= 5) or self.duration_s < 0 \
                or not (-120 <= self.audio_peak_dbfs <= 0):
            raise BroadcastError("prise: rating/durée/pic hors limites")


def select_best_takes(takes) -> dict:
    """1131 : meilleure prise par (scène, plan). Score explicite et
    déterministe : circled > rating > pic audio sain (-12..-3 dBFS) ;
    reject jamais choisi ; égalité -> plus petit take_no."""
    groups: dict[tuple, list[Take]] = {}
    seen = set()
    for t in takes or []:
        if not isinstance(t, Take) or t.id in seen:
            raise BroadcastError(f"prise invalide/dupliquée: {t!r}")
        seen.add(t.id)
        groups.setdefault((t.scene, t.shot), []).append(t)
    chosen, empty = {}, []
    for key in sorted(groups):
        cand = [t for t in groups[key] if t.status != "reject"]
        if not cand:
            empty.append(f"{key[0]}/{key[1]}")
            continue
        def score(t: Take):
            audio = 1.0 if -12 <= t.audio_peak_dbfs <= -3 else 0.0
            return (t.status == "circled", t.rating, audio, -t.take_no)
        best = max(cand, key=score)
        chosen[f"{key[0]}/{key[1]}"] = {"take_id": best.id,
                                        "take_no": best.take_no,
                                        "status": best.status,
                                        "rating": best.rating}
    return {"chosen": chosen, "no_usable_take": empty}


def compare_versions(a_clips, b_clips) -> dict:
    """1132/1133 : diff de deux versions de montage (clips {id, asset,
    start_frames, source_in_frames, duration_frames})."""
    def index(clips, label):
        out = {}
        for c in clips or []:
            cid = c.get("id")
            if not cid or cid in out:
                raise BroadcastError(f"{label}: id absent/dupliqué {cid!r}")
            for k in ("start_frames", "source_in_frames", "duration_frames"):
                if isinstance(c.get(k), bool) or not isinstance(c.get(k), int):
                    raise BroadcastError(f"{label} {cid}: {k} entier requis")
            out[cid] = c
        return out
    a, b = index(a_clips, "A"), index(b_clips, "B")
    changed = []
    for cid in sorted(a.keys() & b.keys()):
        delta = {k: b[cid][k] - a[cid][k] for k in
                 ("start_frames", "source_in_frames", "duration_frames")
                 if b[cid][k] != a[cid][k]}
        asset = a[cid].get("asset") != b[cid].get("asset")
        if delta or asset:
            changed.append({"id": cid, "delta_frames": delta,
                            "asset_changed": asset})
    return {"added": sorted(b.keys() - a.keys()),
            "removed": sorted(a.keys() - b.keys()),
            "changed": changed,
            "identical": not (b.keys() ^ a.keys()) and not changed}


def _conform(events, assets, handles_frames: int) -> dict:
    if isinstance(handles_frames, bool) or not isinstance(handles_frames, int) \
            or handles_frames < 0:
        raise BroadcastError("handles_frames >= 0 requis")
    by_key = {}
    for asset in assets or []:
        for key in (asset.get("reel"), asset.get("name"), asset.get("id")):
            if key:
                by_key.setdefault(str(key).upper(), asset)
    plan, unmatched = [], []
    for ev in events:
        asset = by_key.get(str(ev["reel"]).upper())
        if asset is None:
            unmatched.append(ev)
            continue
        plan.append({**ev, "asset_id": asset.get("id"),
                     "source_in_frames": ev["source_in_frames"] - handles_frames,
                     "source_out_frames": ev["source_out_frames"] + handles_frames,
                     "handles_frames": handles_frames})
    return {"plan": plan, "unmatched": unmatched,
            "complete": not unmatched and bool(plan)}


def conform_edl(text: str, assets, fps, handles_frames: int = 0) -> dict:
    """1134 : conformation depuis EDL CMX3600 (événements V/A/B, coupes).
    Tout événement non matché est rapporté ; rien n'est inventé."""
    fps = _fps(fps)
    if not isinstance(text, str) or not text.strip():
        raise BroadcastError("EDL vide")
    events = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.upper().startswith(("TITLE:", "FCM:")):
            continue
        if m := _EDL.match(line):
            num, reel, track, _trans, si, so, ri, ro = m.groups()
            ev = {"event": int(num), "reel": reel, "track": track,
                  "source_in_frames": parse_timecode(si, fps),
                  "source_out_frames": parse_timecode(so, fps),
                  "record_in_frames": parse_timecode(ri, fps),
                  "record_out_frames": parse_timecode(ro, fps)}
            if ev["source_out_frames"] <= ev["source_in_frames"] or \
                    ev["record_out_frames"] <= ev["record_in_frames"]:
                raise BroadcastError(f"événement {num}: fin <= début")
            events.append(ev)
            if len(events) > MAX_EVENTS:
                raise BroadcastError("trop d'événements EDL")
        elif line[0].isdigit():
            raise BroadcastError(f"ligne EDL non reconnue: {line[:80]!r}")
    if not events:
        raise BroadcastError("aucun événement EDL")
    return _conform(events, assets, handles_frames)


def conform_xml(text: str, assets, fps, handles_frames: int = 0) -> dict:
    """1135 : conformation depuis XML type xmeml/FCPXML simplifié :
    <clipitem>/<asset-clip name= reel= start= end= in= out=> (frames).
    DTD/entités refusées (XXE), taille bornée."""
    _fps(fps)
    if not isinstance(text, str) or not text.strip():
        raise BroadcastError("XML vide")
    if len(text.encode()) > MAX_XML_BYTES:
        raise BroadcastError("XML trop grand")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise BroadcastError("DTD/entités XML refusées")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise BroadcastError(f"XML illisible: {exc}") from exc
    events = []
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] not in ("clipitem", "asset-clip", "clip"):
            continue
        name = el.get("name") or el.findtext("name")
        reel = el.get("reel") or name
        def _int(attr, child):
            raw = el.get(attr) or el.findtext(child)
            try:
                return int(raw)
            except (TypeError, ValueError):
                raise BroadcastError(f"clip {name!r}: {attr} entier requis")
        if not reel:
            raise BroadcastError("clip XML sans nom/reel")
        ev = {"event": len(events) + 1, "reel": reel, "track": "V",
              "source_in_frames": _int("in", "in"),
              "source_out_frames": _int("out", "out"),
              "record_in_frames": _int("start", "start"),
              "record_out_frames": _int("end", "end")}
        if ev["source_out_frames"] <= ev["source_in_frames"] or \
                ev["record_out_frames"] <= ev["record_in_frames"]:
            raise BroadcastError(f"clip {name!r}: fin <= début")
        events.append(ev)
        if len(events) > MAX_EVENTS:
            raise BroadcastError("trop de clips XML")
    if not events:
        raise BroadcastError("aucun clip XML")
    return _conform(events, assets, handles_frames)
