"""Agent 130 — pure stdlib logic, ids/hashes only (no paths, no shell, no I/O).

Ids 1136-1144: AAF conform, original/proxy/hi-res media tiers, archives,
tape/support registry, production/technical/editorial metadata schemas.
Real engines stay separate: FilmCraft aaf_omf.rs + proxies.rs, core/assets.py
(hash registry), ffmpeg proxy-540p. This module only plans/validates typed
requests for a future yourcut.* wiring; nothing here is wired to MCP.
Skills: motion-design-premium (no linear/frozen holds -> conform/archive
progress must report events, never silent waits) and root-cause-debugger
(reproduce/classify mismatch before any relink: missing vs ambiguous vs
timecode drift are distinct causes, never auto-fixed downstream).
"""
from __future__ import annotations
import copy, hashlib, json, re
from typing import Any

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_TC = re.compile(r"^(\d{2}):([0-5]\d):([0-5]\d):([0-5]\d)$")  # HH:MM:SS:FF, FF<60 checked vs fps
_FORBIDDEN = {"path", "url", "shell", "command", "secret", "token", "password", "api_key"}
TIERS = ("original", "proxy", "hires", "archive_copy")
SUPPORT_KINDS = ("lto_tape", "hdd", "ssd", "optical", "cloud_cold", "other")

def _id(v, name):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"{name} invalide")
    return v

def _sha(v, name="sha256"):
    if not isinstance(v, str) or not _SHA.match(v):
        raise ValueError(f"{name} invalide")
    return v

def _text(v, name, hi=200):
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= hi:
        raise ValueError(f"{name} invalide")
    s = v.strip()
    if "://" in s or s.startswith(("/", "~")):
        raise ValueError(f"{name}: chemin/URL interdit")
    return s

def _tc_frames(tc, fps):
    if not isinstance(fps, int) or not 1 <= fps <= 120:
        raise ValueError("fps invalide")
    m = _TC.match(tc) if isinstance(tc, str) else None
    if not m:
        raise ValueError("timecode invalide HH:MM:SS:FF")
    h, mi, s, f = map(int, m.groups())
    if f >= fps:
        raise ValueError("frame >= fps")
    return ((h * 3600 + mi * 60 + s) * fps) + f

# --- 1137/1138/1139 media tiers -------------------------------------------
def validate_media_tier(asset: dict) -> dict:
    """One asset in exactly one tier; proxy/hires point at their original."""
    if not isinstance(asset, dict) or _FORBIDDEN & {str(k).lower() for k in asset}:
        raise ValueError("asset invalide ou clé interdite")
    aid = _id(asset.get("asset_id"), "asset_id")
    tier = asset.get("tier")
    if tier not in TIERS:
        raise ValueError(f"tier inconnu: {tier!r}")
    sha = _sha(asset.get("sha256"))
    w, h = asset.get("width"), asset.get("height")
    if not all(isinstance(x, int) and 16 <= x <= 16384 for x in (w, h)):
        raise ValueError("dimensions invalides")
    parent = asset.get("derived_from")
    if tier in ("proxy", "hires", "archive_copy"):
        parent = _id(parent, "derived_from")
        if parent == aid:
            raise ValueError("derived_from == asset_id")
    elif parent is not None:
        raise ValueError("un original ne dérive de rien")
    return {"asset_id": aid, "tier": tier, "sha256": sha, "width": w,
            "height": h, "derived_from": parent,
            "online": bool(asset.get("online", True))}

def plan_tier_switch(assets, mode):
    """1138/1139: effective source per original; export requires original/hires."""
    if mode not in ("proxy", "original", "hires", "export"):
        raise ValueError("mode proxy|original|hires|export")
    items = [validate_media_tier(a) for a in assets]
    by_parent = {}
    for a in items:
        if a["derived_from"]:
            by_parent.setdefault(a["derived_from"], {})[a["tier"]] = a
    rows, warnings = [], []
    for a in items:
        if a["tier"] != "original":
            continue
        kids = by_parent.get(a["asset_id"], {})
        want = {"proxy": "proxy", "hires": "hires"}.get(mode)
        if mode == "export":  # never export from a proxy (root cause of soft masters)
            eff = kids.get("hires") if kids.get("hires", {}).get("online") else a
            if not eff["online"]:
                warnings.append(f"export_blocked_offline:{a['asset_id']}")
        elif want and kids.get(want, {}).get("online"):
            eff = kids[want]
        else:
            eff = a
            if want:
                warnings.append(f"no_{want}_online:{a['asset_id']}")
        rows.append({"original_id": a["asset_id"],
                     "effective_asset_id": eff["asset_id"],
                     "effective_tier": eff["tier"]})
    return {"mode": mode, "rows": rows, "warnings": warnings,
            "export_safe": mode != "export" or not warnings}

