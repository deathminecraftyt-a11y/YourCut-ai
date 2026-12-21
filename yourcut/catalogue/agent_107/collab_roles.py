"""Agent 107 — RBAC collaboration + commentaires projet (logique pure stdlib).

Fail-closed : rôle/permission inconnu = refus. Aucun secret, aucun réseau,
aucun shell. asset_id seulement pour les médias. Non intégré à l'app/MCP :
prototype testé localement, pas une preuve bout en bout.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

ROLES = ("administrateur", "editeur", "monteur", "coloriste",
         "ingenieur_son", "lecteur")
PERMISSIONS = frozenset({
    "project.read", "project.write", "project.delete",
    "members.manage", "roles.manage",
    "timeline.edit", "media.import", "color.edit", "audio.edit",
    "comment.create", "comment.resolve", "comment.delete", "export.create",
})
_MATRIX = {
    "administrateur": PERMISSIONS,
    "editeur": frozenset({"project.read", "project.write", "timeline.edit",
        "media.import", "color.edit", "audio.edit", "comment.create",
        "comment.resolve", "export.create"}),
    "monteur": frozenset({"project.read", "timeline.edit", "media.import",
        "comment.create", "comment.resolve"}),
    "coloriste": frozenset({"project.read", "color.edit",
        "comment.create", "comment.resolve"}),
    "ingenieur_son": frozenset({"project.read", "audio.edit",
        "comment.create", "comment.resolve"}),
    "lecteur": frozenset({"project.read"}),
}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

class CollabRoleError(ValueError):
    code = "collab_role_refuse"

def permissions_for(role: str) -> frozenset:
    if role not in _MATRIX:
        raise CollabRoleError(f"rôle inconnu: {role!r}")
    return _MATRIX[role]

def can(role: str, permission: str) -> bool:
    """Fail-closed : inconnu -> False (jamais d'exception qui ouvre)."""
    if permission not in PERMISSIONS or role not in _MATRIX:
        return False
    return permission in _MATRIX[role]

def require(role: str, permission: str) -> None:
    if not can(role, permission):
        raise CollabRoleError(f"{role} ne peut pas {permission}")

def assign_role(actor_role: str, target_role: str) -> str:
    """Seul l'administrateur attribue un rôle (skill sécurité pt 9-10)."""
    require(actor_role, "roles.manage")
    if target_role not in ROLES:
        raise CollabRoleError(f"rôle inconnu: {target_role!r}")
    return target_role

@dataclass
class Comment:
    comment_id: str
    project_id: str
    author_id: str
    text: str
    anchor_frame: int = 0
    resolved: bool = False
    replies: list = field(default_factory=list)

    def __post_init__(self):
        for name in ("comment_id", "project_id", "author_id"):
            if not _ID_RE.match(getattr(self, name) or ""):
                raise CollabRoleError(f"{name} invalide")
        if not isinstance(self.text, str) or not self.text.strip() \
                or len(self.text) > 2000 or any(ord(c) < 32 and c not in "\n\t" for c in self.text):
            raise CollabRoleError("texte de commentaire invalide (1-2000 car.)")
        if not isinstance(self.anchor_frame, int) or isinstance(self.anchor_frame, bool) \
                or self.anchor_frame < 0:
            raise CollabRoleError("anchor_frame entier >= 0 requis")
        self.text = self.text.strip()

def create_comment(role: str, **kwargs) -> Comment:
    require(role, "comment.create")
    return Comment(**kwargs)

def resolve_comment(role: str, comment: Comment, actor_id: str) -> Comment:
    require(role, "comment.resolve")
    if actor_id != comment.author_id and role not in ("administrateur", "editeur"):
        raise CollabRoleError("seul l'auteur, un éditeur ou l'admin résout")
    comment.resolved = True
    return comment
