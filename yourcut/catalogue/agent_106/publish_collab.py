"""Agent 106 — logique pure publication/collaboration (stdlib, aucun reseau).

Planifie/valide seulement : signature C2PA, envoi plateforme, appel API
autorisee et envoi d'invitation restent des moteurs separes approuves.
Aucun secret, chemin ou jeton en clair n'est accepte ni emis.
Skills: motion-design-premium (miniatures: hierarchie, lisibilite mobile,
une idee par visuel), root-cause-debugger (refus types, causes explicites).
"""
from __future__ import annotations
import hashlib, re

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
SHA_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PLATFORMS = {  # limites prudentes, a revalider contre l'API autorisee
    "youtube": {"title": 100, "description": 5000, "hashtags": 15},
    "tiktok": {"title": 2200, "description": 2200, "hashtags": 30},
    "instagram": {"title": 2200, "description": 2200, "hashtags": 30},
}
ROLES = ("viewer", "commenter", "editor", "admin")
PUB_STATES = ("preview", "approved", "started", "done", "failed")

def _id(name, v):
    if not ID_RE.match(v or ""):
        raise ValueError(f"{name} invalide (identifiant seulement, jamais un chemin)")
    return v

def _sha(v):
    if not SHA_RE.match(v or ""):
        raise ValueError("file_sha256 attendu au format sha256:<64 hex>")
    return v

# 925 Content Credentials: manifeste a signer par moteur C2PA separe.
def plan_content_credentials(asset_id, file_sha256, actions, ai_generated=False,
                             claim_generator="YourCut AI by Quantum"):
    _id("asset_id", asset_id); _sha(file_sha256)
    acts = list(dict.fromkeys(actions or []))
    if not acts or any(not re.match(r"^c2pa\.[a-z_]+$", a) for a in acts):
        raise ValueError("actions c2pa.* requises (ex. c2pa.created, c2pa.edited)")
    assertions = [{"label": "c2pa.actions", "actions": acts},
                  {"label": "c2pa.hash.data", "file_sha256": file_sha256}]
    if ai_generated:
        assertions.append({"label": "c2pa.ai_generated", "disclosed": True})
    return {"schema": "yourcut.content-credentials-plan/1", "asset_id": asset_id,
            "claim_generator": claim_generator, "assertions": assertions,
            "signed": False, "engine": "c2pa-separe",
            "approval_required": True,
            "note": "plan non signe; ne jamais presenter comme credential valide"}

# 926 Metadonnees sociales exportables (miroir valide de PublishRequest).
def export_social_metadata(platform, title, description="", hashtags=(),
                           visibility="private"):
    if platform not in PLATFORMS:
        raise ValueError(f"plateforme supportee: {sorted(PLATFORMS)}")
    lim = PLATFORMS[platform]
    title = " ".join((title or "").split())
    if not title or len(title) > lim["title"]:
        raise ValueError(f"titre 1..{lim['title']} caracteres pour {platform}")
    if len(description or "") > lim["description"]:
        raise ValueError(f"description > {lim['description']} caracteres")
    tags = []
    for h in hashtags or ():
        t = re.sub(r"[^A-Za-z0-9_]", "", str(h).lstrip("#"))
        if t and t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    if len(tags) > lim["hashtags"]:
        raise ValueError(f"max {lim['hashtags']} hashtags pour {platform}")
    if visibility not in ("private", "unlisted", "public"):
        raise ValueError("visibility: private|unlisted|public")
    return {"platform": platform, "title": title,
            "description": description or "", "hashtags": tags,
            "visibility": visibility, "approval_required": True}

# 927 Miniatures multiples: variantes lisibles (motion-design-premium).
def plan_thumbnails(asset_id, texts, style="premium", count=None):
    _id("asset_id", asset_id)
    if style not in ("premium", "business", "education", "documentaire"):
        raise ValueError("style miniature inconnu")
    clean = [" ".join(t.split()) for t in (texts or []) if t and t.strip()]
    if not clean:
        raise ValueError("au moins un texte de miniature")
    for t in clean:  # une idee, lisible sur telephone: court et pas tout-caps long
        if len(t) > 40 or len(t.split()) > 5:
            raise ValueError(f"texte miniature trop long (<=5 mots/40 car.): {t!r}")
    n = count or len(clean)
    if not 1 <= n <= 10:
        raise ValueError("count 1..10")
    variants = [{"variant_id": f"{asset_id}-thumb-{i+1}", "text": clean[i % len(clean)],
                 "width": 1280, "height": 720, "style": style,
                 "min_font_px": 72, "safe_zone_pct": 7,
                 "engine": "rendu-separe", "approval_required": True}
                for i in range(n)]
    return {"asset_id": asset_id, "variants": variants,
            "note": "plan seulement; rendu + controle visuel avant publication"}

