"""Agent 108 — revue collaborative (logique pure stdlib, fail-closed).

942-950: commentaires clip/timecode, annotations image, validation
modifications/exports, historique contributions, auteurs, verrous clip/piste.
Non intégré app/MCP/réseau: prototype testé, pas preuve bout en bout.
UI future: Quantum royal glass (#1D4ED8/#3B82F6, WCAG AA+, reduced-motion).
QA: lister le non-vérifié, ne jamais publier/valider sans accord explicite.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
class CollabError(ValueError): code="collab_review_refuse"
def _id(v,n):
    if not isinstance(v,str) or not _ID.match(v): raise CollabError(f"{n} invalide")
    return v
def _text(v):
    if not isinstance(v,str) or not v.strip() or len(v)>2000 or any(ord(c)<32 and c not in "\n\t" for c in v):
        raise CollabError("texte invalide (1-2000)")
    return v.strip()
def _frame(v):
    if isinstance(v,bool) or not isinstance(v,int) or v<0: raise CollabError("frame entier >=0")
    return v

@dataclass(frozen=True)
class Comment:
    comment_id:str; clip_id:str; author_id:str; text:str; timecode_frame:int|None=None
    def __post_init__(self):
        for n in ("comment_id","clip_id","author_id"): _id(getattr(self,n),n)
        object.__setattr__(self,"text",_text(self.text))
        if self.timecode_frame is not None: _frame(self.timecode_frame)

@dataclass(frozen=True)
class Annotation:
    annotation_id:str; clip_id:str; author_id:str; text:str
    x:float; y:float; w:float; h:float; timecode_frame:int
    def __post_init__(self):
        for n in ("annotation_id","clip_id","author_id"): _id(getattr(self,n),n)
        object.__setattr__(self,"text",_text(self.text)); _frame(self.timecode_frame)
        for n in ("x","y","w","h"):
            v=getattr(self,n)
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not 0<=v<=1:
                raise CollabError(f"{n} normalisé 0..1 requis")
        if self.w==0 or self.h==0 or self.x+self.w>1 or self.y+self.h>1:
            raise CollabError("rectangle hors image")

@dataclass
class Review:
    """Validation modification/export: pending->approved|rejected, terminal."""
    review_id:str; kind:str; target_id:str; author_id:str; state:str="pending"; decided_by:str|None=None
    def __post_init__(self):
        _id(self.review_id,"review_id"); _id(self.target_id,"target_id"); _id(self.author_id,"author_id")
        if self.kind not in ("modification","export"): raise CollabError("kind inconnu")
        if self.state!="pending": raise CollabError("état initial pending requis")
    def decide(self, actor_id:str, approve:bool):
        _id(actor_id,"actor_id")
        if self.state!="pending": raise CollabError("décision déjà prise (terminale)")
        if actor_id==self.author_id: raise CollabError("auto-validation interdite")
        if not isinstance(approve,bool): raise CollabError("approve bool requis")
        self.state="approved" if approve else "rejected"; self.decided_by=actor_id
        return self

@dataclass(frozen=True)
class Contribution:
    seq:int; author_id:str; action:str; target_id:str
    def __post_init__(self):
        _frame(self.seq); _id(self.author_id,"author_id"); _id(self.target_id,"target_id")
        if self.action not in ("comment","annotation","modification","export","lock","unlock","review"):
            raise CollabError("action inconnue")

@dataclass
class ContributionLog:
    entries:list=field(default_factory=list)
    def append(self, author_id, action, target_id):
        e=Contribution(len(self.entries)+1,author_id,action,target_id)
        self.entries.append(e); return e
    def by_author(self, author_id):
        _id(author_id,"author_id")
        return [e for e in self.entries if e.author_id==author_id]
    def authors(self): return sorted({e.author_id for e in self.entries})

@dataclass
class LockRegistry:
    """Verrous clip/piste: un détenteur, conflit refusé, déverrouillage
    par détenteur ou administrateur seulement."""
    locks:dict=field(default_factory=dict)  # (kind,id)->owner
    def lock(self, kind, target_id, owner_id):
        if kind not in ("clip","track"): raise CollabError("kind verrou inconnu")
        _id(target_id,"target_id"); _id(owner_id,"owner_id")
        cur=self.locks.get((kind,target_id))
        if cur is not None and cur!=owner_id: raise CollabError(f"{kind} verrouillé par {cur}")
        self.locks[(kind,target_id)]=owner_id; return owner_id
    def unlock(self, kind, target_id, actor_id, is_admin=False):
        if kind not in ("clip","track"): raise CollabError("kind verrou inconnu")
        _id(target_id,"target_id"); _id(actor_id,"actor_id")
        cur=self.locks.get((kind,target_id))
        if cur is None: raise CollabError("pas de verrou")
        if actor_id!=cur and not is_admin: raise CollabError("seul détenteur/admin déverrouille")
        del self.locks[(kind,target_id)]
    def can_edit(self, kind, target_id, actor_id):
        if kind not in ("clip","track"): return False
        cur=self.locks.get((kind,target_id))
        return cur is None or cur==actor_id
