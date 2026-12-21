"""Agent 140 — dépendances (1224-1225) + QC montage (1226-1232). Logique pure.

Non branché MCP/UI, aucune copie de fichier, aucune analyse pixel.
Entrées: document bundle-like (assets/timelines/clips/effects/documents/
captions/ai_generations) ou liste de clips. Clips: id, asset, track,
start_s|start_ticks, duration_s|duration_ticks, source_in_s|source_in_ticks,
speed, transition_s, luminance/volume/scale/x/y, scene. ticks_per_second
requis si *_ticks. Aucun chemin absolu n'est recopié dans les rapports.
Skill captions: les captions sont des dépendances et leurs trous sont
signalés en continuité si fournis (caption_start_s/caption_end_s par clip
ou document['captions'] avec start_s/end_s).
"""
import math

def _num(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def _safe_rel(p):
    return isinstance(p,str) and p and not p.startswith(("/","\\")) and ".." not in p.replace("\\","/").split("/") and ":" not in p.split("/")[0]

def collect_dependencies(document):
    """1224: inventaire dédupliqué des dépendances référencées/déclarées."""
    if not isinstance(document,dict): raise ValueError("document dict requis")
    deps={}
    def add(kind,ident,used_by,path=None,declared=False):
        if not isinstance(ident,str) or not ident: return
        d=deps.setdefault((kind,ident),{"kind":kind,"id":ident,"used_by":[],"declared":False})
        if used_by and used_by not in d["used_by"]: d["used_by"].append(used_by)
        d["declared"]=d["declared"] or declared
        if path and _safe_rel(path): d.setdefault("paths",[])
        if path and _safe_rel(path) and path not in d.get("paths",[]): d["paths"].append(path)
    for a in document.get("assets",[]) or []:
        if isinstance(a,dict):
            paths=a.get("paths") or ([a["path"]] if a.get("path") else [])
            add("asset",a.get("id"),None,paths[0] if paths else None,True)
            for p in paths[1:]: add("asset",a.get("id"),None,p,True)
            for r in a.get("craft_refs",[]) or []:
                if isinstance(r,dict): add("document",r.get("document"),a.get("id"))
    for d in document.get("documents",[]) or []:
        if isinstance(d,dict): add("document",d.get("id"),None,d.get("path"),True)
    for e in document.get("effects",[]) or []:
        if isinstance(e,dict):
            add("effect",e.get("id"),None,None,True); add("document",e.get("document"),e.get("id"))
    for tl in document.get("timelines",[]) or []:
        if not isinstance(tl,dict): continue
        add("document",tl.get("document"),tl.get("id"))
        for c in tl.get("clips",[]) or []:
            if not isinstance(c,dict): continue
            add("asset",c.get("asset"),c.get("id"))
            for fx in c.get("effects",[]) or []: add("effect",fx,c.get("id"))
            add("font",c.get("font"),c.get("id"))
    for cap in document.get("captions",[]) or []:
        if isinstance(cap,dict):
            add("caption",cap.get("id"),None,cap.get("path"),True)
            add("document",cap.get("document"),cap.get("id")); add("font",cap.get("font"),cap.get("id"))
    for g in document.get("ai_generations",[]) or []:
        if isinstance(g,dict): add("asset",g.get("output_asset"),g.get("id"))
    out=sorted(deps.values(),key=lambda d:(d["kind"],d["id"]))
    for d in out: d["used_by"]=sorted(x for x in d["used_by"] if isinstance(x,str))
    return {"dependencies":out,"count":len(out),
            "by_kind":{k:sum(1 for d in out if d["kind"]==k) for k in sorted({d["kind"] for d in out})}}

def missing_dependencies(document, available_ids=None, available_paths=None):
    """1225: référencé non déclaré, ou déclaré absent des ensembles fournis.
    Sans available_*, seul le non-déclaré est prouvable (pas d'accès disque)."""
    inv=collect_dependencies(document)["dependencies"]
    missing=[]
    for d in inv:
        reasons=[]
        if not d["declared"]: reasons.append("referenced_not_declared")
        if available_ids is not None and d["id"] not in set(available_ids): reasons.append("id_unavailable")
        if available_paths is not None and d.get("paths") and not any(p in set(available_paths) for p in d["paths"]):
            reasons.append("file_unavailable")
        if reasons: missing.append({**d,"reasons":reasons})
    return {"missing":missing,"count":len(missing),"ok":not missing,
            "checked_files":available_paths is not None}

def _clips(document_or_clips,ticks_per_second=None):
    if isinstance(document_or_clips,dict):
        clips=[]
        for tl in document_or_clips.get("timelines",[]) or []:
            for c in (tl.get("clips",[]) or []) if isinstance(tl,dict) else []:
                if isinstance(c,dict): clips.append({**c,"track":c.get("track",tl.get("id","main"))})
        raw=clips
    elif isinstance(document_or_clips,list): raw=[c for c in document_or_clips if isinstance(c,dict)]
    else: raise ValueError("document ou liste de clips requis")
    out=[]
    for i,c in enumerate(raw):
        def sec(skey,tkey,default=None):
            if _num(c.get(skey)): return float(c[skey])
            if _num(c.get(tkey)):
                if not _num(ticks_per_second) or ticks_per_second<=0: raise ValueError("ticks_per_second requis >0")
                return float(c[tkey])/float(ticks_per_second)
            return default
        dur=sec("duration_s","duration_ticks"); start=sec("start_s","start_ticks",0.0)
        if dur is None or dur<=0 or start is None or start<0: raise ValueError(f"clip {c.get('id',i)}: start/duration invalides")
        speed=c.get("speed",1)
        if isinstance(speed,dict) and _num(speed.get("num")) and _num(speed.get("den")) and speed["den"]:
            speed=speed["num"]/speed["den"]
        if not _num(speed) or speed<=0: raise ValueError(f"clip {c.get('id',i)}: speed invalide")
        out.append({**c,"id":str(c.get("id",f"clip_{i}")),"track":str(c.get("track","main")),
                    "start_s":start,"duration_s":dur,"end_s":start+dur,
                    "source_in_s":sec("source_in_s","source_in_ticks",0.0),"speed":float(speed)})
    return sorted(out,key=lambda c:(c["track"],c["start_s"],c["id"]))

def _issue(code,clip,detail,**kw): return {"code":code,"clip_id":clip["id"],"start_s":round(clip["start_s"],3),"detail":detail,**kw}

def detect_short(clips,min_s=0.5,**kw):
    if not _num(min_s) or min_s<0: raise ValueError("min_s >=0")
    return [_issue("clip_too_short",c,f"{c['duration_s']:.3f}s < {min_s}s") for c in _clips(clips,**kw) if c["duration_s"]<min_s]

def detect_long(clips,max_s=30.0,**kw):
    if not _num(max_s) or max_s<=0: raise ValueError("max_s >0")
    return [_issue("clip_too_long",c,f"{c['duration_s']:.3f}s > {max_s}s") for c in _clips(clips,**kw) if c["duration_s"]>max_s]

def detect_repeated(clips,overlap_ratio=0.8,**kw):
    """Même asset + plages source qui se recouvrent >= ratio de la plus courte."""
    if not _num(overlap_ratio) or not 0<overlap_ratio<=1: raise ValueError("overlap_ratio (0,1]")
    cs=_clips(clips,**kw); out=[]
    for i,a in enumerate(cs):
        for b in cs[i+1:]:
            if not a.get("asset") or a.get("asset")!=b.get("asset"): continue
            a_end=a["source_in_s"]+a["duration_s"]*a["speed"]; b_end=b["source_in_s"]+b["duration_s"]*b["speed"]
            ov=max(0.0,min(a_end,b_end)-max(a["source_in_s"],b["source_in_s"]))
            if ov and ov/min(a_end-a["source_in_s"],b_end-b["source_in_s"])>=overlap_ratio:
                out.append(_issue("repeated_plan",b,f"même asset/plage source que {a['id']}",other_clip_id=a["id"],overlap_s=round(ov,3)))
    return out

def _adjacent(cs):
    by={}
    for c in cs: by.setdefault(c["track"],[]).append(c)
    for track in sorted(by):
        seq=sorted(by[track],key=lambda c:c["start_s"])
        yield from zip(seq,seq[1:])

def detect_abrupt_transitions(clips,delta=0.5,**kw):
    """Coupe franche (transition_s=0/absent) + saut luminance/volume/scale.
    Sans métadonnée, une coupe franche seule n'est pas un défaut."""
    out=[]
    for a,b in _adjacent(_clips(clips,**kw)):
        if _num(b.get("transition_s")) and b["transition_s"]>0: continue
        jumps={k:round(abs(float(b[k])-float(a[k])),3) for k in ("luminance","volume","scale") if _num(a.get(k)) and _num(b.get(k)) and abs(b[k]-a[k])>delta}
        if jumps: out.append(_issue("abrupt_transition",b,f"coupe franche, sauts {jumps}",other_clip_id=a["id"],jumps=jumps))
    return out

def detect_visual_jumps(clips,tolerance_s=0.04,position_delta=0.25,**kw):
    """Même asset adjacent: source attendue != source réelle; ou saut x/y/scale."""
    out=[]
    for a,b in _adjacent(_clips(clips,**kw)):
        reasons=[]
        if a.get("asset") and a.get("asset")==b.get("asset"):
            expected=a["source_in_s"]+a["duration_s"]*a["speed"]
            if abs(b["source_in_s"]-expected)>tolerance_s: reasons.append(f"source {b['source_in_s']:.3f}s != attendue {expected:.3f}s")
        for k in ("x","y","scale"):
            if _num(a.get(k)) and _num(b.get(k)) and abs(b[k]-a[k])>position_delta: reasons.append(f"{k} {a[k]}->{b[k]}")
        if reasons: out.append(_issue("visual_jump",b,"; ".join(reasons),other_clip_id=a["id"]))
    return out

def detect_continuity(clips,gap_tolerance_s=0.04,**kw):
    """Trous/chevauchements même piste, changement scene sans transition,
    caption absente sur un clip marqué speech=True."""
    out=[]
    cs=_clips(clips,**kw)
    for a,b in _adjacent(cs):
        gap=b["start_s"]-a["end_s"]
        if gap>gap_tolerance_s: out.append(_issue("continuity_gap",b,f"trou {gap:.3f}s après {a['id']}",other_clip_id=a["id"]))
        elif gap<-gap_tolerance_s: out.append(_issue("continuity_overlap",b,f"chevauchement {-gap:.3f}s avec {a['id']}",other_clip_id=a["id"]))
        if a.get("scene") and b.get("scene") and a["scene"]!=b["scene"] and not (_num(b.get("transition_s")) and b["transition_s"]>0):
            out.append(_issue("continuity_scene_change",b,f"scene {a['scene']}->{b['scene']} sans transition",other_clip_id=a["id"]))
    for c in cs:
        if c.get("speech") and not (_num(c.get("caption_start_s")) and _num(c.get("caption_end_s"))):
            out.append(_issue("continuity_caption_missing",c,"clip parlé sans caption synchronisée"))
    return out

def check_montage(document_or_clips,ticks_per_second=None,min_s=0.5,max_s=30.0):
    """1226: agrégateur. N'inclut ni QA rendu (yourcut/qa) ni visionnage."""
    kw={"ticks_per_second":ticks_per_second}
    checks={"too_short":detect_short(document_or_clips,min_s,**kw),
            "too_long":detect_long(document_or_clips,max_s,**kw),
            "repeated":detect_repeated(document_or_clips,**kw),
            "abrupt_transitions":detect_abrupt_transitions(document_or_clips,**kw),
            "visual_jumps":detect_visual_jumps(document_or_clips,**kw),
            "continuity":detect_continuity(document_or_clips,**kw)}
    if isinstance(document_or_clips,dict):
        checks["missing_dependencies"]=missing_dependencies(document_or_clips)["missing"]
    total=sum(len(v) for v in checks.values())
    return {"ok":total==0,"issue_count":total,"checks":checks,
            "unverified":["analyse pixel/frames","QA rendu ffprobe","visionnage humain","appareil de Nlox"]}
