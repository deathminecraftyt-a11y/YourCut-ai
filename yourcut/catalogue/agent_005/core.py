"""Agent 005 — pure stdlib logic (no I/O, no shell, no paths, asset_id only).

Covers ids 36-44: metadata, production notes, changelog view,
sequence templates, settings import/export, media import planning
(single + batch, video/image/audio). Actual file import stays in
yourcut.core.assets.AssetRegistry behind user approval; this module
only validates/plans typed requests for a future yourcut.* wiring.
Style hints follow quantum-royal-glass-style (#1D4ED8/#3B82F6) and
motion-design-premium (stagger, no linear holds) as data only.
"""
from __future__ import annotations
import copy, re
from typing import Any

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_ASSET = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")
_SHA = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
_FORBIDDEN = {"path","url","shell","command","secret","token","password","api_key"}
KINDS = ("video","image","audio")
LIMITS = {"video":2048*1024*1024,"audio":512*1024*1024,"image":64*1024*1024}
ACCENT_LIGHT, ACCENT_DARK = "#1D4ED8", "#3B82F6"

def _id(v, name):
    if not isinstance(v,str) or not _ID.match(v): raise ValueError(f"{name} invalide")
    return v
def _text(v,name,lo=1,hi=2000):
    if not isinstance(v,str) or not lo<=len(v.strip())<=hi: raise ValueError(f"{name} invalide")
    return v.strip()

# 36 metadata
def normalize_metadata(meta: dict) -> dict:
    if not isinstance(meta,dict) or len(meta)>64: raise ValueError("metadata invalide")
    out={}
    for k,v in meta.items():
        if not isinstance(k,str) or k.lower() in _FORBIDDEN or not re.match(r"^[a-z][a-z0-9_]{0,63}$",k):
            raise ValueError(f"clé metadata refusée: {k!r}")
        if isinstance(v,bool) or v is None or isinstance(v,(int,float)): out[k]=v
        elif isinstance(v,str) and len(v)<=500 and "://" not in v and not v.startswith(("/","~")): out[k]=v
        elif isinstance(v,list) and len(v)<=32 and all(isinstance(x,str) and len(x)<=100 for x in v): out[k]=list(v)
        else: raise ValueError(f"valeur metadata refusée: {k}")
    return out

# 37 production notes (in-memory model; persistence = bundle layer, to wire)
class ProductionNotes:
    def __init__(self): self._n={}
    def add(self, note_id, project_id, text, *, at_ms=0, pinned=False, author="user"):
        _id(note_id,"note_id"); _id(project_id,"project_id")
        if note_id in self._n: raise ValueError("note_id déjà présent")
        if not isinstance(at_ms,int) or at_ms<0: raise ValueError("at_ms invalide")
        note={"note_id":note_id,"project_id":project_id,"text":_text(text,"text",1,4000),
              "at_ms":at_ms,"pinned":bool(pinned),"author":_text(author,"author",1,64)}
        self._n[note_id]=note; return copy.deepcopy(note)
    def list(self, project_id, query=""):
        _id(project_id,"project_id"); q=query.lower()
        rows=[n for n in self._n.values() if n["project_id"]==project_id and q in n["text"].lower()]
        return copy.deepcopy(sorted(rows,key=lambda n:(not n["pinned"],n["at_ms"],n["note_id"])))
    def remove(self, note_id, project_id):
        n=self._n.get(note_id)
        if not n or n["project_id"]!=project_id: raise ValueError("note introuvable")
        del self._n[note_id]; return True

# 38 changelog view over existing journal/history entries
def changelog(entries, *, limit=50):
    if not isinstance(limit,int) or not 1<=limit<=200: raise ValueError("limit invalide")
    out=[]
    for e in entries:
        if not isinstance(e,dict): continue
        out.append({"revision":e.get("revision"),"label":str(e.get("label",""))[:200],
                    "operations":len(e.get("operations",[])) if isinstance(e.get("operations"),list) else 0})
    return out[-limit:]

