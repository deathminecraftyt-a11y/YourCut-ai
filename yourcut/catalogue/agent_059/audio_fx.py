"""Pure-logic planning/validation for audio FX (ids 511-519).

No file I/O, no shell, no paths: callers pass asset_id only. This module
validates typed parameters and computes deterministic plans (delay samples,
echo taps, pitch ratio, pitch-correction cents) that a separate SoundCraft
engine process would execute after approval. It does NOT render audio.
"""
import math, re
__all__=["validate_asset_id","plan_reverb","plan_delay","plan_echo","plan_modulation","plan_distortion","pitch_ratio","plan_pitch_correction","EFFECTS"]
_ASSET=re.compile(r"^[A-Za-z0-9_-]{1,64}$")
def validate_asset_id(asset_id):
    if not isinstance(asset_id,str) or not _ASSET.match(asset_id):
        raise ValueError("asset_id invalide: identifiant opaque attendu, aucun chemin")
    return asset_id
def _num(name,v,lo,hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError(f"{name} hors limites [{lo},{hi}]: {v!r}")
    return float(v)
def plan_reverb(asset_id,preset="room",mix_percent=25.0,decay_s=1.2,predelay_ms=10.0):
    validate_asset_id(asset_id)
    if preset not in ("room","plate"): raise ValueError("preset room|plate")
    return {"asset_id":asset_id,"plugin":f"{preset}_reverb","mix_percent":_num("mix",mix_percent,0,100),
            "decay_s":_num("decay_s",decay_s,0.1,10),"predelay_ms":_num("predelay_ms",predelay_ms,0,200),
            "tail_samples_48k":int(_num("decay_s",decay_s,0.1,10)*48000)}
def plan_delay(asset_id,time_ms=250.0,feedback_percent=30.0,mix_percent=25.0,sample_rate=48000):
    validate_asset_id(asset_id); t=_num("time_ms",time_ms,1,2000)
    return {"asset_id":asset_id,"plugin":"mod_delay","time_ms":t,"delay_samples":round(t/1000*_num("sample_rate",sample_rate,8000,192000)),
            "feedback_percent":_num("feedback",feedback_percent,0,95),"mix_percent":_num("mix",mix_percent,0,100)}
def plan_echo(asset_id,time_ms=375.0,feedback_percent=40.0,mix_percent=30.0,repeats=4):
    """Echo = distinct preset over mod_delay (no dedicated echo plugin found)."""
    p=plan_delay(asset_id,time_ms,feedback_percent,mix_percent)
    if isinstance(repeats,bool) or not isinstance(repeats,int) or not 1<=repeats<=16: raise ValueError("repeats 1..16")
    g=p["feedback_percent"]/100; p.update(plugin="mod_delay",preset="echo",
        taps=[{"index":i+1,"at_ms":round(p["time_ms"]*(i+1),3),"gain":round(g**i,6)} for i in range(repeats)])
    return p
def plan_modulation(asset_id,kind,rate_hz=0.5,depth_percent=50.0,mix_percent=50.0):
    validate_asset_id(asset_id)
    if kind not in ("chorus","flanger","phaser"): raise ValueError("kind chorus|flanger|phaser")
    return {"asset_id":asset_id,"plugin":kind,"rate_hz":_num("rate_hz",rate_hz,0.01,20),
            "depth_percent":_num("depth",depth_percent,0,100),"mix_percent":_num("mix",mix_percent,0,100)}
def plan_distortion(asset_id,drive_db=12.0,mix_percent=100.0,output_db=0.0):
    validate_asset_id(asset_id)
    return {"asset_id":asset_id,"plugin":"saturator","drive_db":_num("drive_db",drive_db,0,36),
            "mix_percent":_num("mix",mix_percent,0,100),"output_db":_num("output_db",output_db,-24,12)}
def pitch_ratio(semitones):
    return 2**(_num("semitones",semitones,-24,24)/12)
def plan_pitch_correction(asset_id,detected_hz,target_hz=None,strength_percent=80.0):
    """Cents/semitone shift to nearest equal-tempered note (A4=440) or target."""
    validate_asset_id(asset_id); f=_num("detected_hz",detected_hz,20,20000)
    if target_hz is None:
        midi=round(69+12*math.log2(f/440.0)); target=440.0*2**((midi-69)/12)
    else:
        target=_num("target_hz",target_hz,20,20000); midi=None
    cents=1200*math.log2(target/f); s=_num("strength",strength_percent,0,100)/100
    return {"asset_id":asset_id,"detected_hz":f,"target_hz":round(target,4),"nearest_midi":midi,
            "correction_cents":round(cents*s,3),"correction_semitones":round(cents*s/100,6),
            "plugin":"pitch_shifter","note":"plan seulement: detection+rendu par segment a creer (parite P4)"}
EFFECTS={511:"reverb",512:"delay",513:"echo",514:"chorus",515:"flanger",516:"phaser",517:"distortion",518:"pitch_shift",519:"pitch_correction"}
