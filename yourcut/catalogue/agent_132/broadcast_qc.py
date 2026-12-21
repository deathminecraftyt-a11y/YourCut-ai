"""Logique pure agent 132 — QC broadcast (ids 1153-1161).

Aucun effet de bord : ni fichier, ni shell, ni chemin. Le moteur reel
existant (yourcut/qa/analyze.py : ffprobe, blackdetect, freezedetect,
silencedetect, loudnorm/astats) mesure ; ce module classe les mesures
en verdicts deterministes et testables, y compris les controles absents
du moteur (coupures audio courtes, synchronisation, plages legales,
porte de diffusion). Rien n'est publie/diffuse automatiquement :
broadcast_gate ne fait que dire pret / bloque, avec les bloqueurs.

Skills : in-this-town-qa-video (regarder en entier, lister le non
verifie, ne jamais publier sans accord) -> chaque verdict porte
``unverified`` ; quantum-royal-glass-style -> verdicts lisibles sans
la seule couleur (libelle FR + severite), style_note dans spec.json.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

__all__ = [
    "audio_levels", "technical_conformity", "classify_intervals",
    "audio_dropouts", "sync_error", "legal_color_ranges",
    "broadcast_gate", "PROFILES",
]

# Profils de diffusion connus (cibles publiques : EBU R128 / ATSC A/85).
PROFILES = {
    "ebu_r128": {"target_lufs": -23.0, "tolerance_lu": 0.5,
                 "true_peak_max_dbtp": -1.0, "sample_rate": 48000},
    "atsc_a85": {"target_lufs": -24.0, "tolerance_lu": 2.0,
                 "true_peak_max_dbtp": -2.0, "sample_rate": 48000},
    "shorts": {"target_lufs": -14.0, "tolerance_lu": 1.0,
               "true_peak_max_dbtp": -1.0, "sample_rate": 48000},
}
_SEV = {"ok": 0, "warn": 1, "fail": 2}
_UNVERIFIED = ["Visionnage complet humain", "Rendu sur l'appareil de Nlox"]


def _num(v: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name}: nombre fini dans [{lo}, {hi}] requis")
    return float(v)


def _profile(name: Any) -> dict:
    if name not in PROFILES:
        raise ValueError(f"profil inconnu: {name!r} "
                         f"(attendu {sorted(PROFILES)})")
    return PROFILES[name]


def _finish(checks: list[dict]) -> dict:
    worst = max((_SEV[c["severity"]] for c in checks), default=0)
    return {"status": {0: "pass", 1: "warn", 2: "fail"}[worst],
            "checks": checks, "unverified": list(_UNVERIFIED)}


def _check(checks, code, severity, detail_fr, start_s=None, end_s=None):
    item = {"code": code, "severity": severity, "detail_fr": detail_fr}
    if start_s is not None:
        item["start_s"] = round(start_s, 3)
    if end_s is not None:
        item["end_s"] = round(end_s, 3)
    checks.append(item)


def audio_levels(integrated_lufs: Any, true_peak_dbtp: Any,
                 profile: Any = "ebu_r128") -> dict:
    """1153 : niveaux audio vs profil. Correction proposee bornee par
    la marge true-peak (jamais de renormalisation silencieuse)."""
    p = _profile(profile)
    checks: list[dict] = []
    if integrated_lufs is None:
        _check(checks, "loudness_off_target", "fail",
               "Loudness non mesurable : piste muette ou absente")
        return {**_finish(checks), "profile": profile,
                "suggested_gain_db": None}
    lufs = _num(integrated_lufs, "integrated_lufs", -70, 0)
    tp = _num(true_peak_dbtp, "true_peak_dbtp", -70, 3)
    diff = lufs - p["target_lufs"]
    if abs(diff) > p["tolerance_lu"]:
        sev = "fail" if abs(diff) > 2 * p["tolerance_lu"] + 1 else "warn"
        _check(checks, "loudness_off_target", sev,
               f"{lufs:.1f} LUFS contre cible {p['target_lufs']:.0f} "
               f"±{p['tolerance_lu']} ({profile})")
    if tp >= 0:
        _check(checks, "true_peak", "fail", f"True peak {tp:.1f} dBTP, ecretage")
    elif tp > p["true_peak_max_dbtp"]:
        _check(checks, "true_peak", "warn",
               f"True peak {tp:.1f} dBTP au-dessus de "
               f"{p['true_peak_max_dbtp']:.0f} dBTP")
    # Gain propose : atteindre la cible sans depasser le plafond TP.
    gain = min(-diff, p["true_peak_max_dbtp"] - tp)
    return {**_finish(checks), "profile": profile,
            "suggested_gain_db": round(gain, 2)}


def technical_conformity(probe: Any, expected: Any) -> dict:
    """1154 : conformite technique probe ffprobe vs profil attendu.
    Champ attendu None = non controle (jamais invente)."""
    if not isinstance(probe, Mapping) or not isinstance(expected, Mapping):
        raise ValueError("probe et expected: objets requis")
    checks: list[dict] = []
    for key in ("width", "height", "vcodec", "acodec", "sample_rate",
                "channels", "fps", "color_space"):
        want = expected.get(key)
        if want is None:
            continue
        got = probe.get(key)
        if got != want:
            _check(checks, f"{key}_mismatch", "fail",
                   f"{key}: {got!r} contre {want!r} attendu")
    if expected.get("audio_required") and not probe.get("acodec"):
        _check(checks, "audio_missing", "fail", "Piste audio attendue absente")
    if probe.get("decode_error"):
        _check(checks, "decode_error", "fail",
               "Decodage complet en erreur (fichier corrompu)")
    if not checks:
        _check(checks, "conformity", "ok", "Conforme au profil attendu")
    return _finish(checks)


def classify_intervals(kind: Any, intervals: Any, duration_s: Any,
                       intentional: Any = None) -> dict:
    """1155/1156/1157 : noirs, gels, silences mesures par le moteur
    (blackdetect/freezedetect/silencedetect) classes avec les memes
    regles que yourcut/qa/analyze.py ; intentionnel declare = ok."""
    if kind not in ("black", "freeze", "silence"):
        raise ValueError("kind: black, freeze ou silence")
    duration = _num(duration_s, "duration_s", 0.001, 86400)
    if not isinstance(intervals, Sequence) or isinstance(intervals, (str, bytes)) \
            or len(intervals) > 10000:
        raise ValueError("intervals: liste de 10000 maximum")
    declared = []
    for it in intentional or []:
        if not isinstance(it, Mapping):
            raise ValueError("intentional: objets {start_s, end_s} requis")
        declared.append((_num(it.get("start_s"), "start_s", 0, duration),
                         _num(it.get("end_s"), "end_s", 0, duration)))
    checks: list[dict] = []
    for iv in intervals:
        if not isinstance(iv, Mapping):
            raise ValueError("intervals: objets {start_s, end_s} requis")
        start = _num(iv.get("start_s"), "start_s", 0, duration)
        end = _num(iv.get("end_s"), "end_s", 0, duration)
        if end <= start:
            raise ValueError("end_s doit depasser start_s")
        length = end - start
        if any(min(end, e) - max(start, s) >= 0.8 * length
               for s, e in declared):
            _check(checks, f"{kind}_interval", "ok",
                   "Intervalle intentionnel declare", start, end)
        elif kind == "silence" and length >= duration - 0.1:
            _check(checks, "silence", "fail",
                   "Piste entierement silencieuse", start, end)
        elif kind == "black" and (length >= 2.0 or start <= 0.05
                                  or end >= duration - 0.05):
            _check(checks, "black_interval", "fail",
                   f"Plan noir de {length:.1f} s", start, end)
        else:
            label = {"black": "Plan noir", "freeze": "Image gelee",
                     "silence": "Silence"}[kind]
            _check(checks, f"{kind}_interval", "warn",
                   f"{label} de {length:.1f} s", start, end)
    return _finish(checks)


def audio_dropouts(windows: Any, *, drop_db: Any = 30.0,
                   max_dropout_s: Any = 0.5) -> dict:
    """1158 : coupures audio courtes, distinctes des silences longs.
    Entree : fenetres RMS {start_s, end_s, rms_db} contigues mesurees
    par le moteur ; une coupure = chute >= drop_db, duree <=
    max_dropout_s, entouree de signal des deux cotes."""
    drop = _num(drop_db, "drop_db", 6, 90)
    max_dur = _num(max_dropout_s, "max_dropout_s", 0.01, 5)
    if not isinstance(windows, Sequence) or isinstance(windows, (str, bytes)) \
            or not 1 <= len(windows) <= 100000:
        raise ValueError("windows: liste de 1 a 100000 fenetres")
    parsed = []
    for w in windows:
        if not isinstance(w, Mapping):
            raise ValueError("windows: objets {start_s, end_s, rms_db}")
        parsed.append((_num(w.get("start_s"), "start_s", 0, 86400),
                       _num(w.get("end_s"), "end_s", 0, 86400),
                       _num(w.get("rms_db"), "rms_db", -120, 0)))
    checks: list[dict] = []
    for i in range(1, len(parsed) - 1):
        start, end, rms = parsed[i]
        prev_rms, next_rms = parsed[i - 1][2], parsed[i + 1][2]
        if end - start <= max_dur and prev_rms - rms >= drop \
                and next_rms - rms >= drop:
            _check(checks, "audio_dropout", "fail",
                   f"Coupure audio de {end - start:.2f} s "
                   f"(chute {min(prev_rms, next_rms) - rms:.0f} dB)",
                   start, end)
    return _finish(checks)


def sync_error(offset_ms: Any, drift_ms_per_min: Any = 0.0,
               duration_s: Any = 0.0) -> dict:
    """1159 : synchronisation A/V. Seuils usuels broadcast : imperceptible
    <= 40 ms, genant > 80 ms ; derive projetee en fin de programme."""
    offset = _num(offset_ms, "offset_ms", -10000, 10000)
    drift = _num(drift_ms_per_min, "drift_ms_per_min", -1000, 1000)
    duration = _num(duration_s, "duration_s", 0, 86400)
    end_offset = offset + drift * duration / 60.0
    worst = max(abs(offset), abs(end_offset))
    checks: list[dict] = []
    if worst > 80:
        _check(checks, "av_sync", "fail",
               f"Desync A/V {offset:+.0f} ms (fin {end_offset:+.0f} ms)")
    elif worst > 40:
        _check(checks, "av_sync", "warn",
               f"Desync A/V {offset:+.0f} ms (fin {end_offset:+.0f} ms)")
    else:
        _check(checks, "av_sync", "ok",
               f"Sync A/V {offset:+.0f} ms, dans la tolerance")
    # Correction : retarder l'audio si l'image est en avance (offset>0
    # = audio en retard, convention documentee dans spec.json).
    return {**_finish(checks), "end_offset_ms": round(end_offset, 1),
            "suggested_audio_delay_ms": round(-offset, 1)}


def legal_color_ranges(illegal_pct: Any, *, warn_pct: Any = 0.1,
                       fail_pct: Any = 1.0, range_kind: Any = "limited"
                       ) -> dict:
    """1160 : plages legales. Entree : % de pixels hors plage mesure
    par le moteur (signalstats/histogramme YUV) pour la plage declaree
    (limited 16-235 / full 0-255) ; ce module ne mesure pas l'image."""
    if range_kind not in ("limited", "full"):
        raise ValueError("range_kind: limited ou full")
    pct = _num(illegal_pct, "illegal_pct", 0, 100)
    warn = _num(warn_pct, "warn_pct", 0, 100)
    fail = _num(fail_pct, "fail_pct", 0, 100)
    if fail < warn:
        raise ValueError("fail_pct doit etre >= warn_pct")
    checks: list[dict] = []
    if pct > fail:
        _check(checks, "illegal_levels", "fail",
               f"{pct:.2f} % de pixels hors plage legale ({range_kind})")
    elif pct > warn:
        _check(checks, "illegal_levels", "warn",
               f"{pct:.2f} % de pixels hors plage legale ({range_kind})")
    else:
        _check(checks, "illegal_levels", "ok",
               f"Plages legales respectees ({range_kind})")
    return _finish(checks)


