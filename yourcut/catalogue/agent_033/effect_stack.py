"""Pile d'effets YourCut — logique pure stdlib (agent 33, ids 282-289).
Aucun shell, aucun chemin libre : asset_id/clip_id/effect_id opaques validés."""
import copy, re
_ID=re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$')
def _id(v,n):
    if not isinstance(v,str) or not _ID.match(v) or '..' in v: raise ValueError(f"{n} invalide")
    return v
class EffectStack:
    """Effets ordonnés, activables, paramètres animables par images clés."""
    def __init__(self, clip_id):
        self.clip_id=_id(clip_id,"clip_id"); self._fx=[]  # [{effect_id,kind,enabled,params}]
    def add(self,effect_id,kind,params=None,enabled=True):
        _id(effect_id,"effect_id"); _id(kind,"kind")
        if any(e["effect_id"]==effect_id for e in self._fx): raise ValueError("effect_id dupliqué")
        self._fx.append({"effect_id":effect_id,"kind":kind,"enabled":bool(enabled),
                         "params":copy.deepcopy(params or {})}); return self
    def reorder(self,ordered_ids):
        if sorted(ordered_ids)!=sorted(e["effect_id"] for e in self._fx): raise ValueError("ordre incomplet")
        by={e["effect_id"]:e for e in self._fx}; self._fx=[by[i] for i in ordered_ids]; return self
    def set_enabled(self,effect_id,enabled):
        for e in self._fx:
            if e["effect_id"]==effect_id: e["enabled"]=bool(enabled); return self
        raise KeyError(effect_id)
    def active(self): return copy.deepcopy([e for e in self._fx if e["enabled"]])
    def to_preset(self,name):
        _id(name,"preset_id"); return {"preset_id":name,"version":1,"effects":copy.deepcopy(self._fx)}
    @classmethod
    def from_preset(cls,clip_id,preset):
        if preset.get("version")!=1 or not isinstance(preset.get("effects"),list): raise ValueError("preset invalide")
        s=cls(clip_id)
        for e in preset["effects"]: s.add(e["effect_id"],e["kind"],e.get("params"),e.get("enabled",True))
        return s
def apply_preset_to_clips(preset,clip_ids):
    if not clip_ids: raise ValueError("clip_ids vide")
    return {c:EffectStack.from_preset(c,preset) for c in clip_ids}
def sample_keyframes(frames,ticks):
    """frames: [{ticks,value,interp: hold|linear|smooth}] triés; valeur interpolée."""
    if not frames: raise ValueError("keyframes vide")
    ticks=int(ticks)
    if ticks<=frames[0]["ticks"]: return frames[0]["value"]
    if ticks>=frames[-1]["ticks"]: return frames[-1]["value"]
    for a,b in zip(frames,frames[1:]):
        if a["ticks"]<=ticks<b["ticks"]:
            if a.get("interp","linear")=="hold": return a["value"]
            u=(ticks-a["ticks"])/(b["ticks"]-a["ticks"])
            if a.get("interp")=="smooth": u=u*u*(3-2*u)
            return a["value"]+(b["value"]-a["value"])*u
    raise ValueError("ticks hors plage")
