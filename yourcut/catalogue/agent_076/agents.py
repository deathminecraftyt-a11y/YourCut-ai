"""Logique pure stdlib: agents specialises YourCut, orchestration, validation
humaine, historique chaine, comparaison avant/apres, verification.
Aucun shell, aucun acces fichier reseau: asset_id/project_id opaques seulement.
Les moteurs reels (couleur Craft, audio FFmpeg, faster-whisper separe, QA)
restent derriere les outils yourcut.* declares dans spec.json; ce module ne
fait que planifier/valider/tracer, jamais appliquer sans approbation humaine.
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, field

ROLES={"coloriste","sound_designer","sous_titres","verification"}
# outil d'ecriture existant ou propose par role (voir spec.json)
ROLE_TOOLS={"coloriste":"yourcut.color_update","sound_designer":"yourcut.audio_mix_update",
 "sous_titres":"yourcut.captions_update","verification":"yourcut.qa_report"}
WRITE_ROLES={"coloriste","sound_designer","sous_titres"}  # verification = lecture

class AgentError(ValueError): pass

@dataclass(frozen=True)
class Task:
    task_id:str; role:str; project_id:str; params:dict=field(default_factory=dict)
    depends_on:tuple=()
    def validate(self):
        if self.role not in ROLES: raise AgentError(f"role inconnu: {self.role}")
        if not self.task_id or not self.project_id: raise AgentError("ids requis")
        for k in self.params:
            if k in ("path","command","shell","url"): raise AgentError(f"parametre interdit: {k}")
        return self
    @property
    def needs_approval(self): return self.role in WRITE_ROLES
    def to_tool_call(self):
        self.validate()
        return {"tool":ROLE_TOOLS[self.role],"task_id":self.task_id,
                "project_id":self.project_id,"params":dict(self.params),
                "approval":"humaine_requise" if self.needs_approval else "lecture"}

def orchestrate(tasks):
    """Tri topologique deterministe; cycle/dependance inconnue = refus."""
    tasks=[t.validate() for t in tasks]; ids={t.task_id for t in tasks}
    if len(ids)!=len(tasks): raise AgentError("task_id duplique")
    for t in tasks:
        if not set(t.depends_on)<=ids: raise AgentError("dependance inconnue")
    done,order,rest=set(),[],list(tasks)
    while rest:
        ready=sorted([t for t in rest if set(t.depends_on)<=done],key=lambda t:t.task_id)
        if not ready: raise AgentError("cycle de dependances")
        for t in ready: order.append(t); done.add(t.task_id); rest.remove(t)
    return [t.to_tool_call() for t in order]

class ApprovalGate:
    """Validation humaine: pending -> approved|rejected, usage unique, pas d'auto-approbation."""
    def __init__(self): self._s={}
    def submit(self,plan_id,actor):
        if plan_id in self._s: raise AgentError("plan deja soumis")
        self._s[plan_id]={"actor":actor,"state":"pending"}
    def decide(self,plan_id,approver,approve:bool):
        r=self._s.get(plan_id)
        if not r or r["state"]!="pending": raise AgentError("plan non en attente")
        if approver==r["actor"]: raise AgentError("auto-approbation interdite")
        r["state"]="approved" if approve else "rejected"; r["approver"]=approver
        return r["state"]
    def consume(self,plan_id):
        r=self._s.get(plan_id)
        if not r or r["state"]!="approved": raise AgentError("non approuve")
        r["state"]="consumed"; return True

class HistoryLog:
    """Historique actions IA append-only chaine par hash (miroir logique du journal)."""
    def __init__(self): self.entries=[]
    def append(self,actor,tool,project_id,summary):
        prev=self.entries[-1]["hash"] if self.entries else "sha256:"+"0"*64
        body={"seq":len(self.entries)+1,"actor":actor,"tool":tool,
              "project_id":project_id,"summary":summary,"prev":prev}
        h="sha256:"+hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
        self.entries.append({**body,"hash":h}); return h
    def verify(self):
        prev="sha256:"+"0"*64
        for e in self.entries:
            body={k:e[k] for k in ("seq","actor","tool","project_id","summary","prev")}
            if e["prev"]!=prev: return False
            if e["hash"]!="sha256:"+hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest(): return False
            prev=e["hash"]
        return True

def diff_before_after(before:dict,after:dict):
    """Comparaison avant/apres IA sur etats documentaires (dicts plats imbriques simples)."""
    added=sorted(set(after)-set(before)); removed=sorted(set(before)-set(after))
    changed=sorted(k for k in set(before)&set(after) if before[k]!=after[k])
    return {"added":added,"removed":removed,"changed":changed,
            "identical":not(added or removed or changed)}

def verification_report(checks:dict):
    """Agent verification: checks {nom: bool}; unverified obligatoire si incomplet."""
    failed=sorted(k for k,v in checks.items() if not v)
    return {"passed":sorted(k for k,v in checks.items() if v),"failed":failed,
            "ok":bool(checks) and not failed,
            "unverified":[] if checks else ["aucun controle execute"]}
