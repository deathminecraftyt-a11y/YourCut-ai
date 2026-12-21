"""Pure logic for features 379-387. No I/O, network, eval/exec, or external app launch.
Captions skill applied to manual subtitles: centred, y=71.5%, size=3.2% height,
max width 68%, Shorts safe zones (right 16%, bottom 25%, top 8%).
Evidence skill: these are coded+unit-tested only, not proven end-to-end.
"""
import hashlib, json, math, re

def _num(v, lo=None, hi=None):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v): raise ValueError("number expected")
    if lo is not None and v<lo: raise ValueError("below min")
    if hi is not None and v>hi: raise ValueError("above max")
    return float(v)
def _text(v, maxlen=500):
    if not isinstance(v,str) or not v.strip() or len(v)>maxlen: raise ValueError("text expected")
    if any(ord(c)<32 and c not in "\n\t" for c in v): raise ValueError("control chars")
    return v.strip()
def _ease(p): p=_num(p,0,1); return p*p*(3-2*p)

# 379
def data_visualization(kind, series, progress=1.0):
    if kind not in ("bar","line","pie","counter"): raise ValueError("kind")
    if not isinstance(series,list) or not 1<=len(series)<=100: raise ValueError("series")
    vals=[]; labels=[]
    for s in series:
        if not isinstance(s,dict): raise ValueError("point")
        labels.append(_text(s.get("label"),80)); vals.append(_num(s.get("value")))
    e=_ease(progress)
    if kind=="pie":
        if any(v<0 for v in vals) or sum(vals)<=0: raise ValueError("pie values >=0, sum>0")
        total=sum(vals); start=0.0; out=[]
        for lab,v in zip(labels,vals):
            sweep=360*v/total*e; out.append({"label":lab,"value":v,"start_deg":round(start,4),"sweep_deg":round(sweep,4)}); start+=360*v/total
        return {"kind":kind,"items":out}
    mx=max(vals); mn=min(0.0,min(vals)); span=(mx-mn) or 1.0
    items=[{"label":l,"value":v,"normalized":round((v-mn)/span*e,6),
            "display_value":round(v*e,4)} for l,v in zip(labels,vals)]
    return {"kind":kind,"min":mn,"max":mx,"items":items}

# 380
TEMPLATES={
 "lower_third":{"duration_s":3.0,"accent":"#1D4ED8","position":"bottom_left"},
 "title_reveal":{"duration_s":2.0,"accent":"#3B82F6","position":"center"},
 "data_callout":{"duration_s":2.5,"accent":"#1D4ED8","position":"top_right"},
 "kinetic_text":{"duration_s":1.5,"accent":"#3B82F6","position":"center"},
}
def motion_template(template_id, params=None):
    if template_id not in TEMPLATES: raise ValueError("unknown template")
    p=dict(TEMPLATES[template_id]); params=params or {}
    if not isinstance(params,dict) or set(params)-set(p): raise ValueError("unknown param")
    p.update(params); p["duration_s"]=_num(p["duration_s"],0.1,60)
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}",str(p["accent"])): raise ValueError("accent")
    if p["position"] not in ("center","bottom_left","top_right","bottom_center"): raise ValueError("position")
    return {"template_id":template_id,"params":p,"keyframes":[
        {"t":0.0,"opacity":0.0,"offset_y":24},{"t":round(p["duration_s"]*0.2,4),"opacity":1.0,"offset_y":0},
        {"t":p["duration_s"],"opacity":1.0,"offset_y":0}]}

# 381 - proprietary .aep cannot be parsed here; validate descriptor + plan only
def import_after_effects(filename, size_bytes, layers=None):
    name=_text(filename,255)
    if not re.search(r"\.(aep|aepx)$",name,re.I): raise ValueError("expected .aep/.aepx")
    if isinstance(size_bytes,bool) or not isinstance(size_bytes,int) or not 1<=size_bytes<=2_000_000_000: raise ValueError("size")
    layers=layers or []
    if not isinstance(layers,list) or len(layers)>1000: raise ValueError("layers")
    clean=[]
    for l in layers:
        if not isinstance(l,dict): raise ValueError("layer")
        clean.append({"name":_text(l.get("name"),120),"type":l.get("type") if l.get("type") in ("text","solid","footage","null","shape","unknown") else "unknown"})
    return {"source":name,"format":name.rsplit(".",1)[1].lower(),"layers":clean,
            "plan":["extract via licensed AE/interchange exporter","map text/solid layers","report unsupported effects/plugins"],
            "limitations":"Proprietary .aep not parsed by pure logic; scripts/expressions never executed"}

# 382 - descriptor/change detection only, never launches external app
APPS={"blender","gimp","inkscape","kdenlive","audacity","after_effects","photoshop"}
def dynamic_link(app, asset_id, revision, previous_revision=None):
    if app not in APPS: raise ValueError("app not allowlisted")
    asset=_text(asset_id,120); rev=_text(revision,128)
    if not re.fullmatch(r"[A-Za-z0-9._\-]+",asset): raise ValueError("asset_id")
    changed=previous_revision is not None and rev!=previous_revision
    return {"app":app,"asset_id":asset,"revision":rev,"changed":changed,
            "action":"refresh_preview" if changed else "none",
            "link_key":hashlib.sha256(f"{app}:{asset}:{rev}".encode()).hexdigest()[:16]}

