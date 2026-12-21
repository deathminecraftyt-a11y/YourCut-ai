"""Pure-logic planners for catalogue agent 031 (ids 265-272).

No rendering, no shell, no file paths: asset_id/project/clip ids only.
Produces typed, deterministic effect plans for the EffectCraft engine
(or a future CPU renderer) to execute after approval.
"""
from __future__ import annotations
import hashlib

KINDS = {"glitch","vhs","retro","pixelate","mosaic","face_warp","speed","time_warp"}

def _clamp(v, lo, hi, name):
    if not isinstance(v,(int,float)) or isinstance(v,bool): raise ValueError(f"{name} must be number")
    if not lo <= v <= hi: raise ValueError(f"{name} out of range [{lo},{hi}]")
    return float(v)

def plan_effect(kind, asset_id, start_s, end_s, intensity=0.5, seed=0, **params):
    if kind not in KINDS: raise ValueError(f"unknown kind {kind}")
    if not isinstance(asset_id,str) or not asset_id or "/" in asset_id or "\\" in asset_id:
        raise ValueError("asset_id only, no paths")
    _clamp(start_s,0,86400,"start_s"); _clamp(end_s,0,86400,"end_s")
    if end_s <= start_s: raise ValueError("end_s must exceed start_s")
    _clamp(intensity,0,1,"intensity")
    engine = {"glitch":"effectcraft:ec.vr.digitalglitch","mosaic":"effectcraft:ec.stylize.mosaic",
              "pixelate":"effectcraft:ec.stylize.mosaic","face_warp":"effectcraft:ec.distort.bulge+ec.utility.facetrackpoints",
              "speed":"effectcraft:ec.time.timewarp","time_warp":"effectcraft:ec.time.timewarp",
              "vhs":"to_create:preset(noise+grain+chroma_shift)","retro":"to_create:preset(posterize+grain+vignette)"}[kind]
    p = dict(params)
    if kind in ("pixelate","mosaic"):
        block = int(p.get("block_px", 8 + round(intensity*56)))
        if not 2 <= block <= 256: raise ValueError("block_px out of range [2,256]")
        p["block_px"]=block
    if kind=="glitch":
        # deterministic slice offsets from seed (reproducible, QA-friendly)
        n=int(p.get("slices",12));
        if not 1<=n<=64: raise ValueError("slices out of range")
        p["slice_offsets_px"]=[int(hashlib.sha256(f"{seed}:{i}".encode()).hexdigest()[:4],16)%41-20 for i in range(n)]
    if kind=="face_warp":
        _clamp(p.get("bulge",intensity),-1,1,"bulge"); p.setdefault("bulge",intensity)
        p.setdefault("track_face",True)  # requires face landmarks; consent/privacy note in spec
    if kind in ("speed","time_warp"):
        curve=p.get("curve",[[0.0,1.0],[1.0,1.0]])
        if not curve or any(len(pt)!=2 for pt in curve): raise ValueError("curve must be [[t,speed],...]")
        for t,s in curve:
            _clamp(t,0,1,"curve_t"); _clamp(s,0.05,16,"speed")
        if [pt[0] for pt in curve]!=sorted(pt[0] for pt in curve): raise ValueError("curve t must be sorted")
        p["curve"]=[[float(t),float(s)] for t,s in curve]
        p["output_duration_s"]=round(integrate_speed(p["curve"], end_s-start_s),6)
    return {"kind":kind,"asset_id":asset_id,"start_s":float(start_s),"end_s":float(end_s),
            "intensity":float(intensity),"seed":int(seed),"engine":engine,"params":p,
            "approval":"approval_required","rendered":False}

def speed_at(curve, t):
    if t<=curve[0][0]: return curve[0][1]
    if t>=curve[-1][0]: return curve[-1][1]
    for (t0,s0),(t1,s1) in zip(curve,curve[1:]):
        if t0<=t<=t1: return s0+(s1-s0)*(t-t0)/(t1-t0) if t1>t0 else s1
    return curve[-1][1]

def integrate_speed(curve, source_duration_s):
    """Output duration = integral dt/speed over normalized source time (trapezoid, 1000 steps)."""
    n=1000; total=0.0
    for i in range(n):
        t0,t1=i/n,(i+1)/n
        total += (t1-t0)*0.5*(1/speed_at(curve,t0)+1/speed_at(curve,t1))
    return total*source_duration_s

def source_time_at(curve, output_t_norm):
    """Invert speed curve: normalized output time -> normalized source time (bisection)."""
    _clamp(output_t_norm,0,1,"output_t_norm")
    total=integrate_speed(curve,1.0); target=output_t_norm*total
    lo,hi=0.0,1.0
    for _ in range(60):
        mid=(lo+hi)/2
        # integral 0..mid
        n=200; acc=sum((mid/n)*0.5*(1/speed_at(curve,mid*i/n)+1/speed_at(curve,mid*(i+1)/n)) for i in range(n)) if mid else 0.0
        if acc<target: lo=mid
        else: hi=mid
    return round((lo+hi)/2,6)