# 39 sequence templates
def validate_sequence_template(t: dict) -> dict:
    if not isinstance(t,dict): raise ValueError("template invalide")
    _id(t.get("template_id"),"template_id"); _text(t.get("name"),"name",1,120)
    w,h=t.get("width"),t.get("height")
    if not all(isinstance(x,int) and 16<=x<=16384 for x in (w,h)): raise ValueError("dimensions invalides")
    tracks=t.get("tracks")
    if not isinstance(tracks,list) or not 1<=len(tracks)<=32: raise ValueError("tracks invalides")
    for tr in tracks:
        if not isinstance(tr,dict) or tr.get("kind") not in ("video","audio","text","effect"): raise ValueError("track kind invalide")
        _id(tr.get("track_id"),"track_id")
    return {"template_id":t["template_id"],"name":t["name"].strip(),"width":w,"height":h,
            "tracks":copy.deepcopy(tracks),
            "style":{"accent_light":ACCENT_LIGHT,"accent_dark":ACCENT_DARK,"glass":True},
            "motion":{"stagger_ms":80,"linear":False,"max_hold_ms":500}}
def instantiate_sequence(template: dict, sequence_id: str) -> dict:
    t=validate_sequence_template(template); _id(sequence_id,"sequence_id")
    return {"sequence_id":sequence_id,"from_template":t["template_id"],"width":t["width"],
            "height":t["height"],"tracks":copy.deepcopy(t["tracks"]),"clips":[]}

# 40 settings import/export (whitelist, round-trip)
_SETTING_KEYS={"width","height","fps_num","fps_den","language","export_preset","theme"}
def export_settings(settings: dict) -> dict:
    if not isinstance(settings,dict): raise ValueError("settings invalides")
    unknown=set(settings)-_SETTING_KEYS
    if unknown: raise ValueError(f"settings inconnus: {sorted(unknown)}")
    out=dict(settings)
    if "theme" in out and out["theme"] not in ("light","dark","system"): raise ValueError("theme invalide")
    if "language" in out and not re.match(r"^[a-z]{2}(-[A-Z]{2})?$",str(out["language"])): raise ValueError("language invalide")
    for k in ("width","height","fps_num","fps_den"):
        if k in out and (not isinstance(out[k],int) or out[k]<=0): raise ValueError(f"{k} invalide")
    return {"schema":"yourcut.settings/1","settings":out}
def import_settings(payload: dict) -> dict:
    if not isinstance(payload,dict) or payload.get("schema")!="yourcut.settings/1": raise ValueError("schéma settings refusé")
    return export_settings(payload.get("settings",{}))["settings"]

# 41-44 import planning (asset_id + sha only; approval outside MCP)
def plan_import(project_id, asset_id, kind, sha256, size_bytes=None):
    _id(project_id,"project_id")
    if not isinstance(asset_id,str) or not _ASSET.match(asset_id): raise ValueError("asset_id invalide")
    if kind not in KINDS: raise ValueError("kind invalide")
    if not isinstance(sha256,str) or not _SHA.match(sha256): raise ValueError("sha256 invalide")
    if size_bytes is not None and (not isinstance(size_bytes,int) or size_bytes<=0 or size_bytes>LIMITS[kind]):
        raise ValueError("taille hors limite")
    return {"project_id":project_id,"asset_id":asset_id,"kind":kind,
            "sha256":sha256.removeprefix("sha256:"),"approval":"plan_or_user_required",
            "engine":"yourcut.core.assets.AssetRegistry"}
def plan_batch_import(project_id, items):
    """42: several videos (or mixed media) at once; dedup by sha, all-or-nothing plan."""
    if not isinstance(items,list) or not 1<=len(items)<=100: raise ValueError("batch invalide (1..100)")
    plans=[plan_import(project_id,i.get("asset_id"),i.get("kind"),i.get("sha256"),i.get("size_bytes"))
           if isinstance(i,dict) else (_ for _ in ()).throw(ValueError("item invalide")) for i in items]
    seen=set(); uniq=[]
    for p in plans:
        if p["sha256"] not in seen: seen.add(p["sha256"]); uniq.append(p)
    return {"project_id":project_id,"count":len(uniq),"duplicates_removed":len(plans)-len(uniq),
            "items":uniq,"approval":"plan_or_user_required"}
