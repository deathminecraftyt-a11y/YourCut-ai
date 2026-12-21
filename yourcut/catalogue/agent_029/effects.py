"""Agent 029 - logique pure effets visuels (validation/plans, aucun rendu).
Style Quantum: bleu royal #1D4ED8/#3B82F6 par defaut pour glow/flare/particules.
Aucun shell, asset_id seulement. Le rendu reel = EffectCraft (GPU) via outil IA approuve.
"""
import math, random
ROYAL="#1D4ED8"; ROYAL_DARK="#3B82F6"
EFFECTS={
 "noise":{"engine":"ec.noise.noise","params":{"amount":(0,1,0.15),"seed":(0,999999,1)}},
 "distortion":{"engine":"ec.distort.cclens","params":{"amount":(-1,1,0.2)}},
 "chromatic_aberration":{"engine":None,"params":{"offset_px":(0,50,3),"angle_deg":(0,360,0)}},
 "vignette":{"engine":"ec.stylize.ccvignette","params":{"amount":(0,1,0.4),"feather":(0,1,0.5)}},
 "glow":{"engine":"ec.stylize.glow","params":{"radius_px":(0,200,24),"intensity":(0,2,0.8)}},
 "bloom":{"engine":None,"params":{"threshold":(0,1,0.75),"radius_px":(0,200,32),"intensity":(0,2,0.6)}},
 "lens_flare":{"engine":"ec.generate.lensflare","params":{"brightness":(0,2,1.0),"x":(0,1,0.5),"y":(0,1,0.5)}},
 "light_effects":{"engine":"ec.generate.cclightrays","params":{"intensity":(0,2,0.7),"angle_deg":(0,360,45)}},
 "particles":{"engine":"ec.sim.ccparticlesystems2","params":{"count":(0,100000,500),"speed":(0,10,1.0),"seed":(0,999999,1)}},
}
def validate(effect, params=None):
    if effect not in EFFECTS: raise ValueError(f"effet inconnu: {effect}")
    params=params or {}; out={}
    for k,(lo,hi,default) in EFFECTS[effect]["params"].items():
        v=params.get(k,default)
        if isinstance(v,bool) or not isinstance(v,(int,float)): raise ValueError(f"{k} doit etre numerique")
        if not lo<=v<=hi: raise ValueError(f"{k}={v} hors [{lo},{hi}]")
        out[k]=v
    extra=set(params)-set(EFFECTS[effect]["params"])
    if extra: raise ValueError(f"parametres inconnus: {sorted(extra)}")
    return out
def plan(asset_id, effect, params=None, color=ROYAL):
    if not isinstance(asset_id,str) or not asset_id.strip(): raise ValueError("asset_id requis")
    if "/" in asset_id or "\\" in asset_id: raise ValueError("asset_id seulement, pas de chemin")
    p=validate(effect,params)
    return {"asset_id":asset_id,"effect":effect,"engine":EFFECTS[effect]["engine"],
            "params":p,"color":color,"approval_required":True,"render":"effectcraft_gpu" if EFFECTS[effect]["engine"] else "a_creer"}
def vignette_factor(x,y,amount=0.4,feather=0.5):
    """Facteur luminosite 0..1, 1 au centre, decroit vers les coins."""
    validate("vignette",{"amount":amount,"feather":feather})
    d=math.hypot(x-0.5,y-0.5)/math.hypot(0.5,0.5)  # 0 centre, 1 coin
    t=max(0.0,(d-(1-feather)))/max(feather,1e-9) if feather else (1.0 if d>0 else 0.0)
    return round(1-amount*min(1.0,t)**2,6)
def chromatic_offsets(offset_px=3,angle_deg=0):
    validate("chromatic_aberration",{"offset_px":offset_px,"angle_deg":angle_deg})
    a=math.radians(angle_deg); dx=round(offset_px*math.cos(a),4); dy=round(offset_px*math.sin(a),4)
    return {"r":(dx,dy),"g":(0.0,0.0),"b":(-dx,-dy)}
def particle_positions(count=5,seed=1,speed=1.0):
    validate("particles",{"count":count,"seed":seed,"speed":speed})
    rng=random.Random(seed)
    return [{"x":round(rng.random(),6),"y":round(rng.random(),6),
             "vx":round((rng.random()-0.5)*speed,6),"vy":round((rng.random()-0.5)*speed,6)} for _ in range(int(count))]
