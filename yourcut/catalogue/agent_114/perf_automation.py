"""Agent 114 — logique pure stdlib (ids 995-1003).

Aucun acces disque/reseau/shell, aucun chemin libre, aucun secret:
les mesures (octets, compteurs) sont fournies par le noyau confine,
les references sont des asset_id/project_id/job_id opaques, les macros
et automatisations ne contiennent que des operations typees allowlistees
(jamais script.*, shortcuts.*, ui.*, shell ou command_run).
"""
from __future__ import annotations
import re
_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
ALLOWED_OPS={"clip.add","clip.split","clip.trim","clip.move","clip.remove","audio.set_gain","caption.set","caption.remove","effect.add","effect.remove"}
FORBIDDEN_PREFIXES=("script.","shortcuts.","ui.","ui_","prefs.","shell","command")
def _id(v,name):
    if not isinstance(v,str) or not _ID.match(v): raise ValueError(f"{name} invalide")
    return v
def _num(v,name,lo=0):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or v<lo: raise ValueError(f"{name} invalide")
    return v

def disk_status(total_bytes,free_bytes,project_bytes=0,warn_ratio=0.15,critical_ratio=0.05):
    """995: etat disque depuis mesures du noyau (aucun chemin expose)."""
    _num(total_bytes,"total_bytes",1);_num(free_bytes,"free_bytes");_num(project_bytes,"project_bytes")
    if free_bytes>total_bytes: raise ValueError("free>total")
    if not 0<critical_ratio<warn_ratio<1: raise ValueError("seuils invalides")
    ratio=free_bytes/total_bytes
    level="critical" if ratio<=critical_ratio else "warn" if ratio<=warn_ratio else "ok"
    return {"level":level,"free_ratio":round(ratio,6),"free_bytes":int(free_bytes),"project_bytes":int(project_bytes),"can_render":level!="critical"}

def network_status(samples,min_mbps=1.0):
    """996: debit/latence depuis echantillons {t_s,bytes,latency_ms} du noyau."""
    if not isinstance(samples,list) or len(samples)<2: raise ValueError("2 echantillons min")
    prev=None;rates=[];lat=[]
    for s in samples:
        _num(s["t_s"],"t_s");_num(s["bytes"],"bytes")
        if "latency_ms" in s: lat.append(_num(s["latency_ms"],"latency_ms"))
        if prev is not None:
            dt=s["t_s"]-prev["t_s"];db=s["bytes"]-prev["bytes"]
            if dt<=0 or db<0: raise ValueError("echantillons non monotones")
            rates.append(db*8/dt/1e6)
        prev=s
    mbps=min(rates)
    return {"mbps_min":round(mbps,3),"mbps_avg":round(sum(rates)/len(rates),3),
            "latency_ms_max":max(lat) if lat else None,"level":"ok" if mbps>=min_mbps else "slow"}

def order_tasks(tasks):
    """997: tri stable priorite decroissante puis FIFO (seq), dependances d abord."""
    seen=set();out=[]
    for t in tasks:
        _id(t["job_id"],"job_id");_num(t.get("priority",0),"priority")
        if t["job_id"] in seen: raise ValueError("job_id duplique")
        seen.add(t["job_id"])
    pending=sorted(tasks,key=lambda t:(-t.get("priority",0),t.get("seq",0)))
    done=set()
    while pending:
        ready=[t for t in pending if set(t.get("depends_on",[]))<=done]
        if not ready: raise ValueError("dependances cycliques ou inconnues")
        nxt=ready[0];out.append(nxt["job_id"]);done.add(nxt["job_id"]);pending.remove(nxt)
    return out

