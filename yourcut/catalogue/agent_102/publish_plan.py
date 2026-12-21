"""Agent 102 - logique pure export automatise / publication (stdlib).

Aucune publication reelle, aucun secret, aucun reseau : planification et
validation seulement. Regle non negociable (yourcut/export/publish.py) :
rien n'est publie sans validation manuelle sur le contenu exact (hash).
L'export automatise peut enchainer rendu+QA, jamais publier seul.
Limites de titre/duree = garde-fous internes YourCut, pas des garanties
des plateformes (a reverifier sur leurs docs officielles au branchement).
"""
from __future__ import annotations
import re

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
SECRET_KEYS = {"token", "access_token", "password", "api_key", "secret",
               "client_secret", "refresh_token", "cookie", "session"}

# preset_id None = aucun preset de livraison code (a creer avant branchement)
PLATFORMS = {
    "youtube":        {"preset_id": "yourcut-youtube-1080p", "aspect": "16:9", "vertical": False},
    "youtube_shorts": {"preset_id": "yourcut-shorts",       "aspect": "9:16", "vertical": True},
    "tiktok":         {"preset_id": "yourcut-tiktok",       "aspect": "9:16", "vertical": True},
    "instagram":      {"preset_id": None,                   "aspect": "4:5",  "vertical": True},
    "instagram_reels": {"preset_id": "yourcut-reels",       "aspect": "9:16", "vertical": True},
    "facebook":       {"preset_id": None,                   "aspect": "16:9", "vertical": False},
    "facebook_reels": {"preset_id": None,                   "aspect": "9:16", "vertical": True},
}
VISIBILITIES = ("private", "unlisted", "public")
TRIGGERS = ("manual", "on_timeline_saved", "scheduled")


def _reject_secrets(payload):
    bad = sorted(SECRET_KEYS & {str(k).lower() for k in (payload or {})})
    if bad:
        raise ValueError(f"secret interdit dans le plan (coffre uniquement): {bad}")


def plan_automated_export(project_id, targets, trigger="manual"):
    """Jobs d'export automatise par cible. Publication toujours manuelle."""
    if not ID_RE.match(project_id or ""):
        raise ValueError("project_id invalide")
    if trigger not in TRIGGERS:
        raise ValueError(f"trigger supporte: {TRIGGERS}")
    targets = list(dict.fromkeys(targets or []))
    if not targets or any(t not in PLATFORMS for t in targets):
        raise ValueError(f"cibles supportees: {sorted(PLATFORMS)}")
    jobs = []
    for t in targets:
        p = PLATFORMS[t]
        jobs.append({
            "job_id": f"{project_id}-export-{t}", "project_id": project_id,
            "target": t, "preset_id": p["preset_id"], "aspect": p["aspect"],
            "trigger": trigger, "steps": ["render", "qa", "publish_preview"],
            "qa_required": True, "auto_publish": False,
            "manual_validation_required": True,
            "blocked_reason": None if p["preset_id"] else "preset_manquant",
        })
    return {"project_id": project_id, "job_count": len(jobs), "jobs": jobs,
            "note": "automatise jusqu'a l'apercu; publication apres validation manuelle seulement"}


def validate_publish_target(platform, *, width, height, duration_s, title,
                            account, visibility="private", extra=None):
    """Valide une cible avant apercu. Ne publie rien, ne prend aucun secret."""
    _reject_secrets(extra)
    if platform not in PLATFORMS:
        raise ValueError(f"plateforme supportee: {sorted(PLATFORMS)}")
    errors, warnings = [], []
    p = PLATFORMS[platform]
    if p["preset_id"] is None:
        errors.append("preset_manquant: creer le preset de livraison d'abord")
    if not str(account or "").strip():
        errors.append("compte requis (identifiant de compte, jamais un secret)")
    if not str(title or "").strip():
        errors.append("titre requis")
    elif len(title) > 100:
        warnings.append("titre > 100 caracteres (garde-fou interne)")
    if visibility not in VISIBILITIES:
        errors.append(f"visibility doit etre {VISIBILITIES}")
    if not (isinstance(width, int) and isinstance(height, int)
            and width > 0 and height > 0):
        errors.append("dimensions entieres positives requises")
    elif p["vertical"] and height <= width:
        errors.append(f"format vertical {p['aspect']} requis pour {platform}")
    elif not p["vertical"] and width <= height:
        errors.append(f"format horizontal {p['aspect']} requis pour {platform}")
    if not (isinstance(duration_s, (int, float)) and duration_s > 0):
        errors.append("duree positive requise")
    return {"platform": platform, "preset_id": p["preset_id"],
            "ok": not errors, "errors": errors, "warnings": warnings,
            "manual_validation_required": True, "auto_publish": False}


def gate_publication(*, plan_hash, approved_hash, qa_ok, already_published=False):
    """Porte finale : publier seulement si QA ok + hash approuve = hash exact."""
    reasons = []
    if not qa_ok:
        reasons.append("qa_non_ok")
    if not approved_hash:
        reasons.append("validation_manuelle_absente")
    elif approved_hash != plan_hash:
        reasons.append("hash_approuve_different_du_contenu_exact")
    if already_published:
        reasons.append("deja_publie_usage_unique")
    return {"ready_to_publish": not reasons, "blocked_reasons": reasons}
