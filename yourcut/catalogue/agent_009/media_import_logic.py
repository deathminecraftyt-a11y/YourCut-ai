"""Logique pure import/gestion médias (agent 009, ids 71-79).

Aucun chemin libre, aucun shell : entrées = asset_id/deposit_id opaques et
métadonnées déjà sondées par le noyau. Le décodage/transcodage réel reste
aux moteurs séparés (ffmpeg/ffprobe). Stdlib uniquement.
"""
from __future__ import annotations

import math
import re

_ID_RE = re.compile(r"^(asset|deposit)_[A-Za-z0-9_-]{8,64}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
KINDS = frozenset({"video", "audio", "image", "captions", "lut", "preset",
                   "template", "project"})
# Formats lus nativement par le montage ; sinon proxy/conversion moteur.
NATIVE_FORMATS = frozenset({"mp4", "mov", "webm", "wav", "mp3", "flac",
                            "png", "jpg", "jpeg", "webp", "webvtt", "srt"})
CONVERT_FORMATS = frozenset({"mkv", "avi", "wmv", "flv", "m4a", "aac",
                             "ogg", "opus", "tiff", "bmp", "heic", "mxf"})
REJECT_FORMATS = frozenset({"exe", "dll", "sh", "bat", "zip", "rar", "7z"})


def _valid_id(value):
    return isinstance(value, str) and bool(_ID_RE.match(value))


def classify_drop(items):
    """71: classe un dépôt glisser-déposer (ids opaques, jamais de chemins)."""
    accepted, rejected, seen = [], [], set()
    total = 0
    for it in items or []:
        oid, kind, size = it.get("id"), it.get("kind"), it.get("size_bytes")
        if not _valid_id(oid):
            rejected.append({"id": None, "reason": "id_opaque_requis"})
        elif kind not in KINDS:
            rejected.append({"id": oid, "reason": "kind_inconnu"})
        elif not isinstance(size, int) or size <= 0:
            rejected.append({"id": oid, "reason": "taille_invalide"})
        elif oid in seen:
            rejected.append({"id": oid, "reason": "doublon_depot"})
        else:
            seen.add(oid)
            accepted.append({"id": oid, "kind": kind, "size_bytes": size})
            total += size
    return {"accepted": accepted, "rejected": rejected,
            "total_bytes": total, "needs_approval": bool(accepted)}


def plan_batch_import(items, *, max_items=200, quota_bytes=None):
    """72: plan d'import par lots, dédup par sha256, décisions par item."""
    if not isinstance(max_items, int) or not 1 <= max_items <= 1000:
        raise ValueError("max_items hors bornes")
    decisions, seen_hash, used = [], {}, 0
    for idx, it in enumerate(items or []):
        oid, sha, size = it.get("id"), it.get("sha256"), it.get("size_bytes")
        if idx >= max_items:
            decisions.append({"id": oid if _valid_id(oid) else None,
                              "decision": "reject", "reason": "lot_trop_grand"})
        elif not _valid_id(oid) or not (isinstance(sha, str) and _SHA_RE.match(sha)):
            decisions.append({"id": None, "decision": "reject",
                              "reason": "id_ou_hash_invalide"})
        elif not isinstance(size, int) or size <= 0:
            decisions.append({"id": oid, "decision": "reject",
                              "reason": "taille_invalide"})
        elif sha in seen_hash:
            decisions.append({"id": oid, "decision": "dedupe",
                              "reason": "hash_deja_present",
                              "duplicate_of": seen_hash[sha]})
        elif quota_bytes is not None and used + size > quota_bytes:
            decisions.append({"id": oid, "decision": "reject",
                              "reason": "quota_projet"})
        else:
            seen_hash[sha] = oid
            used += size
            decisions.append({"id": oid, "decision": "import",
                              "reason": "ok", "size_bytes": size})
    return {"decisions": decisions, "import_bytes": used,
            "import_count": sum(d["decision"] == "import" for d in decisions)}


def detect_missing(referenced_ids, present):
    """74: referenced=ids timeline, present={asset_id: 'online'|'offline'}."""
    missing, offline, ok = [], [], []
    for aid in referenced_ids or []:
        if not _valid_id(aid):
            missing.append(aid)
        elif aid not in present:
            missing.append(aid)
        elif present[aid] != "online":
            offline.append(aid)
        else:
            ok.append(aid)
    return {"missing": missing, "offline": offline, "online": ok,
            "healthy": not missing and not offline}


def propose_relink(missing, candidates):
    """75: relink par hash exact, sinon nom+taille unique ; ambigu=jamais auto."""
    out = []
    for m in missing or []:
        exact = [c for c in candidates or []
                 if _valid_id(c.get("id")) and m.get("sha256")
                 and c.get("sha256") == m["sha256"]]
        pool = exact or [c for c in candidates or []
                         if _valid_id(c.get("id"))
                         and c.get("display_name") == m.get("display_name")
                         and c.get("size_bytes") == m.get("size_bytes")]
        if len(pool) == 1:
            out.append({"asset_id": m.get("asset_id"),
                        "candidate_id": pool[0]["id"],
                        "confidence": "hash_exact" if exact else "nom_taille",
                        "auto": bool(exact)})
        elif len(pool) > 1:
            out.append({"asset_id": m.get("asset_id"), "candidate_id": None,
                        "confidence": "ambigu", "auto": False,
                        "candidate_ids": [c["id"] for c in pool]})
        else:
            out.append({"asset_id": m.get("asset_id"), "candidate_id": None,
                        "confidence": "aucun", "auto": False})
    return out


def compatibility(kind, fmt):
    """76: décision native/proxy/conversion/rejet (exécution = moteur ffmpeg)."""
    f = str(fmt or "").lower().lstrip(".")
    if kind not in KINDS or not f:
        return {"decision": "reject", "reason": "kind_ou_format_inconnu"}
    if f in REJECT_FORMATS:
        return {"decision": "reject", "reason": "format_interdit"}
    if f in NATIVE_FORMATS:
        return {"decision": "native", "reason": "format_natif"}
    if f in CONVERT_FORMATS:
        return {"decision": "convert", "reason": "moteur_ffmpeg_requis",
                "target_format": "mp4" if kind == "video" else
                "wav" if kind == "audio" else "png"}
    return {"decision": "proxy", "reason": "format_non_garanti_sonder_dabord"}


def thumbnail_timestamps(duration_s, count=1):
    """77: instants de miniatures, marges début/fin évitées."""
    if not isinstance(duration_s, (int, float)) or not math.isfinite(duration_s) \
            or duration_s <= 0:
        raise ValueError("duration_s invalide")
    if not isinstance(count, int) or not 1 <= count <= 100:
        raise ValueError("count hors bornes")
    if count == 1:
        return [round(duration_s / 2, 3)]
    lo, hi = duration_s * 0.05, duration_s * 0.95
    return [round(lo + (hi - lo) * i / (count - 1), 3) for i in range(count)]


def waveform_peaks(samples, buckets=100):
    """78: peaks min/max + RMS par bucket depuis PCM float [-1,1] décodé."""
    vals = [float(s) for s in samples or []]
    if not vals or any(not math.isfinite(v) for v in vals):
        raise ValueError("samples invalides")
    if not isinstance(buckets, int) or not 1 <= buckets <= 10000:
        raise ValueError("buckets hors bornes")
    buckets = min(buckets, len(vals))
    peaks = []
    for b in range(buckets):
        chunk = vals[b * len(vals) // buckets:(b + 1) * len(vals) // buckets]
        clamped = [max(-1.0, min(1.0, v)) for v in chunk]
        peaks.append({
            "min": round(min(clamped), 4), "max": round(max(clamped), 4),
            "rms": round(math.sqrt(sum(v * v for v in clamped) / len(clamped)), 4),
        })
    return {"buckets": buckets, "peaks": peaks,
            "peak_dbfs": round(20 * math.log10(max(
                max(abs(p["min"]), abs(p["max"])) for p in peaks)), 2)
            if any(p["max"] or p["min"] for p in peaks) else None}


_ALLOW = ("kind", "format", "codec", "width", "height", "fps", "duration_s",
          "sample_rate", "channels", "bitrate", "size_bytes", "sha256")


def metadata_summary(probe):
    """79: résumé métadonnées en liste blanche (aucun chemin/champ libre)."""
    src = probe if isinstance(probe, dict) else {}
    out = {k: src[k] for k in _ALLOW
           if isinstance(src.get(k), (str, int, float)) and k != "sha256"
           or (k == "sha256" and isinstance(src.get(k), str)
               and _SHA_RE.match(src[k]))}
    out["probe_status"] = "stored" if out else "unavailable"
    return out
