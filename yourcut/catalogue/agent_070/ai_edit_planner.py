"""Agent 070 - planification IA pure (stdlib) : scripts, scenarios,
storyboards et plans de montage (prompt/script/transcription), plus
validation de jobs doublage/lip-sync. Aucune execution, aucun shell,
aucun chemin : asset_id uniquement, plans en pending_approval."""
from __future__ import annotations
import re
_ASSET=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_LANG=re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")
def _asset(a):
    if not isinstance(a,str) or not _ASSET.match(a) or ".." in a: raise ValueError("invalid asset_id")
    return a
def _text(t,lo=1,hi=20000):
    if not isinstance(t,str) or not lo<=len(t.strip())<=hi: raise ValueError("invalid text")
    return t.strip()
def _num(v,lo,hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not lo<=v<=hi: raise ValueError("invalid number")
    return float(v)

def script_outline(topic, duration_s=60, tone="neutre", language="fr"):
    _text(topic,3,500); _num(duration_s,5,3600)
    if not _LANG.match(language): raise ValueError("invalid language")
    beats=[("accroche",0.10),("contexte",0.20),("developpement",0.45),("climax",0.15),("conclusion",0.10)]
    t=0.0; out=[]
    for name,frac in beats:
        d=round(duration_s*frac,3); out.append({"beat":name,"start_s":round(t,3),"duration_s":d,
            "prompt":f"{name} sur {topic.strip()} (ton {tone}, {language})"}); t+=d
    return {"kind":"script_outline","topic":topic.strip(),"language":language,"beats":out,"status":"pending_approval"}

def scenario_structure(title, acts):
    _text(title,1,200)
    if not isinstance(acts,list) or not 1<=len(acts)<=12: raise ValueError("acts 1..12")
    out=[]
    for i,a in enumerate(acts):
        if not isinstance(a,dict): raise ValueError("act dict")
        out.append({"act":i+1,"title":_text(a.get("title",""),1,200),
                    "objective":_text(a.get("objective",""),1,1000),
                    "duration_s":_num(a.get("duration_s",30),1,3600)})
    return {"kind":"scenario","title":title.strip(),"acts":out,
            "total_duration_s":sum(a["duration_s"] for a in out),"status":"pending_approval"}

def storyboard_from_scenes(scenes):
    if not isinstance(scenes,list) or not 1<=len(scenes)<=200: raise ValueError("scenes 1..200")
    panels=[]; t=0.0
    for i,s in enumerate(scenes):
        if not isinstance(s,dict): raise ValueError("scene dict")
        d=_num(s.get("duration_s",3),0.1,600)
        panels.append({"panel":i+1,"start_s":round(t,3),"duration_s":d,
            "description":_text(s.get("description",""),1,1000),
            "shot":s.get("shot","plan_moyen"),"camera":s.get("camera","fixe"),
            "asset_id":_asset(s["asset_id"]) if s.get("asset_id") else None,
            "image_prompt":f"{s.get('shot','plan_moyen')}, {s['description'].strip()}, camera {s.get('camera','fixe')}"})
        t+=d
    return {"kind":"storyboard","panels":panels,"total_duration_s":round(t,3),"status":"pending_approval"}

_STYLES={"rapide":{"clip_s":2.0,"transition":"cut"},"calme":{"clip_s":5.0,"transition":"fondu"},
         "dynamique":{"clip_s":1.5,"transition":"cut"},"documentaire":{"clip_s":6.0,"transition":"fondu"}}
def plan_from_prompt(prompt, asset_ids, style="rapide", target_duration_s=60):
    _text(prompt,3,2000); _num(target_duration_s,5,3600)
    if style not in _STYLES: raise ValueError("unknown style")
    if not isinstance(asset_ids,list) or not asset_ids: raise ValueError("asset_ids required")
    ids=[_asset(a) for a in asset_ids]; cfg=_STYLES[style]
    n=max(1,int(target_duration_s//cfg["clip_s"])); ops=[]; t=0.0
    for i in range(n):
        ops.append({"op":"clip.add","asset_id":ids[i%len(ids)],"start_s":round(t,3),
                    "duration_s":cfg["clip_s"],"transition":cfg["transition"]}); t+=cfg["clip_s"]
    return {"kind":"edit_plan","source":"prompt","prompt":prompt.strip(),"style":style,
            "operations":ops,"status":"pending_approval"}

_LINE=re.compile(r"^(?:\[(?P<t>\d+(?:\.\d+)?)\]\s*)?(?:(?P<sp>[A-Za-z0-9 _-]{1,40}):\s*)?(?P<txt>.+)$")
def plan_from_script(script, asset_ids=None, seconds_per_line=3.0):
    _text(script,1,50000); _num(seconds_per_line,0.5,60)
    ids=[_asset(a) for a in (asset_ids or [])]; ops=[]; t=0.0
    for raw in script.splitlines():
        raw=raw.strip()
        if not raw: continue
        m=_LINE.match(raw); start=float(m.group("t")) if m.group("t") else t
        ops.append({"op":"clip.add","asset_id":ids[len(ops)%len(ids)] if ids else None,
                    "start_s":round(start,3),"duration_s":seconds_per_line,
                    "speaker":(m.group("sp") or "").strip() or None,"text":m.group("txt").strip()})
        t=start+seconds_per_line
    if not ops: raise ValueError("empty script")
    return {"kind":"edit_plan","source":"script","operations":ops,"status":"pending_approval"}

def plan_from_transcript(words, delete_ranges):
    """words: [{word,start_s,end_s}] ; delete_ranges: [[start_s,end_s],...]
    Retourne segments a garder (ripple) - montage par le texte."""
    if not isinstance(words,list) or not words or len(words)>20000: raise ValueError("words")
    ws=[]
    for w in words:
        s=_num(w["start_s"],0,86400); e=_num(w["end_s"],0,86400)
        if e<=s: raise ValueError("word timing")
        ws.append({"word":_text(w["word"],1,100),"start_s":s,"end_s":e})
    cuts=sorted((_num(a,0,86400),_num(b,0,86400)) for a,b in delete_ranges)
    for a,b in cuts:
        if b<=a: raise ValueError("delete range")
    kept=[w for w in ws if not any(w["start_s"]<b and w["end_s"]>a for a,b in cuts)]
    segs=[]
    for w in kept:
        if segs and abs(w["start_s"]-segs[-1]["end_s"])<0.5:
            segs[-1]["end_s"]=w["end_s"]; segs[-1]["text"]+=" "+w["word"]
        else: segs.append({"start_s":w["start_s"],"end_s":w["end_s"],"text":w["word"]})
    offset=0.0
    for s in segs:
        s["new_start_s"]=round(s["start_s"]-offset,3)
        # offset = duree supprimee avant ce segment (approximee par ecarts)
    removed=sum(b-a for a,b in cuts)
    return {"kind":"edit_plan","source":"transcript","keep_segments":segs,
            "removed_s":round(removed,3),"kept_words":len(kept),"status":"pending_approval"}

def dubbing_job(asset_id, source_language, target_language, voice_asset_id, consent):
    if consent is not True: raise ValueError("consent required")
    for l in (source_language,target_language):
        if not _LANG.match(l or ""): raise ValueError("invalid language")
    if source_language==target_language: raise ValueError("languages differ")
    return {"kind":"dubbing_job","asset_id":_asset(asset_id),"voice_asset_id":_asset(voice_asset_id),
            "source_language":source_language,"target_language":target_language,
            "engine":"separate_process_transcribe_translate_tts","status":"pending_approval"}

def lipsync_job(video_asset_id, audio_asset_id, consent):
    if consent is not True: raise ValueError("consent required")
    return {"kind":"lipsync_job","video_asset_id":_asset(video_asset_id),
            "audio_asset_id":_asset(audio_asset_id),
            "engine":"gpu_model_separate_process","status":"pending_approval"}
