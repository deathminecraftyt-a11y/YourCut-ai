"""YourCut catalogue agent 109 — collaboration sync (features 951-959).

Pure in-memory logic, fail-closed. No network/server: real-time simultaneous
editing and cross-device sync require a Quantum sync server (see spec.json).
IDs are opaque strings; no secrets stored.
"""
from __future__ import annotations
import copy, hashlib, time

class CollabError(ValueError): pass

def _id(v, name):
    if not isinstance(v, str) or not v.strip() or len(v) > 128:
        raise CollabError(f"{name} invalide")
    return v

class CollabSync:
    def __init__(self, now=time.time):
        self._now = now
        self.locks = {}          # (project, sequence) -> {owner, expires}
        self.presence = {}       # project -> {user: last_seen}
        self.changes = []        # append-only change log, seq = index+1
        self.entities = {}       # (project, entity) -> {version, value, author}
        self.shared_versions = {}# project -> [{version_id,label,author,at,snapshot}]
        self.shares = []         # {kind: media|library, item, grantee, level}
        self.workspaces = {}     # ws_id -> {name, members:set}
        self.notifications = []  # {user, kind, payload, read}

    # 951 sequence locks -------------------------------------------------
    def lock_sequence(self, project_id, sequence_id, user_id, ttl_s=300):
        _id(project_id,"project_id"); _id(sequence_id,"sequence_id"); _id(user_id,"user_id")
        if not (0 < ttl_s <= 86400): raise CollabError("ttl_s invalide")
        key=(project_id,sequence_id); cur=self.locks.get(key); t=self._now()
        if cur and cur["expires"]>t and cur["owner"]!=user_id:
            raise CollabError(f"sequence verrouillee par {cur['owner']}")
        self.locks[key]={"owner":user_id,"expires":t+ttl_s}
        return {"locked":True,"owner":user_id,"expires":t+ttl_s}

    def unlock_sequence(self, project_id, sequence_id, user_id):
        key=(project_id,sequence_id); cur=self.locks.get(key)
        if not cur: return {"locked":False}
        if cur["owner"]!=user_id: raise CollabError("verrou d'un autre utilisateur")
        del self.locks[key]; return {"locked":False}

    def lock_status(self, project_id, sequence_id):
        cur=self.locks.get((project_id,sequence_id))
        if not cur or cur["expires"]<=self._now(): return {"locked":False,"owner":None}
        return {"locked":True,"owner":cur["owner"],"expires":cur["expires"]}

    # 952 simultaneous editing (presence + guarded apply) ----------------
    def heartbeat(self, project_id, user_id):
        _id(project_id,"project_id"); _id(user_id,"user_id")
        self.presence.setdefault(project_id,{})[user_id]=self._now()
        return {"present":self.present_users(project_id)}

    def present_users(self, project_id, within_s=60):
        t=self._now()
        return sorted(u for u,seen in self.presence.get(project_id,{}).items() if t-seen<=within_s)

    # 953/954 sync + conflicts -------------------------------------------
    def apply_change(self, project_id, entity_id, user_id, base_version, value):
        """Apply if base_version matches current; else report conflict (954)."""
        _id(project_id,"project_id"); _id(entity_id,"entity_id"); _id(user_id,"user_id")
        if not isinstance(base_version,int) or base_version<0: raise CollabError("base_version invalide")
        key=(project_id,entity_id); cur=self.entities.get(key,{"version":0,"value":None,"author":None})
        if base_version!=cur["version"]:
            return {"applied":False,"conflict":True,"current_version":cur["version"],
                    "current_value":copy.deepcopy(cur["value"]),"current_author":cur["author"]}
        new={"version":cur["version"]+1,"value":copy.deepcopy(value),"author":user_id}
        self.entities[key]=new
        self.changes.append({"seq":len(self.changes)+1,"project_id":project_id,
            "entity_id":entity_id,"user_id":user_id,"version":new["version"],
            "value":copy.deepcopy(value),"at":self._now()})
        return {"applied":True,"conflict":False,"version":new["version"],"seq":len(self.changes)}

    def resolve_conflict(self, project_id, entity_id, user_id, strategy, value=None):
        """strategy: keep_current | take_mine (value required, re-based on current)."""
        key=(project_id,entity_id); cur=self.entities.get(key)
        if not cur: raise CollabError("entite inconnue")
        if strategy=="keep_current":
            return {"resolved":True,"version":cur["version"],"value":copy.deepcopy(cur["value"])}
        if strategy=="take_mine":
            r=self.apply_change(project_id,entity_id,user_id,cur["version"],value)
            return {"resolved":r["applied"],"version":r.get("version"),"value":copy.deepcopy(value)}
        raise CollabError("strategie inconnue (keep_current|take_mine)")

    def changes_since(self, project_id, since_seq=0):
        if not isinstance(since_seq,int) or since_seq<0: raise CollabError("since_seq invalide")
        out=[copy.deepcopy(c) for c in self.changes if c["project_id"]==project_id and c["seq"]>since_seq]
        return {"changes":out,"cursor":len(self.changes)}

    # 955 shared versions --------------------------------------------------
    def publish_shared_version(self, project_id, user_id, label):
        _id(project_id,"project_id"); _id(user_id,"user_id"); _id(label,"label")
        snapshot={e:copy.deepcopy(v["value"]) for (p,e),v in self.entities.items() if p==project_id}
        digest=hashlib.sha256(repr(sorted(snapshot.items())).encode()).hexdigest()[:16]
        entry={"version_id":f"{project_id}@{len(self.shared_versions.get(project_id,[]))+1}",
               "label":label,"author":user_id,"at":self._now(),"digest":digest,"snapshot":snapshot}
        self.shared_versions.setdefault(project_id,[]).append(entry)
        for u in self.present_users(project_id):
            if u!=user_id: self.notify(u,"shared_version",{"project_id":project_id,"version_id":entry["version_id"]})
        return {k:entry[k] for k in ("version_id","label","author","digest")}

    def list_shared_versions(self, project_id):
        return [{k:v[k] for k in ("version_id","label","author","digest","at")}
                for v in self.shared_versions.get(project_id,[])]

    # 956/957 share media / libraries --------------------------------------
    def share_item(self, kind, item_id, owner_id, grantee_id, level="view"):
        if kind not in ("media","library"): raise CollabError("kind invalide (media|library)")
        if level not in ("view","edit"): raise CollabError("level invalide (view|edit)")
        for v,n in ((item_id,"item_id"),(owner_id,"owner_id"),(grantee_id,"grantee_id")): _id(v,n)
        if owner_id==grantee_id: raise CollabError("partage a soi-meme refuse")
        rec={"kind":kind,"item_id":item_id,"owner_id":owner_id,"grantee_id":grantee_id,"level":level}
        self.shares=[s for s in self.shares if not (s["kind"]==kind and s["item_id"]==item_id and s["grantee_id"]==grantee_id)]
        self.shares.append(rec)
        self.notify(grantee_id,f"share_{kind}",{"item_id":item_id,"level":level})
        return dict(rec)

    def shared_with(self, user_id, kind=None):
        return [dict(s) for s in self.shares if s["grantee_id"]==user_id and (kind is None or s["kind"]==kind)]

    # 958 shared workspaces -------------------------------------------------
    def create_workspace(self, workspace_id, name, owner_id):
        _id(workspace_id,"workspace_id"); _id(name,"name"); _id(owner_id,"owner_id")
        if workspace_id in self.workspaces: raise CollabError("espace deja existant")
        self.workspaces[workspace_id]={"name":name,"members":{owner_id}}
        return {"workspace_id":workspace_id,"name":name,"members":[owner_id]}

    def join_workspace(self, workspace_id, user_id, invited_by):
        ws=self.workspaces.get(workspace_id)
        if not ws: raise CollabError("espace inconnu")
        if invited_by not in ws["members"]: raise CollabError("invitant non membre")
        ws["members"].add(user_id); self.notify(user_id,"workspace_join",{"workspace_id":workspace_id})
        return {"workspace_id":workspace_id,"members":sorted(ws["members"])}

    # 959 notifications -------------------------------------------------------
    def notify(self, user_id, kind, payload=None):
        _id(user_id,"user_id"); _id(kind,"kind")
        self.notifications.append({"user_id":user_id,"kind":kind,"payload":payload or {},"read":False,"at":self._now()})
        return {"queued":True}

    def list_notifications(self, user_id, unread_only=False):
        return [dict(n) for n in self.notifications if n["user_id"]==user_id and (not unread_only or not n["read"])]

    def mark_notifications_read(self, user_id):
        n=0
        for notif in self.notifications:
            if notif["user_id"]==user_id and not notif["read"]: notif["read"]=True; n+=1
        return {"marked":n}
