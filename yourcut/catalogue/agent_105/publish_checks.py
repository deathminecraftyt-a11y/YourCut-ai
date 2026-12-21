"""Agent 105 (ids 916-924) : historique, erreurs, réessai, multi-format,
limites plateforme, dimensions, durée, codecs, droits musicaux.

Logique pure, aucun réseau, aucune publication. S'appuie sur le journal
``publish.*`` de ``yourcut/export/publish.py`` et les 7 presets de
``yourcut/export/presets.py`` ; ne les remplace pas.

Règles (critic-loop) :
- l'historique ne fuit jamais ``proof``/``nonce`` d'approbation ;
- un réessai est interdit si déjà publié ou résultat inconnu
  (anti-doublon, même règle que ``publish()``) ;
- chaque format/plateforme = un plan distinct = une approbation
  distincte sur le contenu exact ;
- les limites plateforme ci-dessous sont des défauts prudents à
  re-vérifier contre la doc officielle de chaque plateforme avant
  branchement (elles changent) ; elles ne sont pas une promesse ;
- droits musicaux : ce module vérifie la *déclaration* (licence,
  source, attribution, expiration), il ne peut pas garantir
  l'absence de revendication Content ID ou équivalent.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

__all__ = [
    "PLATFORM_LIMITS", "PLATFORM_PRESET", "summarize_history",
    "classify_publish_error", "plan_retry", "plan_multi_format",
    "check_platform_limits", "check_dimensions", "check_duration",
    "check_codecs", "check_music_rights",
]

# Défauts prudents, à re-vérifier (doc officielle) avant tout branchement.
# max_duration_s None = pas de plafond connu imposé ici.
PLATFORM_LIMITS: dict[str, dict[str, Any]] = {
    "youtube": {
        "max_duration_s": None, "min_duration_s": 1,
        "aspects": ("16:9", "9:16", "1:1", "4:5", "21:9", "4:3"),
        "max_width": 7680, "max_height": 4320,
        "video_codecs": ("h264", "hevc", "vp9", "av1", "prores_422_hq"),
        "audio_codecs": ("aac", "mp3", "pcm_s24le", "opus", "flac"),
        "containers": ("mp4", "mov", "webm", "mkv"),
        "max_title_chars": 100, "max_description_chars": 5000,
        "max_hashtags": 15, "max_file_bytes": 256 * 1024**3,
    },
    "youtube_shorts": {
        "max_duration_s": 180, "min_duration_s": 1,
        "aspects": ("9:16", "1:1"),
        "max_width": 2160, "max_height": 3840,
        "video_codecs": ("h264", "hevc", "vp9", "av1"),
        "audio_codecs": ("aac", "mp3", "opus"),
        "containers": ("mp4", "mov", "webm"),
        "max_title_chars": 100, "max_description_chars": 5000,
        "max_hashtags": 15, "max_file_bytes": 256 * 1024**3,
    },
    "tiktok": {
        "max_duration_s": 3600, "min_duration_s": 3,
        "aspects": ("9:16", "1:1", "16:9"),
        "max_width": 2160, "max_height": 3840,
        "video_codecs": ("h264", "hevc"),
        "audio_codecs": ("aac", "mp3"),
        "containers": ("mp4", "mov"),
        "max_title_chars": 2200, "max_description_chars": 2200,
        "max_hashtags": 100, "max_file_bytes": 4 * 1024**3,
    },
    "instagram_reels": {
        "max_duration_s": 900, "min_duration_s": 3,
        "aspects": ("9:16", "1:1", "4:5"),
        "max_width": 2160, "max_height": 3840,
        "video_codecs": ("h264", "hevc"),
        "audio_codecs": ("aac", "mp3"),
        "containers": ("mp4", "mov"),
        "max_title_chars": 2200, "max_description_chars": 2200,
        "max_hashtags": 30, "max_file_bytes": 4 * 1024**3,
    },
    "facebook_reels": {
        "max_duration_s": 90, "min_duration_s": 3,
        "aspects": ("9:16", "1:1", "4:5"),
        "max_width": 2160, "max_height": 3840,
        "video_codecs": ("h264", "hevc"),
        "audio_codecs": ("aac", "mp3"),
        "containers": ("mp4", "mov"),
        "max_title_chars": 255, "max_description_chars": 63206,
        "max_hashtags": 30, "max_file_bytes": 4 * 1024**3,
    },
}

PLATFORM_PRESET = {
    "youtube": "yourcut-youtube-1080p",
    "youtube_shorts": "yourcut-shorts",
    "tiktok": "yourcut-tiktok",
    "instagram_reels": "yourcut-reels",
    "facebook_reels": "yourcut-reels",
}

_PUBLISH_KINDS = ("publish.preview", "publish.approved",
                  "publish.started", "publish.done", "publish.failed")
_SECRET_KEYS = {"proof", "nonce", "approval_key", "token", "password"}


def _limits(platform: str) -> dict[str, Any]:
    try:
        return PLATFORM_LIMITS[platform]
    except KeyError:
        raise ValueError(
            f"plateforme inconnue: {platform!r} "
            f"(connues: {sorted(PLATFORM_LIMITS)})") from None


def _issue(code: str, detail: str) -> dict:
    return {"code": code, "detail_fr": detail}


# 916 -----------------------------------------------------------------------
def summarize_history(records: Sequence[Mapping]) -> list[dict]:
    """Historique de publication depuis les enregistrements du journal.

    Ne garde que les événements ``publish.*``, dans l'ordre du journal,
    sans jamais exposer preuve/nonce d'approbation ni chemin de fichier.
    """
    out = []
    for rec in records:
        payload = rec.get("payload") or {}
        kind = payload.get("kind")
        if rec.get("type") != "event" or kind not in _PUBLISH_KINDS:
            continue
        entry = {k: v for k, v in payload.items()
                 if k not in _SECRET_KEYS and k != "file_path"}
        entry["status"] = kind.split(".", 1)[1]
        out.append(entry)
    return out


# 917 -----------------------------------------------------------------------
_ERROR_TABLE = {
    # code PublishError -> (catégorie, réessayable, action utilisateur)
    "no_publisher": ("configuration", False,
                     "Brancher un connecteur officiel de la plateforme."),
    "hash_mismatch": ("approbation", False,
                      "Refaire l'aperçu et approuver le contenu exact."),
    "plan_expired": ("approbation", False,
                     "Refaire l'aperçu puis approuver à nouveau (< 1 h)."),
    "not_approved": ("approbation", False,
                     "Approuver explicitement le contenu exact."),
    "approval_unverified": ("approbation", False,
                            "Approbation authentifiée requise."),
    "approval_replay": ("approbation", False,
                        "Nouvelle approbation requise (anti-rejeu)."),
    "already_published": ("anti_doublon", False,
                          "Déjà publié : ne pas renvoyer."),
    "outcome_unknown": ("anti_doublon", False,
                        "Vérifier sur la plateforme avant tout renvoi."),
    "file_not_found": ("fichier", False, "Réexporter le fichier."),
    "file_changed": ("fichier", False,
                     "Fichier modifié : nouvel aperçu + approbation."),
    "invalid_request": ("requete", False, "Corriger la demande."),
    "unknown_plan": ("approbation", False, "Refaire l'aperçu."),
    "publisher_failed": ("plateforme", True,
                         "Échec du connecteur : réessai possible "
                         "avec backoff, sans doublon."),
}
_SECRET_RE = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|bearer)\s*[:=]?\s*\S+")


def classify_publish_error(code: str, message: str = "") -> dict:
    """Classe une erreur de publication ; message assaini (secrets masqués)."""
    category, retryable, action = _ERROR_TABLE.get(
        code, ("inconnue", False,
               "Erreur inconnue : vérifier le journal, ne pas renvoyer "
               "sans diagnostic."))
    safe = _SECRET_RE.sub(r"\1=[masqué]", str(message))[:500]
    return {"code": code, "category": category, "retryable": retryable,
            "user_action_fr": action, "message_sanitized": safe}


# 918 -----------------------------------------------------------------------
def plan_retry(records: Sequence[Mapping], plan_hash: str,
               attempt: int, max_attempts: int = 3) -> dict:
    """Décide si un réessai est permis, avec backoff exponentiel plafonné.

    Interdit si déjà publié, résultat inconnu (started > failed),
    aucune tentative échouée, ou plafond atteint. Le réessai réutilise
    le même plan approuvé : si l'aperçu a expiré, ``publish()``
    refusera et il faudra ré-approuver (voir classify_publish_error).
    """
    if attempt < 1 or max_attempts < 1:
        raise ValueError("attempt/max_attempts >= 1 requis")
    history = [e for e in summarize_history(records)
               if e.get("plan_hash") == plan_hash]
    kinds = [e["status"] for e in history]
    if "done" in kinds:
        return {"allowed": False, "reason": "already_published",
                "delay_s": None}
    if kinds.count("started") > kinds.count("failed"):
        return {"allowed": False, "reason": "outcome_unknown",
                "delay_s": None}
    if "failed" not in kinds:
        return {"allowed": False, "reason": "no_failed_attempt",
                "delay_s": None}
    if attempt > max_attempts:
        return {"allowed": False, "reason": "max_attempts_reached",
                "delay_s": None}
    return {"allowed": True, "reason": "retry_after_failure",
            "delay_s": min(30 * 2 ** (attempt - 1), 900),
            "attempt": attempt, "max_attempts": max_attempts,
            "requires_same_approved_plan": True}


# 919 -----------------------------------------------------------------------
def plan_multi_format(platforms: Sequence[str]) -> dict:
    """Plan multi-formats : un preset + une approbation par plateforme.

    Déduplique en gardant l'ordre ; refuse une liste vide ou inconnue.
    """
    seen: list[str] = []
    for platform in platforms:
        _limits(platform)
        if platform not in seen:
            seen.append(platform)
    if not seen:
        raise ValueError("au moins une plateforme requise")
    return {
        "targets": [{"platform": p, "preset_id": PLATFORM_PRESET[p],
                     "approval": "approbation_contenu_exact_par_cible"}
                    for p in seen],
        "target_count": len(seen),
        "note_fr": "Chaque cible a son fichier, son hash de plan et "
                   "son approbation distincts ; aucun envoi groupé "
                   "sans approbation par cible.",
    }


# 921 / 922 / 923 ------------------------------------------------------------
def _aspect(width: int, height: int) -> str:
    from math import gcd
    g = gcd(width, height)
    return f"{width // g}:{height // g}"


def check_dimensions(platform: str, width: Any, height: Any) -> dict:
    lim = _limits(platform)
    issues = []
    if (not isinstance(width, int) or isinstance(width, bool)
            or not isinstance(height, int) or isinstance(height, bool)
            or width <= 0 or height <= 0):
        return {"ok": False, "platform": platform, "aspect": None,
                "issues": [_issue("dimensions_absentes",
                                  "Dimensions inconnues ou invalides.")]}
    aspect = _aspect(width, height)
    if width % 2 or height % 2:
        issues.append(_issue("dimensions_impaires",
                             "Dimensions impaires : les codecs H.264/"
                             "HEVC exigent des dimensions paires."))
    if width > lim["max_width"] or height > lim["max_height"]:
        issues.append(_issue("dimensions_trop_grandes",
                             f"{width}x{height} dépasse le maximum "
                             f"{lim['max_width']}x{lim['max_height']}."))
    if aspect not in lim["aspects"]:
        issues.append(_issue("ratio_non_recommande",
                             f"Ratio {aspect} hors ratios attendus "
                             f"{lim['aspects']} pour {platform}."))
    return {"ok": not issues, "platform": platform, "aspect": aspect,
            "width": width, "height": height, "issues": issues}


def check_duration(platform: str, duration_s: Any) -> dict:
    lim = _limits(platform)
    issues = []
    if (not isinstance(duration_s, (int, float))
            or isinstance(duration_s, bool) or duration_s <= 0):
        issues.append(_issue("duree_absente",
                             "Durée inconnue ou invalide."))
    else:
        if duration_s < lim["min_duration_s"]:
            issues.append(_issue("duree_trop_courte",
                                 f"{duration_s}s < minimum "
                                 f"{lim['min_duration_s']}s."))
        if lim["max_duration_s"] is not None \
                and duration_s > lim["max_duration_s"]:
            issues.append(_issue("duree_trop_longue",
                                 f"{duration_s}s > maximum "
                                 f"{lim['max_duration_s']}s pour "
                                 f"{platform} : raccourcir ou changer "
                                 "de format."))
    return {"ok": not issues, "platform": platform,
            "duration_s": duration_s,
            "max_duration_s": lim["max_duration_s"], "issues": issues}


def check_codecs(platform: str, video_codec: Any, audio_codec: Any,
                 container: Any) -> dict:
    lim = _limits(platform)
    issues = []
    for label, value, allowed in (
            ("video", video_codec, lim["video_codecs"]),
            ("audio", audio_codec, lim["audio_codecs"]),
            ("conteneur", container, lim["containers"])):
        if not value:
            issues.append(_issue(f"codec_{label}_absent",
                                 f"Codec/conteneur {label} inconnu."))
        elif str(value).lower() not in allowed:
            issues.append(_issue(f"codec_{label}_non_supporte",
                                 f"{label}={value!r} hors {allowed} "
                                 f"pour {platform} : réencoder."))
    return {"ok": not issues, "platform": platform, "issues": issues}


# 920 -----------------------------------------------------------------------
def check_platform_limits(platform: str, probe: Mapping,
                          metadata: Mapping | None = None) -> dict:
    """Adaptation aux limites d'une plateforme (probe QA + métadonnées)."""
    lim = _limits(platform)
    metadata = metadata or {}
    parts = {
        "dimensions": check_dimensions(
            platform, probe.get("width"), probe.get("height")),
        "duration": check_duration(platform, probe.get("duration_s")),
        "codecs": check_codecs(platform, probe.get("vcodec"),
                               probe.get("acodec"),
                               probe.get("container")),
    }
    issues = [i for part in parts.values() for i in part["issues"]]
    for field, key in (("title", "max_title_chars"),
                       ("description", "max_description_chars")):
        value = metadata.get(field)
        if isinstance(value, str) and len(value) > lim[key]:
            issues.append(_issue(f"{field}_trop_long",
                                 f"{field} {len(value)} caractères > "
                                 f"{lim[key]} pour {platform}."))
    hashtags = metadata.get("hashtags") or ()
    if len(hashtags) > lim["max_hashtags"]:
        issues.append(_issue("trop_de_hashtags",
                             f"{len(hashtags)} hashtags > "
                             f"{lim['max_hashtags']} pour {platform}."))
    size = probe.get("file_size")
    if isinstance(size, (int, float)) and size > lim["max_file_bytes"]:
        issues.append(_issue("fichier_trop_lourd",
                             f"Fichier {int(size)} octets > maximum "
                             f"{lim['max_file_bytes']} pour {platform}."))
    return {"ok": not issues, "platform": platform, "parts": parts,
            "issues": issues,
            "limits_note_fr": "Limites par défaut prudentes, à "
                              "re-vérifier contre la doc officielle "
                              "de la plateforme avant publication."}


