"""Agent 054 — logique pure scopes/couleur (stdlib, aucun shell, asset_id seulement).

Pixels = séquence de tuples (r,g,b) entiers 0..255 (SDR 8 bit) sauf gamut_check
qui accepte des floats linéaires pouvant sortir de [0,1].
Ne remplace pas craft/filmcraft/crates/scopes (Rust) : couche de validation/
résumé numérique pour l'outil IA proposé, testable sans GUI ni matériel.
"""
import colorsys, math

GAMUT_PRIMARIES = {  # xy CIE 1931, D65 (repris de spaces.rs:46-48)
    "bt709": [(0.640, 0.330), (0.300, 0.600), (0.150, 0.060)],
    "bt2020": [(0.708, 0.292), (0.170, 0.797), (0.131, 0.046)],
    "p3_d65": [(0.680, 0.320), (0.265, 0.690), (0.150, 0.060)],
}

def _check(pixels):
    px = [tuple(p) for p in pixels]
    if not px: raise ValueError("pixels vide")
    for p in px:
        if len(p) != 3 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in p):
            raise ValueError(f"pixel invalide: {p!r}")
    return px

def histogram(pixels):
    px = _check(pixels); out = {c: [0]*256 for c in "rgby"}
    for r, g, b in px:
        out["r"][r] += 1; out["g"][g] += 1; out["b"][b] += 1
        out["y"][round(0.2126*r + 0.7152*g + 0.0722*b)] += 1
    return out

def _columns(px, width, fn):
    if width <= 0 or len(px) % width: raise ValueError("width doit diviser len(pixels)")
    cols = []
    for x in range(width):
        vals = [fn(px[y*width+x]) for y in range(len(px)//width)]
        cols.append({"min": min(vals), "max": max(vals), "mean": round(sum(vals)/len(vals), 4)})
    return cols

def waveform(pixels, width):
    return _columns(_check(pixels), width, lambda p: round((0.2126*p[0]+0.7152*p[1]+0.0722*p[2])/255, 4))

def parade_rgb(pixels, width):
    px = _check(pixels)
    return {c: _columns(px, width, lambda p, i=i: round(p[i]/255, 4)) for i, c in enumerate("rgb")}

def vectorscope(pixels, bins=16):
    if bins <= 0: raise ValueError("bins>0")
    grid = [[0]*bins for _ in range(bins)]; max_chroma = 0.0
    for r, g, b in _check(pixels):
        y = 0.2126*r + 0.7152*g + 0.0722*b
        cb, cr = (b-y)/255, (r-y)/255
        max_chroma = max(max_chroma, math.hypot(cb, cr))
        i = min(bins-1, max(0, int((cb+0.5)*bins))); j = min(bins-1, max(0, int((cr+0.5)*bins)))
        grid[j][i] += 1
    return {"bins": bins, "grid": grid, "max_chroma": round(max_chroma, 4)}

def _in_triangle(pt, tri):
    def sign(a, b, c): return (a[0]-c[0])*(b[1]-c[1])-(b[0]-c[0])*(a[1]-c[1])
    d = [sign(pt, tri[i], tri[(i+1) % 3]) for i in range(3)]
    return not (any(v < -1e-9 for v in d) and any(v > 1e-9 for v in d))

def gamut_check(xy_points, target="bt709"):
    """Contrôle de gamut : fraction de points xy hors du triangle cible."""
    if target not in GAMUT_PRIMARIES: raise ValueError(f"gamut inconnu: {target}")
    pts = [tuple(p) for p in xy_points]
    if not pts: raise ValueError("points vide")
    out = sum(1 for p in pts if not _in_triangle(p, GAMUT_PRIMARIES[target]))
    return {"target": target, "total": len(pts), "out_of_gamut": out,
            "out_ratio": round(out/len(pts), 4)}

def selective_correction(pixels, hue_center_deg, hue_range_deg, saturation_delta):
    """Correction sélective HSL : ajuste la saturation dans une plage de teinte."""
    if not 0 <= hue_center_deg < 360 or not 0 < hue_range_deg <= 180: raise ValueError("teinte/plage invalide")
    if not -1 <= saturation_delta <= 1: raise ValueError("saturation_delta hors [-1,1]")
    out, touched = [], 0
    for r, g, b in _check(pixels):
        h, l, s = colorsys.rgb_to_hls(r/255, g/255, b/255)
        dist = min(abs(h*360-hue_center_deg), 360-abs(h*360-hue_center_deg))
        if dist <= hue_range_deg/2 and s > 0:
            s = min(1.0, max(0.0, s+saturation_delta)); touched += 1
            r, g, b = (round(v*255) for v in colorsys.hls_to_rgb(h, l, s))
        out.append((r, g, b))
    return {"pixels": out, "touched": touched}

def chroma_denoise(pixels, width, strength=0.5):
    """Réduction du bruit chromatique : lisse Cb/Cr (voisinage 3x3), luma intacte."""
    if not 0 <= strength <= 1: raise ValueError("strength hors [0,1]")
    px = _check(pixels)
    if width <= 0 or len(px) % width: raise ValueError("width doit diviser len(pixels)")
    height = len(px)//width
    ycbcr = []
    for r, g, b in px:
        y = 0.2126*r + 0.7152*g + 0.0722*b
        ycbcr.append((y, b-y, r-y))
    out = []
    for idx, (y, cb, cr) in enumerate(ycbcr):
        x, yy = idx % width, idx//width; neigh = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, ny = x+dx, yy+dy
                if 0 <= nx < width and 0 <= ny < height: neigh.append(ycbcr[ny*width+nx])
        mcb = sum(n[1] for n in neigh)/len(neigh); mcr = sum(n[2] for n in neigh)/len(neigh)
        cb2, cr2 = cb+(mcb-cb)*strength, cr+(mcr-cr)*strength
        r = y+cr2; b = y+cb2; g = (y-0.2126*r-0.0722*b)/0.7152
        out.append(tuple(min(255, max(0, round(v))) for v in (r, g, b)))
    return out

def hdr_monitoring_plan(peak_nits, transfer="pq", display_hdr_capable=False):
    if transfer not in ("pq", "hlg"): raise ValueError("transfer pq|hlg")
    if not 100 <= peak_nits <= 10000: raise ValueError("peak_nits hors [100,10000]")
    return {"transfer": transfer, "peak_nits": peak_nits, "ready": bool(display_hdr_capable),
            "blocker": None if display_hdr_capable else "écran HDR/EDR + displayColorManagement non branché (wired:false)"}

def calibration_plan(target="bt709", white_point_k=6500, probe_present=False):
    if target not in GAMUT_PRIMARIES: raise ValueError(f"gamut inconnu: {target}")
    if white_point_k not in (5000, 6500, 9300): raise ValueError("white_point_k: 5000|6500|9300")
    return {"target": target, "white_point_k": white_point_k, "ready": bool(probe_present),
            "blocker": None if probe_present else "sonde de calibration + profil ICC requis (matériel)"}
