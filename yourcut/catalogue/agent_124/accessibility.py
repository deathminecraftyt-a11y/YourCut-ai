"""Agent 124 (1083-1091): accessibilité + compatibilité, logique pure non branchée UI/MCP."""
from __future__ import annotations
import math, re

def _lum(hexcolor: str) -> float:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", hexcolor or ""): raise ValueError("couleur #rrggbb requise")
    rgb=[int(hexcolor[i:i+2],16)/255 for i in (1,3,5)]
    rgb=[c/12.92 if c<=0.03928 else ((c+0.055)/1.055)**2.4 for c in rgb]
    return 0.2126*rgb[0]+0.7152*rgb[1]+0.0722*rgb[2]

def contrast_ratio(fg: str, bg: str) -> float:
    a,b=sorted((_lum(fg),_lum(bg)),reverse=True); return round((a+0.05)/(b+0.05),3)

def check_contrast(fg,bg,*,large=False,high=False):
    r=contrast_ratio(fg,bg); need=7.0 if high else (3.0 if large else 4.5)
    return {"ratio":r,"required":need,"ok":r>=need}

def text_scale(requested: float, base_px: float=16) -> dict:
    if not math.isfinite(requested) or base_px<=0: raise ValueError("échelle/base invalide")
    scale=min(2.0,max(0.85,requested))  # WCAG resize 200%
    return {"scale":scale,"font_px":round(base_px*scale,2),"clamped":scale!=requested}

def resolve_motion(system_reduced: bool, user: str="system") -> dict:
    if user not in ("system","reduce","full"): raise ValueError("préférence motion inconnue")
    reduced = user=="reduce" or (user=="system" and bool(system_reduced))
    return {"reduced":reduced,"transition_ms":0 if reduced else 200,"autoplay":not reduced}

def touch_target(width_px,height_px,*,minimum=48) -> dict:
    ok=width_px>=minimum and height_px>=minimum
    return {"ok":ok,"minimum":minimum,"deficit_px":max(0,minimum-width_px,minimum-height_px)}

def audit_controls(controls: list[dict]) -> dict:
    issues=[]
    for c in controls:
        cid=c.get("id","?")
        if not (c.get("label") or c.get("aria_label")): issues.append(f"{cid}:sans_nom_accessible")
        if c.get("focusable") is False and c.get("interactive"): issues.append(f"{cid}:non_focusable")
        if c.get("interactive") and not touch_target(c.get("width_px",0),c.get("height_px",0))["ok"]:
            issues.append(f"{cid}:cible_trop_petite")
    return {"ok":not issues,"issues":issues,"count":len(controls)}

def caption_accessibility(cues: list[dict],*,fg="#ffffff",bg="#000000",font_pct=3.2) -> dict:
    issues=[]
    if not cues: issues.append("aucun_sous_titre")
    for i,c in enumerate(cues):
        dur=c.get("end_s",0)-c.get("start_s",0)
        if dur<=0: issues.append(f"{i}:duree_invalide")
        elif len(c.get("text",""))/dur>20: issues.append(f"{i}:lecture_trop_rapide")  # >20 car/s
        if not c.get("text","").strip(): issues.append(f"{i}:texte_vide")
    if not check_contrast(fg,bg,large=True)["ok"]: issues.append("contraste_sous_titres")
    if font_pct<2.5: issues.append("police_trop_petite")
    return {"ok":not issues,"issues":issues,"formats":["srt","vtt"]}

_PLATFORMS={"windows":{"installer":"msi","script":"packaging/windows/build-installer.ps1"},
 "macos":{"installer":"dmg","script":"packaging/macos/build-dmg.sh"},
 "linux":{"installer":"tar.gz","script":"scripts/stage-linux-tarball.sh"}}
def platform_support(os_name: str, arch: str="x86_64") -> dict:
    key=(os_name or "").lower().replace("darwin","macos").replace("win32","windows")
    if key not in _PLATFORMS: return {"supported":False,"os":key,"reason":"plateforme_non_ciblee"}
    return {"supported":arch in ("x86_64","amd64","arm64","aarch64"),"os":key,"arch":arch,**_PLATFORMS[key],
            "signed":False,"note":"alpha non signée: SmartScreen/Gatekeeper à avertir"}
