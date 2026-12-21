"""Agent 69 prototype: pure-stdlib generation helpers (not MCP-integrated).

Realised here: deterministic procedural music/SFX WAV synthesis and
typed planners for cutaways / voice translation. Image/animation/voice
generation themselves need external engines, weights or cloud (see spec.json).
No shell, no paths from the AI: outputs are bytes / plans keyed by asset_id.
"""
from __future__ import annotations
import io, math, random, re, struct, wave
from dataclasses import dataclass

_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
def _asset(v):
    if not isinstance(v,str) or not _ASSET.match(v): raise ValueError("invalid asset_id")
    return v

def _wav(samples, rate=22050):
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h",max(-32767,min(32767,int(s*32767)))) for s in samples))
    return buf.getvalue()

_STYLES={"calme":[261.63,329.63,392.0,493.88],"tension":[220.0,233.08,261.63,311.13],
         "joyeux":[261.63,329.63,392.0,523.25],"science":[293.66,369.99,440.0,554.37]}
def synthesize_music(style="calme", duration_s=4.0, tempo_bpm=90, seed=0):
    if style not in _STYLES: raise ValueError("unknown style")
    if not (0.5<=duration_s<=120): raise ValueError("duration_s out of range")
    if not (40<=tempo_bpm<=200): raise ValueError("tempo_bpm out of range")
    rate=22050; n=int(duration_s*rate); beat=60.0/tempo_bpm; rng=random.Random(seed)
    notes=_STYLES[style]; seq=[notes[rng.randrange(len(notes))] for _ in range(int(duration_s/beat)+1)]
    out=[]
    for i in range(n):
        t=i/rate; k=int(t/beat); f=seq[k]; lt=t-k*beat
        env=min(1.0,lt*20)*math.exp(-2.2*lt)
        out.append(0.35*env*(math.sin(2*math.pi*f*t)+0.4*math.sin(4*math.pi*f*t)
                             +0.25*math.sin(2*math.pi*(f/2)*t)))
    return _wav(out,rate)

def synthesize_sfx(kind="pop", duration_s=0.5, seed=0):
    if kind not in ("pop","boom","whoosh","tada","crickets"): raise ValueError("unknown sfx kind")
    if not (0.05<=duration_s<=10): raise ValueError("duration_s out of range")
    rate=22050; n=int(duration_s*rate); rng=random.Random(seed); out=[]; lp=0.0
    for i in range(n):
        t=i/rate; u=t/duration_s
        if kind=="pop": s=math.sin(2*math.pi*(600-400*u)*t)*math.exp(-18*t)
        elif kind=="boom": s=math.sin(2*math.pi*(90-50*u)*t)*math.exp(-4*t)
        elif kind=="whoosh":
            lp+=0.08*(rng.uniform(-1,1)-lp); s=lp*4*math.sin(math.pi*u)
        elif kind=="tada":
            f=[523.25,659.25,783.99][min(2,int(u*3))]; s=0.6*math.sin(2*math.pi*f*t)*math.exp(-1.5*t)
        else: s=0.4*math.sin(2*math.pi*4200*t)*(1 if (t*12)%1<0.4 else 0)*math.sin(math.pi*u)
        out.append(max(-0.89,min(0.89,0.7*s)))
    return _wav(out,rate)

@dataclass(frozen=True)
class CutawaySlot:
    start_s: float; end_s: float; reason: str; query: str

def cutaway_plan(segments, min_gap_s=2.0, max_slots=20):
    """segments: iterable of dicts {start_s,end_s,text?}. Propose insert
    slots inside long speech segments / gaps. Planner only: no footage
    is generated or fetched; each slot needs approval + a source asset."""
    segs=sorted(segments,key=lambda s:s["start_s"]); slots=[]
    for s in segs:
        a,b=float(s["start_s"]),float(s["end_s"])
        if b<=a: raise ValueError("segment end<=start")
        if b-a>=max(min_gap_s,6.0):
            slots.append(CutawaySlot(a+2.0,min(b-1.0,a+5.0),"long_segment",
                                     str(s.get("text",""))[:80]))
    for prev,nxt in zip(segs,segs[1:]):
        gap=float(nxt["start_s"])-float(prev["end_s"])
        if gap>=min_gap_s:
            slots.append(CutawaySlot(float(prev["end_s"]),float(nxt["start_s"]),"gap",""))
    return sorted(slots,key=lambda x:x.start_s)[:max_slots]

_LANG=re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
def voice_translation_plan(source_asset_id, source_lang, target_lang,
                           preserve_voice=False, consent_id=None):
    """Typed chain plan only (STT->MT->TTS/dub). Voice preservation is
    cloning: blocked without a consent_id (see engines/voice consent)."""
    _asset(source_asset_id)
    for l in (source_lang,target_lang):
        if not _LANG.match(l): raise ValueError("invalid language")
    if source_lang==target_lang: raise ValueError("same language")
    if preserve_voice and not consent_id: raise ValueError("consent_id required to preserve voice")
    if consent_id: _asset(consent_id)
    return {"source_asset_id":source_asset_id,"source_lang":source_lang,
            "target_lang":target_lang,"preserve_voice":preserve_voice,
            "consent_id":consent_id,"steps":["transcribe","translate","synthesize","align","mix"],
            "approval":"required","status":"planned_not_executed"}
