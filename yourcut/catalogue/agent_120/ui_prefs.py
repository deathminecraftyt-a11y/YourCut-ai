"""Agent 120 — logique pure interface (ids 1048-1056), stdlib, sans E/S ni shell.
References opaques uniquement (layout_id/profile_id), aucun secret/chemin."""
from __future__ import annotations
import hashlib, json, re
_ID=re.compile(r"^[a-z][a-z0-9_]{2,63}$")
PANELS={"timeline","preview","inspector","media","audio","effects","export"}
LOCALES={"fr","en","nl","de","es"}
NOTIF={"export_done","render_failed","collab_invite","update_available"}
class UiError(ValueError):
    def __init__(self,code,msg): super().__init__(msg); self.code=code
def _id(v,label):
    if not isinstance(v,str) or not _ID.match(v): raise UiError("invalid_id",label)
    return v
def validate_layout(layout):
    if not isinstance(layout,dict): raise UiError("invalid_layout","dict requis")
    _id(layout.get("layout_id"),"layout_id")
    panels=layout.get("panels")
    if not isinstance(panels,list) or not panels: raise UiError("invalid_layout","panels")
    seen=set()
    for p in panels:
        if not isinstance(p,dict) or p.get("panel") not in PANELS: raise UiError("invalid_panel",str(p)[:40])
        if p["panel"] in seen: raise UiError("duplicate_panel",p["panel"])
        seen.add(p["panel"])
        for k in ("x","y","w","h"):
            if not isinstance(p.get(k),(int,float)) or isinstance(p.get(k),bool): raise UiError("invalid_geometry",k)
        if p["w"]<=0 or p["h"]<=0 or p["x"]<0 or p["y"]<0: raise UiError("invalid_geometry","bornes")
        if not isinstance(p.get("screen",0),int) or p.get("screen",0)<0: raise UiError("invalid_screen","screen")
    return {"layout_id":layout["layout_id"],"panels":[dict(p) for p in panels]}
def serialize_layout(layout):
    v=validate_layout(layout); raw=json.dumps(v,sort_keys=True,separators=(",",":"))
    return {"layout_id":v["layout_id"],"payload":raw,"sha256":hashlib.sha256(raw.encode()).hexdigest(),"version":1}
def restore_layout(blob,screens=1):
    if not isinstance(blob,dict) or blob.get("version")!=1: raise UiError("invalid_blob","version")
    raw=blob.get("payload","")
    if hashlib.sha256(raw.encode()).hexdigest()!=blob.get("sha256"): raise UiError("hash_mismatch","integrite")
    v=validate_layout(json.loads(raw))
    # Repli multi-ecrans: panneau hors ecrans disponibles -> ecran 0 (jamais perdu)
    for p in v["panels"]:
        if p.get("screen",0)>=max(1,screens): p["screen"]=0
    return v
def touch_target_audit(targets,min_px=48):
    bad=[]
    for t in targets:
        if t.get("w",0)<min_px or t.get("h",0)<min_px: bad.append(t.get("id","?"))
    return {"ok":not bad,"min_px":min_px,"too_small":bad}
def focus_order(elements):
    els=[e for e in elements if e.get("focusable",True) and not e.get("disabled",False)]
    return [e["id"] for e in sorted(els,key=lambda e:(e.get("tabindex",0)<=0,e.get("tabindex",0),e.get("y",0),e.get("x",0)))]
def hidpi_scale(css_w,css_h,dpr):
    if dpr<=0 or dpr>4: raise UiError("invalid_dpr","dpr")
    return {"css":[css_w,css_h],"device":[round(css_w*dpr),round(css_h*dpr)],"dpr":dpr}
def locale_fallback(requested,available=LOCALES):
    if not requested: return "fr"
    r=requested.lower().replace("_","-")
    if r in available: return r
    base=r.split("-")[0]
    return base if base in available else "fr"
def validate_notifications(prefs):
    if not isinstance(prefs,dict): raise UiError("invalid_prefs","dict")
    out={}
    for k,v in prefs.items():
        if k not in NOTIF or not isinstance(v,bool): raise UiError("invalid_prefs",k)
        out[k]=v
    return {k:out.get(k,True) for k in sorted(NOTIF)}
def secure_connection_policy(url,has_pkce,token_storage):
    ok=url.startswith("https://") and has_pkce and token_storage=="system_vault"
    return {"ok":ok,"https":url.startswith("https://"),"pkce":bool(has_pkce),"vault":token_storage=="system_vault"}
