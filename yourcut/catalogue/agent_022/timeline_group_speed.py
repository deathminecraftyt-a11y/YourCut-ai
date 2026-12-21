"""Agent 022 — logique pure (stdlib) timeline : chevauchements, sync,
sélection multiple, édition groupée, copie propriétés/effets, remplacement
média, vitesse constante et variable. Aucun shell, asset_id seulement.
Clips = dicts {id, track_id, asset_id, start_ticks, duration_ticks,
source_in_ticks, speed:{num,den}|number, properties:{}, effects:[],
link_group?, sync_offset_ticks?}. Toutes les fonctions sont pures
(copies profondes, entrées jamais mutées) et atomiques (ValueError si
le résultat serait invalide, ex. chevauchement créé).
Motion (skill motion-design-premium) : une rampe de vitesse ne doit pas
être linéaire par défaut côté UI — proposer des segments à accélération
progressive (ease) ; ici les segments sont explicites et typés.
"""
from __future__ import annotations
import copy
from fractions import Fraction

def _speed(clip) -> Fraction:
    s = clip.get("speed", 1)
    f = Fraction(int(s["num"]), int(s["den"])) if isinstance(s, dict) else Fraction(s).limit_denominator(10000)
    if f <= 0: raise ValueError(f"clip {clip.get('id')}: speed > 0 requis")
    return f

def _check(clip):
    for k in ("id", "track_id", "asset_id"):
        if not isinstance(clip.get(k), str) or not clip[k]: raise ValueError(f"clip: {k} (str) requis")
    for k in ("start_ticks", "duration_ticks"):
        if not isinstance(clip.get(k), int) or isinstance(clip[k], bool): raise ValueError(f"clip {clip['id']}: {k} int requis")
    if clip["start_ticks"] < 0 or clip["duration_ticks"] <= 0: raise ValueError(f"clip {clip['id']}: bornes invalides")
    _speed(clip)

def detect_overlaps(clips):
    """185 — paires chevauchantes par piste (fin exclusive : adjacents OK)."""
    by = {}
    for c in clips:
        _check(c); by.setdefault(c["track_id"], []).append(c)
    out = []
    for track, cs in sorted(by.items()):
        cs = sorted(cs, key=lambda c: (c["start_ticks"], c["id"]))
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                ov = a["start_ticks"] + a["duration_ticks"] - b["start_ticks"]
                if ov <= 0: break
                if True:
                    out.append({"track_id": track, "clip_a": a["id"], "clip_b": b["id"], "overlap_ticks": ov})
    return out

def detect_out_of_sync(clips, tolerance_ticks=0):
    """186 — clips d'un même link_group : écart vs sync_offset_ticks attendu
    (relatif au clip ancre = plus petit offset attendu, départ le plus tôt)."""
    if tolerance_ticks < 0: raise ValueError("tolerance_ticks >= 0")
    groups = {}
    for c in clips:
        _check(c)
        if c.get("link_group"): groups.setdefault(c["link_group"], []).append(c)
    out = []
    for g, cs in sorted(groups.items()):
        if len(cs) < 2: continue
        anchor = min(cs, key=lambda c: (c.get("sync_offset_ticks", 0), c["start_ticks"]))
        base = anchor["start_ticks"] - anchor.get("sync_offset_ticks", 0)
        for c in cs:
            drift = c["start_ticks"] - (base + c.get("sync_offset_ticks", 0))
            if abs(drift) > tolerance_ticks:
                out.append({"link_group": g, "clip_id": c["id"], "anchor_id": anchor["id"], "drift_ticks": drift})
    return sorted(out, key=lambda x: x["clip_id"])

def multi_select(clips, *, clip_ids=None, track_ids=None, asset_id=None, range_ticks=None):
    """187 — sélection multiple par critères combinés (ET). Retourne ids triés
    par (start, track, id). range_ticks=(début, fin) : intersection non vide."""
    sel = []
    for c in clips:
        _check(c)
        if clip_ids is not None and c["id"] not in set(clip_ids): continue
        if track_ids is not None and c["track_id"] not in set(track_ids): continue
        if asset_id is not None and c["asset_id"] != asset_id: continue
        if range_ticks is not None:
            lo, hi = range_ticks
            if hi <= lo: raise ValueError("range_ticks: fin > début requis")
            if c["start_ticks"] >= hi or c["start_ticks"] + c["duration_ticks"] <= lo: continue
        sel.append(c)
    return [c["id"] for c in sorted(sel, key=lambda c: (c["start_ticks"], c["track_id"], c["id"]))]

def _by_id(clips, ids):
    m = {c["id"]: c for c in clips}
    missing = [i for i in ids if i not in m]
    if missing: raise ValueError(f"clips introuvables: {missing}")
    if len(set(ids)) != len(ids): raise ValueError("ids en double")
    return m

def group_edit(clips, clip_ids, *, delta_ticks=0, property_updates=None):
    """188 — déplace et/ou met à jour les propriétés d'un groupe, atomique :
    refus si départ < 0 ou chevauchement résultant (cause racine, pas de
    correction silencieuse)."""
    if not clip_ids: raise ValueError("clip_ids non vide requis")
    _by_id(clips, clip_ids)
    out = copy.deepcopy(list(clips))
    for c in out:
        if c["id"] in set(clip_ids):
            c["start_ticks"] += int(delta_ticks)
            if property_updates: c.setdefault("properties", {}).update(copy.deepcopy(property_updates))
            _check(c)
    ov = detect_overlaps(out)
    if ov: raise ValueError(f"chevauchement résultant: {ov}")
    return out

