"""Agent 135 - logique pure 360/immersif (features 1180-1188). Non branche UI/MCP/moteur.
Angles en degres: yaw [-180,180), pitch [-90,90]. Aucun rendu revendique."""
import math

def _num(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} hors [{lo},{hi}]: {v!r}")
    return float(v)

def wrap_yaw(yaw):
    return (float(yaw) + 180.0) % 360.0 - 180.0

# 1180 Animation camera virtuelle
def camera_at(keyframes, t_s):
    """Keyframes triees [{t_s,yaw,pitch,fov}]; interpole yaw par plus court chemin (couture)."""
    if not keyframes:
        raise ValueError("keyframes vides")
    ks = sorted(keyframes, key=lambda k: k["t_s"])
    for k in ks:
        _num(k["t_s"], 0, 86400, "t_s"); _num(k["pitch"], -90, 90, "pitch"); _num(k["fov"], 10, 170, "fov")
    _num(t_s, 0, 86400, "t_s")
    if t_s <= ks[0]["t_s"]:
        k = ks[0]; return {"yaw": wrap_yaw(k["yaw"]), "pitch": float(k["pitch"]), "fov": float(k["fov"])}
    if t_s >= ks[-1]["t_s"]:
        k = ks[-1]; return {"yaw": wrap_yaw(k["yaw"]), "pitch": float(k["pitch"]), "fov": float(k["fov"])}
    for a, b in zip(ks, ks[1:]):
        if a["t_s"] <= t_s <= b["t_s"]:
            u = (t_s - a["t_s"]) / (b["t_s"] - a["t_s"]) if b["t_s"] > a["t_s"] else 0.0
            u = u * u * (3 - 2 * u)  # smoothstep
            dyaw = wrap_yaw(b["yaw"] - a["yaw"])
            return {"yaw": wrap_yaw(a["yaw"] + dyaw * u),
                    "pitch": a["pitch"] + (b["pitch"] - a["pitch"]) * u,
                    "fov": a["fov"] + (b["fov"] - a["fov"]) * u}
    raise AssertionError("inatteignable")

def angular_distance(yaw1, pitch1, yaw2, pitch2):
    p1, p2 = math.radians(pitch1), math.radians(pitch2)
    dy = math.radians(wrap_yaw(yaw2 - yaw1))
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dy)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))

# 1181 Titres 360 / 1183 Incrustation dans environnement 360
def place_overlay(yaw, pitch, angular_width_deg, view_yaw=0.0, view_pitch=0.0, view_fov=90.0):
    _num(pitch, -90, 90, "pitch"); _num(angular_width_deg, 1, 180, "angular_width_deg")
    _num(view_fov, 10, 170, "view_fov")
    y = wrap_yaw(yaw)
    dist = angular_distance(view_yaw, view_pitch, y, pitch)
    half = angular_width_deg / 2.0
    return {"yaw": y, "pitch": float(pitch), "angular_width_deg": float(angular_width_deg),
            "distance_from_view_deg": round(dist, 3),
            "visible_in_view": dist - half <= view_fov / 2.0,
            "fully_in_view": dist + half <= view_fov / 2.0,
            "crosses_seam": abs(y) + half > 180.0,
            "near_pole_distortion": abs(pitch) > 60.0}

# 1182 Effets 360
SEAM_SAFE_EFFECTS = {"blur_wrap", "sharpen_wrap", "color_grade", "vignette_spherical", "stabilize_360", "denoise"}
def validate_effect_chain(effects):
    issues = []
    for e in effects:
        if e not in SEAM_SAFE_EFFECTS:
            issues.append(f"effet non sur a la couture/inconnu: {e}")
    return {"ok": not issues, "issues": issues, "count": len(effects)}

