"""Agent 079 - planification pure (stdlib) des looks cinematographiques.
Aucun rendu, aucun shell: valide des parametres types et produit un plan
deterministe destine aux moteurs FilmCraft/EffectCraft (asset_id seulement).
"""
import hashlib, math
FILM_STOCKS={"kodak_5219_like":{"grain":0.35,"halation":0.45,"contrast":1.05,"saturation":0.95},
 "fuji_eterna_like":{"grain":0.25,"halation":0.30,"contrast":0.98,"saturation":0.90},
 "16mm_doc":{"grain":0.70,"halation":0.55,"contrast":1.10,"saturation":0.85},
 "super8_home":{"grain":0.90,"halation":0.65,"contrast":1.15,"saturation":1.05}}
SENSORS={"full_frame":{"crop":1.0,"noise_floor":0.10},"aps_c":{"crop":1.5,"noise_floor":0.16},
 "m43":{"crop":2.0,"noise_floor":0.22},"super35":{"crop":1.39,"noise_floor":0.12}}
LENSES={"50mm_prime":{"focal_mm":50,"vignette":0.25,"flare":0.30},
 "35mm_prime":{"focal_mm":35,"vignette":0.20,"flare":0.35},
 "105mm_prime":{"focal_mm":105,"vignette":0.15,"flare":0.20},
 "anamorphic_2x":{"focal_mm":40,"vignette":0.35,"flare":0.80}}
def _chk(name,v,lo,hi):
    if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError(f"{name} hors [{lo},{hi}]: {v!r}")
    return float(v)
def _asset(a):
    if not isinstance(a,str) or not a or "/" in a or "\\" in a: raise ValueError("asset_id invalide")
    return a
def flicker_sequence(frames,amount,seed=0):
    if not isinstance(frames,int) or frames<0 or frames>100000: raise ValueError("frames")
    _chk("amount",amount,0,1)
    out=[]
    for i in range(frames):
        h=int(hashlib.sha256(f"{seed}:{i}".encode()).hexdigest()[:8],16)/0xFFFFFFFF
        out.append(round(1.0+amount*(h-0.5)*2,6))
    return out
def plan(asset_id,feature,params=None):
    _asset(asset_id); p=dict(params or {})
    if feature=="motion_deblur":
        engine="effectcraft:ec.blur.camerashakedeblur"
        norm={"strength":_chk("strength",p.get("strength",100),0,400),
              "sensitivity":_chk("sensitivity",p.get("sensitivity",50),0,100),
              "method":p.get("method","high_quality")}
        if norm["method"] not in ("high_quality","standard"): raise ValueError("method")
    elif feature=="film_simulation":
        stock=p.get("stock","kodak_5219_like")
        if stock not in FILM_STOCKS: raise ValueError("stock inconnu (profils originaux, aucune marque deposee reproduite)")
        engine="filmcraft:noise+light_leaks+wonder_glow (composition a creer)"; norm={"stock":stock,**FILM_STOCKS[stock],
              "intensity":_chk("intensity",p.get("intensity",1.0),0,2)}
    elif feature=="sensor_simulation":
        s=p.get("sensor","full_frame")
        if s not in SENSORS: raise ValueError("sensor")
        engine="a_creer:profils capteur"; norm={"sensor":s,**SENSORS[s],"iso":_chk("iso",p.get("iso",800),50,102400)}
    elif feature=="lens_simulation":
        l=p.get("lens","50mm_prime")
        if l not in LENSES: raise ValueError("lens")
        engine="filmcraft:lens_flare+lens_distortion+vignette (partiel)"; norm={"lens":l,**LENSES[l],
              "aperture":_chk("aperture",p.get("aperture",2.8),0.7,22)}
    elif feature=="film_grain":
        engine="filmcraft:noise"; norm={"amount":_chk("amount",p.get("amount",20),0,100),
          "grain_size":_chk("grain_size",p.get("grain_size",1.0),1,10),
          "color":bool(p.get("color",False)),"seed":int(p.get("seed",0))}
    elif feature=="halation":
        engine="a_creer:halation (seuil+flou teinte rouge)"; norm={"threshold":_chk("threshold",p.get("threshold",0.75),0,1),
          "radius_px":_chk("radius_px",p.get("radius_px",24),0,200),
          "intensity":_chk("intensity",p.get("intensity",0.5),0,2),"tint":"warm_red"}
    elif feature=="cinematic_bloom":
        engine="filmcraft:wonder_glow"; norm={"threshold_pct":_chk("threshold_pct",p.get("threshold_pct",60),0,100),
          "radius_px":_chk("radius_px",p.get("radius_px",25),0,1000),
          "intensity_pct":_chk("intensity_pct",p.get("intensity_pct",100),0,1000)}
    elif feature=="light_leaks":
        engine="filmcraft:light_leaks"; norm={"intensity_pct":_chk("intensity_pct",p.get("intensity_pct",100),0,100),
          "speed":_chk("speed",p.get("speed",1.0),0,20),"seed":int(p.get("seed",0)),
          "mode":p.get("mode","screen")}
        if norm["mode"] not in ("screen","add","overlay"): raise ValueError("mode")
    elif feature=="film_flicker":
        engine="filmcraft:flicker(transition)+a_creer:effet scintillement"
        amt=_chk("amount",p.get("amount",0.08),0,1); seed=int(p.get("seed",0))
        norm={"amount":amt,"seed":seed,"preview_gains":flicker_sequence(8,amt,seed)}
    else: raise ValueError(f"feature inconnue: {feature}")
    return {"asset_id":asset_id,"feature":feature,"engine":engine,"params":norm,
            "approval_required":True,"render":"plan_only"}
