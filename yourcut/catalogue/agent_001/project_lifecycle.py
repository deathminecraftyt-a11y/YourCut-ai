"""Pure stdlib logic for project lifecycle (agent 001, ids 1-8).
No filesystem, shell, paths or secrets: ids only. Host/MCP layer performs I/O
after approval where required."""
from __future__ import annotations
import re
_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
def _check_id(v:str)->str:
    if not isinstance(v,str) or not _ID.match(v): raise ValueError("invalid project_id")
    return v
def autosave_due(*,enabled:bool,dirty:bool,now_s:float,last_save_s:float,interval_s:int)->bool:
    if interval_s<1: raise ValueError("interval_s>=1")
    return bool(enabled and dirty and now_s-last_save_s>=interval_s)
def duplicate_name(name:str,existing:list[str])->str:
    base=(name.strip() or "Projet")[:100]; cand=f"{base} (copie)"; n=2
    taken=set(existing)
    while cand in taken: cand=f"{base} (copie {n})"; n+=1
    return cand
def recovery_candidate(candidates:list[dict])->dict|None:
    """Pick newest valid candidate: {project_id:str,revision:int,dirty:bool,saved_at_s:float}."""
    valid=[c for c in candidates if c.get("dirty") and isinstance(c.get("revision"),int) and c["revision"]>=0 and _ID.match(str(c.get("project_id","")))]
    return max(valid,key=lambda c:(c.get("saved_at_s",0),c["revision"])) if valid else None
def prune_versions(versions:list[dict],keep:int,protected_ids:set[str])->list[str]:
    """Return snapshot_ids to prune, oldest first, never protected/head/named."""
    if keep<0: raise ValueError("keep>=0")
    ordered=sorted(versions,key=lambda v:v.get("revision",0))
    removable=[v["snapshot_id"] for v in ordered if v["snapshot_id"] not in protected_ids and not v.get("named") and not v.get("head")]
    excess=max(0,len(ordered)-keep)
    return removable[:excess]
def validate_tool_call(tool:str,project_id:str)->dict:
    allowed={"yourcut.project_create","yourcut.project_open","yourcut.project_save","yourcut.project_autosave_configure","yourcut.project_background_save_status","yourcut.project_recover","yourcut.project_versions_list","yourcut.project_duplicate"}
    if tool not in allowed: raise ValueError("unknown tool")
    return {"tool":tool,"project_id":_check_id(project_id)}