# 383
LIBRARY=[
 {"id":"fade_in","category":"entrance","duration_s":0.5},{"id":"slide_up","category":"entrance","duration_s":0.6},
 {"id":"pop","category":"emphasis","duration_s":0.4},{"id":"pulse","category":"emphasis","duration_s":1.0},
 {"id":"fade_out","category":"exit","duration_s":0.5},{"id":"typewriter","category":"text","duration_s":1.2},
]
def animation_library(query="", category=None):
    q=str(query).lower()
    return [dict(a) for a in LIBRARY if q in a["id"] and (category is None or a["category"]==category)]
def apply_animation(preset_id, start_s=0.0, duration_s=None):
    m=[a for a in LIBRARY if a["id"]==preset_id]
    if not m: raise ValueError("unknown preset")
    start=_num(start_s,0); dur=_num(duration_s if duration_s is not None else m[0]["duration_s"],0.05,60)
    return {"preset_id":preset_id,"start_s":start,"end_s":round(start+dur,4),
            "keyframes":[{"t":start,"progress":0.0},{"t":round(start+dur,4),"progress":1.0}]}

# 384 - preview plan/cache key, not a realtime renderer
def realtime_preview(duration_s, fps=30, width=1920, height=1080, budget="balanced"):
    dur=_num(duration_s,0.1,3600); fps=_num(fps,1,240)
    if budget not in ("draft","balanced","full"): raise ValueError("budget")
    scale={"draft":0.25,"balanced":0.5,"full":1.0}[budget]
    frames=int(round(dur*fps))
    spec={"duration_s":dur,"fps":fps,"width":int(width*scale),"height":int(height*scale),"frames":frames,"scale":scale}
    spec["cache_key"]=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()[:16]
    spec["frame_times_sample"]=[round(i/fps,4) for i in range(min(frames,5))]
    return spec

# 385/386
def _layer(text,start_s,duration_s,x,y,size_pct,kind):
    t=_text(text,500); start=_num(start_s,0); dur=_num(duration_s,0.1,3600)
    x=_num(x,0,1); y=_num(y,0,1); size=_num(size_pct,0.005,0.3)
    # crude width estimate: 0.6*size per char relative to height; flag overflow only
    est_width=min(1.0, len(t)*0.6*size*9/16)
    return {"kind":kind,"text":t,"start_s":start,"end_s":round(start+dur,4),"x":x,"y":y,
            "size_pct_height":size,"estimated_width_pct":round(est_width,4),
            "within_frame": bool(est_width<=1.0 and 0.04<=y<=0.96)}
def free_text(text,start_s=0.0,duration_s=3.0,x=0.5,y=0.5,size_pct=0.04):
    return _layer(text,start_s,duration_s,x,y,size_pct,"free_text")
def title(text,subtitle="",start_s=0.0,duration_s=3.0):
    main=_layer(text,start_s,duration_s,0.5,0.45,0.07,"title")
    sub=_layer(subtitle,start_s,duration_s,0.5,0.58,0.035,"subtitle_of_title") if subtitle else None
    return {"title":main,"subtitle":sub,"fade_in_s":0.3,"fade_out_s":0.3}

# 387 manual subtitles (captions skill geometry/safe zone)
def _sanitize(t): return re.sub(r"\{[^}]*\}|<[^>]+>","",t).strip()
def manual_subtitles(cues, width=1080, height=1920):
    if not isinstance(cues,list) or not cues or len(cues)>10000: raise ValueError("cues")
    out=[]; prev_end=-1.0
    for c in cues:
        if not isinstance(c,dict): raise ValueError("cue")
        start=_num(c.get("start_s"),0); end=_num(c.get("end_s"),0)
        if end<=start: raise ValueError("end>start")
        if start<prev_end: raise ValueError("cues overlap/out of order")
        txt=_sanitize(_text(c.get("text"),200))
        if not txt: raise ValueError("empty after sanitize")
        words=txt.split()
        est_width=min(1.0,len(txt)*0.6*0.032*height/width)
        out.append({"start_s":start,"end_s":end,"text":txt.upper(),"words":len(words),
                    "y_pct":71.5,"size_pct_height":3.2,"estimated_width_pct":round(est_width*100,2),
                    "shorts_safe": bool(est_width<=0.68),  # right 16% + margins; y in 69.8-74, above bottom 25%
                    "warning": None if est_width<=0.68 else "outside Shorts safe zone: shorten/split cue"})
        prev_end=end
    def ts(s,vtt=False):
        ms=int(round(s*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); sec,ms=divmod(ms,1000)
        return f"{h:02d}:{m:02d}:{sec:02d}{'.' if vtt else ','}{ms:03d}"
    srt="\n\n".join(f"{i}\n{ts(c['start_s'])} --> {ts(c['end_s'])}\n{c['text']}" for i,c in enumerate(out,1))+"\n"
    vtt="WEBVTT\n\n"+"\n\n".join(f"{ts(c['start_s'],True)} --> {ts(c['end_s'],True)}\n{c['text']}" for c in out)+"\n"
    return {"cues":out,"srt":srt,"vtt":vtt,"burned_in":False}
