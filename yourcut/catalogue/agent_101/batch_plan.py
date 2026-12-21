"""Agent 101 - logique pure export/QA (stdlib, aucun shell, asset_id seulement).

Planification multi-ratios / multi-langues / multi-versions, comparaison
export vs timeline, classification d'erreurs d'encodage. Aucun rendu ici :
le moteur FFmpeg separe execute les jobs approuves.
"""
from __future__ import annotations
import re
RATIOS={"16:9":(1920,1080),"9:16":(1080,1920),"1:1":(1080,1080),"4:5":(1080,1350),"21:9":(2560,1080)}
LANG_RE=re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
ASSET_RE=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
def plan_multi_export(project_id, ratios, languages, versions, watermark_asset_id=None):
    if not ASSET_RE.match(project_id or ""): raise ValueError("project_id invalide")
    if watermark_asset_id is not None and not ASSET_RE.match(watermark_asset_id):
        raise ValueError("watermark_asset_id invalide (asset_id seulement, jamais un chemin)")
    ratios=list(dict.fromkeys(ratios)); languages=list(dict.fromkeys(languages)); versions=list(dict.fromkeys(versions))
    if not ratios or any(r not in RATIOS for r in ratios): raise ValueError(f"ratios supportes: {sorted(RATIOS)}")
    if not languages or any(not LANG_RE.match(l) for l in languages): raise ValueError("langues BCP47 simples requises (fr, en, fr-BE)")
    if not versions or any(not isinstance(v,int) or v<1 for v in versions): raise ValueError("versions entieres >=1")
    jobs=[]
    for v in sorted(versions):
        for r in ratios:
            for lang in languages:
                w,h=RATIOS[r]
                jobs.append({"job_id":f"{project_id}-v{v}-{r.replace(':','x')}-{lang}",
                    "project_id":project_id,"version":v,"ratio":r,"width":w,"height":h,"language":lang,
                    "watermark_asset_id":watermark_asset_id,"watermark_imposed":False,
                    "engine":"ffmpeg-separe","approval_required":True,"qa_required":True})
    return {"project_id":project_id,"job_count":len(jobs),"jobs":jobs,
            "note":"filigrane jamais impose; watermark_asset_id = choix explicite de l'utilisateur"}
def compare_export_to_timeline(expected, probe, duration_tol_s=0.5):
    """expected/probe: dicts duration_s,width,height,fps,audio_tracks,subtitle_languages."""
    diffs=[]
    if abs(float(expected["duration_s"])-float(probe["duration_s"]))>duration_tol_s:
        diffs.append({"field":"duration_s","expected":expected["duration_s"],"actual":probe["duration_s"],"severity":"fail"})
    for f in ("width","height","audio_tracks"):
        if f in expected and expected[f]!=probe.get(f):
            diffs.append({"field":f,"expected":expected[f],"actual":probe.get(f),"severity":"fail"})
    if "fps" in expected and abs(float(expected["fps"])-float(probe.get("fps",0)))>0.01:
        diffs.append({"field":"fps","expected":expected["fps"],"actual":probe.get("fps"),"severity":"warn"})
    missing=sorted(set(expected.get("subtitle_languages",[]))-set(probe.get("subtitle_languages",[])))
    if missing: diffs.append({"field":"subtitle_languages","expected":missing,"actual":probe.get("subtitle_languages",[]),"severity":"fail"})
    return {"match":not any(d["severity"]=="fail" for d in diffs),"diffs":diffs}
_PATTERNS=[("decode_error",r"error while decoding|invalid data|corrupt"),("missing_stream",r"stream map .* matches no streams|no such"),
 ("encoder_unavailable",r"unknown encoder|encoder .* not found"),("disk_full",r"no space left"),("permission",r"permission denied")]
def classify_encoding_errors(stderr_text):
    out=[]
    for line in (stderr_text or "").splitlines():
        low=line.lower()
        for kind,pat in _PATTERNS:
            if re.search(pat,low): out.append({"kind":kind,"line":line.strip()[:300]}); break
    return {"error_count":len(out),"errors":out,"ok":not out}
