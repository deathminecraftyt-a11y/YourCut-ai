"""Agent 141 catalogue (ids 1233-1240): QC detection pure logic.

Stdlib only, no I/O/shell/secrets. Host layer extracts per-frame metrics
(mean luma/RGB, Laplacian variance), subject/text boxes (detector/OCR) and
speech segments (VAD/ASR, cf. video-sound-design: measure, never claim to
have listened/watched) and passes plain dicts here. Every result carries
``unverified``: thresholds are heuristics, intentional effects (fade, flash,
rack focus, stylised crop) must be declared by caller, not guessed.
Critic-loop guards: bool/NaN/inf rejected, inputs sorted, empty -> no issue.
"""
from __future__ import annotations
import math, re, statistics

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
UNVERIFIED = ["visionnage complet sur appareil reel",
              "seuils heuristiques a calibrer sur rushes reels",
              "effets intentionnels non declares (fondu/flash/rack-focus)"]

def _num(v, name, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} hors bornes [{lo},{hi}]")
    return float(v)

def _samples(samples, key, lo, hi):
    if not isinstance(samples, (list, tuple)) or len(samples) > 100000:
        raise ValueError("samples: liste <=100000")
    out = []
    for s in samples:
        if not isinstance(s, dict):
            raise ValueError("sample: objet attendu")
        out.append({"t_s": _num(s.get("t_s"), "t_s", 0, 86400),
                    key: s.get(key), "shot_id": s.get("shot_id")})
        if key != "mean_rgb":
            out[-1][key] = _num(s.get(key), key, lo, hi)
    return sorted(out, key=lambda s: s["t_s"])

def _issue(code, t_s, detail, severity="warn"):
    return {"code": code, "severity": severity, "at_s": round(t_s, 3), "detail_fr": detail}

def _wrap(issues):
    return {"issues": issues, "unverified": list(UNVERIFIED)}

def brightness_jumps(samples, threshold=0.25):
    """1233: |delta mean_luma| >= threshold between consecutive samples."""
    _num(threshold, "threshold", 0.01, 1)
    s = _samples(samples, "mean_luma", 0, 1)
    return _wrap([_issue("brightness_jump", b["t_s"],
                  f"Luminosite {a['mean_luma']:.2f}->{b['mean_luma']:.2f}")
                  for a, b in zip(s, s[1:]) if abs(b["mean_luma"] - a["mean_luma"]) >= threshold])

def color_shifts(samples, threshold=0.30):
    """1234: euclidean delta of mean_rgb (each 0..1) >= threshold."""
    _num(threshold, "threshold", 0.01, 1.8)
    s = _samples(samples, "mean_rgb", 0, 1)
    for x in s:
        rgb = x["mean_rgb"]
        if not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
            raise ValueError("mean_rgb: 3 composantes")
        x["mean_rgb"] = [_num(c, "mean_rgb", 0, 1) for c in rgb]
    out = []
    for a, b in zip(s, s[1:]):
        d = math.dist(a["mean_rgb"], b["mean_rgb"])
        if d >= threshold:
            out.append(_issue("color_shift", b["t_s"], f"Variation couleur distance {d:.2f}"))
    return _wrap(out)

def sharpness_issues(samples, min_variance=50.0):
    """1235: Laplacian variance below min_variance (absolute, resolution-dep.)."""
    _num(min_variance, "min_variance", 0, 1e7)
    s = _samples(samples, "laplacian_var", 0, 1e9)
    return _wrap([_issue("low_sharpness", x["t_s"],
                  f"Nettete variance {x['laplacian_var']:.1f} < {min_variance:g}")
                  for x in s if x["laplacian_var"] < min_variance])

def blurry_shots(samples, min_variance=50.0, min_fraction=0.6):
    """1236: shot where >=min_fraction of samples are below min_variance."""
    _num(min_variance, "min_variance", 0, 1e7); _num(min_fraction, "min_fraction", 0.01, 1)
    s = _samples(samples, "laplacian_var", 0, 1e9)
    shots = {}
    for x in s:
        if not isinstance(x["shot_id"], str) or not _ID.match(x["shot_id"]):
            raise ValueError("shot_id invalide")
        shots.setdefault(x["shot_id"], []).append(x)
    out = []
    for sid, xs in sorted(shots.items()):
        frac = sum(x["laplacian_var"] < min_variance for x in xs) / len(xs)
        if frac >= min_fraction:
            out.append({**_issue("blurry_shot", xs[0]["t_s"],
                        f"Plan {sid}: {frac:.0%} d'images floues"), "shot_id": sid})
    return _wrap(out)

def _box(b):
    if not isinstance(b, dict):
        raise ValueError("box: objet attendu")
    bid = b.get("id")
    if not isinstance(bid, str) or not _ID.match(bid):
        raise ValueError("box.id invalide")
    return {"id": bid, "t_s": _num(b.get("t_s", 0), "t_s", 0, 86400),
            "x": _num(b.get("x"), "x", -1, 2), "y": _num(b.get("y"), "y", -1, 2),
            "w": _num(b.get("w"), "w", 0.001, 2), "h": _num(b.get("h"), "h", 0.001, 2)}

