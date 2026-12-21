"""Collaboration YourCut (agent 110) : logique pure stdlib, aucun reseau/secret.
Discussions, taches, attribution, progression, delais, revision, validations,
liens de previsualisation (empreinte seulement), controle d'acces par role.
Les identifiants d'assets sont opaques (asset_id), jamais de chemins."""
from __future__ import annotations
import hashlib, hmac, re, secrets
from datetime import datetime, timezone, timedelta

_ID=re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
ROLES={"viewer":0,"commenter":1,"editor":2,"admin":3}
class CollabBoardError(ValueError): pass
def _id(v,n):
    if not isinstance(v,str) or not _ID.match(v): raise CollabBoardError(f"{n} invalide")
    return v
def _aware(v,n):
    if not isinstance(v,datetime) or v.tzinfo is None: raise CollabBoardError(f"{n}: datetime aware requis")
    return v.astimezone(timezone.utc)

class CollabBoard:
    def __init__(self, project_id, members):  # members: {user_id: role}
        self.project_id=_id(project_id,"project_id")
        if not members: raise CollabBoardError("membres requis")
        self.members={}
        for u,r in members.items():
            _id(u,"user_id")
            if r not in ROLES: raise CollabBoardError(f"role inconnu: {r}")
            self.members[u]=r
        if "admin" not in self.members.values(): raise CollabBoardError("au moins un admin")
        self.threads={}; self.tasks={}; self.validations=[]; self.links={}
        self._seq=0
    def _next(self,p): self._seq+=1; return f"{p}-{self._seq}"
    def require(self,user,min_role):
        if ROLES.get(self.members.get(user,""),-1) < ROLES[min_role]:
            raise CollabBoardError("acces refuse (fail-closed)")
    # 960 discussions
    def post_message(self,user,body,asset_id=None,thread_id=None,at=None):
        self.require(user,"commenter")
        if not isinstance(body,str) or not body.strip() or len(body)>4000: raise CollabBoardError("message invalide")
        if asset_id is not None: _id(asset_id,"asset_id")
        tid=thread_id or self._next("thread")
        if thread_id and tid not in self.threads: raise CollabBoardError("fil inconnu")
        msg={"id":self._next("msg"),"author":user,"body":body.strip(),"asset_id":asset_id,
             "at":_aware(at or datetime.now(timezone.utc),"at").isoformat()}
        self.threads.setdefault(tid,[]).append(msg); return {"thread_id":tid,"message":msg}
    # 961-962 taches + attribution
    def create_task(self,user,title,assignee=None,due=None,asset_id=None):
        self.require(user,"editor")
        if not isinstance(title,str) or not title.strip(): raise CollabBoardError("titre requis")
        if assignee is not None and assignee not in self.members: raise CollabBoardError("assigne non membre")
        if asset_id is not None: _id(asset_id,"asset_id")
        t={"id":self._next("task"),"title":title.strip(),"assignee":assignee,"status":"todo",
           "due":_aware(due,"due").isoformat() if due else None,"asset_id":asset_id,"created_by":user}
        self.tasks[t["id"]]=t; return dict(t)
    def assign_task(self,user,task_id,assignee):
        self.require(user,"editor")
        if task_id not in self.tasks: raise CollabBoardError("tache inconnue")
        if assignee not in self.members: raise CollabBoardError("assigne non membre")
        self.tasks[task_id]["assignee"]=assignee; return dict(self.tasks[task_id])
    def set_task_status(self,user,task_id,status):
        self.require(user,"commenter")
        t=self.tasks.get(task_id)
        if not t: raise CollabBoardError("tache inconnue")
        if status not in ("todo","doing","review","done"): raise CollabBoardError("statut inconnu")
        if user!=t["assignee"] and ROLES[self.members[user]]<ROLES["editor"]:
            raise CollabBoardError("seul l'assigne ou un editeur change le statut")
        t["status"]=status; return dict(t)
    # 963 progression / 964 delais
    def progress(self,user,now=None):
        self.require(user,"viewer"); now=_aware(now or datetime.now(timezone.utc),"now")
        total=len(self.tasks); done=sum(t["status"]=="done" for t in self.tasks.values())
        overdue=[t["id"] for t in self.tasks.values() if t["due"] and t["status"]!="done"
                 and datetime.fromisoformat(t["due"])<now]
        return {"total":total,"done":done,"percent":round(100*done/total,1) if total else 0.0,
                "overdue_task_ids":overdue,
                "by_assignee":{u:sum(t["assignee"]==u and t["status"]!="done" for t in self.tasks.values())
                               for u in self.members}}
    # 965 revision + 966 historique validations (append-only)
    def review(self,user,asset_id,decision,note="",at=None):
        self.require(user,"editor"); _id(asset_id,"asset_id")
        if decision not in ("approved","changes_requested","rejected"): raise CollabBoardError("decision inconnue")
        e={"id":self._next("val"),"asset_id":asset_id,"reviewer":user,"decision":decision,
           "note":str(note)[:1000],"at":_aware(at or datetime.now(timezone.utc),"at").isoformat()}
        self.validations.append(e); return dict(e)
    def validation_history(self,user,asset_id=None):
        self.require(user,"viewer")
        return [dict(e) for e in self.validations if asset_id is None or e["asset_id"]==asset_id]
    # 967 lien de previsualisation : jeton montre une fois, seule l'empreinte est gardee
    def create_preview_link(self,user,asset_id,ttl_hours=72,now=None):
        self.require(user,"editor"); _id(asset_id,"asset_id")
        if not (1<=ttl_hours<=720): raise CollabBoardError("ttl 1..720 h")
        now=_aware(now or datetime.now(timezone.utc),"now"); token=secrets.token_urlsafe(24)
        lid=self._next("link")
        self.links[lid]={"id":lid,"asset_id":asset_id,"sha256":hashlib.sha256(token.encode()).hexdigest(),
                         "expires_at":(now+timedelta(hours=ttl_hours)).isoformat(),"revoked":False}
        return {"link_id":lid,"token":token,"expires_at":self.links[lid]["expires_at"],
                "note":"hebergeur cloud requis pour servir le lien; jeton a ne jamais journaliser"}
    def check_preview_link(self,link_id,token,now=None):
        now=_aware(now or datetime.now(timezone.utc),"now"); l=self.links.get(link_id)
        if not l or l["revoked"] or datetime.fromisoformat(l["expires_at"])<=now: return False
        return hmac.compare_digest(l["sha256"],hashlib.sha256(str(token).encode()).hexdigest())
    def revoke_preview_link(self,user,link_id):
        self.require(user,"editor")
        if link_id not in self.links: raise CollabBoardError("lien inconnu")
        self.links[link_id]["revoked"]=True; return {"link_id":link_id,"revoked":True}
