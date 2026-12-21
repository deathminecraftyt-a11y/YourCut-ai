"""Agent 17 — opérations de montage timeline en frames (logique pure stdlib).

Modèle minimal, sans shell ni chemin : références par clip_id/asset_id only.
Ne remplace pas FilmCraft ; sert de spécification exécutable/testable des
gestes 141-149 avant branchement MCP (approbation plan requise côté serveur).
"""
from __future__ import annotations
from dataclasses import dataclass, replace as _rep
import re

@dataclass(frozen=True)
class Clip:
    clip_id: str
    asset_id: str
    track_id: str
    start_frame: int
    duration_frames: int
    source_in_frame: int = 0
    source_duration_frames: int | None = None
    def __post_init__(self):
        if not self.clip_id or not self.asset_id or not self.track_id:
            raise ValueError("ids requis")
        if self.start_frame < 0 or self.duration_frames <= 0 or self.source_in_frame < 0:
            raise ValueError("frames invalides")
        if self.source_duration_frames is not None and (
            self.source_in_frame + self.duration_frames > self.source_duration_frames):
            raise ValueError("au-delà du média source (handles)")
    @property
    def end_frame(self): return self.start_frame + self.duration_frames

def _get(clips, clip_id):
    for c in clips:
        if c.clip_id == clip_id: return c
    raise ValueError(f"clip inconnu: {clip_id}")

def _swap(clips, *new):
    m = {c.clip_id: c for c in new}
    return [m.get(c.clip_id, c) for c in clips]

def split_at_frame(clips, clip_id, at_frame, new_clip_id):
    c = _get(clips, clip_id)
    if any(x.clip_id == new_clip_id for x in clips): raise ValueError("new_clip_id déjà présent")
    if not c.start_frame < at_frame < c.end_frame: raise ValueError("coupe hors du clip")
    left = _rep(c, duration_frames=at_frame - c.start_frame)
    right = _rep(c, clip_id=new_clip_id, start_frame=at_frame,
                 duration_frames=c.end_frame - at_frame,
                 source_in_frame=c.source_in_frame + (at_frame - c.start_frame))
    out=[]
    for x in clips:
        out.append(left if x.clip_id==clip_id else x)
        if x.clip_id==clip_id: out.append(right)
    return out

_TC = re.compile(r"^(\d{2}):(\d{2}):(\d{2}):(\d{2})$")
def parse_timecode(tc, fps):
    if not isinstance(fps,int) or fps<=0: raise ValueError("fps entier >0 requis")
    m=_TC.match(tc or "")
    if not m: raise ValueError("timecode HH:MM:SS:FF requis")
    h,mi,s,f = map(int,m.groups())
    if mi>=60 or s>=60 or f>=fps: raise ValueError("timecode hors bornes")
    return ((h*3600+mi*60+s)*fps)+f

def format_timecode(frame, fps):
    if frame<0 or not isinstance(fps,int) or fps<=0: raise ValueError("frame/fps invalides")
    s,f = divmod(frame,fps); mi,s=divmod(s,60); h,mi=divmod(mi,60)
    return f"{h:02d}:{mi:02d}:{s:02d}:{f:02d}"

def split_at_timecode(clips, clip_id, timecode, fps, new_clip_id):
    return split_at_frame(clips, clip_id, parse_timecode(timecode,fps), new_clip_id)

def ripple_trim(clips, clip_id, edge, delta_frames):
    """delta>0 allonge (out) / raccourcit la tête (in) ; la suite de la piste suit."""
    c=_get(clips,clip_id)
    if edge not in ("in","out") or delta_frames==0: raise ValueError("edge in|out, delta !=0")
    if edge=="out":
        new=_rep(c,duration_frames=c.duration_frames+delta_frames)
        shift=delta_frames; pivot=c.end_frame
    else:
        new=_rep(c,duration_frames=c.duration_frames-delta_frames,
                 source_in_frame=c.source_in_frame+delta_frames)
        shift=-delta_frames; pivot=c.end_frame
    out=[]
    for x in clips:
        if x.clip_id==clip_id: out.append(new)
        elif x.track_id==c.track_id and x.start_frame>=pivot:
            out.append(_rep(x,start_frame=x.start_frame+shift))
        else: out.append(x)
    if any(x.start_frame<0 for x in out): raise ValueError("ripple avant 0")
    return out

