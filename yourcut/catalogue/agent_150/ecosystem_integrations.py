"""Agent 150 catalogue (ids 1312-1320): ecosystem integration pure logic.

Stdlib only, no I/O, network, filesystem paths or free URLs: opaque ids and
hashes only. Host/MCP layer performs transport after approval. Security
gates follow vibe-coding-security-audit (signature/hash/licence before any
marketplace install; plugins never run in-process).
"""
from __future__ import annotations
import re

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_KEY = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_PERMISSIVE = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib", "Unlicense", "CC0-1.0"}


def _id(v, name="id"):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"invalid {name}")
    return v


def _sha(v, name="sha256"):
    if not isinstance(v, str) or not _SHA.match(v):
        raise ValueError(f"invalid {name}")
    return v


def plan_collab_share(*, project_id, role, expires_days, member_ids):
    """1312: share plan for an external collaboration tool (no transport)."""
    _id(project_id, "project_id")
    if role not in {"viewer", "commenter", "editor"}:
        raise ValueError("unknown role")
    if not isinstance(expires_days, int) or not 1 <= expires_days <= 90:
        raise ValueError("expires_days 1..90")
    members = sorted({_id(m, "member_id") for m in member_ids})
    if not members or len(members) > 100:
        raise ValueError("members 1..100")
    return {"project_id": project_id, "role": role, "expires_days": expires_days,
            "member_ids": members, "approval_required": role == "editor",
            "import_quarantine": True}


def plan_asset_sync(*, base, local, remote):
    """1313: three-way DAM sync plan from {asset_id: sha256} maps."""
    for m in (base, local, remote):
        for k, v in m.items():
            _id(k, "asset_id"); _sha(v)
    up, down, conflict = [], [], []
    for k in sorted(set(base) | set(local) | set(remote)):
        b, l, r = base.get(k), local.get(k), remote.get(k)
        if l == r:
            continue
        if b == l:
            down.append(k)
        elif b == r:
            up.append(k)
        else:
            conflict.append(k)
    return {"upload": up, "download": down, "conflicts": conflict,
            "approval_required": bool(conflict)}


_PROD = {"todo": "a_faire", "in_progress": "en_cours", "review": "en_revue",
         "done": "termine", "blocked": "bloque"}


def plan_production_sync(tasks):
    """1314: map external production tasks to YourCut statuses, deduped."""
    seen, out = set(), []
    for t in tasks:
        tid = _id(t.get("task_id"), "task_id")
        if tid in seen:
            raise ValueError("duplicate task_id")
        seen.add(tid)
        if t.get("status") not in _PROD:
            raise ValueError("unknown production status")
        out.append({"task_id": tid, "status": _PROD[t["status"]],
                    "project_id": _id(t.get("project_id"), "project_id")})
    return {"tasks": out, "count": len(out)}


_FORMATS = {"otio", "edl", "fcpxml", "json_bundle"}
_LOSSES = {"otio": ["effects"], "edl": ["effects", "captions", "keyframes"],
           "fcpxml": ["some_effects"], "json_bundle": []}


def validate_api_exchange(*, direction, fmt, idempotency_key):
    """1315: typed API import/export request (idempotent, no free URL)."""
    if direction not in {"import", "export"} or fmt not in _FORMATS:
        raise ValueError("unknown direction/format")
    if not isinstance(idempotency_key, str) or not _KEY.match(idempotency_key):
        raise ValueError("invalid idempotency_key")
    return {"direction": direction, "format": fmt,
            "idempotency_key": idempotency_key, "approval_required": True,
            "expected_losses": list(_LOSSES[fmt])}


def plan_project_exchange(*, project_id, fmt, direction):
    """1316: cross-software project exchange with explicit loss report."""
    _id(project_id, "project_id")
    if fmt not in _FORMATS or direction not in {"import", "export"}:
        raise ValueError("unknown format/direction")
    return {"project_id": project_id, "format": fmt, "direction": direction,
            "expected_losses": list(_LOSSES[fmt]),
            "quarantine_on_import": direction == "import",
            "approval_required": True}


def audit_dependencies(deps):
    """1317: each dep must be exactly pinned, hashed, permissively licensed."""
    ok, blocked = [], []
    for d in deps:
        name = _id(d.get("name"), "name")
        reasons = []
        if not re.match(r"^\d+\.\d+\.\d+$", str(d.get("version", ""))):
            reasons.append("version_not_pinned")
        if not _SHA.match(str(d.get("sha256", ""))):
            reasons.append("hash_missing")
        if d.get("license") not in _PERMISSIVE:
            reasons.append("license_not_allowlisted")
        (blocked if reasons else ok).append(
            {"name": name, **({"reasons": reasons} if reasons else {})})
    return {"ok": ok, "blocked": blocked, "clean": not blocked}


def _semver(v):
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", str(v))
    if not m:
        raise ValueError("invalid version")
    return tuple(int(x) for x in m.groups())


def plan_library_sync(*, local, remote):
    """1318: external library sync; downgrades refused, never silent."""
    update, keep, refused = [], [], []
    for name in sorted(set(local) | set(remote)):
        _id(name, "library_id")
        if name not in local:
            update.append(name)
        elif name not in remote or _semver(local[name]) == _semver(remote[name]):
            keep.append(name)
        elif _semver(remote[name]) > _semver(local[name]):
            update.append(name)
        else:
            refused.append(name)
    return {"update": update, "keep": keep, "downgrade_refused": refused,
            "approval_required": bool(update)}


def validate_plugin_listing(listing):
    """1319: marketplace plugin gate — signed, hashed, licensed, sandboxed."""
    pid = _id(listing.get("plugin_id"), "plugin_id")
    _sha(listing.get("sha256"))
    reasons = []
    if listing.get("signed") is not True:
        reasons.append("unsigned")
    if listing.get("license") not in _PERMISSIVE:
        reasons.append("license_not_allowlisted")
    if listing.get("sandbox") != "separate_process":
        reasons.append("in_process_forbidden")
    return {"plugin_id": pid, "installable": not reasons, "reasons": reasons,
            "approval_required": True}


def validate_template_listing(listing):
    """1320: marketplace template gate — declarative only, no script/URL."""
    tid = _id(listing.get("template_id"), "template_id")
    _sha(listing.get("sha256"))
    if listing.get("category") not in {"title", "lower_third", "outro", "sequence"}:
        raise ValueError("unknown category")
    reasons = []
    if listing.get("license") not in _PERMISSIVE:
        reasons.append("license_not_allowlisted")
    if listing.get("has_scripts") or listing.get("external_refs"):
        reasons.append("non_declarative_content")
    if listing.get("schema_version") != 1:
        reasons.append("unsupported_schema")
    return {"template_id": tid, "installable": not reasons, "reasons": reasons,
            "approval_required": True}
