"""Agent 146 — productivité créateur (logique pure, non branchée MCP/UI).

Couvre 1277-1284 : réutilisation transitions/animations/paramètres
d'export, rapport de production, temps de montage, estimation de rendu,
coûts externes, crédits IA. Aucune I/O, aucun secret, aucun appel réseau :
les soldes/coûts sont calculés depuis des entrées fournies par l'appelant,
jamais inventés ni convertis sans taux explicite.
"""
from __future__ import annotations
import copy, math, re
from collections import defaultdict

_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_CUR = re.compile(r"^[A-Z]{3}$")

def _num(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} hors bornes [{lo},{hi}]: {v!r}")
    return float(v)

def _id(v, name="id"):
    if not isinstance(v, str) or not _ID.fullmatch(v):
        raise ValueError(f"{name} invalide: {v!r}")
    return v

def _reuse(kind, preset, targets, allowed):
    if not isinstance(preset, dict) or not preset:
        raise ValueError("preset dict non vide requis")
    unknown = set(preset) - allowed
    if unknown:
        raise ValueError(f"clés {kind} non autorisées: {sorted(unknown)}")
    if not isinstance(targets, (list, tuple)) or not targets or len(targets) > 1000:
        raise ValueError("targets: 1..1000 requis")
    seen = set()
    out = []
    for t in targets:
        _id(t, "target")
        if t in seen:
            raise ValueError(f"target dupliqué: {t}")
        seen.add(t)
        out.append({"target_id": t, kind: copy.deepcopy(preset)})  # copie profonde: pas d'alias
    return {"kind": kind, "applied": len(out), "items": out}

def reuse_transition(preset, targets):
    """1277. preset: type/duration_s/easing/direction bornés."""
    if preset.get("type") not in ("cut", "fade", "dissolve", "wipe", "slide", "zoom"):
        raise ValueError("type de transition inconnu")
    _num(preset.get("duration_s"), 0, 10, "duration_s")
    if preset.get("easing", "linear") not in ("linear", "ease_in", "ease_out", "ease_in_out"):
        raise ValueError("easing inconnu")
    return _reuse("transition", preset, targets, {"type", "duration_s", "easing", "direction"})

def reuse_animation(preset, targets):
    """1278. preset: property + keyframes [{t_s,value}] triés, t>=0."""
    if preset.get("property") not in ("opacity", "scale", "position_x", "position_y", "rotation_deg"):
        raise ValueError("property d'animation inconnue")
    kf = preset.get("keyframes")
    if not isinstance(kf, list) or not 2 <= len(kf) <= 200:
        raise ValueError("keyframes: 2..200 requis")
    times = [_num(k.get("t_s") if isinstance(k, dict) else None, 0, 3600, "t_s") for k in kf]
    for k in kf:
        _num(k.get("value"), -1e6, 1e6, "value")
        if set(k) - {"t_s", "value", "easing"}:
            raise ValueError("clé keyframe non autorisée")
    if times != sorted(times) or len(set(times)) != len(times):
        raise ValueError("keyframes: t_s strictement croissants requis")
    return _reuse("animation", preset, targets, {"property", "keyframes"})

def reuse_export_params(preset, targets):
    """1279. Paramètres validés; ne remplace pas le catalogue fermé existant."""
    if preset.get("container") not in ("mp4", "mov", "mkv", "webm", "wav"):
        raise ValueError("container inconnu")
    for k, lo, hi in (("width", 16, 16384), ("height", 16, 16384), ("fps", 1, 240),
                      ("video_bitrate_mbps", 0.1, 1000), ("audio_bitrate_kbps", 8, 2000),
                      ("loudness_lufs", -60, 0)):
        if k in preset:
            _num(preset[k], lo, hi, k)
    return _reuse("export_params", preset, targets,
                  {"container", "width", "height", "fps", "video_codec", "video_bitrate_mbps",
                   "audio_codec", "audio_bitrate_kbps", "loudness_lufs"})

def production_report(project_id, events):
    """1280. Agrège des événements {kind,status,duration_s?}; unverified explicite."""
    _id(project_id, "project_id")
    if not isinstance(events, list) or len(events) > 10000:
        raise ValueError("events: liste <=10000 requise")
    by_kind, by_status, total_s = defaultdict(int), defaultdict(int), 0.0
    for e in events:
        if not isinstance(e, dict) or e.get("status") not in ("done", "failed", "skipped", "unverified"):
            raise ValueError(f"événement invalide: {e!r}")
        _id(e.get("kind"), "kind")
        by_kind[e["kind"]] += 1; by_status[e["status"]] += 1
        if "duration_s" in e:
            total_s += _num(e["duration_s"], 0, 86400 * 30, "duration_s")
    return {"project_id": project_id, "total_events": len(events),
            "by_kind": dict(sorted(by_kind.items())), "by_status": dict(sorted(by_status.items())),
            "total_duration_s": round(total_s, 3),
            "unverified": by_status.get("unverified", 0),
            "complete": bool(events) and by_status.get("failed", 0) == 0 and by_status.get("unverified", 0) == 0}

