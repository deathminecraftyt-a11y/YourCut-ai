"""Agent 128 (1118-1126): broadcast/cinéma, logique pure non branchée UI/MCP.

Aucune preuve bout en bout revendiquée: modèles de montage par genre,
organisation des rushes, journal/script de tournage et synchronisation
(timecode ou pic audio) calculés sur métadonnées fournies par l'appelant.
"""
from __future__ import annotations
import math, re
from collections import Counter, defaultdict

_TEMPLATES = {
    "reportage": {"tracks": ["video", "interview", "voiceover", "ambience", "music", "captions"],
                  "checks": ["lower_thirds", "loudness_broadcast", "captions", "rights"]},
    "sport": {"tracks": ["video", "replay", "scorebug", "commentary", "crowd", "captions"],
              "checks": ["scorebug_sync", "replay_markers", "loudness_broadcast", "rights"]},
    "spectacle": {"tracks": ["wide", "closeups", "stage_audio", "audience", "captions"],
                  "checks": ["multicam_sync", "audio_phase", "captions", "rights"]},
    "podcast_video": {"tracks": ["host_cam", "guest_cam", "screen", "mic_host", "mic_guest", "captions"],
                      "checks": ["speaker_cuts", "silence_trim", "loudness_-16LUFS", "captions"]},
    "film_multicam": {"tracks": ["cam_a", "cam_b", "cam_c", "boom", "lavs", "music", "captions"],
                      "checks": ["multicam_sync", "continuity", "color_match", "captions"]},
}

def template_plan(kind: str) -> dict:
    """Modèle de timeline par genre (1118-1122); inconnu = refus explicite."""
    if kind not in _TEMPLATES:
        raise ValueError(f"genre inconnu: {kind!r} (attendu {sorted(_TEMPLATES)})")
    t = _TEMPLATES[kind]
    return {"kind": kind, "tracks": list(t["tracks"]), "checks": list(t["checks"]),
            "captions_required": "captions" in t["tracks"]}

def organize_rushes(rushes: list[dict]) -> dict:
    """1123: regroupe par scène/caméra, signale métadonnées manquantes/doublons."""
    issues, groups, hashes = [], defaultdict(list), Counter()
    for r in rushes:
        rid = r.get("id", "?")
        for field in ("scene", "take", "camera", "timecode_start_s"):
            if r.get(field) in (None, ""):
                issues.append(f"{rid}:manque_{field}")
        if r.get("sha256"):
            hashes[r["sha256"]] += 1
        groups[f"{r.get('scene','?')}/{r.get('camera','?')}"].append(rid)
    dupes = sorted(h for h, n in hashes.items() if n > 1)
    selects = [r["id"] for r in rushes if r.get("rating", 0) >= 4 or r.get("circled")]
    return {"ok": not issues and not dupes, "issues": issues, "duplicate_hashes": dupes,
            "groups": dict(groups), "selects": selects, "count": len(rushes)}

def shooting_log(entries: list[dict]) -> dict:
    """1124: journal de tournage — prises cerclées, trous de numérotation par scène."""
    issues, by_scene = [], defaultdict(list)
    for e in entries:
        if e.get("scene") in (None, "") or e.get("take") is None:
            issues.append(f"{e.get('id','?')}:scene_ou_prise_manquante"); continue
        by_scene[e["scene"]].append(e)
    gaps = {}
    for scene, es in by_scene.items():
        takes = sorted(e["take"] for e in es)
        missing = [t for t in range(takes[0], takes[-1] + 1) if t not in takes]
        if missing: gaps[str(scene)] = missing
        if len(takes) != len(set(takes)): issues.append(f"scene_{scene}:prise_en_double")
    circled = [e["id"] for e in entries if e.get("circled")]
    return {"ok": not issues and not gaps, "issues": issues, "take_gaps": gaps,
            "circled": circled, "scenes": sorted(by_scene, key=str)}

_HEADING = re.compile(r"^(INT\.|EXT\.|INT/EXT\.)\s+(.+?)(?:\s+-\s+(.+))?$", re.I)

