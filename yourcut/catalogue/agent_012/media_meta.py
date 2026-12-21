"""Pure-stdlib media organisation logic (features 97-103, frame math 105).

No I/O, no shell, asset_id only. Not wired into MCP/UI/AssetRegistry yet:
that integration (persistence, approval, royal-glass UI) is next_action.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

_ASSET=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
def _asset(a):
    if not isinstance(a,str) or not _ASSET.match(a): raise ValueError("asset_id invalide")
    return a
def _label(s, what="label", maxlen=80):
    if not isinstance(s,str): raise ValueError(what+" doit etre str")
    s=" ".join(s.split())
    if not s or len(s)>maxlen: raise ValueError(what+" vide ou trop long")
    return s

@dataclass
class MediaMeta:
    asset_id: str
    collections: set = field(default_factory=set)
    tags: set = field(default_factory=set)
    favorite: bool = False
    note: str = ""
    rating: int = 0  # 0=non note, 1..5
    custom_order: int | None = None
    kind: str = ""
    display_name: str = ""
    def __post_init__(self): _asset(self.asset_id)
    def to_public_dict(self):
        return {"asset_id":self.asset_id,"collections":sorted(self.collections),
                "tags":sorted(self.tags),"favorite":self.favorite,"note":self.note,
                "rating":self.rating,"custom_order":self.custom_order,
                "kind":self.kind,"display_name":self.display_name}

class MediaLibrary:
    """In-memory index keyed by asset_id (97-103)."""
    def __init__(self): self._m={}
    def _get(self, asset_id):
        _asset(asset_id)
        return self._m.setdefault(asset_id, MediaMeta(asset_id))
    def register(self, asset_id, kind="", display_name=""):
        m=self._get(asset_id); m.kind=_label(kind,"kind",40) if kind else ""
        m.display_name=_label(display_name,"display_name",200) if display_name else ""
        return m.to_public_dict()
    # 97 collections / 98 tags
    def add_to_collection(self, asset_id, collection):
        m=self._get(asset_id); m.collections.add(_label(collection,"collection")); return m.to_public_dict()
    def remove_from_collection(self, asset_id, collection):
        m=self._get(asset_id); m.collections.discard(_label(collection,"collection")); return m.to_public_dict()
    def set_tags(self, asset_id, tags):
        if not isinstance(tags,(list,tuple,set)) or len(tags)>32: raise ValueError("tags: liste <=32")
        m=self._get(asset_id); m.tags={_label(t,"tag",40).casefold() for t in tags}; return m.to_public_dict()
    # 99 favorite / 100 note / 101 rating
    def set_favorite(self, asset_id, favorite):
        if not isinstance(favorite,bool): raise ValueError("favorite doit etre bool")
        m=self._get(asset_id); m.favorite=favorite; return m.to_public_dict()
    def set_note(self, asset_id, note):
        if not isinstance(note,str) or len(note)>2000: raise ValueError("note str <=2000")
        m=self._get(asset_id); m.note=note.strip(); return m.to_public_dict()
    def set_rating(self, asset_id, rating):
        if isinstance(rating,bool) or not isinstance(rating,int) or not 0<=rating<=5:
            raise ValueError("rating entier 0..5")
        m=self._get(asset_id); m.rating=rating; return m.to_public_dict()
    # 102 custom sort: explicit order list, unlisted keep name order after
    def set_custom_order(self, asset_ids):
        if not isinstance(asset_ids,list) or len(asset_ids)!=len(set(asset_ids)):
            raise ValueError("asset_ids liste sans doublon")
        for i,a in enumerate(asset_ids): self._get(a).custom_order=i
        return [self._m[a].to_public_dict() for a in asset_ids]
    def sort(self, asset_ids, by="custom"):
        items=[self._get(a) for a in asset_ids]
        if by=="custom":
            key=lambda m:(m.custom_order is None, m.custom_order or 0, m.display_name.casefold(), m.asset_id)
        elif by=="rating_desc": key=lambda m:(-m.rating, m.display_name.casefold(), m.asset_id)
        elif by=="name": key=lambda m:(m.display_name.casefold(), m.asset_id)
        elif by=="favorite_first": key=lambda m:(not m.favorite, -m.rating, m.asset_id)
        else: raise ValueError("tri inconnu: custom|rating_desc|name|favorite_first")
        return [m.to_public_dict() for m in sorted(items,key=key)]
    # 103 combined filters (AND across criteria, OR inside tags/collections)
    def filter(self, *, collection=None, tags=None, favorite=None, min_rating=None,
               kind=None, query=None, has_note=None):
        out=[]
        want_tags={_label(t,"tag",40).casefold() for t in tags} if tags else None
        for m in self._m.values():
            if collection and _label(collection,"collection") not in m.collections: continue
            if want_tags and not (want_tags & m.tags): continue
            if favorite is not None and m.favorite is not favorite: continue
            if min_rating is not None and m.rating < min_rating: continue
            if kind and m.kind != kind: continue
            if has_note is not None and bool(m.note) is not has_note: continue
            if query and query.casefold() not in (m.display_name+" "+m.note+" "+" ".join(m.tags)).casefold(): continue
            out.append(m)
        return [m.to_public_dict() for m in sorted(out,key=lambda m:m.asset_id)]

def frame_step(*, fps_num, fps_den=1, frame_index, step=1, total_frames=None):
    """105 pure math: exact timestamp of frame_index+step (decoder = separate engine)."""
    for v,n in ((fps_num,"fps_num"),(fps_den,"fps_den"),(frame_index,"frame_index"),(step,"step")):
        if isinstance(v,bool) or not isinstance(v,int): raise ValueError(n+" entier")
    if fps_num<=0 or fps_den<=0 or frame_index<0 or step==0 or abs(step)>10000:
        raise ValueError("bornes fps/frame/step")
    idx=frame_index+step
    if idx<0: raise ValueError("avant la premiere image")
    if total_frames is not None and idx>=total_frames: raise ValueError("apres la derniere image")
    return {"frame_index":idx,"at_s":idx*fps_den/fps_num,"fps":fps_num/fps_den}
