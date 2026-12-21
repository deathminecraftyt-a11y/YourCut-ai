"""Pure-stdlib logic for catalogue ids 80-88 (agent 010).

Input is an already-obtained ffprobe JSON dict (engine layer runs ffprobe
as a separate typed process; this module never spawns anything, never
takes a path/shell/secret, only asset_id-keyed metadata dicts).
"""
from fractions import Fraction
import unicodedata

def _fps(stream):
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(stream.get(key) or "")
        try:
            f = Fraction(raw)
        except (ValueError, ZeroDivisionError):
            continue
        if f > 0:
            return {"num": f.numerator, "den": f.denominator, "value": float(f)}
    return None

def _rotation_deg(stream):
    for sd in stream.get("side_data_list") or []:
        if isinstance(sd, dict) and sd.get("rotation") is not None:
            try: return int(sd["rotation"]) % 360
            except (TypeError, ValueError): pass
    tag = (stream.get("tags") or {}).get("rotate")
    try: return int(tag) % 360 if tag is not None else 0
    except (TypeError, ValueError): return 0

def normalize_probe(raw):
    """ffprobe dict -> typed detection fields for ids 80-85. Fail-soft: None."""
    if not isinstance(raw, dict): raise TypeError("probe must be a dict")
    streams=[s for s in raw.get("streams") or [] if isinstance(s,dict)]
    video=next((s for s in streams if s.get("codec_type")=="video"),None)
    audio=next((s for s in streams if s.get("codec_type")=="audio"),None)
    w=video.get("width") if video else None
    h=video.get("height") if video else None
    rot=_rotation_deg(video) if video else 0
    dw,dh=(h,w) if rot in (90,270) else (w,h)
    orientation=None
    if dw and dh:
        orientation="portrait" if dh>dw else "landscape" if dw>dh else "square"
    fmt=raw.get("format") or {}
    dur=fmt.get("duration", video.get("duration") if video else None)
    try: dur=float(dur) if dur is not None else None
    except (TypeError,ValueError): dur=None
    ch=audio.get("channels") if audio else None
    return {
      "width":w,"height":h,"display_width":dw,"display_height":dh,
      "resolution":f"{dw}x{dh}" if dw and dh else None,
      "fps":_fps(video) if video else None,
      "video_codec":video.get("codec_name") if video else None,
      "audio_codec":audio.get("codec_name") if audio else None,
      "duration_s":dur,"rotation_deg":rot,"orientation":orientation,
      "audio_channels":int(ch) if str(ch).isdigit() else None,
      "channel_layout":audio.get("channel_layout") if audio else None,
      "sample_rate":int(audio["sample_rate"]) if audio and str(audio.get("sample_rate","")).isdigit() else None,
    }

def find_duplicates(assets):
    """Group asset dicts (asset_id/id + sha256) sharing a hash. Id 86."""
    groups={}
    for a in assets:
        sha=str(a.get("sha256") or "").removeprefix("sha256:").lower()
        aid=a.get("asset_id") or a.get("id")
        if sha and aid: groups.setdefault(sha,[]).append(aid)
    return [{"sha256":s,"asset_ids":sorted(ids)} for s,ids in sorted(groups.items()) if len(ids)>1]

def _fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD",str(s).casefold()) if not unicodedata.combining(c))

def search_by_name(assets, query, limit=50):
    """Accent/case-insensitive substring on display_name/name. Id 87."""
    q=_fold(query).strip()
    if not q: raise ValueError("query must be non-empty")
    if not (1<=int(limit)<=200): raise ValueError("limit 1..200")
    hits=[a for a in assets if q in _fold(a.get("display_name") or a.get("name") or "")]
    return hits[:int(limit)]

def search_by_type(assets, kind=None, format=None, limit=50):
    """Filter by kind and/or sniffed format. Id 88."""
    if kind is None and format is None: raise ValueError("kind or format required")
    if not (1<=int(limit)<=200): raise ValueError("limit 1..200")
    hits=[a for a in assets
          if (kind is None or a.get("kind")==kind)
          and (format is None or a.get("format")==format)]
    return hits[:int(limit)]