def editing_time(sessions, idle_gap_s=300):
    """1281. sessions [{start,end}] epoch s; fusion des chevauchements,
    les écarts > idle_gap_s ne comptent pas comme montage actif."""
    _num(idle_gap_s, 0, 86400, "idle_gap_s")
    if not isinstance(sessions, list) or len(sessions) > 10000:
        raise ValueError("sessions: liste <=10000 requise")
    iv = []
    for s in sessions:
        a = _num(s.get("start") if isinstance(s, dict) else None, 0, 1e12, "start")
        b = _num(s.get("end") if isinstance(s, dict) else None, 0, 1e12, "end")
        if b < a:
            raise ValueError("session end < start")
        iv.append((a, b))
    iv.sort()
    merged = []
    for a, b in iv:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    active = sum(b - a for a, b in merged)
    # écart court entre sessions fusionnées compté actif seulement si <= idle_gap
    active += sum(min(nxt[0] - cur[1], idle_gap_s) for cur, nxt in zip(merged, merged[1:])
                  if nxt[0] - cur[1] <= idle_gap_s)
    return {"sessions": len(sessions), "merged_intervals": len(merged),
            "active_s": round(active, 3), "active_h": round(active / 3600, 4)}

def render_estimate(duration_s, fps, width, height, samples_fps=None, complexity=1.0):
    """1282. Estimation avec fourchette; sans échantillon mesuré, confiance basse."""
    duration_s = _num(duration_s, 0.01, 86400, "duration_s")
    fps = _num(fps, 1, 240, "fps"); width = _num(width, 16, 16384, "width")
    height = _num(height, 16, 16384, "height"); complexity = _num(complexity, 0.1, 20, "complexity")
    frames = math.ceil(duration_s * fps)
    if samples_fps:
        if not isinstance(samples_fps, list) or len(samples_fps) > 1000:
            raise ValueError("samples_fps: liste <=1000")
        vals = sorted(_num(s, 0.01, 1e6, "sample_fps") for s in samples_fps)
        rate = vals[len(vals) // 2]  # médiane, robuste aux outliers
        confidence = "measured" if len(vals) >= 3 else "low"
        spread = 0.25 if len(vals) >= 3 else 0.6
    else:
        # heuristique déclarée: ~30 fps de traitement en 1080p, échelle pixels
        rate = 30.0 * (1920 * 1080) / (width * height)
        confidence, spread = "heuristic_unverified", 0.8
    est = frames * complexity / rate
    return {"frames": frames, "processing_fps_assumed": round(rate, 3),
            "estimate_s": round(est, 2), "low_s": round(est * (1 - spread), 2),
            "high_s": round(est * (1 + spread), 2), "confidence": confidence}

def external_costs(entries, budget=None):
    """1283. Totaux par devise, aucune conversion implicite; budget {currency,amount}."""
    if not isinstance(entries, list) or len(entries) > 10000:
        raise ValueError("entries: liste <=10000 requise")
    totals, by_cat = defaultdict(float), defaultdict(float)
    for e in entries:
        if not isinstance(e, dict) or not _CUR.fullmatch(str(e.get("currency", ""))):
            raise ValueError(f"devise invalide: {e!r}")
        amt = _num(e.get("amount"), 0, 1e9, "amount")
        _id(e.get("category"), "category")
        totals[e["currency"]] += amt; by_cat[f"{e['category']}:{e['currency']}"] += amt
    out = {"totals": {k: round(v, 2) for k, v in sorted(totals.items())},
           "by_category": {k: round(v, 2) for k, v in sorted(by_cat.items())},
           "entries": len(entries), "converted": False}
    if budget is not None:
        cur = budget.get("currency") if isinstance(budget, dict) else None
        if not _CUR.fullmatch(str(cur or "")):
            raise ValueError("budget.currency invalide")
        cap = _num(budget.get("amount"), 0, 1e12, "budget.amount")
        spent = totals.get(cur, 0.0)
        out["budget"] = {"currency": cur, "amount": cap, "spent": round(spent, 2),
                         "remaining": round(cap - spent, 2), "over_budget": spent > cap}
    return out

def ai_credit_ledger(opening, transactions, low_threshold=0):
    """1284. opening/transactions par fournisseur; txn id unique (idempotence),
    solde jamais négatif: une dépense > solde est refusée, pas tronquée."""
    if not isinstance(opening, dict) or not isinstance(transactions, list) or len(transactions) > 10000:
        raise ValueError("opening dict + transactions <=10000 requis")
    _num(low_threshold, 0, 1e12, "low_threshold")
    balance = {_id(k, "provider"): _num(v, 0, 1e12, "opening") for k, v in opening.items()}
    spent = defaultdict(float); seen = set()
    for t in transactions:
        if not isinstance(t, dict):
            raise ValueError("transaction invalide")
        _id(t.get("id"), "txn id"); _id(t.get("provider"), "provider")
        if t["id"] in seen:
            raise ValueError(f"transaction dupliquée (idempotence): {t['id']}")
        seen.add(t["id"])
        amt = _num(t.get("amount"), 0, 1e12, "amount")
        if t.get("kind") == "spend":
            if amt > balance.get(t["provider"], 0.0):
                raise ValueError(f"crédits insuffisants chez {t['provider']}")
            balance[t["provider"]] = balance.get(t["provider"], 0.0) - amt
            spent[t["provider"]] += amt
        elif t.get("kind") == "topup":
            balance[t["provider"]] = balance.get(t["provider"], 0.0) + amt
        else:
            raise ValueError("kind: spend|topup requis")
    return {"balance": {k: round(v, 4) for k, v in sorted(balance.items())},
            "spent": {k: round(v, 4) for k, v in sorted(spent.items())},
            "low": sorted(k for k, v in balance.items() if v <= low_threshold),
            "transactions": len(transactions)}
