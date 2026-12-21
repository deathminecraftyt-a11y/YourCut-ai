"""Logique pure stdlib agent 084 — aucune E/S, aucun shell, asset_id seulement.

Couvre: licences/attributions (731-732), recherche (733), descripteur de
previsualisation (734, sans rendu), favoris/collections (735), validation
d'en-tete de modele 3D (736, import/rendu reels = moteur separe Blender),
rotation/positionnement 3D (738-739, maths). Visualisation (737) reste
moteur separe. Style UI vise: Quantum royal glass (skill2); QA: preuves
executees seulement (skill1).
"""
from __future__ import annotations
import math, re
from dataclasses import dataclass, field

_ASSET_RE=re.compile(r"^asset_[A-Za-z0-9_-]{8,64}$")
_KNOWN_LICENCES={"CC0-1.0","CC-BY-4.0","CC-BY-SA-4.0","CC-BY-NC-4.0","MIT","Apache-2.0","proprietaire","inconnue"}
_ATTRIBUTION_REQUIRED={"CC-BY-4.0","CC-BY-SA-4.0","CC-BY-NC-4.0"}

def _check_asset(asset_id):
    if not isinstance(asset_id,str) or not _ASSET_RE.match(asset_id):
        raise ValueError("asset_id invalide")

@dataclass(frozen=True)
class Resource:
    asset_id:str; name:str; kind:str; licence:str="inconnue"; author:str=""; tags:tuple=()
    def __post_init__(self):
        _check_asset(self.asset_id)
        if self.licence not in _KNOWN_LICENCES: raise ValueError("licence inconnue du catalogue")
        if not self.name or len(self.name)>200: raise ValueError("nom invalide")

def licence_report(resources):
    """731: resume licences + alertes (inconnue, attribution requise)."""
    counts={}; alerts=[]
    for r in resources:
        counts[r.licence]=counts.get(r.licence,0)+1
        if r.licence=="inconnue": alerts.append({"asset_id":r.asset_id,"code":"licence_inconnue"})
        if r.licence in _ATTRIBUTION_REQUIRED and not r.author:
            alerts.append({"asset_id":r.asset_id,"code":"auteur_manquant"})
    return {"counts":counts,"alerts":alerts,"commercial_ok":all(r.licence!="CC-BY-NC-4.0" for r in resources)}

def attribution_lines(resources):
    """732: lignes de credits deterministes, triees, dedoublonnees."""
    lines=set()
    for r in resources:
        if r.licence in _ATTRIBUTION_REQUIRED:
            lines.add(f"{r.name} — {r.author or 'auteur inconnu'} ({r.licence})")
        elif r.licence=="CC0-1.0" and r.author:
            lines.add(f"{r.name} — {r.author} (CC0-1.0, credit facultatif)")
    return sorted(lines)

def search_resources(resources, query="", kind=None, licence=None, tag=None, limit=50):
    """733: recherche locale insensible casse sur nom/tags, filtres types."""
    if not (1<=limit<=200): raise ValueError("limit 1..200")
    q=query.strip().lower()
    out=[r for r in resources
         if (kind is None or r.kind==kind) and (licence is None or r.licence==licence)
         and (tag is None or tag in r.tags)
         and (not q or q in r.name.lower() or any(q in t.lower() for t in r.tags))]
    return sorted(out,key=lambda r:r.name.lower())[:limit]

def preview_descriptor(resource, width=320):
    """734: descripteur d'apercu (le rendu vignette reste au moteur)."""
    if width not in (160,320,540,960): raise ValueError("largeur non autorisee")
    return {"asset_id":resource.asset_id,"kind":resource.kind,"width":width,
            "format":"image/png","needs_engine_render":resource.kind in ("video","model3d"),
            "licence":resource.licence}

@dataclass
class Collections:
    """735: favoris + collections nommees, asset_id seulement."""
    favorites:set=field(default_factory=set); collections:dict=field(default_factory=dict)
    def toggle_favorite(self,asset_id):
        _check_asset(asset_id)
        self.favorites.symmetric_difference_update({asset_id}); return asset_id in self.favorites
    def add_to(self,name,asset_id):
        _check_asset(asset_id)
        if not name or len(name)>80: raise ValueError("nom collection invalide")
        self.collections.setdefault(name,set()).add(asset_id); return sorted(self.collections[name])

def sniff_model3d(header:bytes):
    """736: validation d'en-tete glTF/GLB/OBJ (import reel = moteur separe)."""
    if header[:4]==b"glTF": return "glb"
    head=header[:512].lstrip()
    if head.startswith(b"{") and b'"asset"' in header[:4096]: return "gltf"
    if head.startswith((b"#",b"v ",b"vn ",b"o ",b"mtllib ")): return "obj"
    raise ValueError("format 3D non reconnu")

def rotate_xyz(point, rx_deg=0.0, ry_deg=0.0, rz_deg=0.0):
    """738: rotation Euler XYZ en degres, bornes finies."""
    x,y,z=(float(v) for v in point)
    for a in (rx_deg,ry_deg,rz_deg):
        if not math.isfinite(a) or abs(a)>3600: raise ValueError("angle invalide")
    rx,ry,rz=(math.radians(a) for a in (rx_deg,ry_deg,rz_deg))
    y,z=y*math.cos(rx)-z*math.sin(rx), y*math.sin(rx)+z*math.cos(rx)
    x,z=x*math.cos(ry)+z*math.sin(ry), -x*math.sin(ry)+z*math.cos(ry)
    x,y=x*math.cos(rz)-y*math.sin(rz), x*math.sin(rz)+y*math.cos(rz)
    return (round(x,9),round(y,9),round(z,9))

def place(point, position=(0.0,0.0,0.0), scale=1.0):
    """739: positionnement 3D (translation + echelle uniforme bornee)."""
    if not math.isfinite(scale) or not (0.001<=scale<=1000): raise ValueError("echelle invalide")
    vals=[float(v) for v in (*point,*position)]
    if not all(math.isfinite(v) and abs(v)<=1e6 for v in vals): raise ValueError("coordonnees invalides")
    return tuple(round(p*scale+t,9) for p,t in zip(point,position))
