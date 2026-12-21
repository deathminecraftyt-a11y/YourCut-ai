"""Logique pure stdlib agent 037 : compositing alpha, précomp/imbrication, plan fond.

Ne rend aucune image produit : valide et calcule la mathématique que les
outils yourcut.* proposés dans spec.json doivent appliquer côté moteur
(EffectCraft). Aucun shell, aucun chemin libre : asset_id/comp_id seulement.
"""
from __future__ import annotations

def _clamp01(v):
    if not isinstance(v,(int,float)) or isinstance(v,bool): raise TypeError("nombre attendu")
    return max(0.0,min(1.0,float(v)))

def premultiply(rgb,a):
    a=_clamp01(a); return tuple(_clamp01(c)*a for c in rgb)+(a,)

def unpremultiply(rgba):
    r,g,b,a=rgba; a=_clamp01(a)
    if a==0: return (0.0,0.0,0.0,0.0)
    return tuple(min(1.0,_clamp01(c)/a) for c in (r,g,b))+(a,)

def alpha_over(fg,bg,opacity=1.0):
    """Composite straight-alpha fg sur bg, opacité du calque fg (0..1)."""
    o=_clamp01(opacity)
    fa=_clamp01(fg[3])*o; ba=_clamp01(bg[3])
    out_a=fa+ba*(1-fa)
    if out_a==0: return (0.0,0.0,0.0,0.0)
    rgb=tuple((_clamp01(fg[i])*fa+_clamp01(bg[i])*ba*(1-fa))/out_a for i in range(3))
    return rgb+(out_a,)

def composite_stack(layers):
    """layers: [(rgba,opacity),...] bas->haut. Retourne rgba final."""
    acc=(0.0,0.0,0.0,0.0)
    for rgba,op in layers: acc=alpha_over(rgba,acc,op)
    return acc

def flatten_nested(comps,root,max_depth=32):
    """Aplatit les comps imbriquées/précomps. comps: {id:[layer,...]},
    layer={'id':str,'comp_id':str|None,'opacity':float}. Détecte cycles,
    profondeur, références inconnues. Retourne [(layer_id,opacity_effective)]."""
    out=[]
    def walk(cid,opacity,depth,path):
        if depth>max_depth: raise ValueError("profondeur max dépassée")
        if cid in path: raise ValueError(f"cycle de compositions: {cid}")
        if cid not in comps: raise KeyError(f"comp inconnue: {cid}")
        for layer in comps[cid]:
            eff=opacity*_clamp01(layer.get("opacity",1.0))
            if layer.get("comp_id"): walk(layer["comp_id"],eff,depth+1,path+(cid,))
            else: out.append((layer["id"],eff))
    walk(root,1.0,0,()); return out

def plan_background_replace(subject_asset_id,background_asset_id,matte_asset_id=None,feather_px=0.0,opacity=1.0):
    for name,v in (("subject",subject_asset_id),("background",background_asset_id)):
        if not isinstance(v,str) or not v or "/" in v or "\\" in v: raise ValueError(f"{name}_asset_id invalide")
    if matte_asset_id is not None and (not isinstance(matte_asset_id,str) or "/" in matte_asset_id):
        raise ValueError("matte_asset_id invalide")
    if not (0<=float(feather_px)<=64): raise ValueError("feather_px hors 0..64")
    return {"steps":["segment_subject","refine_matte","composite_over_background"],
            "subject_asset_id":subject_asset_id,"background_asset_id":background_asset_id,
            "matte_asset_id":matte_asset_id,"feather_px":float(feather_px),
            "opacity":_clamp01(opacity),"alpha_mode":"straight",
            "requires_matte":matte_asset_id is None}