def script_breakdown(scenes: list[dict], *, words_per_minute: float = 150) -> dict:
    """1125: dépouillement — en-tête INT/EXT, durée estimée du dialogue, lieux."""
    if words_per_minute <= 0: raise ValueError("débit de parole invalide")
    issues, out, total = [], [], 0.0
    for i, s in enumerate(scenes):
        m = _HEADING.match((s.get("heading") or "").strip())
        if not m:
            issues.append(f"{i}:en_tete_invalide"); loc = None
        else:
            loc = m.group(2).strip()
        words = len((s.get("dialogue") or "").split())
        est = round(words / words_per_minute * 60, 2); total += est
        out.append({"index": i, "location": loc, "dialogue_words": words, "est_dialogue_s": est})
    return {"ok": not issues, "issues": issues, "scenes": out,
            "locations": sorted({s["location"] for s in out if s["location"]}),
            "total_est_dialogue_s": round(total, 2)}

def sync_rushes(clips: list[dict], *, reference_id: str, tolerance_s: float = 0.04) -> dict:
    """1126: offset par timecode de départ, sinon pic audio commun (clap).

    offset_s = instant à retrancher pour aligner sur la référence.
    Dérive signalée si les durées d'un même événement divergent > tolérance
    ou si les fps diffèrent (resync/resample requis, jamais silencieux).
    """
    ref = next((c for c in clips if c.get("id") == reference_id), None)
    if ref is None: raise ValueError("clip de référence absent")
    def anchor(c):
        if c.get("timecode_start_s") is not None: return float(c["timecode_start_s"]), "timecode"
        if c.get("clap_peak_s") is not None: return float(c["clap_peak_s"]), "clap"
        return None, None
    ref_a, ref_m = anchor(ref)
    if ref_a is None: raise ValueError("référence sans timecode ni pic clap")
    out, issues = [], []
    for c in clips:
        a, method = anchor(c)
        if a is None:
            issues.append(f"{c.get('id','?')}:sans_ancre_sync"); continue
        if method != ref_m:
            issues.append(f"{c.get('id','?')}:methode_mixte_{method}_vs_{ref_m}")
        drift = None
        if c.get("duration_s") is not None and ref.get("duration_s") is not None:
            drift = round(abs(float(c["duration_s"]) - float(ref["duration_s"])), 4)
            if drift > tolerance_s and c["id"] != reference_id:
                issues.append(f"{c['id']}:derive_duree_{drift}s")
        if c.get("fps") and ref.get("fps") and c["fps"] != ref["fps"]:
            issues.append(f"{c['id']}:fps_different_{c['fps']}_vs_{ref['fps']}")
        out.append({"id": c["id"], "offset_s": round(a - ref_a, 4), "method": method, "drift_s": drift})
    return {"ok": not issues, "issues": issues, "reference": reference_id, "clips": out}

def multicam_cut_plan(segments: list[dict], *, angles: list[str], max_same_angle_s: float = 30) -> dict:
    """1122: plan de coupe multicam — couverture sans trou/chevauchement."""
    if not angles: raise ValueError("aucun angle")
    issues, prev_end, run_angle, run_len = [], None, None, 0.0
    for s in sorted(segments, key=lambda x: x.get("start_s", 0)):
        if s.get("angle") not in angles: issues.append(f"{s.get('angle')}:angle_inconnu")
        if s.get("end_s", 0) <= s.get("start_s", 0): issues.append("segment_duree_invalide")
        if prev_end is not None and not math.isclose(s["start_s"], prev_end, abs_tol=1e-6):
            issues.append("trou_ou_chevauchement" if s["start_s"] > prev_end else "chevauchement")
        run_len = run_len + (s["end_s"] - s["start_s"]) if s.get("angle") == run_angle else (s["end_s"] - s["start_s"])
        run_angle = s.get("angle")
        if run_len > max_same_angle_s: issues.append(f"{run_angle}:angle_trop_long_{round(run_len,2)}s")
        prev_end = s["end_s"]
    return {"ok": not issues and bool(segments), "issues": issues,
            "duration_s": round(prev_end - min((s['start_s'] for s in segments), default=0), 4) if segments else 0}
