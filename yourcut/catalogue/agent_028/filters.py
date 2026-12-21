"""Agent 028 - planificateur typé de filtres/flou/grain (logique pure stdlib).

Aucun rendu, aucun shell, aucun filtergraph libre : produit un plan validé
(asset_id seulement) que le moteur EffectCraft/FFmpeg interne exécutera
après approbation. Design-premium : preview + annulation exigées dans le plan.
"""
from __future__ import annotations
import math, re
_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
EFFECTS={
 "cinematic_filter":("ec.color.photofilter","effectcraft"),
 "gaussian_blur":("ec.blur.gaussian","effectcraft"),
 "directional_blur":("ec.blur.directional","effectcraft"),
 "radial_blur":("ec.blur.radial","effectcraft"),
 "motion_blur":("ec.time.pixelmotionblur","effectcraft"),
 "depth_blur":("ec.blur.cameralens","effectcraft"),
 "sharpen":("ec.blur.sharpen","effectcraft"),
 "video_denoise":("ec.noise.removegrain","effectcraft"),
 "film_grain":("ec.noise.addgrain","effectcraft"),
}
CINEMATIC_PRESETS={"teal_orange":{"temperature":0.08,"tint":-0.04,"contrast":1.12,"saturation":0.92,"vignette":0.25},
 "faded_film":{"contrast":0.88,"saturation":0.78,"lift":0.06,"vignette":0.18},
 "noir":{"saturation":0.0,"contrast":1.25,"vignette":0.4}}
def _id(v,n):
    if not isinstance(v,str) or not _ID.match(v): raise ValueError(f"{n} invalide (asset_id seulement)")
    return v
def _num(v,n,lo,hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError(f"{n} hors [{lo},{hi}]")
    return float(v)
def gaussian_kernel(sigma:float,radius:int|None=None)->list[float]:
    _num(sigma,"sigma",0.1,50)
    r=radius if radius is not None else max(1,int(math.ceil(3*sigma)))
    if not 1<=r<=64: raise ValueError("radius hors [1,64]")
    w=[math.exp(-(x*x)/(2*sigma*sigma)) for x in range(-r,r+1)]; s=sum(w)
    return [round(x/s,10) for x in w]
def sharpen_kernel(amount:float)->list[list[float]]:
    a=_num(amount,"amount",0,3)
    return [[0,-a,0],[-a,1+4*a,-a],[0,-a,0]]
def plan_effect(effect:str,asset_id:str,clip_id:str,*,strength:float=0.5,angle_deg:float=0,
                center_x:float=0.5,center_y:float=0.5,preset:str|None=None,
                depth_asset_id:str|None=None,seed:int=42)->dict:
    if effect not in EFFECTS: raise ValueError(f"effet inconnu: {effect}")
    _id(asset_id,"asset_id"); _id(clip_id,"clip_id")
    _num(strength,"strength",0,1); _num(angle_deg,"angle_deg",-360,360)
    _num(center_x,"center_x",0,1); _num(center_y,"center_y",0,1)
    if isinstance(seed,bool) or not isinstance(seed,int) or not 0<=seed<=2**31-1: raise ValueError("seed invalide")
    params={"strength":float(strength)}
    if effect=="cinematic_filter":
        if preset not in CINEMATIC_PRESETS: raise ValueError("preset cinématographique inconnu")
        params.update(preset=preset,look=dict(CINEMATIC_PRESETS[preset]))
    elif effect=="gaussian_blur": params["kernel"]=gaussian_kernel(0.1+strength*9.9)
    elif effect=="directional_blur": params["angle_deg"]=float(angle_deg)
    elif effect=="radial_blur": params.update(center=[float(center_x),float(center_y)])
    elif effect=="depth_blur":
        if depth_asset_id is None: raise ValueError("depth_asset_id requis (carte de profondeur)")
        _id(depth_asset_id,"depth_asset_id"); params["depth_asset_id"]=depth_asset_id
    elif effect=="sharpen": params["kernel"]=sharpen_kernel(strength*2)
    elif effect=="film_grain": params.update(seed=seed,size=round(0.5+strength*2.5,3))
    elif effect=="video_denoise": params["temporal_strength"]=round(strength*0.8,4)
    ec,engine=EFFECTS[effect]
    return {"effect":effect,"engine_effect_id":ec,"engine":engine,"asset_id":asset_id,
            "clip_id":clip_id,"params":params,"approval_required":True,
            "preview_required":True,"undoable":True,"raw_filtergraph_exposed":False}
