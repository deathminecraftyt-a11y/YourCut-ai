"""Registre bibliotheques graphiques + templates + packs (agent 83, stdlib).

Securite (skill vibe-coding-security-audit) : asset_id seulement, aucun chemin
libre, aucune URL externe, aucun secret, licence obligatoire, hash SHA-256 des
packs, rejet de traversee. Design (design-premium) : metadonnees d'apercu
(contraste/reduced-motion) exigees pour les scenes/templates.
"""
import hashlib, json, re
KINDS={"font","model3d","character","animated_scene","template"}
_ID=re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_BAD=re.compile(r"(https?://|api[_-]?key|secret|token|password|\.\./|/home/|^[a-zA-Z]:\\)",re.I)
class LibraryError(ValueError): pass
def _check_text(v,field):
    if not isinstance(v,str) or not v.strip() or len(v)>500: raise LibraryError(field)
    if _BAD.search(v): raise LibraryError(field+":contenu_interdit")
    return v.strip()
class GraphicLibrary:
    def __init__(self): self._items={}
    def register(self,kind,item_id,name,asset_id,licence,preview=None):
        if kind not in KINDS: raise LibraryError("kind")
        if not _ID.match(item_id or ""): raise LibraryError("item_id")
        if not re.match(r"^asset_[A-Za-z0-9_-]{3,63}$",asset_id or ""): raise LibraryError("asset_id")
        _check_text(name,"name"); _check_text(licence,"licence")
        if kind in ("animated_scene","template"):
            p=preview or {}
            if not isinstance(p.get("contrast_ratio"),(int,float)) or p["contrast_ratio"]<4.5: raise LibraryError("preview.contrast_ratio>=4.5")
            if p.get("reduced_motion") is not True: raise LibraryError("preview.reduced_motion")
        if item_id in self._items: raise LibraryError("duplicate")
        rec={"kind":kind,"id":item_id,"name":name.strip(),"asset_id":asset_id,"licence":licence.strip(),"version":1,"preview":preview or {}}
        self._items[item_id]=rec; return dict(rec)
    def list(self,kind=None):
        return [dict(r) for r in sorted(self._items.values(),key=lambda r:r["id"]) if kind is None or r["kind"]==kind]
    def create_template(self,item_id,name,asset_id,licence,preview):
        return self.register("template",item_id,name,asset_id,licence,preview)
    def edit_template(self,item_id,name=None,preview=None):
        r=self._items.get(item_id)
        if not r or r["kind"]!="template": raise LibraryError("template_introuvable")
        if name is not None: r["name"]=_check_text(name,"name")
        if preview is not None:
            if preview.get("contrast_ratio",0)<4.5 or preview.get("reduced_motion") is not True: raise LibraryError("preview")
            r["preview"]=preview
        r["version"]+=1; return dict(r)
    def export_pack(self,pack_id,item_ids):
        if not _ID.match(pack_id or ""): raise LibraryError("pack_id")
        items=[]
        for i in item_ids:
            if i not in self._items: raise LibraryError("item_introuvable:"+str(i))
            items.append(dict(self._items[i]))
        body={"schema":"yourcut.graphic-pack","schema_version":1,"pack_id":pack_id,"items":items}
        body["sha256"]="sha256:"+hashlib.sha256(json.dumps({k:body[k] for k in ("schema","schema_version","pack_id","items")},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return body
    def import_pack(self,pack):
        if not isinstance(pack,dict) or pack.get("schema")!="yourcut.graphic-pack": raise LibraryError("schema")
        expect="sha256:"+hashlib.sha256(json.dumps({k:pack.get(k) for k in ("schema","schema_version","pack_id","items")},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if pack.get("sha256")!=expect: raise LibraryError("sha256")
        added=[]
        for it in pack.get("items",[]):
            if it["id"] in self._items: continue
            added.append(self.register(it["kind"],it["id"],it["name"],it["asset_id"],it["licence"],it.get("preview")))
        return added
