"""Logique pure stdlib agent 043 : squelette 2D (FK), chemin, texte, infographie.
Aucun rendu, aucun shell, asset_id seulement côté outils IA (voir spec.json)."""
import math

def _clamp01(x): return max(0.0, min(1.0, float(x)))
def ease(t, kind="ease_out"):
    t=_clamp01(t)
    return {"linear":t,"ease_in":t*t,"ease_out":1-(1-t)**2,
            "ease_in_out":t*t*(3-2*t)}.get(kind, t) if kind in ("linear","ease_in","ease_out","ease_in_out") else (_ for _ in ()).throw(ValueError(kind))

def fk_2d(bones, angles_deg, origin=(0.0,0.0)):
    """bones: longueurs; angles relatifs deg. Retourne positions des articulations."""
    if len(bones)!=len(angles_deg): raise ValueError("bones/angles length mismatch")
    x,y=map(float,origin); pts=[(x,y)]; acc=0.0
    for length,ang in zip(bones,angles_deg):
        if length<0: raise ValueError("negative bone")
        acc+=math.radians(ang); x+=length*math.cos(acc); y+=length*math.sin(acc); pts.append((x,y))
    return pts

def cubic_bezier(p0,p1,p2,p3,t):
    t=_clamp01(t); u=1-t
    return tuple(u**3*a+3*u*u*t*b+3*u*t*t*c+t**3*d for a,b,c,d in zip(p0,p1,p2,p3))

def path_samples(points, frames, easing="linear"):
    """Échantillonne une polyligne (longueur d'arc) sur `frames` images."""
    if len(points)<2 or frames<1: raise ValueError("need >=2 points, frames>=1")
    seg=[math.dist(points[i],points[i+1]) for i in range(len(points)-1)]
    total=sum(seg)
    if total==0: raise ValueError("zero-length path")
    out=[]
    for f in range(frames):
        d=ease(0 if frames==1 else f/(frames-1),easing)*total; i=0
        while i<len(seg)-1 and d>seg[i]: d-=seg[i]; i+=1
        r=0 if seg[i]==0 else d/seg[i]
        out.append(tuple(a+(b-a)*r for a,b in zip(points[i],points[i+1])))
    return out

def text_stagger(text, t, stagger=0.05, easing="ease_out"):
    """Opacité/décalage par caractère à l'instant normalisé t (animation par texte)."""
    if not text: return []
    span=max(1e-9,1-stagger*(len(text)-1))
    return [{"char":c,"opacity":round(ease((t-i*stagger)/span,easing),6),
             "y_offset":round(20*(1-ease((t-i*stagger)/span,easing)),6)} for i,c in enumerate(text)]

def bar_chart_frames(values, frames, easing="ease_out"):
    """Hauteurs normalisées animées d'une infographie en barres."""
    if not values or frames<1 or any(v<0 for v in values): raise ValueError("bad values/frames")
    mx=max(values) or 1.0
    return [[round(v/mx*ease(1 if frames==1 else f/(frames-1),easing),6) for v in values] for f in range(frames)]

def credits_scroll(lines, t, viewport_lines=5):
    """Fenêtre de générique défilant à t normalisé."""
    if viewport_lines<1: raise ValueError("viewport")
    if len(lines)<=viewport_lines: return list(lines)
    start=round(_clamp01(t)*(len(lines)-viewport_lines))
    return list(lines[start:start+viewport_lines])

def validate_rig(bones):
    """Rigging: bones=[{name,parent,length}]; vérifie unicité, parent existant, pas de cycle."""
    names=[b["name"] for b in bones]
    if len(names)!=len(set(names)) or not names: raise ValueError("duplicate/empty bone names")
    parent={b["name"]:b.get("parent") for b in bones}
    for b in bones:
        if b.get("length",0)<0: raise ValueError("negative length")
        if parent[b["name"]] is not None and parent[b["name"]] not in parent: raise ValueError("unknown parent")
    for n in names:
        seen=set(); cur=n
        while cur is not None:
            if cur in seen: raise ValueError("cycle in rig")
            seen.add(cur); cur=parent[cur]
    return {"bones":len(names),"roots":[n for n in names if parent[n] is None]}

def fk_3d(bones, yaw_pitch_deg, origin=(0.0,0.0,0.0)):
    """Squelette 3D: longueurs + (yaw,pitch) relatifs degrés -> positions articulaires."""
    if len(bones)!=len(yaw_pitch_deg): raise ValueError("bones/angles length mismatch")
    x,y,z=map(float,origin); pts=[(x,y,z)]; yaw=pitch=0.0
    for length,(dy,dp) in zip(bones,yaw_pitch_deg):
        if length<0: raise ValueError("negative bone")
        yaw+=math.radians(dy); pitch+=math.radians(dp)
        x+=length*math.cos(pitch)*math.cos(yaw); y+=length*math.cos(pitch)*math.sin(yaw); z+=length*math.sin(pitch)
        pts.append((x,y,z))
    return pts

def title_animation(text, t, easing="ease_out"):
    """Titre animé: échelle/opacité/glissement à t normalisé (QA: lisible téléphone à prouver au rendu)."""
    e=ease(t,easing)
    return {"text":text,"opacity":round(e,6),"scale":round(0.8+0.2*e,6),"y_offset":round(30*(1-e),6)}

def lower_third_layout(name, role, t, width=1920, height=1080, easing="ease_out"):
    """Lower third: bandeau bas-gauche glissant, zone sûre 5%."""
    if width<=0 or height<=0: raise ValueError("bad frame")
    e=ease(t,easing); margin=round(0.05*width)
    return {"name":name,"role":role,"x":round(margin-(1-e)*0.3*width,3),
            "y":round(0.78*height,3),"opacity":round(e,6),"safe_margin":margin}

def donut_fractions(values):
    """Infographie anneau: fractions cumulées (début,fin) par part."""
    if not values or any(v<0 for v in values) or sum(values)==0: raise ValueError("bad values")
    total=sum(values); out=[]; acc=0.0
    for v in values:
        out.append((round(acc/total,6),round((acc+v)/total,6))); acc+=v
    return out

__all__=["ease","fk_2d","fk_3d","validate_rig","cubic_bezier","path_samples","text_stagger",
         "title_animation","lower_third_layout","credits_scroll","bar_chart_frames","donut_fractions"]
