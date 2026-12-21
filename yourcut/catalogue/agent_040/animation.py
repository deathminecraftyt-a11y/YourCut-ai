"""Agent 040 - logique pure d'animation (stdlib): images-cles, courbes,
interpolations lineaire/Bezier, ease in/out/in-out, trajectoire spatiale,
animation de position. Reference testable alignee sur le crate EffectCraft
craft/effectcraft/crates/keyframe (non branche au MCP: yourcut.keyframe_set
est _NOT_WIRED dans yourcut/mcp/server.py). Aucun shell, aucun asset brut:
les outils IA ne manipulent que des asset_id/clip_id/effect_id."""
from __future__ import annotations
from dataclasses import dataclass, field
import math

INTERPOLATIONS=("linear","hold","bezier")
EASE_PRESETS={"ease_in":(0.42,0.0,1.0,1.0),"ease_out":(0.0,0.0,0.58,1.0),
              "ease_in_out":(0.42,0.0,0.58,1.0),"linear":(0.0,0.0,1.0,1.0)}

def cubic_bezier_ease(x:float,p1x:float,p1y:float,p2x:float,p2y:float)->float:
    """y pour x donne sur cubic-bezier CSS/AE (Newton + bissection)."""
    if not 0.0<=x<=1.0: raise ValueError("x hors [0,1]")
    if not (0.0<=p1x<=1.0 and 0.0<=p2x<=1.0): raise ValueError("p1x/p2x hors [0,1]")
    def bx(t): return 3*(1-t)**2*t*p1x+3*(1-t)*t*t*p2x+t**3
    def by(t): return 3*(1-t)**2*t*p1y+3*(1-t)*t*t*p2y+t**3
    def dbx(t): return 3*(1-t)**2*p1x+6*(1-t)*t*(p2x-p1x)+3*t*t*(1-p2x)
    t=x
    for _ in range(8):
        e=bx(t)-x
        if abs(e)<1e-7: return by(t)
        d=dbx(t)
        if abs(d)<1e-7: break
        t-=e/d
    lo,hi=0.0,1.0; t=x
    for _ in range(40):
        if bx(t)<x: lo=t
        else: hi=t
        t=(lo+hi)/2
    return by(t)

def apply_ease(name:str,x:float)->float:
    if name not in EASE_PRESETS: raise ValueError(f"preset inconnu: {name}")
    return cubic_bezier_ease(x,*EASE_PRESETS[name])

@dataclass
class Keyframe:
    at_ms:int
    value:float
    interpolation:str="linear"   # interpolation SORTANTE vers la cle suivante
    bezier:tuple=(0.42,0.0,0.58,1.0)  # poignees si interpolation=bezier
    def __post_init__(self):
        if self.at_ms<0: raise ValueError("at_ms negatif")
        if self.interpolation not in INTERPOLATIONS: raise ValueError(self.interpolation)
        if len(self.bezier)!=4: raise ValueError("bezier: 4 nombres")

@dataclass
class AnimationCurve:
    """Courbe d'animation d'une propriete scalaire (cles triees, doublons interdits)."""
    property:str
    keys:list=field(default_factory=list)
    def add(self,key:Keyframe)->"AnimationCurve":
        if any(k.at_ms==key.at_ms for k in self.keys): raise ValueError("cle en double")
        self.keys.append(key); self.keys.sort(key=lambda k:k.at_ms); return self
    def sample(self,at_ms:int)->float:
        if not self.keys: raise ValueError("courbe vide")
        if at_ms<=self.keys[0].at_ms: return self.keys[0].value
        if at_ms>=self.keys[-1].at_ms: return self.keys[-1].value
        for a,b in zip(self.keys,self.keys[1:]):
            if a.at_ms<=at_ms<b.at_ms:
                if a.interpolation=="hold": return a.value
                u=(at_ms-a.at_ms)/(b.at_ms-a.at_ms)
                if a.interpolation=="bezier": u=cubic_bezier_ease(u,*a.bezier)
                return a.value+(b.value-a.value)*u
        raise AssertionError("inatteignable")
    def samples(self,start_ms:int,end_ms:int,step_ms:int)->list:
        if step_ms<=0 or end_ms<start_ms: raise ValueError("plage invalide")
        return [{"at_ms":t,"value":self.sample(t)} for t in range(start_ms,end_ms+1,step_ms)]

def spatial_bezier(p0,p1,p2,p3,u:float)->tuple:
    """Point d'une trajectoire spatiale cubique (controle des trajectoires)."""
    if not 0.0<=u<=1.0: raise ValueError("u hors [0,1]")
    if not (len(p0)==len(p1)==len(p2)==len(p3) in (2,3)): raise ValueError("points 2D/3D")
    return tuple((1-u)**3*a+3*(1-u)**2*u*b+3*(1-u)*u*u*c+u**3*d
                 for a,b,c,d in zip(p0,p1,p2,p3))

def animate_position(keys:list,at_ms:int)->tuple:
    """Animation de position: cles (at_ms,(x,y),ease_preset,poignee_out,poignee_in).
    Segment spatial Bezier + ease temporel du preset de la cle de depart."""
    if not keys: raise ValueError("aucune cle de position")
    ks=sorted(keys,key=lambda k:k[0])
    if at_ms<=ks[0][0]: return tuple(ks[0][1])
    if at_ms>=ks[-1][0]: return tuple(ks[-1][1])
    for a,b in zip(ks,ks[1:]):
        if a[0]<=at_ms<b[0]:
            u=apply_ease(a[2],(at_ms-a[0])/(b[0]-a[0]))
            p0=tuple(a[1]); p3=tuple(b[1])
            p1=tuple(p0[i]+a[3][i] for i in range(len(p0)))
            p2=tuple(p3[i]+b[4][i] for i in range(len(p3)))
            return spatial_bezier(p0,p1,p2,p3,u)
    raise AssertionError("inatteignable")