def framing_errors(boxes, margin=0.02):
    """1237: subject box inside frame but violating safe margin / headroom."""
    _num(margin, "margin", 0, 0.25)
    out = []
    for raw in boxes or []:
        b = _box(raw)
        if b["x"] < 0 or b["y"] < 0 or b["x"] + b["w"] > 1 or b["y"] + b["h"] > 1:
            continue  # cut subject, handled by cut_subjects
        sides = [s for s, hit in (("gauche", b["x"] < margin), ("haut", b["y"] < margin),
                 ("droite", b["x"] + b["w"] > 1 - margin), ("bas", b["y"] + b["h"] > 1 - margin)) if hit]
        if sides:
            out.append({**_issue("framing_margin", b["t_s"],
                        f"Sujet {b['id']} trop pres du bord: {'/'.join(sides)}"), "box_id": b["id"]})
    return _wrap(out)

def cut_subjects(boxes):
    """1238: subject box extending outside frame; reports outside fraction."""
    out = []
    for raw in boxes or []:
        b = _box(raw)
        ix = max(0.0, min(b["x"] + b["w"], 1) - max(b["x"], 0))
        iy = max(0.0, min(b["y"] + b["h"], 1) - max(b["y"], 0))
        outside = 1 - (ix * iy) / (b["w"] * b["h"])
        if outside > 0.001:
            out.append({**_issue("subject_cut", b["t_s"],
                        f"Sujet {b['id']} coupe: {outside:.0%} hors cadre",
                        "fail" if outside >= 0.25 else "warn"),
                        "box_id": b["id"], "outside_fraction": round(outside, 3)})
    return _wrap(out)

def unreadable_text(texts, min_height=0.025, min_contrast=4.5, max_cps=20.0):
    """1239: too small (<2.5% height, aligns previews.py), low contrast, too fast."""
    _num(min_height, "min_height", 0.001, 0.5); _num(min_contrast, "min_contrast", 1, 21)
    _num(max_cps, "max_cps", 1, 100)
    out = []
    for raw in texts or []:
        b = _box(raw)
        contrast = _num(raw.get("contrast_ratio", 21), "contrast_ratio", 1, 21)
        dur = _num(raw.get("duration_s", 1), "duration_s", 0.01, 86400)
        chars = raw.get("chars", 0)
        if isinstance(chars, bool) or not isinstance(chars, int) or not 0 <= chars <= 10000:
            raise ValueError("chars invalide")
        reasons = []
        if b["h"] < min_height: reasons.append(f"hauteur {b['h']:.1%}")
        if contrast < min_contrast: reasons.append(f"contraste {contrast:.1f}")
        if chars / dur > max_cps: reasons.append(f"{chars/dur:.0f} car/s")
        if reasons:
            out.append({**_issue("text_unreadable", b["t_s"],
                        f"Texte {b['id']} illisible: {', '.join(reasons)}"), "box_id": b["id"]})
    return _wrap(out)

def subtitle_sync_issues(cues, speech, tolerance_s=0.4):
    """1240: cue start vs nearest speech-segment start beyond tolerance.

    Median offset reported (systematic shift vs isolated cue, critic-loop).
    """
    _num(tolerance_s, "tolerance_s", 0.01, 10)
    starts = sorted(_num(s.get("start_s") if isinstance(s, dict) else None,
                           "speech.start_s", 0, 86400) for s in speech or [])
    if not starts:
        return _wrap([_issue("subtitle_no_speech_ref", 0,
                      "Aucun segment de parole: synchronisation non verifiable")]) if cues else _wrap([])
    out, offsets = [], []
    for c in cues or []:
        if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not _ID.match(c["id"]):
            raise ValueError("cue.id invalide")
        start = _num(c.get("start_s"), "cue.start_s", 0, 86400)
        nearest = min(starts, key=lambda v: abs(v - start))
        offsets.append(start - nearest)
        if abs(start - nearest) > tolerance_s:
            out.append({**_issue("subtitle_desync", start,
                        f"Sous-titre {c['id']} decale de {start-nearest:+.2f}s"),
                        "cue_id": c["id"], "offset_s": round(start - nearest, 3)})
    result = _wrap(out)
    result["median_offset_s"] = round(statistics.median(offsets), 3) if offsets else None
    return result

TOOLS = {1233: "yourcut.qc_brightness_jumps", 1234: "yourcut.qc_color_shifts",
         1235: "yourcut.qc_sharpness", 1236: "yourcut.qc_blurry_shots",
         1237: "yourcut.qc_framing", 1238: "yourcut.qc_cut_subjects",
         1239: "yourcut.qc_text_legibility", 1240: "yourcut.qc_subtitle_sync"}

def validate_tool_call(tool, project_id):
    if tool not in TOOLS.values():
        raise ValueError("unknown tool")
    if not isinstance(project_id, str) or not _ID.match(project_id):
        raise ValueError("invalid project_id")
    return {"tool": tool, "project_id": project_id, "approval": "none_read"}