# 1184 Audio spatial (panoramique egal-puissance + attenuation distance)
def spatial_audio(azimuth_deg, elevation_deg=0.0, distance_m=1.0):
    _num(elevation_deg, -90, 90, "elevation_deg"); _num(distance_m, 0.1, 1000, "distance_m")
    az = math.radians(wrap_yaw(azimuth_deg))
    # devant=0, droite=+90; derriere replie vers les cotes (stereo sans HRTF)
    pan = math.sin(az)  # -1 gauche .. +1 droite
    angle = (pan + 1.0) * math.pi / 4.0
    att = 1.0 / (1.0 + max(0.0, distance_m - 1.0)) * math.cos(math.radians(elevation_deg))
    return {"pan": round(pan, 4), "left_gain": round(math.cos(angle) * att, 4),
            "right_gain": round(math.sin(angle) * att, 4), "attenuation": round(att, 4),
            "behind": abs(wrap_yaw(azimuth_deg)) > 90.0, "hrtf_required_for_behind": abs(wrap_yaw(azimuth_deg)) > 90.0}

# 1185 Audio ambisonique (FOA AmbiX ACN/SN3D: W,Y,Z,X)
def ambisonic_channels(order):
    if order not in (1, 2, 3):
        raise ValueError("ordre ambisonique 1..3")
    return (order + 1) ** 2

def ambisonic_foa_encode(azimuth_deg, elevation_deg=0.0):
    _num(elevation_deg, -90, 90, "elevation_deg")
    az, el = math.radians(wrap_yaw(azimuth_deg)), math.radians(elevation_deg)
    # AmbiX: W=1/sqrt(2)? convention SN3D W=1; ici SN3D: W=1, X=cos(el)cos(az), Y=cos(el)sin(az), Z=sin(el)
    return {"order": 1, "channels": 4, "layout": "AmbiX ACN/SN3D (W,Y,Z,X)",
            "W": 1.0, "Y": round(math.cos(el) * math.sin(az), 4),
            "Z": round(math.sin(el), 4), "X": round(math.cos(el) * math.cos(az), 4)}

# 1186 Video stereoscopique / 1187 Video 3D
STEREO_LAYOUTS = {"sbs": "side-by-side", "tb": "top-bottom", "anaglyph": "anaglyph", "mono": "mono"}
def stereo_plan(width, height, layout="sbs"):
    if layout not in STEREO_LAYOUTS:
        raise ValueError(f"layout inconnu: {layout}")
    for v, n in ((width, "width"), (height, "height")):
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ValueError(f"{n} entier positif requis")
    if layout == "sbs":
        if width % 2: raise ValueError("largeur paire requise (sbs)")
        eye = (width // 2, height)
    elif layout == "tb":
        if height % 2: raise ValueError("hauteur paire requise (tb)")
        eye = (width, height // 2)
    else:
        eye = (width, height)
    filt = {"sbs": "stereo3d=sbsl:ml", "tb": "stereo3d=tbl:ml",
            "anaglyph": "stereo3d=sbsl:arbg", "mono": None}[layout]
    return {"layout": layout, "eye_width": eye[0], "eye_height": eye[1],
            "ffmpeg_filter_plan": filt, "rendered": False}

# 1188 Gestion profondeur stereoscopique
def depth_from_disparity(disparity_px, baseline_m=0.065, focal_px=1000.0, frame_width_px=1920):
    _num(baseline_m, 0.01, 1.0, "baseline_m"); _num(focal_px, 1, 100000, "focal_px")
    if isinstance(frame_width_px, bool) or not isinstance(frame_width_px, int) or frame_width_px <= 0:
        raise ValueError("frame_width_px entier positif")
    if disparity_px == 0:
        return {"depth_m": None, "at_infinity": True, "disparity_pct_width": 0.0, "comfort_ok": True}
    depth = baseline_m * focal_px / abs(disparity_px)
    pct = abs(disparity_px) / frame_width_px * 100.0
    return {"depth_m": round(depth, 3), "at_infinity": False,
            "disparity_pct_width": round(pct, 3),
            "comfort_ok": pct <= 3.0,  # budget confort usuel ~3% largeur
            "in_front_of_screen": disparity_px > 0}
