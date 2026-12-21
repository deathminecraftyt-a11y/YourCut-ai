"""Pure-stdlib planning logic for text effects (ids 405-413).

Produces validated, renderer-agnostic plans only: no file paths, no shell,
no secrets. Rendering stays with FilmCraft/EffectCraft engines; asset and
layer references are opaque ids supplied by the caller.
"""
from __future__ import annotations
import math, re

_HEX=re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
def _color(v,name):
    if not isinstance(v,str) or not _HEX.match(v): raise ValueError(f"{name} must be #RRGGBB[AA]")
    return v.upper()
def _num(v,name,lo,hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError(f"{name} must be a number in [{lo},{hi}]")
    return float(v)
def _text(v):
    if not isinstance(v,str) or not v.strip() or len(v)>500: raise ValueError("text must be 1..500 chars")
    return v

def stroke_plan(width_px=3.0,color="#000000",position="outside",opacity=1.0):
    if position not in ("inside","center","outside"): raise ValueError("position invalid")
    return {"effect":"stroke","width_px":_num(width_px,"width_px",0,64),"color":_color(color,"color"),
            "position":position,"opacity":_num(opacity,"opacity",0,1)}
def shadow_plan(offset_x=4.0,offset_y=4.0,blur_px=6.0,color="#00000080",opacity=0.75):
    return {"effect":"drop_shadow","offset_x":_num(offset_x,"offset_x",-256,256),
            "offset_y":_num(offset_y,"offset_y",-256,256),"blur_px":_num(blur_px,"blur_px",0,128),
            "color":_color(color,"color"),"opacity":_num(opacity,"opacity",0,1)}
def reflection_plan(gap_px=8.0,opacity=0.35,fade=0.8,flip="vertical"):
    if flip not in ("vertical","horizontal"): raise ValueError("flip invalid")
    return {"effect":"reflection","gap_px":_num(gap_px,"gap_px",0,512),
            "opacity":_num(opacity,"opacity",0,1),"fade":_num(fade,"fade",0,1),"flip":flip,
            "mask":"linear_gradient_fade"}
def glow_plan(radius_px=12.0,intensity=1.0,color="#3B82F6",threshold=0.6):
    return {"effect":"glow","radius_px":_num(radius_px,"radius_px",0,128),
            "intensity":_num(intensity,"intensity",0,4),"color":_color(color,"color"),
            "threshold":_num(threshold,"threshold",0,1)}
def warp_plan(text,kind="arc",amount=0.3):
    text=_text(text)
    if kind not in ("arc","wave","skew","bulge"): raise ValueError("kind invalid")
    amount=_num(amount,"amount",-1,1); n=max(len(text)-1,1); out=[]
    for i,ch in enumerate(text):
        t=i/n; u=2*t-1
        if kind=="arc": dy=-amount*(1-u*u); rot=amount*u*30; sx=sy=1.0
        elif kind=="wave": dy=amount*math.sin(t*2*math.pi); rot=amount*math.cos(t*2*math.pi)*15; sx=sy=1.0
        elif kind=="skew": dy=0.0; rot=0.0; sx=1.0; sy=1.0
        else: dy=0.0; rot=0.0; sx=sy=1+amount*(1-u*u)
        out.append({"index":i,"char":ch,"dy_em":round(dy,6),"rotation_deg":round(rot,6),
                    "scale_x":round(sx,6),"scale_y":round(sy,6),
                    "skew_deg":round(amount*30,6) if kind=="skew" else 0.0})
    return {"effect":"character_warp","kind":kind,"amount":amount,"glyphs":out}
def curved_layout(text,radius_px=300.0,start_angle_deg=-90.0,advance_px=24.0,flip=False):
    text=_text(text); r=_num(radius_px,"radius_px",16,10000)
    adv=_num(advance_px,"advance_px",1,512); a0=_num(start_angle_deg,"start_angle_deg",-720,720)
    step=math.degrees(adv/r)*( -1 if flip else 1); out=[]
    for i,ch in enumerate(text):
        a=math.radians(a0+i*step)
        out.append({"index":i,"char":ch,"x":round(r*math.cos(a),4),"y":round(r*math.sin(a),4),
                    "rotation_deg":round(a0+i*step+(90 if not flip else -90),4)})
    return {"effect":"curved_text","radius_px":r,"glyphs":out}
def path_layout(text,points,advance_px=24.0,start_offset_px=0.0):
    text=_text(text)
    if not isinstance(points,(list,tuple)) or len(points)<2: raise ValueError("points needs >=2 points")
    pts=[(_num(p[0],"x",-100000,100000),_num(p[1],"y",-100000,100000)) for p in points]
    adv=_num(advance_px,"advance_px",1,512); off=_num(start_offset_px,"start_offset_px",0,100000)
    segs=[]; total=0.0
    for (x1,y1),(x2,y2) in zip(pts,pts[1:]):
        ln=math.hypot(x2-x1,y2-y1); segs.append((x1,y1,x2,y2,ln,total)); total+=ln
    if total<=0: raise ValueError("path has zero length")
    out=[]
    for i,ch in enumerate(text):
        d=min(off+i*adv,total)
        seg=next(s for s in segs if d<=s[5]+s[4] or s is segs[-1])
        x1,y1,x2,y2,ln,base=seg; t=0.0 if ln==0 else (d-base)/ln
        out.append({"index":i,"char":ch,"x":round(x1+(x2-x1)*t,4),"y":round(y1+(y2-y1)*t,4),
                    "rotation_deg":round(math.degrees(math.atan2(y2-y1,x2-x1)),4),
                    "clamped":off+i*adv>total})
    return {"effect":"text_on_path","path_length_px":round(total,4),"glyphs":out}
def stagger_schedule(text,unit="word",start_s=0.0,step_s=0.12,duration_s=0.3,easing="ease_out"):
    text=_text(text)
    if unit not in ("word","letter"): raise ValueError("unit invalid")
    if easing not in ("linear","ease_out","ease_in_out","pop"): raise ValueError("easing invalid")
    start=_num(start_s,"start_s",0,86400); step=_num(step_s,"step_s",0,10); dur=_num(duration_s,"duration_s",0.01,60)
    tokens=text.split() if unit=="word" else list(text)
    if not tokens: raise ValueError("no tokens")
    items=[{"index":i,"token":tok,"start_s":round(start+i*step,6),
            "end_s":round(start+i*step+dur,6),"easing":easing} for i,tok in enumerate(tokens)]
    return {"effect":f"{unit}_by_{unit}_animation","unit":unit,"items":items,
            "total_end_s":items[-1]["end_s"]}