def broadcast_gate(reports: Any, *, require: Any = None) -> dict:
    """1161 : controle de la diffusion = porte go/no-go, jamais un
    envoi. Bloque si un rapport requis est fail ou absent ; les warn
    exigent un accord humain explicite (jamais de publication auto)."""
    if not isinstance(reports, Mapping):
        raise ValueError("reports: objet {controle: statut} requis")
    required = list(require) if require else [
        "audio_levels", "conformity", "black", "freeze", "silence",
        "dropouts", "sync", "legal_ranges"]
    blockers, warnings = [], []
    for name in required:
        status = reports.get(name)
        if status is None:
            blockers.append(f"{name}: rapport absent")
        elif status == "fail":
            blockers.append(f"{name}: fail")
        elif status == "warn":
            warnings.append(f"{name}: warn")
        elif status != "pass":
            raise ValueError(f"{name}: statut inconnu {status!r}")
    ready = not blockers
    return {
        "ready_for_broadcast": ready and not warnings,
        "needs_human_approval": bool(warnings) and ready,
        "blockers": blockers,
        "warnings": warnings,
        "message_fr": ("Pret pour diffusion (accord humain toujours "
                       "requis avant envoi)" if ready and not warnings
                       else "Diffusion bloquee ou a valider : voir "
                            "blockers/warnings"),
        "unverified": list(_UNVERIFIED),
    }
