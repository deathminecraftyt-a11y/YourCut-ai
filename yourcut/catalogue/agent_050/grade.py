"""Agent 050 - validation pure (stdlib) des reglages d'etalonnage 432-440.

Ne rend aucune image : valide/normalise les parametres IA et produit le
payload type destine a yourcut.color_update -> filmcraft lumetri.setSection.
Bornes copiees de craft/filmcraft/crates/project/src/effect.rs (effet lumetri).
"""
from __future__ import annotations

# id catalogue -> (section lumetri, param filmcraft, min, max, defaut)
PARAMS = {
    432: ("basic", "saturation", 0.0, 200.0, 100.0),
    433: ("creative", "vibrance", -100.0, 100.0, 0.0),
    434: ("basic", "temperature", -100.0, 100.0, 0.0),
    435: ("basic", "tint", -100.0, 100.0, 0.0),
    436: ("basic", "shadows", -100.0, 100.0, 0.0),
    437: ("wheels", "wheel_midtones_l", -100.0, 100.0, 0.0),
    438: ("basic", "highlights", -100.0, 100.0, 0.0),
}
CURVE_PARAMS = {439: ("curve_red", "curve_green", "curve_blue"), 440: ("curve_luma",)}

def validate_scalar(feature_id: int, value: float) -> dict:
    if feature_id not in PARAMS:
        raise ValueError(f"feature {feature_id} is not a scalar grade control")
    section, param, lo, hi, _ = PARAMS[feature_id]
    v = float(value)
    if not (lo <= v <= hi):
        raise ValueError(f"{param}={v} hors bornes [{lo}, {hi}]")
    return {"section": section, "values": {param: v}}

def validate_curve(points) -> list:
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        raise ValueError("courbe: au moins 2 points")
    if any(not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0) for x, y in pts):
        raise ValueError("courbe: points dans [0,1]x[0,1]")
    if any(b[0] <= a[0] for a, b in zip(pts, pts[1:])):
        raise ValueError("courbe: x strictement croissant")
    return [[x, y] for x, y in pts]

def curve_lut(points, size: int = 256) -> list:
    """LUT 1D par interpolation lineaire, extremites prolongees a plat."""
    pts = validate_curve(points)
    lut = []
    for i in range(size):
        x = i / (size - 1)
        if x <= pts[0][0]:
            lut.append(pts[0][1]); continue
        if x >= pts[-1][0]:
            lut.append(pts[-1][1]); continue
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= x <= x1:
                lut.append(y0 + (y1 - y0) * (x - x0) / (x1 - x0)); break
    return lut

def build_payload(asset_id: str, updates: dict) -> dict:
    """updates: {feature_id: valeur scalaire ou {canal: points} / points}."""
    if not isinstance(asset_id, str) or not asset_id or "/" in asset_id or "\\" in asset_id:
        raise ValueError("asset_id invalide (jamais un chemin)")
    sections: dict = {}
    for fid, val in updates.items():
        fid = int(fid)
        if fid in PARAMS:
            p = validate_scalar(fid, val)
            sections.setdefault(p["section"], {}).update(p["values"])
        elif fid in CURVE_PARAMS:
            chans = CURVE_PARAMS[fid]
            given = val if isinstance(val, dict) else {chans[0]: val}
            for ch, pts in given.items():
                if ch not in chans:
                    raise ValueError(f"canal {ch} non autorise pour {fid}")
                sections.setdefault("curves", {})[ch] = validate_curve(pts)
        else:
            raise ValueError(f"feature inconnue {fid}")
    return {"asset_id": asset_id, "tool": "yourcut.color_update", "sections": sections}
