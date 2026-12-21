"""Agent 061 - pure stdlib logic: LUFS gain planning, peak/clipping
detection on decoded samples, and stem-separation job planning.
No shell, no paths, asset_id only. Actual rendering/separation is done
by typed engines (FFmpeg loudnorm / separate Demucs-like process)."""
import math, re
_ASSET=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
STEMS=("vocals","music","drums","bass","other","sfx")
def _asset(a):
    if not isinstance(a,str) or not _ASSET.match(a): raise ValueError("invalid asset_id")
    return a
def plan_lufs_normalization(asset_id, integrated_lufs, true_peak_dbtp, target_lufs=-14.0, ceiling_dbtp=-1.0):
    _asset(asset_id)
    for v,lo,hi,n in [(integrated_lufs,-70,-5,"integrated_lufs"),(target_lufs,-40,-5,"target_lufs"),(ceiling_dbtp,-9,0,"ceiling_dbtp")]:
        if not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi: raise ValueError(n)
    if true_peak_dbtp is not None and (not math.isfinite(true_peak_dbtp) or true_peak_dbtp>3): raise ValueError("true_peak_dbtp")
    gain=round(target_lufs-integrated_lufs,2)
    limited=False
    if true_peak_dbtp is not None and true_peak_dbtp+gain>ceiling_dbtp:
        gain=round(ceiling_dbtp-true_peak_dbtp,2); limited=True
    return {"asset_id":asset_id,"gain_db":gain,"limited_by_peak":limited,
            "predicted_lufs":round(integrated_lufs+gain,2),"engine":"ffmpeg_loudnorm_2pass_typed",
            "requires_approval":True}
def analyze_peaks(samples, clip_threshold=0.999):
    if not samples: raise ValueError("empty samples")
    peak=0.0; clipped=0; runs=0; in_run=False
    for s in samples:
        if not isinstance(s,(int,float)) or not math.isfinite(s) or abs(s)>1.5: raise ValueError("sample out of range")
        peak=max(peak,abs(s))
        if abs(s)>=clip_threshold:
            clipped+=1
            if not in_run: runs+=1; in_run=True
        else: in_run=False
    return {"peak_linear":round(peak,6),
            "peak_dbfs":round(20*math.log10(peak),2) if peak>0 else None,
            "clipped_samples":clipped,"clip_runs":runs,"clipping":clipped>0}
def plan_stem_separation(asset_id, stems):
    _asset(asset_id)
    if not stems or any(s not in STEMS for s in stems) or len(set(stems))!=len(stems):
        raise ValueError("invalid stems")
    return {"asset_id":asset_id,"stems":list(stems),"engine":"separate_process_stem_model",
            "outputs":[f"{asset_id}__{s}" for s in stems],"requires_approval":True,
            "note":"model licence/weights verified before first run; GPU optional, CPU slower"}
