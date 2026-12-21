"""Logique pure stdlib: raccourcis affiches, infobulles, tutoriels/guides,
prise en main, projets recents, favoris, panneaux repliables, zoom UI.
Aucun shell, aucun secret, asset_id/projet_id opaques seulement.
Integration UI reelle = etape suivante (non prouvee ici)."""
from __future__ import annotations
import re
__all__=["format_shortcut","ShortcutRegistry","TooltipRegistry","Guide","Onboarding",
"RecentProjects","Favorites","CollapsiblePanels","clamp_ui_zoom","UI_ZOOM_MIN","UI_ZOOM_MAX"]
UI_ZOOM_MIN,UI_ZOOM_MAX=0.75,2.0
_ID=re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
def _check_id(v):
    if not isinstance(v,str) or not _ID.match(v): raise ValueError("identifiant opaque invalide")
    return v
def format_shortcut(keys, platform="other"):
    if not keys: return ""
    mods={"ctrl":"Ctrl","control":"Ctrl","alt":"Alt","shift":"Shift","meta":"Cmd" if platform=="mac" else "Win","cmd":"Cmd"}
    out=[]
    for k in keys:
        if not isinstance(k,str) or not k.strip(): raise ValueError("touche invalide")
        out.append(mods.get(k.strip().lower(), k.strip().upper() if len(k.strip())==1 else k.strip().capitalize()))
    return "+".join(out)
class ShortcutRegistry:
    def __init__(self): self._m={}
    def register(self,command_id,keys):
        _check_id(command_id); label=format_shortcut(keys)
        if label and label in self._m.values(): raise ValueError("raccourci deja attribue: "+label)
        self._m[command_id]=label; return label
    def display(self,command_id): return self._m.get(_check_id(command_id),"")
    def listing(self): return dict(sorted(self._m.items()))
class TooltipRegistry:
    def __init__(self,max_len=120): self._m={}; self.max_len=max_len
    def set(self,control_id,text):
        _check_id(control_id)
        if not isinstance(text,str) or not text.strip(): raise ValueError("infobulle vide")
        text=" ".join(text.split())
        if len(text)>self.max_len: raise ValueError("infobulle trop longue")
        self._m[control_id]=text; return text
    def get(self,control_id): return self._m.get(_check_id(control_id),"")
    def missing(self,control_ids): return [c for c in control_ids if c not in self._m]
class Guide:
    """Tutoriel/guide interactif: etapes ordonnees, progression, reprise."""
    def __init__(self,guide_id,steps):
        self.id=_check_id(guide_id)
        if not steps: raise ValueError("guide sans etape")
        self.steps=[]
        for s in steps:
            _check_id(s["id"])
            if not str(s.get("title","")).strip(): raise ValueError("etape sans titre")
            self.steps.append({"id":s["id"],"title":str(s["title"]),"target":s.get("target")})
        self.index=0; self.done=False
    def current(self): return None if self.done else dict(self.steps[self.index])
    def advance(self):
        if self.done: return None
        self.index+=1
        if self.index>=len(self.steps): self.done=True; return None
        return self.current()
    def back(self):
        self.done=False; self.index=max(0,self.index-1); return self.current()
    def progress(self): return {"guide_id":self.id,"step":min(self.index+1,len(self.steps)),"total":len(self.steps),"done":self.done}
class Onboarding:
    STEPS=("welcome","account_choice","first_project","done")
    def __init__(self): self.step="welcome"; self.choice=None
    def choose_account(self,choice):
        if choice not in ("quantum","local"): raise ValueError("choix invalide")
        self.choice=choice; self.step="first_project"; return self.state()
    def complete_first_project(self):
        if self.step!="first_project": raise ValueError("etape invalide")
        self.step="done"; return self.state()
    def skip(self): self.step="done"; return self.state()
    def state(self): return {"step":self.step,"choice":self.choice,"done":self.step=="done"}
class RecentProjects:
    def __init__(self,limit=12):
        if limit<1: raise ValueError("limite invalide")
        self.limit=limit; self._items=[]
    def touch(self,project_id,ts):
        _check_id(project_id)
        self._items=[i for i in self._items if i[0]!=project_id]
        self._items.insert(0,(project_id,float(ts))); del self._items[self.limit:]
        return self.list()
    def list(self): return [{"project_id":p,"last_opened_at":t} for p,t in self._items]
    def remove(self,project_id): self._items=[i for i in self._items if i[0]!=project_id]
class Favorites:
    def __init__(self): self._s=set()
    def toggle(self,item_id):
        _check_id(item_id)
        if item_id in self._s: self._s.discard(item_id); return False
        self._s.add(item_id); return True
    def list(self): return sorted(self._s)
class CollapsiblePanels:
    def __init__(self,defaults=None): self._m=dict(defaults or {})
    def set_collapsed(self,panel_id,collapsed):
        _check_id(panel_id); self._m[panel_id]=bool(collapsed); return self._m[panel_id]
    def toggle(self,panel_id): return self.set_collapsed(panel_id,not self._m.get(panel_id,False))
    def state(self): return dict(sorted(self._m.items()))
def clamp_ui_zoom(value):
    v=float(value)
    return max(UI_ZOOM_MIN,min(UI_ZOOM_MAX,round(v,2)))
