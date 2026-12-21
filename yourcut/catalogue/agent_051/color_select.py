"""Agent 051 - logique pure (stdlib) etalonnage 441-448.

Miroir des bornes/cles FilmCraft (effect.rs:664-740, effects.rs hsl_key/
wheel_rgb, color_match.rs skin_weight). Ne rend rien, ne branche aucun MCP:
produit des payloads types proposes pour une extension de
yourcut.color_update (aujourd'hui intensity seule, mcp/server.py:409-415).
Cause racine du non-prouve IA: lumetri.setSection ne fait qu'activer/
desactiver une section (engine/color.rs set_section), aucun setter de
parametres lumetri n'est expose a l'IA.
"""
from __future__ import annotations
import colorsys, math

PRIMARY_BOUNDS = {  # 442 Basic Correction
    "temperature": (-100.,100.), "tint": (-100.,100.), "exposure": (-5.,5.),
    "contrast": (-100.,100.), "highlights": (-100.,100.), "shadows": (-100.,100.),
    "whites": (-100.,100.), "blacks": (-100.,100.), "saturation": (0.,200.),
}
HSL_BOUNDS = {  # 443 HSL Secondary
    "hsl_hue": (0.,360.), "hsl_hue_range": (1.,180.), "hsl_sat_min": (0.,100.),
    "hsl_luma_min": (0.,100.), "hsl_luma_max": (0.,100.), "hsl_soft": (0.,100.),
    "hsl_denoise": (0.,100.), "hsl_blur": (0.,100.), "hsl_clean_black": (0.,100.),
    "hsl_clean_white": (0.,100.), "hsl_matte_finesse": (-100.,100.),
    "hsl_temp": (-100.,100.), "hsl_tint": (-100.,100.), "hsl_sat": (0.,200.),
    "hsl_hue_shift": (-180.,180.),
}
WHEELS = ("shadows", "midtones", "highlights")  # 441, pas d'Offset/log
SHOW_MASK = ("Off", "Color/Gray", "Color/Black", "White/Black")  # 448

def _check_id(asset_id):
    if not isinstance(asset_id, str) or not asset_id or "/" in asset_id or "\\" in asset_id:
        raise ValueError("asset_id invalide (jamais un chemin)")

def _bounded(values, bounds, label):
    out = {}
    for k, v in values.items():
        if k not in bounds:
            raise ValueError(f"{label}: parametre inconnu {k}")
        lo, hi = bounds[k]; v = float(v)
        if not lo <= v <= hi:
            raise ValueError(f"{k}={v} hors bornes [{lo}, {hi}]")
        out[k] = v
    return out

def validate_wheels(wheels: dict) -> dict:
    """441: {shadows|midtones|highlights: {x,y,lightness}} disque unite."""
    out = {}
    for name, w in wheels.items():
        if name not in WHEELS:
            raise ValueError(f"roue inconnue {name} (pas d'Offset/log dans FilmCraft)")
        x, y = float(w.get("x", 0)), float(w.get("y", 0))
        if math.hypot(x, y) > 1.0 + 1e-9:
            raise ValueError(f"wheel_{name}: ({x},{y}) hors disque unite")
        light = float(w.get("lightness", 0))
        if not -100. <= light <= 100.:
            raise ValueError(f"wheel_{name}_l hors bornes [-100, 100]")
        out[f"wheel_{name}"] = [x, y]; out[f"wheel_{name}_l"] = light
    return out

def validate_primary(values: dict) -> dict:
    return _bounded(values, PRIMARY_BOUNDS, "primary")

def validate_secondary(values: dict) -> dict:
    out = _bounded(values, HSL_BOUNDS, "secondary")
    if out.get("hsl_luma_min", 0) > out.get("hsl_luma_max", 100):
        raise ValueError("hsl_luma_min > hsl_luma_max")
    if out.get("hsl_clean_black", 0) + out.get("hsl_clean_white", 0) >= 100:
        raise ValueError("clean_black+clean_white >= 100: matte degeneree")
    return out

