"""Agent 142 — détection QC (ids 1241-1249), logique pure testée.

Consolide les seuils déjà prouvés dans yourcut/qa/analyze.py (LUFS,
true peak, clipping, codec, piste audio absente, decode_error),
yourcut/captions/captions_job.py (safe-zone sous-titres) et
yourcut/core/read_tools.py (_bundle_qa_checks : assets manquants).
Aucun média lu ici : entrées = mesures déjà extraites (ffprobe/ffmpeg).
Non branché MCP/UI.
"""
import math

# Seuils alignés sur qa/presets/shorts-1080x1920-30.json
TARGET_LUFS, TOL_LU, FAIL_TOL_LU, TP_MAX = -14.0, 1.0, 2.0, -1.0
SUPPORTED_VCODECS = {"h264", "hevc", "av1", "vp9", "prores"}
SUPPORTED_ACODECS = {"aac", "mp3", "opus", "pcm_s16le", "flac"}


def _f(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def subtitle_offscreen(cues, width, height, safe_margin_pct=5.0):
    """1241. cue: {id,x,y,w,h} en px. Hors écran = bbox déborde du cadre;
    warn si dans la marge de sécurité. Retourne liste de problèmes."""
    if not (_f(width) and _f(height) and width > 0 and height > 0):
        raise ValueError("dimensions invalides")
    mx, my = width * safe_margin_pct / 100, height * safe_margin_pct / 100
    out = []
    for c in cues or []:
        x, y, w, h = c.get("x"), c.get("y"), c.get("w"), c.get("h")
        if not all(_f(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
            out.append({"id": c.get("id"), "severity": "fail", "code": "subtitle_bbox_invalid"})
        elif x < 0 or y < 0 or x + w > width or y + h > height:
            out.append({"id": c.get("id"), "severity": "fail", "code": "subtitle_offscreen",
                        "overflow_px": round(max(-x, -y, x + w - width, y + h - height), 1)})
        elif x < mx or y < my or x + w > width - mx or y + h > height - my:
            out.append({"id": c.get("id"), "severity": "warn", "code": "subtitle_outside_safe_margin"})
    return out


def audio_errors(probe, decode_returncode=0):
    """1242. probe: dict ffprobe simplifié (acodec,sample_rate,channels,duration_s)."""
    out = []
    if decode_returncode != 0:
        out.append({"severity": "fail", "code": "decode_error"})
    if not probe or not probe.get("acodec"):
        out.append({"severity": "fail", "code": "audio_missing"})
        return out
    if probe.get("sample_rate") not in (44100, 48000, 96000):
        out.append({"severity": "warn", "code": "audio_format",
                    "detail": f"{probe.get('sample_rate')} Hz"})
    if probe.get("channels") not in (1, 2, 6):
        out.append({"severity": "warn", "code": "audio_format",
                    "detail": f"{probe.get('channels')} canaux"})
    if _f(probe.get("duration_s")) and probe["duration_s"] <= 0:
        out.append({"severity": "fail", "code": "audio_duration_invalid"})
    return out


def level_too_high(lufs, true_peak_dbtp, target=TARGET_LUFS):
    """1243."""
    out = []
    if _f(lufs) and lufs - target > TOL_LU:
        out.append({"severity": "warn" if lufs - target <= FAIL_TOL_LU else "fail",
                    "code": "loudness_too_high", "excess_lu": round(lufs - target, 2),
                    "suggested_gain_db": round(target - lufs, 2)})
    if _f(true_peak_dbtp) and true_peak_dbtp > TP_MAX:
        out.append({"severity": "fail" if true_peak_dbtp >= 0 else "warn",
                    "code": "true_peak", "true_peak_dbtp": true_peak_dbtp})
    return out


def level_too_low(lufs, silence_ratio=0.0, target=TARGET_LUFS):
    """1244. lufs None/-inf = piste muette."""
    out = []
    if not _f(lufs):
        out.append({"severity": "fail", "code": "loudness_mute"})
    elif target - lufs > TOL_LU:
        out.append({"severity": "warn" if target - lufs <= FAIL_TOL_LU else "fail",
                    "code": "loudness_too_low", "deficit_lu": round(target - lufs, 2),
                    "suggested_gain_db": round(target - lufs, 2)})
    if _f(silence_ratio) and silence_ratio >= 0.99:
        out.append({"severity": "fail", "code": "silence_full"})
    elif _f(silence_ratio) and silence_ratio > 0.5:
        out.append({"severity": "warn", "code": "silence_majority"})
    return out


def saturation(peak_db, clipped_samples=0, total_samples=0):
    """1245. Écrêtage : peak >= 0 dB (qa/analyze) ou échantillons clippés."""
    out = []
    ratio = clipped_samples / total_samples if total_samples else 0.0
    if (_f(peak_db) and peak_db >= 0) or ratio > 0.001:
        out.append({"severity": "fail", "code": "clipping",
                    "peak_db": peak_db, "clipped_ratio": round(ratio, 6)})
    elif (_f(peak_db) and peak_db > -0.3) or ratio > 0:
        out.append({"severity": "warn", "code": "near_clipping",
                    "peak_db": peak_db, "clipped_ratio": round(ratio, 6)})
    return out


def parasitic_noise(noise_floor_dbfs, signal_rms_dbfs=None, hum_band_dbfs=None):
    """1246. Bruit de fond mesuré en fenêtre sans voix (cf. dialogue.py).
    SNR < 20 dB = warn, < 10 = fail; ronflement proche du signal = warn."""
    out = []
    if not _f(noise_floor_dbfs):
        return [{"severity": "warn", "code": "noise_unmeasured"}]
    if _f(signal_rms_dbfs):
        snr = signal_rms_dbfs - noise_floor_dbfs
        if snr < 10:
            out.append({"severity": "fail", "code": "noise_snr_low", "snr_db": round(snr, 1)})
        elif snr < 20:
            out.append({"severity": "warn", "code": "noise_snr_low", "snr_db": round(snr, 1)})
    elif noise_floor_dbfs > -45:
        out.append({"severity": "warn", "code": "noise_floor_high",
                    "noise_floor_dbfs": noise_floor_dbfs})
    if _f(hum_band_dbfs) and hum_band_dbfs > noise_floor_dbfs + 6:
        out.append({"severity": "warn", "code": "hum_detected",
                    "hum_band_dbfs": hum_band_dbfs})
    return out


def missing_tracks(expected, present):
    """1247. expected/present: dict type->nombre (video/audio/subtitle)."""
    out = []
    for kind, n in (expected or {}).items():
        have = (present or {}).get(kind, 0)
        if have < n:
            out.append({"severity": "fail", "code": f"{kind}_track_missing",
                        "expected": n, "present": have})
    return out


def missing_images(clips, assets):
    """1248. clips: [{id,asset,kind}], assets: [{id,online}]."""
    by_id = {a.get("id"): a for a in assets or []}
    out = []
    for c in clips or []:
        if c.get("kind") not in (None, "image", "video"):
            continue
        a = by_id.get(c.get("asset"))
        if c.get("asset") and a is None:
            out.append({"severity": "fail", "code": "image_missing", "clip": c.get("id")})
        elif a is not None and not a.get("online", True):
            out.append({"severity": "warn", "code": "image_offline", "clip": c.get("id")})
    return out


def codec_errors(probe, expected_vcodec=None, expected_acodec=None, decode_returncode=0):
    """1249."""
    out = []
    if decode_returncode != 0:
        out.append({"severity": "fail", "code": "decode_error"})
    v, a = (probe or {}).get("vcodec"), (probe or {}).get("acodec")
    if v and v not in SUPPORTED_VCODECS:
        out.append({"severity": "warn", "code": "vcodec_unsupported", "codec": v})
    if a and a not in SUPPORTED_ACODECS:
        out.append({"severity": "warn", "code": "acodec_unsupported", "codec": a})
    if expected_vcodec and v != expected_vcodec:
        out.append({"severity": "fail", "code": "codec_mismatch",
                    "detail": f"vidéo {v} contre {expected_vcodec}"})
    if expected_acodec and a != expected_acodec:
        out.append({"severity": "fail", "code": "codec_mismatch",
                    "detail": f"audio {a} contre {expected_acodec}"})
    return out


def qc_report(measurements):
    """Agrège 1241-1249; status pass/warn/fail comme qa/analyze._finish."""
    m = measurements or {}
    checks = []
    for fid, fn, args in [
        (1241, subtitle_offscreen, (m.get("cues"), m.get("width", 1080), m.get("height", 1920))),
        (1242, audio_errors, (m.get("probe"), m.get("decode_returncode", 0))),
        (1243, level_too_high, (m.get("lufs"), m.get("true_peak_dbtp"))),
        (1244, level_too_low, (m.get("lufs"), m.get("silence_ratio", 0.0))),
        (1245, saturation, (m.get("peak_db"), m.get("clipped_samples", 0), m.get("total_samples", 0))),
        (1246, parasitic_noise, (m.get("noise_floor_dbfs"), m.get("signal_rms_dbfs"), m.get("hum_band_dbfs"))),
        (1247, missing_tracks, (m.get("expected_tracks"), m.get("present_tracks"))),
        (1248, missing_images, (m.get("clips"), m.get("assets"))),
        (1249, codec_errors, (m.get("probe"), m.get("expected_vcodec"),
                              m.get("expected_acodec"), m.get("decode_returncode", 0))),
    ]:
        for c in fn(*args):
            checks.append({"feature_id": fid, **c})
    sev = {"ok": 0, "warn": 1, "fail": 2}
    worst = max((sev[c["severity"]] for c in checks), default=0)
    return {"status": {0: "pass", 1: "warn", 2: "fail"}[worst], "checks": checks,
            "unverified": ["média réel non lu par ce module",
                           "sous-titres incrustés (OCR) non détectés",
                           "non branché MCP/UI"]}
