"""Planificateur pur de recadrage YourCut (agent 027) — stdlib, aucun rendu.

Calcule crop/pad vers vertical 9:16, carré 1:1, horizontal 16:9, recentre
sur une boîte sujet fournie (détection externe, jamais devinée ici) et lisse
une piste de suivi. Aucun chemin, aucun shell : asset_id seulement côté spec.
Zone captions (skill captions) : sujet gardé hors bas 25% si possible.
"""
from __future__ import annotations
from dataclasses import dataclass

TARGETS={"vertical":(1080,1920),"square":(1080,1080),"horizontal":(1920,1080)}

@dataclass(frozen=True)
class Box:  # normalisée 0..1
    x:float; y:float; w:float; h:float
    def __post_init__(self):
        if not (0<=self.x<=1 and 0<=self.y<=1 and 0<self.w<=1 and 0<self.h<=1 and self.x+self.w<=1.001 and self.y+self.h<=1.001):
            raise ValueError("boite sujet hors cadre")

def _even(v): return max(2,int(round(v/2))*2)

def plan_reframe(src_w:int,src_h:int,target:str,mode:str="crop",subject:Box|None=None)->dict:
    if src_w<=0 or src_h<=0: raise ValueError("dimensions source invalides")
    if target not in TARGETS: raise ValueError(f"cible inconnue: {target}")
    if mode not in ("crop","pad"): raise ValueError("mode crop|pad")
    tw,th=TARGETS[target]; ta=tw/th; sa=src_w/src_h
    if mode=="pad":
        scale=min(tw/src_w,th/src_h); sw,sh=_even(src_w*scale),_even(src_h*scale)
        return {"target":target,"mode":mode,"output":[tw,th],"scaled":[sw,sh],
                "pad_x":(tw-sw)//2,"pad_y":(th-sh)//2,"crop":None,
                "subject_visible":True,"warnings":[]}
    # crop : plus grand rectangle au ratio cible dans la source
    if sa>ta: cw,ch=src_h*ta,float(src_h)
    else: cw,ch=float(src_w),src_w/ta
    cx,cy=src_w/2,src_h/2
    if subject is not None:
        cx=(subject.x+subject.w/2)*src_w; cy=(subject.y+subject.h/2)*src_h
    x=min(max(cx-cw/2,0),src_w-cw); y=min(max(cy-ch/2,0),src_h-ch)
    warnings=[]
    visible=True
    if subject is not None:
        sx,sy=subject.x*src_w,subject.y*src_h
        visible=(sx>=x and sy>=y and sx+subject.w*src_w<=x+cw and sy+subject.h*src_h<=y+ch)
        if not visible: warnings.append("sujet_partiellement_hors_crop")
        # centre sujet dans la sortie : alerte zone captions bas 25%
        out_cy=((subject.y+subject.h/2)*src_h-y)/ch
        if out_cy>0.75: warnings.append("sujet_zone_captions_bas_25pct")
    return {"target":target,"mode":mode,"output":[tw,th],
            "crop":{"x":_even(x) if x>0 else 0,"y":_even(y) if y>0 else 0,
                    "w":_even(cw),"h":_even(ch)},
            "subject_visible":visible,"warnings":warnings}

def smooth_track(boxes:list[Box],alpha:float=0.35,max_step:float=0.08)->list[Box]:
    """Lissage exponentiel borné d'une piste fournie par un tracker externe."""
    if not 0<alpha<=1 or max_step<=0: raise ValueError("alpha/max_step invalides")
    out=[]
    for b in boxes:
        if not out: out.append(b); continue
        p=out[-1]; vals=[]
        for prev,cur in ((p.x,b.x),(p.y,b.y),(p.w,b.w),(p.h,b.h)):
            step=max(-max_step,min(max_step,alpha*(cur-prev))); vals.append(prev+step)
        x,y,w,h=vals; w=min(w,1-x); h=min(h,1-y)
        out.append(Box(round(x,6),round(y,6),round(w,6),round(h,6)))
    return out

# Catalogue fermé minimal de filtres/effets proposés (validation, pas de rendu)
FILTERS={"video":["blur","sharpen","denoise","vignette","grain","stabilize"],
 "photo":["lut_look","temperature","tint","vibrance","faded_film","contrast"]}
def validate_filter(kind:str,name:str,intensity:float)->dict:
    if kind not in FILTERS or name not in FILTERS[kind]: raise ValueError("filtre hors catalogue fermé")
    if not 0<=intensity<=1: raise ValueError("intensity 0..1")
    return {"kind":kind,"name":name,"intensity":intensity}
