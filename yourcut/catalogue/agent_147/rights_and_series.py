"""Agent 147 — logique pure (non branchée) : droits, versions, série,
duplication, intégrations Adobe (ids 1285-1293).

Cause racine visée (skill root-cause-debugger) : l'existant stocke la
licence en texte libre (yourcut/core/assets.py Asset.licence <=200 car.,
bundle rights = dict libre) — impossible de décider automatiquement
expiré/territoire/commercial. Ici : champs structurés, fail-closed,
toute donnée manquante bloque au lieu d'autoriser par défaut.

Publication : miroir de yourcut/export/publish.py (hash du plan exact,
approbation liée, expiration, usage unique) + porte droits en amont.
Versions linguistiques (skill captions) : captions en fichiers séparés
(SRT/VTT/JSON, clip vert/alpha optionnel pour After Effects), jamais
brûlées dans le film ; chaque langue = version distincte vérifiable.
Adobe : Photoshop/After Effects via moteurs Craft séparés (crates psd/aep
d'EffectCraft, still/psd de FilmCraft), Illustrator .ai non couvert
(SVG seulement, VectorCraft non importé). Jamais de Dynamic Link ni
d'app Adobe prétendus : l'app Adobe elle-même exige sa licence.
"""
from __future__ import annotations

import re
from datetime import date

_LANG = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")
_PURPOSES = ("montage", "publication", "commercial", "archive")


def _d(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def assess_licence(asset: dict, on: date) -> dict:
    """1285 — registre licence structuré ; texte libre seul = insuffisant."""
    missing = [k for k in ("licence", "expires_on", "territories",
                           "commercial") if asset.get(k) in (None, "", [])]
    if missing:
        return {"ok": False, "blocked": True,
                "reason": f"champs licence manquants: {missing} "
                          "(texte libre actuel non décidable)"}
    if _d(asset["expires_on"]) < on:
        return {"ok": False, "blocked": True, "reason": "licence expirée"}
    return {"ok": True, "blocked": False, "reason": "licence en cours"}


def check_usage_rights(asset: dict, *, purpose: str, language: str,
                       territory: str, commercial: bool, on: date) -> dict:
    """1286 — droits d'utilisation par portée (miroir consent voix :
    purposes/languages/commercial_use de engines/voice/consent.py)."""
    if purpose not in _PURPOSES:
        raise ValueError(f"purpose inconnu: {purpose!r} (fail-closed)")
    if not _LANG.match(language or ""):
        raise ValueError(f"langue invalide: {language!r}")
    base = assess_licence(asset, on)
    if not base["ok"]:
        return base
    if territory not in asset["territories"] and "*" not in asset["territories"]:
        return {"ok": False, "blocked": True,
                "reason": f"territoire {territory} hors licence"}
    if commercial and not asset["commercial"]:
        return {"ok": False, "blocked": True,
                "reason": "usage commercial non couvert"}
    langs = asset.get("languages") or []
    if langs and language.split("-")[0] not in [x.split("-")[0] for x in langs]:
        return {"ok": False, "blocked": True,
                "reason": f"langue {language} hors droits"}
    return {"ok": True, "blocked": False, "reason": "droits couvrent l'usage"}


def check_publication(*, plan_hash: str, approved_hash: str | None,
                      rights_ok: bool, expired: bool,
                      already_published: bool) -> dict:
    """1287 — rien ne part sans approbation du contenu exact + droits OK."""
    if not rights_ok:
        return {"ok": False, "reason": "droits non validés : publication bloquée"}
    if not approved_hash or approved_hash != plan_hash:
        return {"ok": False, "reason": "approbation absente ou hash différent"}
    if expired:
        return {"ok": False, "reason": "plan expiré : nouvel aperçu requis"}
    if already_published:
        return {"ok": False, "reason": "déjà publié (usage unique)"}
    return {"ok": True, "reason": "publication autorisée sur ce hash exact"}


def plan_language_versions(languages) -> list[dict]:
    """1288 — une version par langue, captions séparées jamais brûlées."""
    langs = list(languages or ())
    if not langs or len(set(langs)) != len(langs):
        raise ValueError("langues vides ou doublonnées (fail-closed)")
    out = []
    for lang in langs:
        if not _LANG.match(lang):
            raise ValueError(f"langue invalide: {lang!r}")
        out.append({"language": lang,
                    "captions": ("captions.srt", "captions.vtt",
                                 "captions.json"),
                    "captions_burned": False,
                    "ae_clip": "green_or_alpha_optional",
                    "voice_consent_language_required": True})
    return out


def plan_series(template_id: str, episode_ids) -> dict:
    """1289 — production en série : gabarit partagé, épisodes bornés."""
    eps = list(episode_ids or ())
    if not template_id or not eps or len(eps) > 200:
        raise ValueError("template requis, 1..200 épisodes (fail-closed)")
    if len(set(eps)) != len(eps):
        raise ValueError("épisodes doublonnés")
    return {"template_id": template_id, "episodes": eps,
            "shared": ("templates", "presets", "qa"),
            "per_episode": ("medias", "textes", "captions", "droits")}


def plan_duplication(clip_asset_ids, replacements: dict) -> dict:
    """1290 — duplication + remplacement médias : tout ou rien."""
    clips = list(clip_asset_ids or ())
    if not clips:
        raise ValueError("aucun clip (fail-closed)")
    needed = set(clips)
    missing = sorted(needed - set(replacements))
    unused = sorted(set(replacements) - needed)
    if missing:
        return {"ok": False, "reason": f"remplacements manquants: {missing}",
                "unused": unused}
    if len(set(replacements.values())) != len(replacements):
        return {"ok": False, "reason": "deux sources vers le même média",
                "unused": unused}
    return {"ok": True, "clips": [replacements[c] for c in clips],
            "unused": unused,
            "checks": ("duree", "droits_nouveaux_medias", "captions_retime")}


_ADOBE = {
    "photoshop": {"format": "psd", "status": "moteur_separe",
                  "engine": "filmcraft still/psd + effectcraft crates/psd",
                  "adobe_app": False, "dynamic_link": False},
    "illustrator": {"format": "ai", "status": "a_creer",
                    "engine": "svg seulement (effectcraft crates/svg) ; "
                              "VectorCraft non importé, .ai != svg",
                    "adobe_app": False, "dynamic_link": False},
    "after_effects": {"format": "aep", "status": "moteur_separe",
                      "engine": "effectcraft crates/aep import/export + "
                                "captions vert/alpha séparés",
                      "adobe_app": False, "dynamic_link": False},
}


def assess_adobe(app: str) -> dict:
    """1291-1293 — intégration = format via Craft, pas l'app Adobe."""
    if app not in _ADOBE:
        raise ValueError(f"app inconnue: {app!r} (fail-closed)")
    return {"app": app, **_ADOBE[app],
            "note": "app Adobe = licence Adobe séparée, round-trip non prouvé"}