def roll(clips, left_id, right_id, delta_frames):
    l,r=_get(clips,left_id),_get(clips,right_id)
    if l.track_id!=r.track_id or l.end_frame!=r.start_frame: raise ValueError("clips non adjacents")
    return _swap(clips,
        _rep(l,duration_frames=l.duration_frames+delta_frames),
        _rep(r,start_frame=r.start_frame+delta_frames,
             duration_frames=r.duration_frames-delta_frames,
             source_in_frame=r.source_in_frame+delta_frames))

def slip(clips, clip_id, delta_frames):
    c=_get(clips,clip_id)
    return _swap(clips,_rep(c,source_in_frame=c.source_in_frame+delta_frames))

def slide(clips, clip_id, delta_frames):
    c=_get(clips,clip_id)
    same=sorted([x for x in clips if x.track_id==c.track_id],key=lambda x:x.start_frame)
    i=[x.clip_id for x in same].index(clip_id)
    prev=same[i-1] if i>0 else None; nxt=same[i+1] if i+1<len(same) else None
    news=[_rep(c,start_frame=c.start_frame+delta_frames)]
    if prev and prev.end_frame==c.start_frame:
        news.append(_rep(prev,duration_frames=prev.duration_frames+delta_frames))
    if nxt and nxt.start_frame==c.end_frame:
        news.append(_rep(nxt,start_frame=nxt.start_frame+delta_frames,
                    duration_frames=nxt.duration_frames-delta_frames,
                    source_in_frame=nxt.source_in_frame+delta_frames))
    return _swap(clips,*news)

def insert(clips, new_clip):
    """Insertion à new_clip.start_frame : coupe au point si besoin, pousse la suite."""
    if any(x.clip_id==new_clip.clip_id for x in clips): raise ValueError("clip_id déjà présent")
    work=list(clips); at=new_clip.start_frame
    for x in list(work):
        if x.track_id==new_clip.track_id and x.start_frame<at<x.end_frame:
            work=split_at_frame(work,x.clip_id,at,x.clip_id+"__r"); break
    out=[]
    for x in work:
        if x.track_id==new_clip.track_id and x.start_frame>=at:
            out.append(_rep(x,start_frame=x.start_frame+new_clip.duration_frames))
        else: out.append(x)
    out.append(new_clip)
    return sorted(out,key=lambda x:(x.track_id,x.start_frame))

def replace_clip(clips, clip_id, asset_id, source_in_frame=0, source_duration_frames=None):
    c=_get(clips,clip_id)
    return _swap(clips,_rep(c,asset_id=asset_id,source_in_frame=source_in_frame,
                            source_duration_frames=source_duration_frames))

def overwrite(clips, new_clip):
    """Écrase la zone [start,end) sur la piste : tronque/coupe les clips touchés."""
    if any(x.clip_id==new_clip.clip_id for x in clips): raise ValueError("clip_id déjà présent")
    s,e=new_clip.start_frame,new_clip.end_frame; out=[]
    for x in clips:
        if x.track_id!=new_clip.track_id or x.end_frame<=s or x.start_frame>=e:
            out.append(x); continue
        if x.start_frame<s:
            out.append(_rep(x,duration_frames=s-x.start_frame))
        if x.end_frame>e:
            out.append(_rep(x,clip_id=x.clip_id+"__r" if x.start_frame<s else x.clip_id,
                start_frame=e,duration_frames=x.end_frame-e,
                source_in_frame=x.source_in_frame+(e-x.start_frame)))
    out.append(new_clip)
    return sorted(out,key=lambda x:(x.track_id,x.start_frame))
