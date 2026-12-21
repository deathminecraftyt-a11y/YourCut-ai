"""Agent 025 — logique pure (stdlib) de validation/planification des transformations image.
Ne rend aucun pixel : produit des plans typés consommables par FilmCraft/EffectCraft
via yourcut.effect_add / effect_update (asset_id/clip_id seulement, aucun shell)."""
import math

BLEND_MODES = ("normal","dissolve","darken","multiply","color_burn","linear_burn","darker_color",
 "lighten","screen","color_dodge","linear_dodge","lighter_color","overlay","soft_light","hard_light",
 "vivid_light","linear_light","pin_light","hard_mix","difference","exclusion","subtract","divide",
 "hue","saturation","color","luminosity")  # 27, cf. craft/filmcraft/crates/render/src/blend.rs
WARP_KINDS = ("twirl","wave_warp","lens_distortion","mesh")

def _num(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name}: nombre fini requis")
    if not lo <= v <= hi: raise ValueError(f"{name}: hors [{lo},{hi}]")
    return float(v)

def flip_plan(axis="vertical"):
    if axis not in ("vertical","horizontal"): raise ValueError("axis invalide")
    return {"effect_id": f"{axis}_flip", "params": {}}

def warp_plan(kind, amount):
    if kind not in WARP_KINDS: raise ValueError("warp inconnu")
    return {"effect_id": kind, "params": {"amount": _num(amount,-100,100,"amount")}}

def _solve(a,b):  # Gauss, petit système
    n=len(b); m=[row[:]+[b[i]] for i,row in enumerate(a)]
    for c in range(n):
        p=max(range(c,n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c])<1e-12: raise ValueError("coins dégénérés/colinéaires")
        m[c],m[p]=m[p],m[c]
        for r in range(n):
            if r!=c:
                k=m[r][c]/m[c][c]; m[r]=[x-k*y for x,y in zip(m[r],m[c])]
    return [m[i][n]/m[i][i] for i in range(n)]

def homography(src, dst):
    """Matrice 3x3 (h33=1) envoyant 4 points src -> dst, coordonnées normalisées [0,1]."""
    if len(src)!=4 or len(dst)!=4: raise ValueError("4 coins requis")
    a=[];b=[]
    for (x,y),(u,v) in zip(src,dst):
        for c in (x,y,u,v): _num(c,-2,3,"coord")
        a.append([x,y,1,0,0,0,-u*x,-u*y]); b.append(u)
        a.append([0,0,0,x,y,1,-v*x,-v*y]); b.append(v)
    h=_solve(a,b); return [h[0:3],h[3:6],[h[6],h[7],1.0]]

def perspective_plan(corners):
    """Perspective libre = corner_pin FilmCraft (4 coins normalisés)."""
    if len({tuple(c) for c in corners})!=4: raise ValueError("coins dupliqués")
    area=abs(sum(corners[i][0]*corners[(i+1)%4][1]-corners[(i+1)%4][0]*corners[i][1] for i in range(4)))/2
    if area<1e-6: raise ValueError("quadrilatère dégénéré")
    homography([(0,0),(1,0),(1,1),(0,1)], corners)
    names=("upper_left","upper_right","lower_right","lower_left")
    return {"effect_id":"corner_pin","params":{n:list(c) for n,c in zip(names,corners)}}

def perspective_correction_plan(observed_corners):
    """Correction : homographie inverse ramenant le quadrilatère observé au rectangle plein cadre.
    L'estimation automatique des coins (détection) reste à créer côté moteur."""
    h=homography(observed_corners,[(0,0),(1,0),(1,1),(0,1)])
    return {"effect_id":"corner_pin","homography":h,
            "params":{n:list(c) for n,c in zip(("upper_left","upper_right","lower_right","lower_left"),
                                               [(0,0),(1,0),(1,1),(0,1)])},
            "needs_corner_detection": True}

def transform2d_plan(position=(0.5,0.5), scale_pct=100.0, rotation_deg=0.0, anchor=(0.5,0.5)):
    _num(scale_pct,0,10000,"scale"); _num(rotation_deg,-3600,3600,"rotation")
    s=scale_pct/100.0; r=math.radians(rotation_deg)
    affine=[[s*math.cos(r),-s*math.sin(r),position[0]-anchor[0]],
            [s*math.sin(r), s*math.cos(r),position[1]-anchor[1]],[0,0,1]]
    return {"effect_id":"transform","affine":affine,
            "params":{"position":list(position),"scale":scale_pct,"rotation":rotation_deg}}

def transform3d_plan(rot_x=0.0, rot_y=0.0, rot_z=0.0, z=0.0, perspective=50.0):
    for n,v in (("rot_x",rot_x),("rot_y",rot_y),("rot_z",rot_z)): _num(v,-360,360,n)
    _num(perspective,0,100,"perspective"); _num(z,-10000,10000,"z")
    return {"effect_id":"basic_3d","params":{"rot_x":rot_x,"rot_y":rot_y,"rot_z":rot_z,
            "z":z,"perspective":perspective}}

def opacity_plan(opacity_pct):
    return {"effect_id":"opacity","params":{"opacity":_num(opacity_pct,0,100,"opacity")}}

def blend_plan(mode):
    if mode not in BLEND_MODES: raise ValueError(f"mode inconnu: {mode}")
    return {"effect_id":"opacity","params":{"blend_mode":mode}}

def pip_plan(frame_w, frame_h, scale_pct=25.0, corner="bottom_right", margin_pct=3.0):
    """Incrustation image-dans-image : rectangle de l'image incrustée (pixels entiers)."""
    if frame_w<=0 or frame_h<=0: raise ValueError("cadre invalide")
    _num(scale_pct,1,100,"scale"); _num(margin_pct,0,25,"margin")
    w=round(frame_w*scale_pct/100); h=round(frame_h*scale_pct/100)
    mx,my=round(frame_w*margin_pct/100),round(frame_h*margin_pct/100)
    pos={"top_left":(mx,my),"top_right":(frame_w-w-mx,my),
         "bottom_left":(mx,frame_h-h-my),"bottom_right":(frame_w-w-mx,frame_h-h-my)}
    if corner not in pos: raise ValueError("coin invalide")
    x,y=pos[corner]
    return {"effect_id":"transform","rect_px":{"x":x,"y":y,"w":w,"h":h},
            "params":{"scale":scale_pct,"position":[(x+w/2)/frame_w,(y+h/2)/frame_h]}}