# --- 1136 AAF conform -------------------------------------------------------
def plan_aaf_conform(clips, originals, *, fps=25, handles_frames=0):
    """Match AAF clips to originals by tape+source TC, else name+duration.

    Fail-closed classification (root-cause): matched / missing / ambiguous /
    drift. Ambiguous or drifted clips are never auto-relinked.
    clips: {clip_id, tape_name?, source_tc, duration_frames, name?}
    originals: {asset_id, tape_name?, start_tc, duration_frames, name?, sha256}
    """
    if not isinstance(handles_frames, int) or not 0 <= handles_frames <= 2500:
        raise ValueError("handles_frames hors borne")
    pool = []
    for o in originals:
        pool.append({"asset_id": _id(o.get("asset_id"), "asset_id"),
                     "sha256": _sha(o.get("sha256")),
                     "tape": _text(o["tape_name"], "tape_name") if o.get("tape_name") else None,
                     "name": _text(o["name"], "name") if o.get("name") else None,
                     "start": _tc_frames(o.get("start_tc"), fps),
                     "dur": o.get("duration_frames")})
        if not isinstance(pool[-1]["dur"], int) or pool[-1]["dur"] <= 0:
            raise ValueError("duration_frames invalide")
    rows = []
    for c in clips:
        cid = _id(c.get("clip_id"), "clip_id")
        src = _tc_frames(c.get("source_tc"), fps)
        dur = c.get("duration_frames")
        if not isinstance(dur, int) or dur <= 0:
            raise ValueError("duration_frames invalide")
        tape = _text(c["tape_name"], "tape_name") if c.get("tape_name") else None
        name = _text(c["name"], "name") if c.get("name") else None
        cands = [o for o in pool
                 if (tape and o["tape"] == tape) or (not tape and name and o["name"] == name)]
        exact = [o for o in cands if o["start"] <= src - handles_frames
                 and src + dur + handles_frames <= o["start"] + o["dur"]]
        if len(exact) == 1:
            o = exact[0]
            rows.append({"clip_id": cid, "status": "matched",
                         "asset_id": o["asset_id"], "sha256": o["sha256"],
                         "offset_frames": src - o["start"],
                         "handles_frames": handles_frames})
        elif len(exact) > 1:
            rows.append({"clip_id": cid, "status": "ambiguous",
                         "candidates": sorted(o["asset_id"] for o in exact)})
        elif cands:  # same tape/name but TC window outside: drift, not missing
            rows.append({"clip_id": cid, "status": "timecode_drift",
                         "candidates": sorted(o["asset_id"] for o in cands)})
        else:
            rows.append({"clip_id": cid, "status": "missing", "candidates": []})
    return {"fps": fps, "rows": rows,
            "ready": all(r["status"] == "matched" for r in rows),
            "progress_events": [f"conform:{r['clip_id']}:{r['status']}" for r in rows]}

# --- 1140 archives / 1141 supports -----------------------------------------
def build_archive_manifest(project_id, assets, *, retention_years=10):
    """Deterministic manifest (sorted, hashed); archive copies only verified by sha."""
    _id(project_id, "project_id")
    if not isinstance(retention_years, int) or not 1 <= retention_years <= 100:
        raise ValueError("retention_years hors borne")
    items = [validate_media_tier(a) for a in assets]
    if not items:
        raise ValueError("archive vide")
    entries = sorted(({"asset_id": a["asset_id"], "tier": a["tier"],
                       "sha256": a["sha256"]} for a in items),
                      key=lambda e: e["asset_id"])
    if len({e["asset_id"] for e in entries}) != len(entries):
        raise ValueError("asset_id dupliqué")
    canon = json.dumps({"project_id": project_id, "entries": entries},
                       sort_keys=True, separators=(",", ":")).encode()
    return {"schema": "yourcut.archive/1", "project_id": project_id,
            "retention_years": retention_years, "entries": entries,
            "manifest_sha256": hashlib.sha256(canon).hexdigest(),
            "verify_before_delete_originals": True}