# 928 Variantes de titres deterministes, bornees, sans doublon.
def title_variants(base, hooks=(), platform="youtube", max_variants=5):
    lim = PLATFORMS.get(platform, {}).get("title")
    if lim is None:
        raise ValueError(f"plateforme supportee: {sorted(PLATFORMS)}")
    base = " ".join((base or "").split())
    if not base:
        raise ValueError("titre de base requis")
    cands = [base] + [f"{h.strip()} : {base}" for h in hooks if h and h.strip()] \
        + [f"{base} ({h.strip()})" for h in hooks if h and h.strip()]
    out, seen = [], set()
    for c in cands:
        if len(c) <= lim and c.lower() not in seen:
            seen.add(c.lower()); out.append(c)
        if len(out) >= max(1, min(max_variants, 10)):
            break
    if not out:
        raise ValueError(f"aucune variante <= {lim} caracteres")
    return {"platform": platform, "variants": out,
            "note": "choix humain requis; aucune promesse de performance"}

# 929 Suivi des publications: replie les evenements du journal.
def track_publications(events):
    pubs = {}
    for e in events or []:
        kind = str(e.get("type", ""))
        if not kind.startswith("publish."):
            continue
        state = kind.split(".", 1)[1]
        if state not in PUB_STATES:
            continue
        pid = e.get("plan_hash") or e.get("publication_id")
        if not pid:
            continue
        rec = pubs.setdefault(pid, {"publication_id": pid, "state": None,
                                    "history": [], "url": None})
        rec["history"].append(state); rec["state"] = state
        if e.get("url"):
            rec["url"] = e["url"]
    return {"publications": list(pubs.values()),
            "counts": {s: sum(1 for p in pubs.values() if p["state"] == s)
                       for s in PUB_STATES}}

# 930 Performances: agrege des metriques deja obtenues via API autorisee.
def analyse_performance(rows):
    """rows: dicts platform,views,clicks,watch_minutes (aucun appel reseau)."""
    agg = {}
    for r in rows or []:
        p = r.get("platform")
        if p not in PLATFORMS:
            raise ValueError(f"plateforme inconnue: {p!r}")
        vals = {}
        for k in ("views", "clicks", "watch_minutes"):
            v = float(r.get(k, 0))
            if v < 0:
                raise ValueError(f"{k} negatif")
            vals[k] = v
        a = agg.setdefault(p, {"views": 0.0, "clicks": 0.0, "watch_minutes": 0.0})
        for k, v in vals.items():
            a[k] += v
    for a in agg.values():
        a["ctr"] = round(a["clicks"] / a["views"], 6) if a["views"] else None
        a["avg_watch_minutes"] = (round(a["watch_minutes"] / a["views"], 6)
                                  if a["views"] else None)
    return {"by_platform": agg, "source": "api-autorisee-fournie-par-appelant",
            "note": "aucune collecte ici; consentement/compte a prouver en amont"}

# 931 Partage de projet: plan borne, reception deja sandboxee (collab/).
def plan_project_share(project_id, bundle_sha256, role="viewer", expires_days=7):
    _id("project_id", project_id); _sha(bundle_sha256)
    if role not in ROLES:
        raise ValueError(f"role: {ROLES}")
    if not 1 <= int(expires_days) <= 90:
        raise ValueError("expires_days 1..90")
    return {"project_id": project_id, "bundle_sha256": bundle_sha256,
            "role": role, "expires_days": int(expires_days),
            "quarantine_on_import": True, "approval_required": True,
            "note": "envoi par moteur separe; import via yourcut.collab sandboxe"}

# 932 Invitations: seul le hash du jeton circule, jamais le jeton en clair.
def plan_invite(project_id, email, role="editor", expires_days=7):
    _id("project_id", project_id)
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("email invalide")
    if role not in ROLES or role == "admin":
        raise ValueError("role invitables: viewer|commenter|editor (admin = proprietaire)")
    if not 1 <= int(expires_days) <= 30:
        raise ValueError("expires_days 1..30")
    invite_id = "inv-" + hashlib.sha256(
        f"{project_id}|{email}|{role}".encode()).hexdigest()[:16]
    return {"invite_id": invite_id, "project_id": project_id, "email": email,
            "role": role, "expires_days": int(expires_days),
            "token_storage": "hash-seulement", "single_use": True,
            "approval_required": True,
            "note": "envoi par moteur separe apres approbation; aucun jeton ici"}
