"""Logique pure stdlib agent 071 - aucune IO, aucun shell, asset_id seulement cote outil.
Les detecteurs media reels (ffmpeg silencedetect, PySceneDetect, visages) restent
des moteurs separes; ici on classe/score des mesures deja extraites."""
from __future__ import annotations
import re
FILLERS={"euh","heu","hum","ben","bah","alors","donc","voila","enfin","genre","quoi"}
def _seg(a,b,kind,**kw):
    d={"start_s":round(a,3),"end_s":round(b,3),"duration_s":round(b-a,3),"kind":kind};d.update(kw);return d
def detect_silences(levels_db, step_s=0.1, threshold_db=-50.0, min_silence_s=0.8):
    """levels_db: niveaux par fenetre step_s. Retourne segments silencieux."""
    if step_s<=0: raise ValueError("step_s>0")
    out=[];start=None
    for i,v in enumerate(levels_db):
        if v<=threshold_db and start is None: start=i
        if (v>threshold_db or i==len(levels_db)-1) and start is not None:
            end=i if v>threshold_db else i+1
            if (end-start)*step_s>=min_silence_s-1e-9: out.append(_seg(start*step_s,end*step_s,"silence"))
            start=None
    return out
def propose_silence_removal(silences,duration_s,margin_s=0.12,min_cut_s=0.3):
    """Propositions pending_approval + keep_segments; n applique rien."""
    props=[];cursor=0.0;keep=[]
    for s in sorted(silences,key=lambda x:x["start_s"]):
        a=max(0.0,s["start_s"]+(0 if s["start_s"]==0 else margin_s))
        b=min(duration_s,s["end_s"]-(0 if s["end_s"]>=duration_s else margin_s))
        if b-a<min_cut_s: continue
        props.append(_seg(a,b,"remove_silence",proposal_id=f"cut_{len(props)+1:03d}",status="pending_approval",requires_approval=True,applied=False))
        if a>cursor: keep.append(_seg(cursor,a,"keep"))
        cursor=max(cursor,b)
    if cursor<duration_s: keep.append(_seg(cursor,duration_s,"keep"))
    return {"proposals":props,"keep_segments":keep,"removed_s":round(sum(p["duration_s"] for p in props),3)}
def detect_hesitations(words,pause_threshold_s=0.6):
    """words: [{text,start_s,end_s}] transcrits (moteur ASR separe). Fillers + pauses longues."""
    out=[]
    for i,w in enumerate(words):
        t=re.sub(r"[^a-zàâéèêîôûùç-]","",str(w["text"]).lower())
        if t in FILLERS: out.append(_seg(w["start_s"],w["end_s"],"hesitation_filler",text=w["text"]))
        if i and w["start_s"]-words[i-1]["end_s"]>=pause_threshold_s:
            out.append(_seg(words[i-1]["end_s"],w["start_s"],"hesitation_pause"))
    return sorted(out,key=lambda x:x["start_s"])
def detect_repetitions(words,min_words=3):
    """Sequences de mots repetees (prises refaites): retourne occurrences ulterieures."""
    toks=[re.sub(r"[^a-zàâéèêîôûùç0-9]","",str(w["text"]).lower()) for w in words]
    seen={};out=[]
    for i in range(len(toks)-min_words+1):
        key=tuple(toks[i:i+min_words])
        if not all(key): continue
        if key in seen and i>=seen[key]+min_words:
            out.append(_seg(words[i]["start_s"],words[i+min_words-1]["end_s"],"repetition",phrase=" ".join(key),first_index=seen[key]))
        else: seen.setdefault(key,i)
    # dedupe chevauchements meme debut
    uniq=[];starts=set()
    for r in out:
        if r["start_s"] not in starts: uniq.append(r);starts.add(r["start_s"])
    return uniq
def detect_scenes(frame_diffs,step_s=1/30,threshold=0.4,min_scene_len_s=0.5):
    """frame_diffs: scores 0..1 par frame (extraits par moteur separe)."""
    cuts=[0.0];last=0.0
    for i,v in enumerate(frame_diffs):
        t=(i+1)*step_s
        if v>=threshold and t-last>=min_scene_len_s: cuts.append(round(t,3));last=t
    dur=round((len(frame_diffs)+1)*step_s,3)
    return [_seg(cuts[i],cuts[i+1] if i+1<len(cuts) else dur,"scene",index=i) for i in range(len(cuts))]
def score_shots(shots):
    """shots: metadonnees mesurees {start_s,end_s,sharpness 0..1,motion 0..1,faces int,audio_db}
    Score transparent 0..1; ne detecte rien lui-meme."""
    out=[]
    for s in shots:
        dur=max(0.0,s["end_s"]-s["start_s"])
        score=0.4*min(1,max(0,s.get("sharpness",0)))+0.2*(1-abs(min(1,max(0,s.get("motion",0)))-0.4)/0.6)+0.2*min(1,s.get("faces",0)/2)+0.2*min(1,dur/4)
        out.append({**s,"score":round(score,4),"interesting":score>=0.55})
    return sorted(out,key=lambda x:-x["score"])
def select_best_shots(shots,max_shots=10,min_score=0.55):
    ranked=[s for s in score_shots(shots) if s["score"]>=min_score][:max_shots]
    return sorted(ranked,key=lambda x:x["start_s"])
def detect_interesting_moments(shots,threshold=0.55):
    return [_seg(s["start_s"],s["end_s"],"interesting_moment",score=s["score"]) for s in score_shots(shots) if s["score"]>=threshold]