def hsl_key(rgb, hue_center=0., hue_range=30., sat_min=10., luma_min=5.,
            luma_max=95., soft=20.) -> float:
    """444/445: miroir de effects.rs hsl_key (soft en %, plancher 0.01)."""
    r, g, b = (min(1., max(0., float(c))) for c in rgb)
    h, l, s = colorsys.rgb_to_hls(r, g, b)  # HLS: h,l,s
    hc, hr = hue_center / 360., max(hue_range / 360., 1e-3)
    sf = max(soft / 100. * 0.3, 0.01)
    dh = min(abs(h - hc), 1 - abs(h - hc))
    mh = 1 - min(1., max(0., (dh - hr / 2) / sf))
    ms = 1. if sat_min <= 0 else min(1., max(0., (s - sat_min / 100.) / sf))
    lo = 1. if luma_min <= 0 else min(1., max(0., (l - luma_min / 100.) / sf))
    hi = 1. if luma_max >= 100 else min(1., max(0., (luma_max / 100. - l) / sf))
    return mh * ms * min(lo, hi)

def luma_range_key(rgb, luma_min, luma_max, soft=20.) -> float:
    """445 propose: plage de luminance seule (absente du moteur: la cle HSL
    exige toujours une teinte, hue_range max 180)."""
    if not 0 <= luma_min <= luma_max <= 100:
        raise ValueError("plage luminance invalide")
    r, g, b = (min(1., max(0., float(c))) for c in rgb)
    _, l, _ = colorsys.rgb_to_hls(r, g, b)
    sf = max(soft / 100. * 0.3, 0.01)
    lo = 1. if luma_min <= 0 else min(1., max(0., (l - luma_min / 100.) / sf))
    hi = 1. if luma_max >= 100 else min(1., max(0., (luma_max / 100. - l) / sf))
    return min(lo, hi)

def skin_weight_oklab(lab) -> float:
    """447: miroir de color_match.rs skin_weight (teinte Oklab 20-75 deg,
    chroma 0.02-0.2, L 0.25-0.92). Detection seule, aucune correction."""
    L, a, b = (float(v) for v in lab)
    c = math.hypot(a, b)
    if not (0.02 <= c <= 0.2 and 0.25 <= L <= 0.92):
        return 0.0
    h = math.degrees(math.atan2(b, a))
    d = 20 - h if h < 20 else (h - 75 if h > 75 else 0.)
    return min(1., max(0., 1 - d / 10.))

def skin_correction_preset(temp=0., tint=0., sat=100., hue_shift=0.) -> dict:
    """446 propose (a_creer): pas d'outil peau dedie; preset HSL Secondary
    centre teinte peau (~25 deg) a valider sur plan reel avant usage."""
    return validate_secondary({"hsl_hue": 25., "hsl_hue_range": 35.,
        "hsl_sat_min": 10., "hsl_luma_min": 10., "hsl_luma_max": 90.,
        "hsl_temp": temp, "hsl_tint": tint, "hsl_sat": sat,
        "hsl_hue_shift": hue_shift})

def build_payload(asset_id, *, wheels=None, primary=None, secondary=None,
                  show_mask=None) -> dict:
    _check_id(asset_id)
    sections = {}
    if wheels: sections["wheels"] = validate_wheels(wheels)
    if primary: sections["basic"] = validate_primary(primary)
    if secondary is not None:
        sections["hsl"] = {"hsl_on": True, **validate_secondary(secondary)}
    if show_mask is not None:
        if show_mask not in SHOW_MASK:
            raise ValueError(f"hsl_show_mask inconnu {show_mask}")
        sections.setdefault("hsl", {"hsl_on": True})["hsl_show_mask"] = show_mask
    if not sections:
        raise ValueError("payload vide")
    return {"asset_id": asset_id, "tool": "yourcut.color_update (extension proposee)",
            "sections": sections}
