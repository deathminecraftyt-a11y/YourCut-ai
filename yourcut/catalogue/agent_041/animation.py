"""Pure-logic keyframe animation for agent 041 features 353-360.

No shell, no paths, asset/layer ids only. Validates typed keyframes and
evaluates them (linear/hold/smooth) for rotation, scale, opacity, colour,
mask, camera, light and depth. Engine rendering stays in EffectCraft;
this is the testable contract layer proposed for yourcut.* tools.
Style notes (skills): quantum-royal-glass-style palette anchor #1D4ED8 /
#3B82F6 for default colour keyframes; motion-design-premium: never purely
linear by default in UI presets -> default interpolation "smooth",
overshoot allowed only via explicit values, reduced-motion = hold.
"""
from __future__ import annotations
import math, re
_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
PROPERTIES={
 "rotation":{"kind":"scalar","min":-3600.0,"max":3600.0,"unit":"deg"},
 "scale":{"kind":"vec3","min":0.0,"max":1000.0,"unit":"percent"},
 "opacity":{"kind":"scalar","min":0.0,"max":100.0,"unit":"percent"},
 "color":{"kind":"color"},
 "mask":{"kind":"mask"},
 "camera":{"kind":"camera"},
 "light":{"kind":"light"},
 "depth":{"kind":"scalar","min":-100000.0,"max":100000.0,"unit":"px_z"},
}
INTERPOLATIONS=("linear","hold","smooth")
def _id(v,n):
    if not isinstance(v,str) or not _ID.match(v): raise ValueError(f"{n} invalide")
    return v
def _num(v,n,lo=None,hi=None):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v): raise ValueError(f"{n} nombre fini requis")
    v=float(v)
    if lo is not None and v<lo: raise ValueError(f"{n} < {lo}")
    if hi is not None and v>hi: raise ValueError(f"{n} > {hi}")
    return v
def _vec(v,n,lo,hi):
    if not isinstance(v,(list,tuple)) or len(v)!=3: raise ValueError(f"{n} vec3 requis")
    return [_num(x,n,lo,hi) for x in v]
def _color(v):
    if isinstance(v,str):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}",v): raise ValueError("color #RRGGBB requis")
        return [int(v[i:i+2],16)/255 for i in (1,3,5)]+[1.0]
    if isinstance(v,(list,tuple)) and len(v) in (3,4):
        c=[_num(x,"color",0,1) for x in v]; return c if len(c)==4 else c+[1.0]
    raise ValueError("color invalide")
def validate_value(prop,value):
    if prop not in PROPERTIES: raise ValueError(f"propriete inconnue: {prop}")
    k=PROPERTIES[prop]["kind"]
    if k=="scalar": return _num(value,prop,PROPERTIES[prop]["min"],PROPERTIES[prop]["max"])
    if k=="vec3": return _vec(value,prop,PROPERTIES[prop]["min"],PROPERTIES[prop]["max"])
    if k=="color": return _color(value)
    if not isinstance(value,dict): raise ValueError(f"{prop} objet requis")
    if prop=="mask":
        pts=value.get("path")
        if not isinstance(pts,list) or not (3<=len(pts)<=512): raise ValueError("mask.path 3..512 points")
        path=[[_num(p[0],"mask.x",-100000,100000),_num(p[1],"mask.y",-100000,100000)] if isinstance(p,(list,tuple)) and len(p)==2 else (_ for _ in ()).throw(ValueError("mask point [x,y]")) for p in pts]
        return {"path":path,"feather":_num(value.get("feather",0),"feather",0,1000),
                "opacity":_num(value.get("opacity",100),"mask.opacity",0,100),
                "expansion":_num(value.get("expansion",0),"expansion",-1000,1000)}
    if prop=="camera":
        return {"position":_vec(value.get("position"),"camera.position",-100000,100000),
                "poi":_vec(value.get("poi",[0,0,0]),"camera.poi",-100000,100000),
                "zoom":_num(value.get("zoom",1000),"zoom",1,100000),
                "focus_distance":_num(value.get("focus_distance",1000),"focus",0,100000)}
    if prop=="light":
        kind=value.get("kind","point")
        if kind not in ("point","spot","ambient","parallel"): raise ValueError("light.kind invalide")
        return {"kind":kind,"position":_vec(value.get("position",[0,0,0]),"light.position",-100000,100000),
                "intensity":_num(value.get("intensity",100),"intensity",0,10000),
                "color":_color(value.get("color","#FFFFFF")),
                "cone_angle":_num(value.get("cone_angle",90),"cone_angle",0,180)}
    raise ValueError(prop)
def make_track(layer_id,prop,keyframes,asset_id=None):
    _id(layer_id,"layer_id")
    if asset_id is not None: _id(asset_id,"asset_id")
    if prop not in PROPERTIES: raise ValueError(f"propriete inconnue: {prop}")
    if not isinstance(keyframes,list) or not keyframes: raise ValueError("keyframes non vide requis")
    out=[]; seen=set()
    for kf in keyframes:
        if not isinstance(kf,dict): raise ValueError("keyframe objet requis")
        at=_num(kf.get("at_ms"),"at_ms",0,86400000)
        if at in seen: raise ValueError("at_ms en double")
        seen.add(at)
        interp=kf.get("interpolation","smooth")
        if interp not in INTERPOLATIONS: raise ValueError("interpolation invalide")
        out.append({"at_ms":at,"value":validate_value(prop,kf.get("value")),"interpolation":interp})
    out.sort(key=lambda k:k["at_ms"])
    if prop=="mask" and len({len(k["value"]["path"]) for k in out})>1:
        raise ValueError("mask: meme nombre de points requis pour interpoler")
    return {"layer_id":layer_id,"asset_id":asset_id,"property":prop,"keyframes":out}
def _ease(t,interp):
    return 0.0 if interp=="hold" else (t*t*(3-2*t) if interp=="smooth" else t)
def _lerp(a,b,t):
    if isinstance(a,(int,float)): return a+(b-a)*t
    if isinstance(a,list): return [_lerp(x,y,t) for x,y in zip(a,b)]
    if isinstance(a,dict): return {k:(a[k] if isinstance(a[k],str) else _lerp(a[k],b[k],t)) for k in a}
    return a
def evaluate(track,at_ms,reduced_motion=False):
    at=_num(at_ms,"at_ms",0,86400000); kfs=track["keyframes"]
    if at<=kfs[0]["at_ms"]: return kfs[0]["value"]
    if at>=kfs[-1]["at_ms"]: return kfs[-1]["value"]
    for a,b in zip(kfs,kfs[1:]):
        if a["at_ms"]<=at<b["at_ms"]:
            if reduced_motion: return a["value"]
            t=(at-a["at_ms"])/(b["at_ms"]-a["at_ms"])
            return _lerp(a["value"],b["value"],_ease(t,a["interpolation"]))
    return kfs[-1]["value"]
