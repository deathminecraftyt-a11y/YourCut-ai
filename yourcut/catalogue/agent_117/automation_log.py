"""Résumé/filtre du journal d'exécution des automatisations — logique pure.

Consomme des entrées déjà lues (dicts), ne lit aucun fichier : le journal
durable chaîné par hash reste yourcut/core/journal.py.
"""
from __future__ import annotations

STATUSES = ("prepared", "committed", "aborted", "event", "unknown")

def _status(e) -> str:
    t = str(e.get("type", "")) if isinstance(e, dict) else ""
    s = t.split(".", 1)[1] if t.startswith("tx.") else t
    return s if s in STATUSES else "unknown"

def _tool(e):
    payload = e.get("payload") if isinstance(e, dict) else None
    tool = payload.get("tool") if isinstance(payload, dict) else None
    return tool if isinstance(tool, str) and tool else None

def summarize(entries: list) -> dict:
    counts = {s: 0 for s in STATUSES}
    tools = {}
    for e in entries:
        counts[_status(e)] += 1
        tool = _tool(e)
        if tool:
            tools[tool] = tools.get(tool, 0) + 1
    return {"total": len(entries), "by_status": counts, "by_tool": dict(sorted(tools.items()))}

def filter_entries(entries: list, *, tool: str | None = None, status: str | None = None,
                   since_seq: int | None = None, limit: int = 100) -> list:
    if limit < 1 or limit > 1000:
        raise ValueError("limit 1..1000")
    if status is not None and status not in STATUSES:
        raise ValueError(f"status inconnu: {status!r}")
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        seq = e.get("seq", 0)
        if since_seq is not None and (not isinstance(seq, int) or isinstance(seq, bool) or seq < since_seq):
            continue
        if tool is not None and _tool(e) != tool:
            continue
        if status is not None and _status(e) != status:
            continue
        out.append(e)
    return out[-limit:]
