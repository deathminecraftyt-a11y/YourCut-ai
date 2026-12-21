"""Logique pure agent 100 — rendu partiel/zones, reprise, annulation,
priorite, ETA, espace, historique, verification finale (ids 872-880).

Aucun effet de bord : ni fichier, ni shell, ni chemin. Le moteur reel
(FFmpeg/Craft) et l'outil MCP restent a brancher ; ce module ne fait
que planifier/valider de facon deterministe et testable.
Design (skill design-premium) : feedback immediat et annulation
possible -> chaque transition renvoie un message_fr pret a afficher,
jamais un etat silencieux. Son (video-sound-design) : l'estimation
d'espace inclut toujours la piste audio, jamais video seule.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

__all__ = [
    "plan_partial_render", "resume_plan", "cancel_transition",
    "sort_queue", "estimate_eta", "estimate_space",
    "summarize_history", "verify_final",
]

_PRIORITIES = {"basse": 0, "normale": 1, "haute": 2, "urgente": 3}
_TERMINAL = {"succeeded", "failed", "cancelled"}


def _num(v: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name}: nombre fini dans [{lo}, {hi}] requis")
    return float(v)


def plan_partial_render(duration_s: Any, ranges: Any = None,
                        fps: Any = 30) -> dict:
    """872/873 : normalise des zones [debut, fin] (fusion des chevauchements,
    bornage a la duree, alignement image). ranges vide/None = rendu complet."""
    duration = _num(duration_s, "duration_s", 0.001, 86400)
    fps_v = _num(fps, "fps", 1, 240)
    if ranges is None:
        ranges = []
    if not isinstance(ranges, Sequence) or isinstance(ranges, (str, bytes)) \
            or len(ranges) > 512:
        raise ValueError("ranges: liste de 512 zones maximum")
    zones = []
    for i, r in enumerate(ranges):
        if not isinstance(r, Mapping):
            raise ValueError(f"ranges[{i}]: objet {{start_s, end_s}} requis")
        start = _num(r.get("start_s"), f"ranges[{i}].start_s", 0, duration)
        end = _num(r.get("end_s"), f"ranges[{i}].end_s", 0, duration)
        # Alignement image : debut plancher, fin plafond (jamais tronquer).
        start = math.floor(start * fps_v) / fps_v
        end = min(duration, math.ceil(end * fps_v) / fps_v)
        if end <= start:
            raise ValueError(f"ranges[{i}]: end_s doit depasser start_s")
        zones.append((start, end))
    if not zones:
        zones = [(0.0, duration)]
    zones.sort()
    merged: list[list[float]] = []
    for s, e in zones:
        if merged and s <= merged[-1][1] + 1e-9:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    segments = [{"start_s": round(s, 6), "end_s": round(e, 6),
                 "duration_s": round(e - s, 6),
                 "frames": int(round((e - s) * fps_v))}
                for s, e in merged]
    total = round(sum(sg["duration_s"] for sg in segments), 6)
    return {"segments": segments, "render_duration_s": total,
            "timeline_duration_s": duration,
            "is_partial": total < duration - 1e-9,
            "coverage_ratio": round(total / duration, 6)}


def resume_plan(checkpoint: Any, plan: Any, fingerprint: Any) -> dict:
    """874 : reprise seulement si l'empreinte (projet+preset+zones) est
    identique ; sinon refus explicite, jamais de melange de rendus."""
    if not isinstance(checkpoint, Mapping) or not isinstance(plan, Mapping):
        raise ValueError("checkpoint et plan: objets requis")
    if not isinstance(fingerprint, str) or not fingerprint:
        raise ValueError("fingerprint: chaine requise")
    if checkpoint.get("fingerprint") != fingerprint:
        return {"can_resume": False, "remaining_segments": [],
                "message_fr": "Le projet ou le preset a change depuis "
                              "l'interruption : reprise refusee, rendu a relancer."}
    segments = plan.get("segments")
    done = checkpoint.get("completed_segments")
    if not isinstance(segments, list) or not isinstance(done, int) \
            or isinstance(done, bool) or not 0 <= done <= len(segments):
        raise ValueError("completed_segments hors du plan")
    remaining = segments[done:]
    return {"can_resume": bool(remaining),
            "remaining_segments": remaining,
            "skipped_segments": done,
            "message_fr": ("Reprise possible : seuls les segments restants "
                           "seront rendus." if remaining else
                           "Rien a reprendre : tous les segments sont finis.")}


def cancel_transition(status: Any) -> dict:
    """875 : annulation cooperative (alignee yourcut/mcp/jobs.py) :
    en file = jamais demarre ; en cours = arret au prochain controle,
    aucun resultat partiel publie ; terminal = sans effet."""
    if status not in ("queued", "running", *_TERMINAL):
        raise ValueError(f"statut inconnu: {status!r}")
    if status == "queued":
        return {"action": "cancel_now", "publish_partial": False,
                "message_fr": "Annule avant demarrage."}
    if status == "running":
        return {"action": "request_cooperative_cancel",
                "publish_partial": False,
                "message_fr": "Annulation demandee : arret au prochain "
                              "point de controle, aucun fichier partiel publie."}
    return {"action": "none_terminal", "publish_partial": False,
            "message_fr": "Rendu deja termine : annulation sans effet."}


def sort_queue(jobs: Any, *, now_s: Any = 0) -> list[dict]:
    """876 : priorite decroissante, vieillissement anti-famine
    (+1 niveau par 10 min d'attente, plafonne a urgente), FIFO a egalite.
    Un job en cours n'est jamais preempte."""
    if not isinstance(jobs, list) or len(jobs) > 1000:
        raise ValueError("jobs: liste de 1000 maximum")
    now = _num(now_s, "now_s", 0, 10**12)
    decorated = []
    for i, j in enumerate(jobs):
        if not isinstance(j, Mapping) or j.get("priority", "normale") not in _PRIORITIES:
            raise ValueError(f"jobs[{i}].priority invalide")
        if j.get("status", "queued") not in ("queued", "running", *_TERMINAL):
            raise ValueError(f"jobs[{i}].status invalide")
        queued_at = _num(j.get("queued_at_s", now), f"jobs[{i}].queued_at_s", 0, 10**12)
        base = _PRIORITIES[j.get("priority", "normale")]
        aged = min(3, base + int(max(0.0, now - queued_at) // 600))
        decorated.append((j, aged, queued_at, i))
    queued = [d for d in decorated if d[0].get("status", "queued") == "queued"]
    queued.sort(key=lambda d: (-d[1], d[2], d[3]))
    out = []
    for rank, (j, aged, _, _) in enumerate(queued, 1):
        out.append({**j, "queue_position": rank,
                    "effective_priority": aged})
    return out


def estimate_eta(progress: Any, elapsed_s: Any,
                 recent_rate: Any = None) -> dict:
    """877 : ETA depuis la progression ; taux recent prefere (moyenne
    glissante cote moteur), confiance basse sous 5 % de progression."""
    p = _num(progress, "progress", 0, 1)
    elapsed = _num(elapsed_s, "elapsed_s", 0, 86400 * 7)
    if p >= 1:
        return {"eta_s": 0.0, "confidence": "haute",
                "message_fr": "Termine."}
    if recent_rate is not None:
        rate = _num(recent_rate, "recent_rate", 1e-9, 10)  # progression/s
        eta = (1 - p) / rate
        conf = "moyenne" if p >= 0.05 else "basse"
    elif p > 0 and elapsed > 0:
        eta = elapsed * (1 - p) / p
        conf = "moyenne" if p >= 0.2 else "basse"
    else:
        return {"eta_s": None, "confidence": "inconnue",
                "message_fr": "Estimation en cours de calcul…"}
    return {"eta_s": round(eta, 1), "confidence": conf,
            "message_fr": f"Environ {int(round(eta))} s restantes "
                          f"(confiance {conf})."}


def estimate_space(duration_s: Any, *, video_bitrate_mbps: Any = None,
                   audio_bitrate_kbps: Any = 192, width: Any = None,
                   height: Any = None, fps: Any = 30,
                   free_bytes: Any = None) -> dict:
    """878 : espace = (video+audio) x duree + 2 % conteneur. Sans debit
    video (intra type ProRes) : estimation pixels x fps x ~1,5 bit/pixel.
    Verifie l'espace libre avec marge de securite x1,2 si fourni."""
    duration = _num(duration_s, "duration_s", 0.001, 86400)
    audio = _num(audio_bitrate_kbps, "audio_bitrate_kbps", 0, 10000)
    if video_bitrate_mbps is not None:
        video_mbps = _num(video_bitrate_mbps, "video_bitrate_mbps", 0.01, 10000)
        basis = "debit_preset"
    else:
        w = _num(width, "width", 16, 16384)
        h = _num(height, "height", 16, 16384)
        video_mbps = w * h * _num(fps, "fps", 1, 240) * 1.5 / 1e6
        basis = "estimation_intra_pixels"
    total_mbps = video_mbps + audio / 1000
    size = int(total_mbps * 1e6 / 8 * duration * 1.02)
    out: dict[str, Any] = {"estimated_bytes": size, "basis": basis,
                           "total_bitrate_mbps": round(total_mbps, 3)}
    if free_bytes is not None:
        free = _num(free_bytes, "free_bytes", 0, 10**15)
        out["enough_space"] = free >= size * 1.2
        out["message_fr"] = ("Espace suffisant (marge 20 % incluse)."
                             if out["enough_space"] else
                             "Espace insuffisant : liberer de la place "
                             "ou choisir un preset plus leger.")
    return out


def summarize_history(entries: Any, *, limit: Any = 50) -> dict:
    """879 : historique durable (a persister dans le bundle, pas seulement
    en memoire) trie recent d'abord + statistiques de reussite."""
    if not isinstance(entries, list) or len(entries) > 10000:
        raise ValueError("entries: liste de 10000 maximum")
    lim = int(_num(limit, "limit", 1, 500))
    clean = []
    for i, e in enumerate(entries):
        if not isinstance(e, Mapping) or e.get("status") not in _TERMINAL:
            raise ValueError(f"entries[{i}].status terminal requis")
        clean.append(e)
    clean.sort(key=lambda e: str(e.get("finished_at", "")), reverse=True)
    done = [e for e in clean if e["status"] == "succeeded"]
    durations = [float(e["duration_s"]) for e in done
                 if isinstance(e.get("duration_s"), (int, float))
                 and not isinstance(e.get("duration_s"), bool)]
    return {"entries": clean[:lim], "total": len(clean),
            "truncated": len(clean) > lim,
            "success_rate": round(len(done) / len(clean), 4) if clean else None,
            "avg_duration_s": round(sum(durations) / len(durations), 2)
            if durations else None}


def verify_final(qa_report: Any, *, expected_duration_s: Any = None) -> dict:
    """880 : verdict sur le rapport QA reel (yourcut/qa/analyze.py) :
    fail si un check fail, si hash absent, ou duree ecart > 0,5 s."""
    if not isinstance(qa_report, Mapping):
        raise ValueError("qa_report: objet requis")
    checks = qa_report.get("checks")
    if not isinstance(checks, list):
        raise ValueError("qa_report.checks: liste requise")
    fails = [c.get("code") for c in checks
             if isinstance(c, Mapping) and c.get("severity") == "fail"]
    warns = [c.get("code") for c in checks
             if isinstance(c, Mapping) and c.get("severity") == "warn"]
    if not qa_report.get("file_sha256"):
        fails.append("hash_absent")
    if expected_duration_s is not None:
        exp = _num(expected_duration_s, "expected_duration_s", 0.001, 86400)
        got = (qa_report.get("probe") or {}).get("duration_s")
        if not isinstance(got, (int, float)) or isinstance(got, bool) \
                or abs(got - exp) > 0.5:
            fails.append("duration_mismatch")
    verdict = "fail" if fails else ("warn" if warns else "pass")
    return {"verdict": verdict, "failures": fails, "warnings": warns,
            "publishable": verdict != "fail",
            "message_fr": {"pass": "Fichier final verifie : pret.",
                           "warn": "Fichier verifie avec avertissements.",
                           "fail": "Verification echouee : ne pas publier."}[verdict]}
