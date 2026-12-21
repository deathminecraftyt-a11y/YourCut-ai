"""Logique pure stdlib: cycle de vie projet, modèles, sessions, espaces.

Aucun accès disque/réseau/shell, aucun chemin libre: identifiants opaques
(project_id/asset_id) seulement. Les actions destructrices retournent un
plan exigeant approbation, jamais une suppression directe.
"""
from __future__ import annotations
import re
__all__ = ["PROJECT_TEMPLATES","WORKSPACE_PRESETS","validate_custom_project",
 "plan_archive_or_delete","template_project","validate_import_manifest",
 "plan_export","open_projects","plan_windows","resolve_workspace"]
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
PROJECT_TEMPLATES = {
 "short_vertical": {"width":1080,"height":1920,"fps":30,"tracks":["video","audio","captions"]},
 "youtube_16_9": {"width":1920,"height":1080,"fps":30,"tracks":["video","audio","titles"]},
 "square_social": {"width":1080,"height":1080,"fps":30,"tracks":["video","audio"]},
 "podcast_audio": {"width":1920,"height":1080,"fps":25,"tracks":["audio","captions"]},
}
WORKSPACE_PRESETS = {
 "montage": {"panels":["media","timeline","preview","inspector"],"layout":"classic"},
 "couleur": {"panels":["preview","scopes","color","timeline"],"layout":"color"},
 "audio": {"panels":["timeline","mixer","meters"],"layout":"audio"},
 "minimal": {"panels":["preview","timeline"],"layout":"minimal"},
}
def _id(v,label):
    if not isinstance(v,str) or not _ID.match(v): raise ValueError(f"{label} invalide")
    return v
def validate_custom_project(name,width,height,fps):
    if not isinstance(name,str) or not name.strip() or len(name)>120: raise ValueError("name invalide")
    for v,lo,hi,l in [(width,16,7680,"width"),(height,16,4320,"height"),(fps,1,120,"fps")]:
        if isinstance(v,bool) or not isinstance(v,int) or not lo<=v<=hi: raise ValueError(f"{l} invalide")
    return {"name":name.strip(),"width":width,"height":height,"fps":fps,"aspect":round(width/height,4)}
def template_project(template_id,name):
    if template_id not in PROJECT_TEMPLATES: raise ValueError("template inconnu")
    t=PROJECT_TEMPLATES[template_id]
    return {**validate_custom_project(name,t["width"],t["height"],t["fps"]),
            "template_id":template_id,"tracks":list(t["tracks"])}
def plan_archive_or_delete(project_id,action,*,snapshot_id=None):
    _id(project_id,"project_id")
    if action not in ("archive","delete"): raise ValueError("action invalide")
    if action=="delete" and not snapshot_id: raise ValueError("delete exige snapshot_id préalable")
    if snapshot_id: _id(snapshot_id,"snapshot_id")
    return {"project_id":project_id,"action":action,"requires_approval":True,
            "reversible":action=="archive","snapshot_id":snapshot_id,
            "steps":["snapshot","archive_bundle"] if action=="archive" else ["verify_snapshot","soft_delete","purge_after_retention"]}
def validate_import_manifest(manifest):
    if not isinstance(manifest,dict) or manifest.get("format")!="yourcut.project": raise ValueError("format import invalide")
    if manifest.get("schema_version") not in (1,2): raise ValueError("schema_version non supportée")
    assets=manifest.get("asset_ids",[])
    if not isinstance(assets,list) or len(assets)>10000: raise ValueError("asset_ids invalide")
    for a in assets: _id(a,"asset_id")
    return {"ok":True,"asset_count":len(assets),"requires_quarantine":True,"requires_approval":True}
def plan_export(project_id,*,include_assets=True):
    _id(project_id,"project_id")
    return {"project_id":project_id,"format":"yourcut.project","include_assets":bool(include_assets),
            "requires_approval":True,"output":"asset_id","steps":["snapshot","manifest","hash_verify"]}
def open_projects(project_ids,*,max_open=8):
    if not isinstance(project_ids,list) or not project_ids: raise ValueError("project_ids vide")
    ids=[_id(p,"project_id") for p in project_ids]
    if len(set(ids))!=len(ids): raise ValueError("doublons")
    if len(ids)>max_open: raise ValueError("trop de projets ouverts")
    return {"open":ids,"active":ids[0],"count":len(ids)}
def plan_windows(project_ids,*,max_windows=4):
    s=open_projects(project_ids,max_open=max_windows)
    return {"windows":[{"window_index":i,"project_id":p} for i,p in enumerate(s["open"])],
            "note":"une fenêtre par projet; rendu UI à câbler"}
def resolve_workspace(preset="montage",*,panels=None,theme="royal_glass_dark"):
    if preset not in WORKSPACE_PRESETS: raise ValueError("preset inconnu")
    base=WORKSPACE_PRESETS[preset]; chosen=list(panels) if panels else list(base["panels"])
    allowed={"media","timeline","preview","inspector","scopes","color","mixer","meters","captions","export"}
    if not chosen or any(p not in allowed for p in chosen) or len(set(chosen))!=len(chosen):
        raise ValueError("panels invalides")
    if theme not in ("royal_glass_dark","royal_glass_light"): raise ValueError("theme invalide")
    return {"preset":preset,"panels":chosen,"layout":base["layout"],"theme":theme,"customized":bool(panels)}