def verify_archive(manifest, present_sha256):
    """present: {asset_id: sha256 actually read back}. Missing != corrupt."""
    if not isinstance(manifest, dict) or manifest.get("schema") != "yourcut.archive/1":
        raise ValueError("manifest refusé")
    missing, corrupt, ok = [], [], []
    for e in manifest.get("entries", []):
        got = present_sha256.get(e["asset_id"]) if isinstance(present_sha256, dict) else None
        if got is None:
            missing.append(e["asset_id"])
        elif got != e["sha256"]:
            corrupt.append(e["asset_id"])
        else:
            ok.append(e["asset_id"])
    return {"ok": ok, "missing": missing, "corrupt": corrupt,
            "complete": bool(ok) and not missing and not corrupt}

def validate_support(support: dict) -> dict:
    """1141: physical support registry entry; location is an opaque code."""
    if not isinstance(support, dict) or _FORBIDDEN & {str(k).lower() for k in support}:
        raise ValueError("support invalide ou clé interdite")
    kind = support.get("kind")
    if kind not in SUPPORT_KINDS:
        raise ValueError(f"kind support inconnu: {kind!r}")
    cap = support.get("capacity_bytes")
    if not isinstance(cap, int) or cap <= 0:
        raise ValueError("capacity_bytes invalide")
    return {"support_id": _id(support.get("support_id"), "support_id"),
            "kind": kind,
            "label": _text(support.get("label"), "label", 120),
            "location_code": _id(support.get("location_code"), "location_code"),
            "capacity_bytes": cap,
            "manifest_sha256": _sha(support.get("manifest_sha256"), "manifest_sha256"),
            "last_verified_at": _text(support["last_verified_at"], "last_verified_at", 40)
            if support.get("last_verified_at") else None}

# --- 1142/1143/1144 metadata schemas ---------------------------------------
_SCHEMAS = {
    # production: who/what production; editable, approval for client-facing
    "production": {"production_title": str, "client": str, "director": str,
                   "shoot_date": str, "location": str, "rights": str},
    # technical: derived from probe only, read-only for editors/IA
    "technical": {"codec": str, "width": int, "height": int, "fps_num": int,
                  "fps_den": int, "duration_frames": int, "sample_rate": int,
                  "channels": int, "color_space": str, "sha256": str},
    # editorial: logging/selection; freely editable
    "editorial": {"scene": str, "shot": str, "take": int, "description": str,
                  "log_note": str, "rating": int, "keywords": list},
}

def validate_metadata(kind, meta, *, actor="editor"):
    if kind not in _SCHEMAS:
        raise ValueError("kind production|technical|editorial")
    if not isinstance(meta, dict) or len(meta) > 32:
        raise ValueError("metadata invalide")
    if kind == "technical" and actor not in ("probe", "engine"):
        raise ValueError("métadonnées techniques: lecture seule (probe/engine)")
    out = {}
    for k, v in meta.items():
        if k.lower() in _FORBIDDEN or k not in _SCHEMAS[kind]:
            raise ValueError(f"clé {kind} refusée: {k!r}")
        typ = _SCHEMAS[kind][k]
        if typ is str:
            out[k] = _sha(v) if k == "sha256" else _text(v, k, 500)
        elif typ is int:
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ValueError(f"{k} invalide")
            if k == "rating" and v > 5:
                raise ValueError("rating 0..5")
            out[k] = v
        else:  # keywords
            if not isinstance(v, list) or len(v) > 32:
                raise ValueError("keywords invalide")
            out[k] = [_text(x, "keyword", 64) for x in v]
    return {"kind": kind, "fields": out, "editable": kind != "technical"}

__all__ = ["validate_media_tier", "plan_tier_switch", "plan_aaf_conform",
           "build_archive_manifest", "verify_archive", "validate_support",
           "validate_metadata", "TIERS", "SUPPORT_KINDS"]