def parallel_plan(tasks,max_workers=2):
    """998: vagues paralleles respectant dependances et plafond (1..8, comme jobs.py)."""
    if isinstance(max_workers,bool) or not isinstance(max_workers,int) or not 1<=max_workers<=8:
        raise ValueError("max_workers 1..8")
    order=order_tasks(tasks);by={t["job_id"]:t for t in tasks};done=set();waves=[]
    remaining=list(order)
    while remaining:
        wave=[]
        for jid in remaining:
            if set(by[jid].get("depends_on",[]))<=done and len(wave)<max_workers: wave.append(jid)
        if not wave: raise ValueError("blocage dependances")
        waves.append(wave);done.update(wave);remaining=[j for j in remaining if j not in wave]
    return {"max_workers":max_workers,"waves":waves}

def distributed_plan(chunks,workers):
    """999: plan seulement; execution = workers distants/cloud (materiel/compte)."""
    if not chunks or not workers: raise ValueError("chunks/workers requis")
    for w in workers: _id(w,"worker_id")
    assign={w:[] for w in workers}
    for i,c in enumerate(sorted(chunks,key=lambda c:c["start_ms"])):
        _num(c["start_ms"],"start_ms");_num(c["end_ms"],"end_ms",1)
        if c["end_ms"]<=c["start_ms"]: raise ValueError("chunk vide")
        assign[workers[i%len(workers)]].append({"start_ms":c["start_ms"],"end_ms":c["end_ms"]})
    return {"assignments":assign,"requires":"remote_workers_cloud_account","approval":"required"}

def recovery_decision(journal_head,snapshot_head,pending_ops):
    """1000: reprise deterministe; jamais de reexecution d op deja commitee."""
    for v,n in [(journal_head,"journal_head"),(snapshot_head,"snapshot_head")]:
        if v is not None: _id(v,n)
    committed={o["op_id"] for o in pending_ops if o.get("committed")}
    replay=[_id(o["op_id"],"op_id") for o in pending_ops if not o.get("committed")]
    if journal_head is None and snapshot_head is None:
        return {"action":"start_fresh","replay_op_ids":[],"approval":"none"}
    return {"action":"recover_from_journal" if journal_head else "recover_from_snapshot",
            "replay_op_ids":replay,"skipped_committed":sorted(committed),"approval":"required"}

def validate_macro(macro):
    """1001: macro = suite d operations typees allowlistees, parametres asset_id only."""
    _id(macro["macro_id"],"macro_id");steps=macro.get("steps")
    if not isinstance(steps,list) or not 1<=len(steps)<=100: raise ValueError("steps 1..100")
    for s in steps:
        op=s.get("op","")
        if op.startswith(FORBIDDEN_PREFIXES) or op not in ALLOWED_OPS: raise ValueError(f"op interdite: {op}")
        for k,v in s.get("params",{}).items():
            if k in ("path","command","shell","script","url"): raise ValueError(f"param interdit: {k}")
            if k.endswith("_id"): _id(v,k)
    return {"macro_id":macro["macro_id"],"steps":len(steps),"approval":"required_before_run"}

def shortcut_conflicts(bindings,reserved=()):
    """1002: conflits de raccourcis personnalises (normalisation casse/espaces)."""
    norm=lambda s:"+".join(p.strip().lower() for p in s.split("+") if p.strip())
    seen={norm(r):"<reserved>" for r in reserved};conf=[]
    for b in bindings:
        _id(b["command_id"],"command_id");k=norm(b["shortcut"])
        if not k: raise ValueError("raccourci vide")
        if k in seen: conf.append({"shortcut":k,"commands":[seen[k],b["command_id"]]})
        else: seen[k]=b["command_id"]
    return {"conflicts":conf,"ok":not conf}

def automation_decision(rule,event):
    """1003: regle declencheur->macro typee; execution toujours sur approbation."""
    _id(rule["rule_id"],"rule_id")
    if rule.get("trigger") not in {"job_succeeded","job_failed","asset_imported","project_opened","schedule"}:
        raise ValueError("trigger inconnu")
    validate_macro(rule["macro"])
    fired=event.get("type")==rule["trigger"]
    return {"rule_id":rule["rule_id"],"fired":fired,
            "action":"propose_macro_for_approval" if fired else "none","approval":"required"}
