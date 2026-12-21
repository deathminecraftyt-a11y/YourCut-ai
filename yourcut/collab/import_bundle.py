"""Import projet partagé sandboxé: zip borné, quarantaine, rapport."""
import hashlib, json, zipfile
from pathlib import Path, PurePosixPath
MAX_FILES=2000; MAX_TOTAL=512*1024*1024; MAX_RATIO=100
class CollabError(Exception): code="collab_error"
def import_shared_bundle(zip_path, quarantine_dir):
    zp=Path(zip_path); q=Path(quarantine_dir); q.mkdir(parents=True,exist_ok=True)
    try: z=zipfile.ZipFile(zp)
    except Exception: raise CollabError("archive illisible") from None
    infos=z.infolist()
    if len(infos)>MAX_FILES: raise CollabError("trop de fichiers")
    total=sum(i.file_size for i in infos); comp=sum(i.compress_size for i in infos)
    if total>MAX_TOTAL: raise CollabError("archive trop grande")
    if comp and total/comp>MAX_RATIO: raise CollabError("ratio compression suspect (bombe)")
    files=[]
    for i in infos:
        name=i.filename.replace("\\","/")
        parts=PurePosixPath(name).parts
        if name.startswith("/") or ".." in parts or ":" in parts[0]:
            raise CollabError("chemin hostile dans archive")
        if i.is_dir(): continue
        if (i.external_attr>>16)&0o170000==0o120000: raise CollabError("lien symbolique refusé")
        data=z.read(i)
        dest=q.joinpath(*parts); dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.resolve().is_relative_to(q.resolve()): raise CollabError("évasion quarantaine")
        dest.write_bytes(data)
        files.append({"path":name,"size":len(data),"sha256":hashlib.sha256(data).hexdigest()})
    report={"schema":"yourcut.collab.import/1","files":files,"total_bytes":total,
            "bundle_sha256":hashlib.sha256(zp.read_bytes()).hexdigest(),
            "quarantine":True,"unverified":["Contenu média non décodé","Projet non ouvert"]}
    (q/"import-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report
