"""Pure-logic typography style validation for YourCut AI (agent 046).
No shell, no filesystem paths from callers: fonts referenced by asset_id only.
Maps validated styles onto FilmCraft graphic props (font, font_style, size,
align, tracking, leading, fill_color, gradient_*)."""
import re
_HEX=re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
_ASSET=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
ALIGNS={"left","center","right","justify"}
WEIGHTS={100:"Thin",200:"ExtraLight",300:"Light",400:"Regular",500:"Medium",600:"SemiBold",700:"Bold",800:"ExtraBold",900:"Black"}
FONT_FORMATS={"ttf","otf","woff","woff2","ttc"}

def _num(v,lo,hi,name):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not (lo<=v<=hi):
        raise ValueError(f"{name} hors limites [{lo},{hi}]: {v!r}")
    return float(v)

def validate_font_import(asset_id,fmt,family,license_declared):
    if not _ASSET.match(asset_id or ""): raise ValueError("asset_id invalide")
    if fmt.lower() not in FONT_FORMATS: raise ValueError(f"format police non supporte: {fmt}")
    if not family or len(family)>80: raise ValueError("family invalide")
    if license_declared is not True: raise ValueError("licence de police non declaree (requis)")
    return {"asset_id":asset_id,"format":fmt.lower(),"family":family.strip(),"kind":"police"}

def weight_to_style(weight):
    w=int(_num(weight,100,900,"weight"))
    nearest=min(WEIGHTS,key=lambda k:abs(k-w))
    return WEIGHTS[nearest]

def validate_color(c):
    if not _HEX.match(c or ""): raise ValueError(f"couleur hex invalide: {c!r}")
    return c.lower()

def gradient_stops(stops):
    if not isinstance(stops,list) or len(stops)<2: raise ValueError("degrade: >=2 stops requis")
    out=[]; prev=-1.0
    for s in stops:
        pos=_num(s["position"],0,1,"gradient.position")
        if pos<prev: raise ValueError("stops non tries")
        prev=pos; out.append({"position":pos,"color":validate_color(s["color"])})
    return out

def lerp_color(a,b,t):
    _num(t,0,1,"t"); a=validate_color(a); b=validate_color(b)
    ca=[int(a[i:i+2],16) for i in (1,3,5)]; cb=[int(b[i:i+2],16) for i in (1,3,5)]
    return "#%02x%02x%02x"%tuple(round(x+(y-x)*t) for x,y in zip(ca,cb))

def build_text_style(size_px=None,weight=None,letter_spacing_em=None,line_height=None,
                     align=None,color=None,gradient=None,gradient_angle_deg=0):
    """Return FilmCraft graphic props dict; only provided fields included."""
    props={}
    if size_px is not None: props["size"]=_num(size_px,1,2000,"size_px")
    if weight is not None: props["font_style"]=weight_to_style(weight)
    if letter_spacing_em is not None:
        # FilmCraft tracking is in 1/1000 em
        props["tracking"]=round(_num(letter_spacing_em,-0.5,2,"letter_spacing_em")*1000,3)
    if line_height is not None:
        # FilmCraft leading is extra px; store ratio-derived leading relative to size if known
        lh=_num(line_height,0.5,4,"line_height")
        props["leading"]=round((lh-1.0)*(props.get("size",100.0)),3)
        props["line_height_ratio"]=lh
    if align is not None:
        if align not in ALIGNS: raise ValueError(f"align invalide: {align}")
        props["align"]=align
    if color is not None and gradient is not None:
        raise ValueError("color et gradient mutuellement exclusifs")
    if color is not None: props["fill_color"]=validate_color(color)
    if gradient is not None:
        stops=gradient_stops(gradient)
        props["gradient_start"]=stops[0]["color"]; props["gradient_end"]=stops[-1]["color"]
        props["gradient_stops"]=stops
        props["gradient_angle"]=_num(gradient_angle_deg,-360,360,"gradient_angle_deg")
    if not props: raise ValueError("aucun champ de style fourni")
    return props
