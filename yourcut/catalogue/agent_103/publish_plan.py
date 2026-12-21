"""Agent 103 — publication X/LinkedIn/autres, OAuth, comptes/chaînes,
génération titres/descriptions/hashtags (ids 898-906).

Logique pure, aucun réseau, aucun secret, aucune publication réelle.
S'appuie sur le cadre existant yourcut/export/publish.py (aperçu hashé,
approbation, publisher injecté) : ici on prépare/valide le plan en amont.
Règles skills : rien n'est publié sans accord explicite (video-creator-ai)
et QA vidéo passée avant livraison (in-this-town-qa-video).
Limites ci-dessous = limites internes prudentes du plan, pas une promesse
sur les quotas réels des plateformes (à revérifier au branchement connecteur).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone

# platform -> limites internes + scopes OAuth minimaux (lecture identité + publier)
PLATFORMS = {
    "x": {"title_max": 100, "text_max": 280, "hashtags_max": 3,
          "scopes": ("tweet.write", "users.read", "offline.access")},
    "linkedin": {"title_max": 200, "text_max": 3000, "hashtags_max": 5,
                 "scopes": ("w_member_social", "openid", "profile")},
    "youtube": {"title_max": 100, "text_max": 5000, "hashtags_max": 15,
                "scopes": ("youtube.upload",)},
    "tiktok": {"title_max": 100, "text_max": 2200, "hashtags_max": 10,
               "scopes": ("video.publish",)},
    "instagram": {"title_max": 100, "text_max": 2200, "hashtags_max": 30,
                  "scopes": ("instagram_content_publish",)},
}
_SECRET_RE = re.compile(r"(token|secret|password|bearer\s|sk-[a-z0-9])", re.I)


class PlanError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _platform(name):
    key = str(name or "").strip().lower()
    if key not in PLATFORMS:
        raise PlanError("unknown_platform",
                        f"plateforme non compatible: {name!r} "
                        f"(compatibles: {sorted(PLATFORMS)})")
    return key, PLATFORMS[key]


def normalize_hashtag(raw):
    """'#Été 2026!' -> 'Ete2026' ; '' si rien d'utilisable."""
    s = unicodedata.normalize("NFKD", str(raw).lstrip("#").strip())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9_]", "", s)


def generate_hashtags(keywords, platform, limit=None):
    _, spec = _platform(platform)
    cap = spec["hashtags_max"] if limit is None else min(limit, spec["hashtags_max"])
    out, seen = [], set()
    for kw in keywords or ():
        tag = normalize_hashtag(kw)
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append("#" + tag)
        if len(out) >= cap:
            break
    return tuple(out)


