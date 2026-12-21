"""Logique pure stdlib: marqueurs, in/out, navigation, zoom/scroll timeline.

Aucun shell, aucun acces fichier/reseau, asset_id/timeline_id opaques seulement.
Temps en frames entieres (grille fps) pour eviter les flottants.
"""
from __future__ import annotations
from dataclasses import dataclass, field

COLORS={"red","orange","yellow","green","cyan","blue","purple","pink","white","black"}
KINDS={"standard","chapter","sync","comment"}

@dataclass
class Marker:
    marker_id:str; timeline_id:str; frame:int; color:str="blue"; kind:str="standard"
    name:str=""; comment:str=""; asset_id:str|None=None
    def __post_init__(self):
        if not self.marker_id or not self.timeline_id: raise ValueError("ids requis")
        if self.frame<0: raise ValueError("frame>=0")
        if self.color not in COLORS: raise ValueError(f"couleur inconnue: {self.color}")
        if self.kind not in KINDS: raise ValueError(f"kind inconnu: {self.kind}")
        if self.kind=="chapter" and not self.name.strip(): raise ValueError("chapitre: name requis")
        if self.kind=="comment" and not self.comment.strip(): raise ValueError("commentaire requis")
        if len(self.comment)>2000 or len(self.name)>200: raise ValueError("texte trop long")

@dataclass
class MarkerStore:
    markers:list[Marker]=field(default_factory=list)
    def add(self,m:Marker)->Marker:
        if any(x.marker_id==m.marker_id for x in self.markers): raise ValueError("marker_id duplique")
        self.markers.append(m); self.markers.sort(key=lambda x:(x.timeline_id,x.frame,x.marker_id)); return m
    def list(self,timeline_id=None,kind=None,color=None):
        return [m for m in self.markers if (timeline_id is None or m.timeline_id==timeline_id)
                and (kind is None or m.kind==kind) and (color is None or m.color==color)]
    def chapters(self,timeline_id): return self.list(timeline_id,kind="chapter")
    def nearest_sync(self,timeline_id,frame):
        c=self.list(timeline_id,kind="sync")
        return min(c,key=lambda m:abs(m.frame-frame)) if c else None
    def delete(self,marker_id):
        n=len(self.markers); self.markers=[m for m in self.markers if m.marker_id!=marker_id]
        return len(self.markers)<n

def validate_in_out(in_frame,out_frame,duration_frames):
    if duration_frames<=0: raise ValueError("duree>0")
    if not (0<=in_frame<out_frame<=duration_frames): raise ValueError("0<=in<out<=duree")
    return {"in_frame":in_frame,"out_frame":out_frame,"length_frames":out_frame-in_frame}

def step_frame(current,delta,duration_frames):
    if duration_frames<=0: raise ValueError("duree>0")
    return max(0,min(duration_frames-1,current+delta))

SHORTCUTS={"ArrowLeft":-1,"ArrowRight":1,"Shift+ArrowLeft":-10,"Shift+ArrowRight":10,
           "Home":"start","End":"end","i":"set_in","o":"set_out","m":"add_marker"}
def shortcut_action(key):
    if key not in SHORTCUTS: raise ValueError(f"raccourci inconnu: {key}")
    return SHORTCUTS[key]

def clamp_zoom(px_per_second):
    return max(1.0,min(1000.0,float(px_per_second)))
def scroll_offset(center_s,px_per_second,viewport_px,duration_s):
    """Offset horizontal (px) centrant center_s, borne [0,total-viewport]."""
    if viewport_px<=0 or duration_s<0: raise ValueError("viewport>0, duree>=0")
    z=clamp_zoom(px_per_second); total=duration_s*z
    return max(0.0,min(max(0.0,total-viewport_px),center_s*z-viewport_px/2))
def visible_range(offset_px,px_per_second,viewport_px):
    z=clamp_zoom(px_per_second); return (offset_px/z,(offset_px+viewport_px)/z)
