"""Agent 023 - pure logic: speed curve, freeze, reverse, loop, repeat, transition, offset.
Stdlib only, asset_id/clip_id opaque strings, no shell, no paths, no secrets.
Security (vibe-coding-security-audit): strict typed validation, bounded values.
Design (design-premium): deterministic, undoable plans (pure functions return plan dicts).
"""
from __future__ import annotations
import math
MAX_MS=24*3600*1000
def _id(v,name):
    if not isinstance(v,str) or not v or len(v)>128 or any(c in v for c in "/\\\x00"): raise ValueError(f"{name} invalide")
    return v
def _ms(v,name,allow_zero=True):
    if isinstance(v,bool) or not isinstance(v,int) or v< (0 if allow_zero else 1) or v>MAX_MS: raise ValueError(f"{name} hors bornes")
    return v
def _num(v,name,lo,hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi: raise ValueError(f"{name} hors bornes")
    return float(v)

def speed_curve_source_ms(points, timeline_ms):
    """points: [(timeline_ms, speed)] sorted; integrate piecewise-linear speed -> source offset ms."""
    _ms(timeline_ms,"timeline_ms")
    if not isinstance(points,(list,tuple)) or not 1<=len(points)<=256: raise ValueError("points invalides")
    pts=[]
    for p in points:
        if not isinstance(p,(list,tuple)) or len(p)!=2: raise ValueError("point invalide")
        pts.append((_ms(p[0],"t"),_num(p[1],"speed",0.01,16.0)))
    if pts[0][0]!=0 or any(pts[i][0]>=pts[i+1][0] for i in range(len(pts)-1)): raise ValueError("points non croissants depuis 0")
    total=0.0
    for i,(t,s) in enumerate(pts):
        end=pts[i+1][0] if i+1<len(pts) else timeline_ms
        seg=min(end,timeline_ms)-t
        if seg<=0: break
        s_end=pts[i+1][1] if i+1<len(pts) else s
        # speed at seg end (linear interp if partial)
        span=(pts[i+1][0]-t) if i+1<len(pts) else seg
        s_seg_end=s+(s_end-s)*(seg/span if span else 0)
        total+=seg*(s+s_seg_end)/2
        if timeline_ms<=end: break
    return round(total)

def freeze_plan(clip_id, at_source_ms, duration_ms):
    return {"op":"freeze_frame","clip_id":_id(clip_id,"clip_id"),"frame_hold_source_ms":_ms(at_source_ms,"at_source_ms"),"duration_ms":_ms(duration_ms,"duration_ms",False)}
def reverse_plan(clip_id, source_in_ms, source_out_ms):
    _ms(source_in_ms,"source_in_ms"); _ms(source_out_ms,"source_out_ms")
    if source_out_ms<=source_in_ms: raise ValueError("plage vide")
    return {"op":"reverse","clip_id":_id(clip_id,"clip_id"),"reverse":True,"first_source_ms":source_out_ms-1,"last_source_ms":source_in_ms}
def loop_plan(clip_id, start_ms, end_ms, count):
    _ms(start_ms,"start_ms"); _ms(end_ms,"end_ms")
    if end_ms<=start_ms or isinstance(count,bool) or not isinstance(count,int) or not 1<=count<=1000: raise ValueError("boucle invalide")
    return {"op":"playback_loop","clip_id":_id(clip_id,"clip_id"),"start_ms":start_ms,"end_ms":end_ms,"count":count,"total_ms":(end_ms-start_ms)*count}
def repeat_plan(clip_id, timeline_start_ms, duration_ms, count, gap_ms=0):
    _ms(timeline_start_ms,"timeline_start_ms"); _ms(duration_ms,"duration_ms",False); _ms(gap_ms,"gap_ms")
    if isinstance(count,bool) or not isinstance(count,int) or not 2<=count<=100: raise ValueError("count invalide")
    starts=[timeline_start_ms+i*(duration_ms+gap_ms) for i in range(count)]
    if starts[-1]+duration_ms>MAX_MS: raise ValueError("depasse 24h")
    return {"op":"repeat_clip","clip_id":_id(clip_id,"clip_id"),"starts_ms":starts,"duration_ms":duration_ms}
def transition_plan(left_clip_id,right_clip_id,kind,duration_ms):
    if kind not in ("cut","dissolve","fade","wipe","slide","zoom"): raise ValueError("kind inconnu")
    d=0 if kind=="cut" else _ms(duration_ms,"duration_ms",False)
    if d>10000: raise ValueError("transition trop longue")
    return {"op":"transition","left_clip_id":_id(left_clip_id,"left"),"right_clip_id":_id(right_clip_id,"right"),"kind":kind,"duration_ms":d}
def offset_plan(clip_id,dx_px,dy_px,canvas_w,canvas_h):
    for v,n in ((canvas_w,"canvas_w"),(canvas_h,"canvas_h")):
        if isinstance(v,bool) or not isinstance(v,int) or not 16<=v<=16384: raise ValueError(n)
    return {"op":"offset","clip_id":_id(clip_id,"clip_id"),"dx_px":_num(dx_px,"dx_px",-canvas_w,canvas_w),"dy_px":_num(dy_px,"dy_px",-canvas_h,canvas_h)}
