"""Modèle pur (stdlib) de disposition d'espace de travail YourCut (agent 003).

Couche logique typée destinée à être branchée sur le dock FilmCraft
(craft/filmcraft/crates/ui-egui/src/dock.rs, app/window.rs) et exposée en
outils IA yourcut.workspace_* : aucun shell, aucun chemin libre, identifiants
de panneaux en liste blanche uniquement.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
import copy

PANELS = ("project","source","program","timeline","effects","audio_mixer",
          "captions","history","metadata","scopes","export")
MODES = ("standard","compact","professional","cinema","fullscreen")
MIN_W, MIN_H, MAX_W, MAX_H = 160, 120, 3840, 2160

def _check_panel(p):
    if p not in PANELS: raise ValueError(f"panneau inconnu: {p!r}")
    return p

@dataclass
class Panel:
    panel_id: str
    visible: bool = True
    detached: bool = False
    width: int = 480
    height: int = 360
    order: int = 0
    def __post_init__(self):
        _check_panel(self.panel_id)
        self.width = max(MIN_W, min(MAX_W, int(self.width)))
        self.height = max(MIN_H, min(MAX_H, int(self.height)))

@dataclass
class WorkspaceLayout:
    name: str = "Personnalisé"
    mode: str = "standard"
    panels: list = field(default_factory=list)
    def __post_init__(self):
        if self.mode not in MODES: raise ValueError(f"mode inconnu: {self.mode!r}")
        ids=[p.panel_id for p in self.panels]
        if len(ids)!=len(set(ids)): raise ValueError("panneau en double")
    def _get(self,pid):
        _check_panel(pid)
        for p in self.panels:
            if p.panel_id==pid: return p
        raise ValueError(f"panneau absent: {pid}")
    def resize(self,pid,width,height):
        p=self._get(pid); p.width=max(MIN_W,min(MAX_W,int(width)))
        p.height=max(MIN_H,min(MAX_H,int(height))); return p
    def detach(self,pid):
        p=self._get(pid)
        docked=[x for x in self.panels if x.visible and not x.detached]
        if not p.detached and len(docked)<=1:
            raise ValueError("dernier panneau ancré: détachement refusé")
        p.detached=True; p.visible=True; return p
    def dock(self,pid):
        p=self._get(pid); p.detached=False; p.visible=True; return p
    def set_mode(self,mode):
        if mode not in MODES: raise ValueError(f"mode inconnu: {mode!r}")
        self.mode=mode
        if mode=="cinema":
            for p in self.panels: p.visible = p.panel_id in ("program","timeline")
        elif mode=="fullscreen":
            for p in self.panels: p.visible = p.panel_id=="program"
        elif mode=="compact":
            for p in self.panels:
                p.visible = p.panel_id in ("project","program","timeline","captions")
                p.width=min(p.width,420)
        elif mode=="professional":
            for p in self.panels: p.visible=True
        return self
    def to_dict(self): return {"name":self.name,"mode":self.mode,
        "panels":[asdict(p) for p in sorted(self.panels,key=lambda x:x.order)]}
    @classmethod
    def from_dict(cls,d):
        return cls(name=str(d.get("name","Personnalisé")),mode=d.get("mode","standard"),
                   panels=[Panel(**p) for p in d.get("panels",[])])

def preset(mode):
    base=[Panel(pid,order=i) for i,pid in enumerate(PANELS)]
    return WorkspaceLayout(name=mode,mode="standard",panels=copy.deepcopy(base)).set_mode(mode)
