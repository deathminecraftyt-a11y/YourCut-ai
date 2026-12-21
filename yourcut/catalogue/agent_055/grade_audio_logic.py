"""Agent 055 — logique pure étalonnage avancé + enregistrement audio (stdlib).

Skills: video-creator-ai (phases séparées, voix en dernier, QA -16 LUFS /
crête <= -1,5 dBFS, rien publié sans accord) + in-this-town-qa-video
(preuve exécutée, lister le non-vérifié, jamais publier sans accord).
Aucun shell, aucun chemin libre: asset_id / device_id opaques seulement.
Ne remplace ni FilmCraft (lumetri/masks/voiceover) ni SoundCraft
(file.import_audio, mix.record_arm, transport.record): couche de
validation/planification testable sans GUI ni matériel.
"""
import colorsys, hashlib, json, math

AUDIO_FORMATS = {"wav", "mp3", "flac", "m4a", "aac", "ogg", "aiff"}
SAMPLE_RATES = {44100, 48000, 88200, 96000}

def _pixels(pixels, width):
    px = [tuple(p) for p in pixels]
    if not px or width <= 0 or len(px) % width:
        raise ValueError("pixels/width invalides")
    for p in px:
        if len(p) != 3 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in p):
            raise ValueError(f"pixel invalide: {p!r}")
    return px

def _clamp255(v): return max(0, min(255, round(v)))

# 476 — Réduction du bruit temporel (protection mouvement)
def temporal_denoise(frames, width, strength=0.5, motion_threshold=24):
    if not 0 < strength <= 1: raise ValueError("strength hors (0,1]")
    if motion_threshold < 0: raise ValueError("motion_threshold < 0")
    fr = [_pixels(f, width) for f in frames]
    if len(fr) < 2: raise ValueError("au moins 2 images")
    if len({len(f) for f in fr}) != 1: raise ValueError("images de tailles différentes")
    out, prev, blended, protected = [fr[0]], fr[0], 0, 0
    for cur in fr[1:]:
        nxt = []
        for c, p in zip(cur, prev):
            if max(abs(c[i]-p[i]) for i in range(3)) <= motion_threshold:
                nxt.append(tuple(_clamp255(c[i]*(1-strength)+p[i]*strength) for i in range(3)))
                blended += 1
            else:
                nxt.append(c); protected += 1
        out.append(nxt); prev = nxt
    return {"frames": out, "blended_pixels": blended, "motion_protected_pixels": protected}

# 478 — Masques colorimétriques (poids 0..1, feather sur la teinte)
def color_mask(pixels, width, hue_center_deg, hue_range_deg, sat_min=0.2, feather_deg=10):
    if not 0 <= hue_center_deg < 360 or not 0 < hue_range_deg <= 360: raise ValueError("teinte/plage invalide")
    if not 0 <= sat_min <= 1 or feather_deg < 0: raise ValueError("sat_min/feather invalide")
    weights = []
    for r, g, b in _pixels(pixels, width):
        h, _l, s = colorsys.rgb_to_hls(r/255, g/255, b/255)
        if s < sat_min:
            weights.append(0.0); continue
        dist = min(abs(h*360-hue_center_deg), 360-abs(h*360-hue_center_deg))
        half = hue_range_deg/2
        if dist <= half: w = 1.0
        elif feather_deg and dist <= half+feather_deg: w = 1-(dist-half)/feather_deg
        else: w = 0.0
        weights.append(round(w, 4))
    return {"weights": weights, "selected": sum(1 for w in weights if w > 0),
            "coverage_ratio": round(sum(weights)/len(weights), 4)}

# 477 — Netteté sélective (unsharp pondéré par masque)
def selective_sharpen(pixels, width, amount=0.5, mask_weights=None):
    if not 0 <= amount <= 2: raise ValueError("amount hors [0,2]")
    px = _pixels(pixels, width); height = len(px)//width
    wts = [1.0]*len(px) if mask_weights is None else list(mask_weights)
    if len(wts) != len(px) or any(not 0 <= w <= 1 for w in wts): raise ValueError("masque invalide")
    out, touched = [], 0
    for y in range(height):
        for x in range(width):
            i = y*width+x
            neigh = [px[yy*width+xx] for yy in range(max(0,y-1), min(height,y+2))
                     for xx in range(max(0,x-1), min(width,x+2))]
            blur = [sum(p[c] for p in neigh)/len(neigh) for c in range(3)]
            k = amount*wts[i]
            if k: touched += 1
            out.append(tuple(_clamp255(px[i][c]+k*(px[i][c]-blur[c])) for c in range(3)))
    return {"pixels": out, "touched": touched}

# 479 — Suivi des corrections (interpolation des keyframes de masque suivi)
def tracked_correction(keyframes, frame_count):
    """keyframes: [(frame, dx, dy), ...] triés; retourne offset par image."""
    if frame_count <= 0: raise ValueError("frame_count <= 0")
    kf = sorted((int(f), float(dx), float(dy)) for f, dx, dy in keyframes)
    if not kf or kf[0][0] < 0 or kf[-1][0] >= frame_count: raise ValueError("keyframe hors plage")
    if len({f for f, _, _ in kf}) != len(kf): raise ValueError("keyframe dupliquée")
    offsets = []
    for frame in range(frame_count):
        if frame <= kf[0][0]: offsets.append((kf[0][1], kf[0][2])); continue
        if frame >= kf[-1][0]: offsets.append((kf[-1][1], kf[-1][2])); continue
        for (f0,x0,y0),(f1,x1,y1) in zip(kf, kf[1:]):
            if f0 <= frame <= f1:
                t = (frame-f0)/(f1-f0)
                offsets.append((round(x0+(x1-x0)*t,4), round(y0+(y1-y0)*t,4))); break
    return {"offsets": offsets, "keyframes": len(kf),
            "max_step_px": round(max((math.hypot(b[0]-a[0], b[1]-a[1])
                                      for a,b in zip(offsets, offsets[1:])), default=0.0), 4)}