# 924 -----------------------------------------------------------------------
_LICENSES_OK = {"cc0", "cc-by", "cc-by-sa", "domaine_public",
                "original_synthetise", "original", "licence_achetee",
                "bibliotheque_plateforme"}


def check_music_rights(tracks: Sequence[Mapping],
                       today: str | None = None) -> dict:
    """Vérifie la déclaration de droits de chaque piste musicale.

    Bloque (``ok=False``) toute piste sans licence reconnue ni source,
    expirée, ou CC-BY sans attribution. Ne garantit jamais l'absence
    de revendication automatique de la plateforme.
    """
    issues = []
    if not tracks:
        return {"ok": True, "track_count": 0, "issues": [],
                "note_fr": "Aucune piste musicale déclarée."}
    for idx, track in enumerate(tracks):
        name = str(track.get("title") or f"piste {idx + 1}")
        licence = str(track.get("license") or "").strip().lower()
        if licence not in _LICENSES_OK:
            issues.append(_issue(
                "licence_musicale_inconnue",
                f"{name} : licence {licence or 'absente'!r} non "
                "reconnue ; déclarer CC0/CC-BY/original synthétisé/"
                "licence achetée/bibliothèque de la plateforme."))
            continue
        if licence not in ("original", "original_synthetise") \
                and not str(track.get("source") or "").strip():
            issues.append(_issue(
                "source_musicale_absente",
                f"{name} : source de la licence requise (preuve)."))
        if licence in ("cc-by", "cc-by-sa") \
                and not str(track.get("attribution") or "").strip():
            issues.append(_issue(
                "attribution_manquante",
                f"{name} : attribution requise par {licence}."))
        expires = track.get("expires_at")
        if today and isinstance(expires, str) and expires < today:
            issues.append(_issue(
                "licence_musicale_expiree",
                f"{name} : licence expirée le {expires}."))
    return {"ok": not issues, "track_count": len(tracks),
            "issues": issues,
            "note_fr": "Déclaration vérifiée seulement ; aucune "
                       "garantie contre une revendication automatique "
                       "(Content ID ou équivalent)."}
