"""Logique pure sécurité YourCut (agent 121) — stdlib uniquement.

Ne stocke aucun secret, n'ouvre aucun réseau, ne fait aucun chiffrement
maison : le chiffrement réel exige une bibliothèque auditée (voir spec.json).
Fournit : vérification TOTP RFC 6238 (secret fourni transitoirement par
l'appelant coffre, jamais via un outil IA), registre de sessions révocable
à distance, matrice de permissions par utilisateur et par projet,
validation d'un descripteur de stockage local.
"""
from __future__ import annotations
import hashlib, hmac, re, struct, time
from dataclasses import dataclass, field

_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")

def _check_id(v, name):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"{name}: identifiant invalide")
    return v

def totp_code(secret: bytes, at: float | None = None, period: int = 30, digits: int = 6) -> str:
    if not isinstance(secret, (bytes, bytearray)) or len(secret) < 10:
        raise ValueError("secret TOTP trop court")
    counter = int((time.time() if at is None else at) // period)
    digest = hmac.new(bytes(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[o:o+4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)

def verify_totp(secret: bytes, code: str, at: float | None = None, window: int = 1) -> bool:
    if not isinstance(code, str) or not code.isdigit() or len(code) != 6:
        return False
    now = time.time() if at is None else at
    return any(hmac.compare_digest(totp_code(secret, now + d * 30), code)
               for d in range(-window, window + 1))

@dataclass
class Session:
    session_id: str; user_id: str; device_id: str
    created_at: float; expires_at: float; revoked_at: float | None = None
    def active(self, now: float) -> bool:
        return self.revoked_at is None and now < self.expires_at

class SessionRegistry:
    """Gestion des sessions + déconnexion à distance (révocation ciblée/totale)."""
    def __init__(self): self._s: dict[str, Session] = {}
    def create(self, session_id, user_id, device_id, now, ttl=30*86400):
        _check_id(session_id, "session_id"); _check_id(user_id, "user_id"); _check_id(device_id, "device_id")
        if session_id in self._s: raise ValueError("session en double")
        s = Session(session_id, user_id, device_id, now, now + ttl); self._s[session_id] = s; return s
    def list_for_user(self, user_id, now):
        return [s for s in self._s.values() if s.user_id == user_id and s.active(now)]
    def revoke(self, session_id, now) -> bool:  # déconnexion à distance d'un appareil
        s = self._s.get(session_id)
        if s is None or s.revoked_at is not None: return False
        s.revoked_at = now; return True
    def revoke_all_except(self, user_id, keep_session_id, now) -> int:
        n = 0
        for s in self._s.values():
            if s.user_id == user_id and s.session_id != keep_session_id and s.active(now):
                s.revoked_at = now; n += 1
        return n
    def is_valid(self, session_id, now) -> bool:
        s = self._s.get(session_id); return bool(s and s.active(now))

ROLES = {"viewer": {"read"}, "editor": {"read", "write"}, "owner": {"read", "write", "admin", "publish"}}

@dataclass
class PermissionMatrix:
    """Permissions par utilisateur (rôle global) et par projet (rôle projet).
    Fail-closed : inconnu = refusé ; le rôle projet prime, sans dépasser le global
    sauf owner du projet."""
    global_roles: dict = field(default_factory=dict)      # user_id -> role
    project_roles: dict = field(default_factory=dict)     # (project_id, user_id) -> role
    def set_global(self, user_id, role):
        _check_id(user_id, "user_id")
        if role not in ROLES: raise ValueError("rôle inconnu")
        self.global_roles[user_id] = role
    def set_project(self, project_id, user_id, role):
        _check_id(project_id, "project_id"); _check_id(user_id, "user_id")
        if role not in ROLES: raise ValueError("rôle inconnu")
        self.project_roles[(project_id, user_id)] = role
    def can(self, user_id, action, project_id=None) -> bool:
        if action not in {"read", "write", "admin", "publish"}: return False
        if project_id is not None and (project_id, user_id) in self.project_roles:
            return action in ROLES[self.project_roles[(project_id, user_id)]]
        role = self.global_roles.get(user_id)
        return bool(role and action in ROLES[role])

def validate_local_storage(descriptor: dict) -> dict:
    """Stockage local : descripteur sans chemin libre ni secret, asset_id only."""
    if not isinstance(descriptor, dict): raise ValueError("descripteur invalide")
    forbidden = {"path", "chemin", "secret", "token", "password", "api_key"}
    if forbidden & set(descriptor): raise ValueError("clé interdite dans le descripteur")
    mode = descriptor.get("mode")
    if mode not in {"local", "local_encrypted", "cloud_opt_in"}:
        raise ValueError("mode de stockage inconnu")
    return {"mode": mode, "encrypted": mode == "local_encrypted",
            "quota_mb": int(descriptor.get("quota_mb", 0)) or None}
