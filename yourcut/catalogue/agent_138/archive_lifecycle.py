"""Agent 138 — archivage, intégrité, stockage, quotas, cycle de vie (pur).

Logique de décision non branchée : aucune E/S, aucun chemin exposé.
Garde-fous (vibe-coding-security-audit) : membres d'archive confinés
(zip-slip, liens, absolus refusés), hash vérifié avant réouverture/
restauration, purge uniquement approuvée + rétention écoulée,
quota et espace libre vérifiés avant écriture.
"""
from __future__ import annotations
import re

_HASH = re.compile(r"^(sha256:)?[0-9a-f]{64}$")
_STORED = {".mp4", ".mov", ".mkv", ".mp3", ".aac", ".jpg", ".jpeg", ".png", ".zip"}

def safe_archive_member(name, *, is_symlink=False, is_dir=False):
    """True si le membre reste confiné dans la destination d'extraction."""
    if is_symlink or not isinstance(name, str) or not name or "\x00" in name:
        return False
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name) or "\\" in name:
        return False
    parts = [p for p in name.split("/") if p not in ("", ".")]
    return bool(parts) and ".." not in parts

def verify_hash(expected, actual):
    """ok | hash_mismatch | missing | invalid_hash (jamais d'exception)."""
    if not isinstance(expected, str) or not _HASH.match(expected):
        return "invalid_hash"
    if actual is None:
        return "missing"
    if not isinstance(actual, str) or not _HASH.match(actual):
        return "invalid_hash"
    strip = lambda h: h.removeprefix("sha256:")
    return "ok" if strip(expected) == strip(actual) else "hash_mismatch"

def classify_corruption(*, hash_status, probe_ok, size):
    """healthy | corrupt | missing | unknown — fail closed."""
    if hash_status == "missing" or size is None:
        return "missing"
    if hash_status != "ok" or size <= 0:
        return "corrupt"
    if probe_ok is None:
        return "unknown"
    return "healthy" if probe_ok else "corrupt"

def storage_status(*, used, quota, free, incoming=0):
    """ok | warn | quota_exceeded | insufficient_space | invalid."""
    vals = (used, free, incoming)
    if any(type(v) is not int or v < 0 for v in vals):
        return "invalid"
    if quota is not None and (type(quota) is not int or quota <= 0):
        return "invalid"
    if incoming > free:
        return "insufficient_space"
    if quota is not None and used + incoming > quota:
        return "quota_exceeded"
    if quota is not None and used + incoming >= 0.8 * quota:
        return "warn"
    if free - incoming < 0.05 * max(free, 1):
        return "warn"
    return "ok"

def compression_plan(entries):
    """entries: [(name, size)] -> méthode par fichier (store si déjà compressé)."""
    plan = []
    for name, size in entries:
        if not safe_archive_member(name) or type(size) is not int or size < 0:
            raise ValueError("entrée d'archive invalide")
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        plan.append({"name": name, "size": size,
                     "method": "store" if ext in _STORED else "deflate"})
    return plan

def manifest_check(entries, *, quota=None):
    """entries: dicts name/size/sha256. Retourne problèmes (liste vide = sain)."""
    problems, seen, total = [], set(), 0
    for e in entries:
        name = e.get("name")
        if not safe_archive_member(name, is_symlink=bool(e.get("is_symlink"))):
            problems.append(f"unsafe_member:{name!r}")
        if name in seen:
            problems.append(f"duplicate:{name!r}")
        seen.add(name)
        if verify_hash(e.get("sha256"), e.get("sha256")) != "ok":
            problems.append(f"invalid_hash:{name!r}")
        size = e.get("size")
        if type(size) is not int or size < 0:
            problems.append(f"invalid_size:{name!r}")
        else:
            total += size
    if quota is not None and total > quota:
        problems.append("quota_exceeded")
    return problems

_TRANSITIONS = {
    ("active", "archive"): "archived",
    ("archived", "reopen"): "active",
    ("archived", "restore_media"): "active",
    ("archived", "purge"): "purged",
    ("active", "revoke"): "revoked",
}

def lifecycle_transition(state, action, *, finished=False, hash_ok=False,
                         approved=False, retention_elapsed=False):
    """État suivant, ou refus explicite (jamais de purge/restauration muette)."""
    nxt = _TRANSITIONS.get((state, action))
    if nxt is None:
        return {"ok": False, "reason": "transition_refusee", "state": state}
    if action == "archive" and not (finished and hash_ok):
        return {"ok": False, "reason": "projet_non_termine_ou_hash_non_verifie", "state": state}
    if action in ("reopen", "restore_media") and not hash_ok:
        return {"ok": False, "reason": "hash_non_verifie", "state": state}
    if action == "purge" and not (approved and retention_elapsed and hash_ok):
        return {"ok": False, "reason": "purge_exige_approbation_retention_et_archive_verifiee", "state": state}
    return {"ok": True, "reason": "ok", "state": nxt}