def _truncate(text, max_len):
    text = " ".join(str(text).split())
    if len(text) <= max_len:
        return text
    cut = text[:max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:—-")
    return (cut or text[:max_len - 1]) + "…"


def generate_titles(topic, keywords=(), platform="youtube", count=3):
    """Titres déterministes (pas d'IA branchée) : gabarits + troncature plateforme."""
    _, spec = _platform(platform)
    topic = " ".join(str(topic or "").split())
    if not topic:
        raise PlanError("invalid_request", "sujet requis pour générer un titre")
    kw = [k for k in (str(k).strip() for k in keywords or ()) if k]
    candidates = [topic]
    if kw:
        candidates.append(f"{topic} — {kw[0]}")
        candidates.append(f"{kw[0]} : {topic}")
    candidates.append(f"{topic} (version courte)")
    out, seen = [], set()
    for c in candidates:
        t = _truncate(c, spec["title_max"])
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
        if len(out) >= max(1, count):
            break
    return tuple(out)


def generate_description(summary, chapters=(), hashtags=(), platform="youtube"):
    _, spec = _platform(platform)
    lines = [" ".join(str(summary or "").split())]
    if not lines[0]:
        raise PlanError("invalid_request", "résumé requis pour la description")
    for ch in chapters or ():
        stamp, label = ch
        if not re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", str(stamp)):
            raise PlanError("invalid_request", f"chapitre invalide: {stamp!r}")
        lines.append(f"{stamp} {label}")
    tags = generate_hashtags([h.lstrip("#") for h in hashtags], platform)
    if tags:
        lines.append(" ".join(tags))
    return _truncate("\n".join(lines), spec["text_max"]) \
        if platform != "x" else _truncate(" ".join(lines), spec["text_max"])


def validate_metadata(platform, title, description="", hashtags=()):
    """Retourne la liste des erreurs (vide = plan publiable côté métadonnées)."""
    key, spec = _platform(platform)
    errors = []
    if not str(title or "").strip():
        errors.append("title_required")
    elif len(title) > spec["title_max"]:
        errors.append("title_too_long")
    tags = generate_hashtags([str(h).lstrip("#") for h in hashtags], key,
                             limit=10 ** 6)
    if len(hashtags or ()) > spec["hashtags_max"]:
        errors.append("too_many_hashtags")
    text = f"{title} {description} {' '.join(tags)}".strip()
    if key == "x" and len(text) > spec["text_max"]:
        errors.append("x_text_too_long")  # X : titre+texte+tags dans 280
    elif len(description or "") > spec["text_max"]:
        errors.append("description_too_long")
    if _SECRET_RE.search(text):
        errors.append("secret_in_metadata")
    return errors


@dataclass(frozen=True)
class ConnectedAccount:
    """Compte connecté SANS secret : id public, scopes, expiration, chaînes.
    Le jeton OAuth vit au coffre/connecteur, jamais ici."""
    platform: str
    account_id: str
    display_name: str
    scopes: tuple = ()
    expires_at: str = ""          # ISO 8601 UTC, vide = inconnu
    channels: tuple = ()          # ids/noms de chaînes (YouTube…) ou pages

    def __post_init__(self):
        key, spec = _platform(self.platform)
        object.__setattr__(self, "platform", key)
        if not str(self.account_id).strip() or _SECRET_RE.search(self.account_id):
            raise PlanError("invalid_account", "account_id public requis, sans secret")
        extra = set(self.scopes) - set(spec["scopes"])
        if extra:
            raise PlanError("scope_not_allowed", f"scopes hors minimum: {sorted(extra)}")
        object.__setattr__(self, "channels", tuple(dict.fromkeys(self.channels)))

    def is_expired(self, now=None):
        if not self.expires_at:
            return True  # inconnu = fail-closed, reconnecter
        exp = datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
        return exp <= (now or datetime.now(timezone.utc))

    def can_publish(self, now=None):
        _, spec = _platform(self.platform)
        publish_scope = spec["scopes"][0]
        return publish_scope in self.scopes and not self.is_expired(now)


class AccountRegistry:
    """Gestion comptes connectés + chaînes (ids 902-903), en mémoire pure."""

    def __init__(self):
        self._accounts = {}

    def add(self, account: ConnectedAccount):
        self._accounts[(account.platform, account.account_id)] = account
        return account

    def revoke(self, platform, account_id):
        return self._accounts.pop((_platform(platform)[0], account_id), None) is not None

    def list(self, platform=None):
        return [a for (p, _), a in sorted(self._accounts.items())
                if platform is None or p == _platform(platform)[0]]

    def channels(self, platform, account_id):
        acc = self._accounts.get((_platform(platform)[0], account_id))
        if acc is None:
            raise PlanError("unknown_account", f"compte inconnu: {platform}/{account_id}")
        return acc.channels


def build_oauth_intention(platform, redirect_uri, state, code_challenge):
    """Intention OAuth 2.1 + PKCE S256 (id 901) : paramètres seulement,
    aucun secret, aucun appel réseau. L'ouverture navigateur + échange du
    code restent au connecteur officiel de la plateforme."""
    key, spec = _platform(platform)
    if not str(redirect_uri).startswith("https://"):
        raise PlanError("invalid_redirect", "redirect_uri HTTPS requis")
    if not state or len(str(state)) < 16:
        raise PlanError("invalid_state", "state anti-CSRF >= 16 caractères requis")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", str(code_challenge or "")):
        raise PlanError("invalid_pkce", "code_challenge S256 base64url requis")
    return {"platform": key, "response_type": "code",
            "redirect_uri": redirect_uri, "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "scope": " ".join(spec["scopes"])}


def plan_publication(platform, account: ConnectedAccount, title,
                     description="", hashtags=(), channel=None,
                     qa_passed=False, approved=False, now=None):
    """Plan prêt pour export.publish.publish_preview. Refuse sans QA ni
    accord explicite ; ne publie jamais lui-même."""
    key, _ = _platform(platform)
    if account.platform != key:
        raise PlanError("account_platform_mismatch", "compte d'une autre plateforme")
    if not qa_passed:
        raise PlanError("qa_required", "QA vidéo non passée : rien ne part")
    if not approved:
        raise PlanError("approval_required", "accord explicite requis avant publication")
    if not account.can_publish(now):
        raise PlanError("account_not_ready",
                        "scope publication absent ou connexion expirée : reconnecter OAuth")
    if channel is not None and channel not in account.channels:
        raise PlanError("unknown_channel", f"chaîne inconnue pour ce compte: {channel!r}")
    errors = validate_metadata(key, title, description, hashtags)
    if errors:
        raise PlanError("invalid_metadata", ", ".join(errors))
    return {"platform": key, "account": account.account_id,
            "channel": channel, "title": title, "description": description,
            "hashtags": generate_hashtags(
                [str(h).lstrip("#") for h in hashtags], key),
            "visibility": "private",  # défaut sûr, élargi seulement à l'approbation
            "next": "yourcut.export.publish_preview puis approve/publish"}