# 480 — Versions d'étalonnage (snapshots immuables hashés + diff)
def grade_version_create(versions, name, params):
    if not name or not isinstance(params, dict) or not params: raise ValueError("nom/params requis")
    if any(v["name"] == name for v in versions): raise ValueError("version déjà existante")
    snap = json.loads(json.dumps(params, sort_keys=True))  # copie profonde
    digest = hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).hexdigest()
    return versions + [{"name": name, "params": snap, "sha256": digest}]

def grade_version_diff(versions, name_a, name_b):
    by = {v["name"]: v["params"] for v in versions}
    if name_a not in by or name_b not in by: raise ValueError("version inconnue")
    a, b = by[name_a], by[name_b]
    return {k: {"from": a.get(k), "to": b.get(k)} for k in sorted(set(a)|set(b)) if a.get(k) != b.get(k)}

# 481 — Importation audio (plan validé, asset_id confiné)
def audio_import_plan(asset_id, fmt, sample_rate, channels, duration_s, target_track_kind="audio"):
    if not asset_id or "/" in asset_id or "\\" in asset_id: raise ValueError("asset_id opaque requis")
    fmt = str(fmt).lower().lstrip(".")
    if fmt not in AUDIO_FORMATS: raise ValueError(f"format audio non accepté: {fmt}")
    if sample_rate not in SAMPLE_RATES: raise ValueError("sample_rate non supporté")
    if channels not in (1, 2, 6): raise ValueError("channels hors {1,2,6}")
    if duration_s <= 0: raise ValueError("duration_s <= 0")
    if target_track_kind != "audio": raise ValueError("piste cible non audio")
    return {"asset_id": asset_id, "format": fmt, "sample_rate": sample_rate,
            "channels": channels, "duration_s": duration_s,
            "resample_needed": sample_rate != 48000, "approval": "enhanced"}

# 482 — Enregistrement vocal (plan + QA de prise, seuils video-creator-ai)
def voice_recording_plan(track_id, record_point_s, preroll_s=2.0, punch_out_s=None, count_in_beats=0):
    if not track_id or record_point_s < 0 or preroll_s < 0: raise ValueError("piste/points invalides")
    if punch_out_s is not None and punch_out_s <= record_point_s: raise ValueError("punch_out <= record_point")
    if count_in_beats < 0: raise ValueError("count_in_beats < 0")
    return {"track_id": track_id, "capture_start_s": max(0.0, record_point_s-preroll_s),
            "record_point_s": record_point_s, "punch_out_s": punch_out_s,
            "count_in_beats": count_in_beats, "keeps_preroll_audio": False,
            "approval": "plan"}

def analyze_voice_take(samples, sample_rate=48000):
    if not samples or sample_rate not in SAMPLE_RATES: raise ValueError("échantillons/rate invalides")
    if any(not -1.0 <= s <= 1.0 for s in samples): raise ValueError("échantillon hors [-1,1]")
    peak = max(abs(s) for s in samples)
    peak_dbfs = round(20*math.log10(peak), 2) if peak else None
    silence = sum(1 for s in samples if abs(s) < 0.001)/len(samples)
    return {"duration_s": round(len(samples)/sample_rate, 4), "peak_dbfs": peak_dbfs,
            "silence_ratio": round(silence, 4),
            "qa_ok": bool(peak and peak_dbfs <= -1.5 and silence < 0.9),
            "qa_notes": "cible mix -16 LUFS / crête <= -1,5 dBFS (video-creator-ai); écoute humaine non faite"}

# 483 — Micro direct (matériel + permission OS + approbation explicite)
def mic_capture_plan(device_id, permission_granted=False, user_approved=False, sample_rate=48000):
    if not device_id or "/" in device_id: raise ValueError("device_id opaque requis")
    if sample_rate not in SAMPLE_RATES: raise ValueError("sample_rate non supporté")
    blockers = []
    if not permission_granted: blockers.append("permission micro OS non accordée")
    if not user_approved: blockers.append("approbation explicite d'enregistrement requise")
    return {"device_id": device_id, "sample_rate": sample_rate,
            "ready": not blockers, "blockers": blockers, "approval": "enhanced"}

# 484 — Enregistrement multipiste (pistes armées, entrées sans conflit)
def multitrack_record_plan(tracks, sample_rate=48000, max_tracks=16):
    if sample_rate not in SAMPLE_RATES: raise ValueError("sample_rate non supporté")
    armed = [t for t in tracks if t.get("armed")]
    if not armed: raise ValueError("aucune piste armée")
    if len(armed) > max_tracks: raise ValueError("trop de pistes armées")
    seen_inputs, seen_ids = {}, set()
    for t in armed:
        if t.get("kind") != "audio": raise ValueError("piste armée non audio")
        if t["track_id"] in seen_ids: raise ValueError("track_id dupliqué")
        seen_ids.add(t["track_id"])
        inp = t.get("input_channel")
        if inp is None or int(inp) < 1: raise ValueError("input_channel requis >= 1")
        if inp in seen_inputs and not t.get("shared_input"): raise ValueError(f"conflit entrée {inp}")
        seen_inputs[inp] = t["track_id"]
    return {"armed_track_ids": [t["track_id"] for t in armed],
            "input_channels": sorted(seen_inputs), "sample_rate": sample_rate,
            "approval": "enhanced"}
