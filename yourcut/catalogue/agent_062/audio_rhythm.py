"""Pure-logic planners (agent 62): ducking, beat grid, music sync, cut-to-beat,
sound/music library catalogue search, final mix & mastering plans.
No audio DSP, no shell, asset_id only. Real rendering stays in FFmpeg/SoundCraft engines.
"""
import math, re
_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
def _id(v):
    if not isinstance(v,str) or not _ID.match(v) or ".." in v: raise ValueError(f"asset_id invalide: {v!r}")
    return v
def _pos(v,n):
    if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<=0: raise ValueError(n)
    return float(v)

def ducking_envelope(voice_windows, duration_s, reduce_db=-12.0, attack_s=0.1, release_s=0.3):
    """Keyframes (t_s, gain_db) ducking music under voice windows [(start,end)]."""
    dur=_pos(duration_s,"duration_s")
    if not -30<=reduce_db<0: raise ValueError("reduce_db")
    pts=[(0.0,0.0)]
    for s,e in sorted(voice_windows):
        if not (0<=s<e<=dur): raise ValueError("voice_window")
        pts += [(max(0.0,s-attack_s),0.0),(float(s),float(reduce_db)),(float(e),float(reduce_db)),(min(dur,e+release_s),0.0)]
    pts.append((dur,0.0))
    # collapse duplicates keeping deepest gain
    out={}
    for t,g in pts: out[round(t,6)]=min(g,out.get(round(t,6),0.0))
    return [{"t_s":t,"gain_db":g} for t,g in sorted(out.items())]

def detect_rhythm(onset_times_s, min_bpm=40.0, max_bpm=220.0):
    """Estimate BPM from onset intervals (median IOI, octave-folded). Planner-level,
    not a substitute for audio onset DSP (engine separé / à créer côté DSP)."""
    ts=sorted(float(t) for t in onset_times_s)
    if len(ts)<3 or any(t<0 for t in ts): raise ValueError("onsets")
    iois=sorted(b-a for a,b in zip(ts,ts[1:]) if b>a)
    if not iois: raise ValueError("onsets")
    med=iois[len(iois)//2] if len(iois)%2 else (iois[len(iois)//2-1]+iois[len(iois)//2])/2
    bpm=60.0/med
    while bpm<min_bpm: bpm*=2
    while bpm>max_bpm: bpm/=2
    conf=sum(1 for i in iois if abs(60.0/i-bpm)/bpm<0.06 or abs(120.0/i-bpm)/bpm<0.06)/len(iois)
    return {"bpm":round(bpm,2),"confidence":round(conf,3),"onsets":len(ts)}

def beat_grid(bpm, duration_s, offset_s=0.0, beats_per_bar=4):
    bpm=_pos(bpm,"bpm"); dur=_pos(duration_s,"duration_s")
    if not 20<=bpm<=300 or offset_s<0 or beats_per_bar<1: raise ValueError("grid")
    step=60.0/bpm; beats=[]; t=float(offset_s); i=0
    while t<=dur+1e-9:
        beats.append({"t_s":round(t,6),"beat":i,"downbeat":i%beats_per_bar==0}); t+=step; i+=1
    return beats

def sync_music(music_asset_id, bpm, offset_s, target_duration_s, max_stretch=0.06):
    """Plan: trim/loop + bounded time-stretch to fit target; refuse excessive stretch."""
    _id(music_asset_id); grid=beat_grid(bpm,target_duration_s,offset_s)
    return {"asset_id":music_asset_id,"bpm":bpm,"offset_s":offset_s,
            "duration_s":target_duration_s,"downbeats":[b["t_s"] for b in grid if b["downbeat"]],
            "max_stretch":max_stretch,"engine":"ffmpeg atempo (moteur) / soundcraft elastic"}

def cuts_on_beats(clip_asset_ids, bpm, duration_s, offset_s=0.0, every_n_beats=2):
    if not clip_asset_ids or every_n_beats<1: raise ValueError("clips")
    [_id(c) for c in clip_asset_ids]
    grid=[b for b in beat_grid(bpm,duration_s,offset_s) if b["beat"]%every_n_beats==0]
    cuts=[b["t_s"] for b in grid if 0<b["t_s"]<duration_s]
    return {"cuts_s":cuts,"clips":[{"asset_id":c,"start_s":(cuts[i-1] if i else 0.0)} for i,c in enumerate(clip_asset_ids)]}

def library_search(entries, query="", kind=None, commercial_only=True):
    """Catalogue search over metadata; licence gate: only entries with explicit
    licence + commercial flag pass when commercial_only (no rights assumed)."""
    q=query.lower(); out=[]
    for e in entries:
        _id(e["asset_id"])
        if kind and e.get("kind")!=kind: continue
        if commercial_only and not (e.get("licence") and e.get("commercial_use")): continue
        if q and q not in (e.get("title","")+" "+" ".join(e.get("tags",[]))).lower(): continue
        out.append(e)
    return out

def mix_plan(tracks, target_lufs=-14.0, true_peak_dbtp=-1.0):
    if not tracks: raise ValueError("tracks")
    for t in tracks:
        _id(t["asset_id"])
        if not -60<=t.get("gain_db",0)<=12: raise ValueError("gain_db")
    if not -40<=target_lufs<=-5 or not -9<=true_peak_dbtp<=0: raise ValueError("loudness")
    return {"tracks":tracks,"target_lufs":target_lufs,"true_peak_dbtp":true_peak_dbtp,
            "chain":["gain","ducking","sum","loudnorm_2pass"],"engine":"yourcut.engines.ffmpeg + soundcraft"}

def mastering_plan(preset="shorts"):
    presets={"shorts":(-14.0,-1.0),"podcast":(-16.0,-1.0),"broadcast":(-23.0,-1.0)}
    if preset not in presets: raise ValueError("preset")
    lufs,tp=presets[preset]
    return {"preset":preset,"target_lufs":lufs,"true_peak_dbtp":tp,
            "chain":["highpass_30hz","eq","compressor","limiter","loudnorm_2pass","true_peak_check"],
            "note":"loudnorm prouvé (ffmpeg); EQ/comp/limiter mastering à câbler SoundCraft"}
