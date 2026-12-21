"""Pure-stdlib planning/validation for AI enhance features 643-651.

No rendering, no model execution, no shell: builds typed job plans that a
separate engine (GPU model process or EffectCraft/FilmCraft) would execute
after explicit approval. asset_id only.
"""
import re
_ASSET=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
FEATURES={643:"generative_fill",644:"background_replace",645:"video_upscale",646:"sharpen",
647:"old_video_restore",648:"colorize_bw",649:"frame_interpolation",650:"inbetween_frames",651:"smart_denoise"}
ENGINES={643:"separate_gpu_inpaint_model",644:"separate_gpu_matting_model+filmcraft_composite",
645:"separate_gpu_super_resolution_model",646:"effectcraft:ec.blur.sharpen",
647:"separate_gpu_restoration_model",648:"separate_gpu_colorization_model",
649:"filmcraft_optical_flow",650:"filmcraft_optical_flow|separate_gpu_rife_model",
651:"effectcraft:ec.noise.removegrain"}

def _asset(v):
    if not isinstance(v,str) or not _ASSET.match(v) or ".." in v: raise ValueError("asset_id invalide")
    return v
def _range(v,lo,hi,name):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not lo<=v<=hi: raise ValueError(name)
    return float(v)

def upscale_dimensions(width,height,factor,max_side=7680):
    for v in (width,height):
        if isinstance(v,bool) or not isinstance(v,int) or not 16<=v<=7680: raise ValueError("dimensions")
    _range(factor,1.0,4.0,"factor")
    w,h=round(width*factor),round(height*factor)
    if max(w,h)>max_side: raise ValueError("sortie trop grande")
    return {"width":w-w%2,"height":h-h%2}  # even dims for codecs

def inbetween_timestamps(start_ms,end_ms,count):
    _range(start_ms,0,10**9,"start_ms"); _range(end_ms,0,10**9,"end_ms")
    if end_ms<=start_ms: raise ValueError("plage")
    if isinstance(count,bool) or not isinstance(count,int) or not 1<=count<=240: raise ValueError("count")
    step=(end_ms-start_ms)/(count+1)
    return [round(start_ms+step*(i+1),3) for i in range(count)]

def plan_job(feature_id,asset_id,strength=0.5,**kw):
    if feature_id not in FEATURES: raise ValueError("feature_id hors tranche 643-651")
    _asset(asset_id); _range(strength,0,1,"strength")
    extra={}
    if feature_id==643:
        extra["mask_asset_id"]=_asset(kw.get("mask_asset_id")); 
        p=kw.get("prompt","")
        if not isinstance(p,str) or len(p)>500: raise ValueError("prompt")
        extra["prompt"]=p
    elif feature_id==644:
        extra["background_asset_id"]=_asset(kw.get("background_asset_id"))
        extra["feather_px"]=_range(kw.get("feather_px",0),0,64,"feather_px")
    elif feature_id==645:
        extra["output"]=upscale_dimensions(kw.get("width"),kw.get("height"),kw.get("factor",2.0))
    elif feature_id in (649,650):
        extra["timestamps_ms"]=inbetween_timestamps(kw.get("start_ms",0),kw.get("end_ms",1000),kw.get("count",1))
        m=kw.get("method","optical_flow")
        if m not in ("optical_flow","frame_blending","ai_model"): raise ValueError("method")
        extra["method"]=m
    elif feature_id==648:
        extra["preserve_luma"]=bool(kw.get("preserve_luma",True))
    return {"feature_id":feature_id,"kind":FEATURES[feature_id],"asset_id":asset_id,
            "strength":float(strength),"engine":ENGINES[feature_id],
            "approval":"required_write","output":"new_asset_id",**extra}
