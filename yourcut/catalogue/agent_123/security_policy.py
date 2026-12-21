"""Agent 123 — politique sécurité/accessibilité, logique pure stdlib.

Aucun shell, aucun chemin libre exposé à l'IA, aucun secret stocké :
les liens partagés ne conservent que le SHA-256 du jeton opaque.
asset_id / project_id / link_id uniquement.
"""
from __future__ import annotations
import hashlib, re
from dataclasses import dataclass, field
from datetime import datetime, timezone

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_ASSET = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")
SCOPES = ("view", "comment", "edit")

def _id(v, name):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"{name} invalide")
    return v

def _aware(dt):
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        raise ValueError("datetime timezone-aware requis")
    return dt

# 1074 — vérification fichiers importés (magic bytes, jamais extension)
_MAGICS = [(b"\x89PNG\r\n\x1a\n", "png", "image"), (b"\xff\xd8\xff", "jpeg", "image"),
           (b"GIF8", "gif", "image"), (b"RIFF", "riff", None), (b"ID3", "mp3", "audio"),
           (b"OggS", "ogg", "audio"), (b"%PDF-", "pdf", "template")]
_EXEC = (b"MZ", b"\x7fELF", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe", b"#!")
def sniff_import(header: bytes, declared_kind: str) -> dict:
    if not isinstance(header, (bytes, bytearray)) or not header:
        return {"ok": False, "reason": "empty"}
    h = bytes(header)
    if any(h.startswith(m) for m in _EXEC):
        return {"ok": False, "reason": "executable_refused"}
    if len(h) >= 12 and h[4:8] == b"ftyp":
        fmt, kind = "mp4", "video"
    elif h.startswith(b"WEBVTT"):
        fmt, kind = "webvtt", "captions"
    else:
        fmt = kind = None
        for magic, f, k in _MAGICS:
            if h.startswith(magic):
                fmt, kind = f, k; break
        if fmt == "riff":
            kind = "video" if h[8:12] == b"AVI " else "audio" if h[8:12] == b"WAVE" else None
            if kind is None: return {"ok": False, "reason": "riff_unknown"}
    if fmt is None:
        return {"ok": False, "reason": "unknown_content"}
    if kind != declared_kind:
        return {"ok": False, "reason": "kind_mismatch", "detected": fmt, "detected_kind": kind}
    return {"ok": True, "format": fmt, "kind": kind, "sha256_header": hashlib.sha256(h).hexdigest()}

# 1075/1079 — isolation projets + médias privés (refus générique, pas d'oracle)
def authorize_asset(project_id: str, asset_id: str, registry: dict) -> bool:
    """registry: {asset_id: {project_id, revoked, private}} — False générique si absent/autre projet/révoqué."""
    _id(project_id, "project_id")
    if not isinstance(asset_id, str) or not _ASSET.match(asset_id):
        return False
    rec = registry.get(asset_id)
    return bool(rec and rec.get("project_id") == project_id and not rec.get("revoked"))

# 1076/1077/1078 — liens partagés : contrôle, expiration, révocation
@dataclass
class ShareLink:
    link_id: str; project_id: str; scope: str; expires_at: datetime
    token_sha256: str; revoked_at: datetime | None = None
    def check(self, token: str, now: datetime, needed: str = "view") -> dict:
        _aware(now)
        if needed not in SCOPES: raise ValueError("scope invalide")
        if self.revoked_at is not None: return {"ok": False, "reason": "revoked"}
        if now >= self.expires_at: return {"ok": False, "reason": "expired"}
        if hashlib.sha256(token.encode()).hexdigest() != self.token_sha256:
            return {"ok": False, "reason": "denied"}
        if SCOPES.index(self.scope) < SCOPES.index(needed):
            return {"ok": False, "reason": "insufficient_scope"}
        return {"ok": True, "scope": self.scope, "project_id": self.project_id}
    def revoke(self, now: datetime) -> bool:
        _aware(now)
        if self.revoked_at is not None: return False
        self.revoked_at = now; return True

def create_share_link(link_id, project_id, scope, expires_at, token, now):
    _id(link_id, "link_id"); _id(project_id, "project_id"); _aware(expires_at); _aware(now)
    if scope not in SCOPES: raise ValueError("scope invalide")
    if expires_at <= now: raise ValueError("expiration dans le passé refusée (lien sans expiration interdit)")
    if not isinstance(token, str) or len(token) < 32: raise ValueError("jeton trop court")
    return ShareLink(link_id, project_id, scope, expires_at, hashlib.sha256(token.encode()).hexdigest())

# 1080 — propriété intellectuelle : droits par asset, fail-closed
def check_rights(rights: dict | None, *, commercial: bool) -> dict:
    if not isinstance(rights, dict) or not rights.get("licence") or not rights.get("source"):
        return {"ok": False, "reason": "rights_missing"}
    if commercial and not rights.get("commercial_use"):
        return {"ok": False, "reason": "commercial_not_allowed"}
    return {"ok": True, "licence": rights["licence"],
            "attribution_required": bool(rights.get("attribution_required")),
            "attribution": rights.get("attribution") if rights.get("attribution_required") else None}

# 1081/1082 — audit accessibilité pur sur HTML (clavier + lecteur d'écran, heuristiques)
def audit_a11y_html(html: str) -> dict:
    issues = []
    if "<html" in html and "lang=" not in html.split(">", 1)[0]: issues.append("html_lang_missing")
    for m in re.finditer(r"<button\b([^>]*)>(.*?)</button>", html, re.S | re.I):
        attrs, inner = m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if not inner and "aria-label" not in attrs: issues.append("button_without_name")
    for m in re.finditer(r"<img\b([^>]*)>", html, re.I):
        if "alt=" not in m.group(1): issues.append("img_without_alt")
    for m in re.finditer(r'tabindex\s*=\s*"?([1-9]\d*)', html): issues.append("positive_tabindex")
    if 'href="#main"' not in html and "skip" not in html.lower(): issues.append("skip_link_missing")
    return {"ok": not issues, "issues": sorted(set(issues)),
            "has_focus_visible_hint": ":focus-visible" in html, "has_live_region": "aria-live" in html}