def copy_properties(clips, source_id, target_ids, keys):
    """189 — copie profonde des propriétés listées (whitelist explicite)."""
    if not keys: raise ValueError("keys non vide requis")
    m = _by_id(clips, [source_id, *target_ids])
    props = m[source_id].get("properties", {})
    missing = [k for k in keys if k not in props]
    if missing: raise ValueError(f"propriétés absentes de la source: {missing}")
    out = copy.deepcopy(list(clips))
    for c in out:
        if c["id"] in set(target_ids):
            for k in keys: c.setdefault("properties", {})[k] = copy.deepcopy(props[k])
    return out

def copy_effects(clips, source_id, target_ids, *, mode="replace"):
    """190 — copie profonde des effets ; ids d'effets re-suffixés par cible
    pour éviter les doublons. mode: replace|append."""
    if mode not in ("replace", "append"): raise ValueError("mode replace|append")
    m = _by_id(clips, [source_id, *target_ids])
    src = m[source_id].get("effects", [])
    out = copy.deepcopy(list(clips))
    for c in out:
        if c["id"] in set(target_ids):
            copied = []
            for e in src:
                e2 = copy.deepcopy(e)
                if isinstance(e2, dict) and e2.get("id"): e2["id"] = f"{e2['id']}@{c['id']}"
                copied.append(e2)
            c["effects"] = copied if mode == "replace" else [*c.get("effects", []), *copied]
    return out

def replace_media(clips, clip_id, new_asset_id, *, new_source_duration_ticks=None):
    """191 — remplace asset_id en préservant réglages/effets/vitesse/position.
    Refus si le nouveau média est trop court pour source_in + durée source
    consommée (duration_ticks * speed)."""
    if not isinstance(new_asset_id, str) or not new_asset_id: raise ValueError("new_asset_id requis")
    m = _by_id(clips, [clip_id]); c0 = m[clip_id]; _check(c0)
    needed = c0.get("source_in_ticks", 0) + Fraction(c0["duration_ticks"]) * _speed(c0)
    if new_source_duration_ticks is not None and Fraction(new_source_duration_ticks) < needed:
        raise ValueError(f"média trop court: {new_source_duration_ticks} < {needed} ticks requis")
    out = copy.deepcopy(list(clips))
    for c in out:
        if c["id"] == clip_id:
            c["replaced_from_asset_id"] = c["asset_id"]; c["asset_id"] = new_asset_id
    return out

def set_speed(clips, clip_id, speed_num, speed_den=1):
    """192 — ralentissement (<1) / accélération (>1) : durée timeline =
    durée source / vitesse, arrondi au tick le plus proche (>=1).
    Refus atomique si chevauchement résultant sur la piste."""
    new = Fraction(int(speed_num), int(speed_den))
    if new <= 0: raise ValueError("vitesse > 0 requise")
    m = _by_id(clips, [clip_id]); c0 = m[clip_id]; _check(c0)
    source_dur = Fraction(c0["duration_ticks"]) * _speed(c0)
    out = copy.deepcopy(list(clips))
    for c in out:
        if c["id"] == clip_id:
            c["speed"] = {"num": new.numerator, "den": new.denominator}
            c["duration_ticks"] = max(1, round(source_dur / new))
    ov = detect_overlaps(out)
    if ov: raise ValueError(f"chevauchement résultant: {ov}")
    return out

def variable_speed_map(segments):
    """193 — vitesse variable par segments source explicites
    [{source_duration_ticks, speed_num, speed_den}] -> segments timeline
    + durée totale. Rampe conseillée non linéaire (ease) côté appelant."""
    if not segments: raise ValueError("segments non vide requis")
    out, t_cursor, s_cursor = [], Fraction(0), 0
    for s in segments:
        sd = s["source_duration_ticks"]; sp = Fraction(int(s["speed_num"]), int(s.get("speed_den", 1)))
        if not isinstance(sd, int) or sd <= 0 or sp <= 0: raise ValueError(f"segment invalide: {s}")
        td = Fraction(sd) / sp
        out.append({"source_start_ticks": s_cursor, "source_duration_ticks": sd,
                    "speed": {"num": sp.numerator, "den": sp.denominator},
                    "timeline_start_ticks": float(t_cursor), "timeline_duration_ticks": float(td)})
        s_cursor += sd; t_cursor += td
    return {"segments": out, "total_source_ticks": s_cursor, "total_timeline_ticks": float(t_cursor)}

def source_time_at(segments, timeline_offset_ticks):
    """193 — instant source correspondant à un offset timeline (rampe)."""
    m = variable_speed_map(segments)
    if timeline_offset_ticks < 0 or timeline_offset_ticks > m["total_timeline_ticks"]:
        raise ValueError("offset hors rampe")
    for s in m["segments"]:
        end = s["timeline_start_ticks"] + s["timeline_duration_ticks"]
        if timeline_offset_ticks <= end:
            sp = Fraction(s["speed"]["num"], s["speed"]["den"])
            return float(s["source_start_ticks"] + Fraction(str(timeline_offset_ticks - s["timeline_start_ticks"])) * sp)
    return float(m["total_source_ticks"])
