"""Lot wave3-lot11 (2026-12-27) — publication locale honnête,
IDs 900, 901, 902, 903, 912, 913, 914, 915, 917, 918.

Fallback local via les outils existants du MCP Quantum unique
(0 nouvel outil) : ``publish_create`` (paquet local approuvé,
platform_label/channel_*/schedule_at), ``publish_list``
(view=preview/calendar/queue/errors/retry/accounts, lecture du
journal chaîné) et ``integration_account_list``
(provider_check=oauth, intention PKCE validée localement).

Aucun connecteur plateforme, aucun compte OAuth réel, aucun
navigateur ouvert, aucun jeton lu/stocké, aucun envoi, aucune
publication automatique : la programmation est un rappel local
de téléversement manuel, les comptes/chaînes sont déclarés
localement (connected=false), l'OAuth s'arrête à l'intention
validée. Réutilise la logique pure existante agent_103
(scopes/intention OAuth), agent_105 (classification d'erreurs,
plan de réessai) et les limites paquet de publish_tools (920).
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "Lot11Error", "validate_publish_extras", "preview_card",
    "accounts_view", "calendar_view", "queue_view",
    "errors_view", "retry_view", "oauth_check",
]

_SECRET_RE = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization|"
    r"bearer)\s*[:=]")
_LABEL_PLATFORMS = ("other", "vimeo", "twitch")
_MAX_SCHEDULE_AHEAD = timedelta(days=366)


class Lot11Error(Exception):
    """Refus typé du lot11 (code stable + message FR honnête)."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message_fr: str) -> Lot11Error:
    return Lot11Error("invalid_argument", message_fr)


def _label(value: Any, field: str, max_len: int) -> str:
    text = str(value or "").strip()
    if not text or len(text) > max_len:
        raise _invalid(
            f"{field} : libellé de 1 à {max_len} caractères "
            "requis.")
    if any(ord(c) < 32 for c in text) \
            or "://" in text or _SECRET_RE.search(text):
        raise _invalid(
            f"{field} : libellé public seulement, sans URL ni "
            "secret.")
    return text


def _parse_dt(value: Any, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(
            str(value or "").replace("Z", "+00:00"))
    except ValueError:
        raise _invalid(
            f"{field} : date ISO 8601 requise "
            "(ex. 2026-12-29T18:00:00+01:00).") from None
    if parsed.tzinfo is None:
        raise _invalid(
            f"{field} : fuseau horaire obligatoire "
            "(ex. +01:00 ou Z).")
    return parsed.astimezone(timezone.utc)


def validate_publish_extras(params: Mapping[str, Any], *,
                            check_future: bool = True) -> dict:
    """900/903/913 : extras fermés du paquet local, validés
    avant approbation (et revérifiés à l'exécution)."""
    extras: dict[str, Any] = {
        "platform_label": None, "channel_id": None,
        "channel_label": None, "schedule": None}
    if params.get("platform_label") is not None:
        if params.get("platform") not in _LABEL_PLATFORMS:
            raise _invalid(
                "platform_label : seulement pour platform="
                "other/vimeo/twitch (900, autres plateformes) ; "
                "les plateformes du catalogue gardent leur nom.")
        extras["platform_label"] = _label(
            params["platform_label"], "platform_label", 64)
    if params.get("channel_label") is not None \
            and not params.get("channel_id"):
        raise _invalid(
            "channel_label : channel_id requis avec le libellé "
            "de chaîne (903).")
    if params.get("channel_id"):
        extras["channel_id"] = params["channel_id"]
    if params.get("channel_label") is not None:
        extras["channel_label"] = _label(
            params["channel_label"], "channel_label", 80)
    if params.get("schedule_at") is not None:
        when = _parse_dt(params["schedule_at"], "schedule_at")
        now = datetime.now(timezone.utc)
        if check_future and when <= now:
            raise _invalid(
                "schedule_at : programmation dans le futur "
                "requise (913) ; une date passée est refusée "
                "avant approbation.")
        if when > now + _MAX_SCHEDULE_AHEAD:
            raise _invalid(
                "schedule_at : au plus 366 jours à l'avance.")
        extras["schedule"] = {
            "publish_at_utc": when.isoformat(),
            "status": "awaiting_manual_upload",
            "auto_publish": False,
            "note_fr": "Programmation locale (913) : rappel de "
                       "téléversement manuel à l'échéance, "
                       "aucun envoi automatique, aucune "
                       "plateforme contactée."}
    return extras


def preview_card(plan: Mapping[str, Any]) -> dict:
    """912 : carte de prévisualisation mesurée, rien publié."""
    from yourcut.mcp.publish_tools import package_platform_limits
    platform = str(plan.get("platform") or "")
    limits = package_platform_limits(platform)
    if limits is None:
        raise _invalid(
            f"preview : plateforme {platform!r} hors catalogue "
            "paquet local.")
    title = str(plan.get("title") or "")
    description = str(plan.get("description") or "")
    hashtags = [str(h) for h in plan.get("hashtags") or []]
    visibility = str(plan.get("visibility") or "private")
    issues = []
    if not title.strip():
        issues.append("titre vide")
    if len(title) > limits["title_max_chars"]:
        issues.append(
            f"titre {len(title)} caractères > limite paquet "
            f"{platform} {limits['title_max_chars']}")
    if len(description) > limits["description_max_chars"]:
        issues.append(
            f"description {len(description)} caractères > "
            f"limite paquet {platform} "
            f"{limits['description_max_chars']}")
    if len(hashtags) > limits["hashtags_max"]:
        issues.append(
            f"hashtags {len(hashtags)} > limite paquet "
            f"{platform} {limits['hashtags_max']}")
    if visibility not in limits["visibilities"]:
        issues.append(
            f"visibilité {visibility!r} non acceptée au "
            f"pré-vol {platform} "
            f"({', '.join(limits['visibilities'])})")
    # Wave6 (912/891-900) : validation format/dimensions/codecs
    # sur les mesures déclarées du plan (ou relues du journal),
    # contre le paquet plateforme dédié.
    from yourcut.mcp.publish_wave6 import (
        Wave6Error, package_spec, validate_measured)
    measured = {key: plan.get(key) for key in (
        "format", "width", "height", "fps", "duration_s",
        "video_codec", "audio_codec", "file_size")}
    validation = None
    try:
        validation = validate_measured(platform, measured)
        issues.extend(validation["issues"])
    except Wave6Error as exc:
        issues.append(str(exc))
    return {
        "plan_hash": plan.get("plan_hash"),
        "platform": platform,
        "platform_label": plan.get("platform_label"),
        "account_id": plan.get("account") or plan.get(
            "account_id"),
        "channel_id": plan.get("channel_id"),
        "channel_label": plan.get("channel_label"),
        "title": title, "title_chars": len(title),
        "title_max_chars": limits["title_max_chars"],
        "description_chars": len(description),
        "description_max_chars":
            limits["description_max_chars"],
        "hashtags": hashtags, "hashtags_count": len(hashtags),
        "hashtags_max": limits["hashtags_max"],
        "visibility": visibility,
        "schedule": plan.get("schedule"),
        "issues": issues,
        "package_spec": package_spec(platform),
        "package_validation": validation,
        "measured": measured,
        "ready_for_package": not issues,
        "published": False, "network_used": False,
        "note_fr": "Prévisualisation locale mesurée (912) "
                   "contre les bornes prudentes du paquet ; "
                   "rien n'est publié, acceptation plateforme "
                   "non promise."}


def _scheduled(publications: Sequence[Mapping]) -> list[dict]:
    out = []
    for pub in publications:
        schedule = pub.get("schedule") or {}
        when = schedule.get("publish_at_utc")
        if not when:
            continue
        out.append({
            "plan_hash": pub.get("plan_hash"),
            "platform": pub.get("platform"),
            "platform_label": pub.get("platform_label"),
            "account_id": pub.get("account"),
            "channel_id": pub.get("channel_id"),
            "title": pub.get("title"),
            "status": pub.get("status"),
            "publish_at_utc": when,
            "auto_publish": False})
    return sorted(out, key=lambda e: e["publish_at_utc"])


def calendar_view(publications: Sequence[Mapping]) -> dict:
    """914 : calendrier éditorial local, conflits mesurés."""
    scheduled = _scheduled(publications)
    days: dict[str, list] = {}
    seen: dict[tuple, int] = {}
    for entry in scheduled:
        days.setdefault(
            entry["publish_at_utc"][:10], []).append(entry)
        key = (entry["platform"], entry["publish_at_utc"])
        seen[key] = seen.get(key, 0) + 1
    conflicts = [{"platform": platform,
                  "publish_at_utc": when, "count": count}
                 for (platform, when), count in sorted(
                     seen.items()) if count > 1]
    return {"days": days, "count": len(scheduled),
            "conflicts": conflicts, "network_used": False,
            "note_fr": "Calendrier éditorial local (914) lu au "
                       "journal des paquets programmés ; conflit "
                       "= même plateforme et même heure UTC. "
                       "Aucun envoi automatique."}


def queue_view(publications: Sequence[Mapping],
               at: Optional[str] = None) -> dict:
    """915 : file d'attente locale à un instant mesuré."""
    ref = _parse_dt(at, "at") if at else datetime.now(
        timezone.utc)
    due, upcoming, blocked = [], [], []
    scheduled_hashes = set()
    for entry in _scheduled(publications):
        scheduled_hashes.add(entry["plan_hash"])
        when = _parse_dt(entry["publish_at_utc"],
                         "publish_at_utc")
        (due if when <= ref else upcoming).append(entry)
    for pub in publications:
        if pub.get("status") == "package_prepared" \
                and pub.get("plan_hash") not in scheduled_hashes:
            blocked.append({
                "plan_hash": pub.get("plan_hash"),
                "platform": pub.get("platform"),
                "platform_label": pub.get("platform_label"),
                "account_id": pub.get("account"),
                "title": pub.get("title"),
                "reason": "unscheduled"})
    return {"at_utc": ref.isoformat(),
            "due_manual_upload": due, "upcoming": upcoming,
            "blocked_unscheduled": blocked,
            "auto_publish": False, "network_used": False,
            "note_fr": "File d'attente locale (915) : "
                       "due_manual_upload = échéance atteinte, "
                       "à téléverser manuellement ; aucun worker, "
                       "aucun envoi automatique."}


def accounts_view(publications: Sequence[Mapping]) -> dict:
    """902/903 : comptes/chaînes déclarés localement, relus au
    journal. Déclaré ≠ connecté : connected=false toujours."""
    accounts: dict[tuple, dict] = {}
    for pub in publications:
        platform = pub.get("platform")
        account_id = pub.get("account")
        if not platform or not account_id:
            continue
        key = (platform, account_id)
        account = accounts.setdefault(key, {
            "platform": platform,
            "platform_label": pub.get("platform_label"),
            "account_id": account_id, "connected": False,
            "packages_prepared": 0, "channels": {}})
        if pub.get("platform_label"):
            account["platform_label"] = pub["platform_label"]
        if pub.get("status") == "package_prepared":
            account["packages_prepared"] += 1
        channel_id = pub.get("channel_id")
        if channel_id:
            channel = account["channels"].setdefault(
                channel_id, {"channel_id": channel_id,
                             "channel_label": pub.get(
                                 "channel_label"),
                             "packages_prepared": 0})
            if pub.get("channel_label"):
                channel["channel_label"] = pub["channel_label"]
            if pub.get("status") == "package_prepared":
                channel["packages_prepared"] += 1
    out = []
    for account in accounts.values():
        account = dict(account)
        account["channels"] = [
            account["channels"][cid]
            for cid in sorted(account["channels"])]
        out.append(account)
    out.sort(key=lambda a: (a["platform"], a["account_id"]))
    return {"accounts": out, "total_accounts": len(out),
            "network_used": False,
            "note_fr": "Comptes et chaînes déclarés localement "
                       "(902/903), relus au journal des paquets : "
                       "connected=false, aucun compte OAuth "
                       "connecté, aucune API plateforme "
                       "contactée, aucun jeton stocké."}


def sanitize_error(raw: Any) -> Any:
    """917 : erreur journal rendue sans secret, dès la lecture."""
    from yourcut.catalogue.agent_105.publish_checks import (
        classify_publish_error)
    if isinstance(raw, Mapping):
        classified = classify_publish_error(
            str(raw.get("code") or "unknown"),
            str(raw.get("message") or ""))
        return {"code": classified["code"],
                "message": classified["message_sanitized"]}
    if isinstance(raw, str):
        return classify_publish_error(
            raw)["message_sanitized"] or raw
    return raw


def errors_view(publications: Sequence[Mapping]) -> dict:
    """917 : erreurs de publication du journal, classées."""
    from yourcut.catalogue.agent_105.publish_checks import (
        classify_publish_error)
    errors = []
    for pub in publications:
        raw = pub.get("error")
        if pub.get("status") != "failed" and not raw:
            continue
        if isinstance(raw, Mapping):
            code = str(raw.get("code") or "unknown")
            message = str(raw.get("message") or "")
        else:
            code = str(raw or "unknown")
            message = ""
        classified = classify_publish_error(code, message)
        errors.append({
            "plan_hash": pub.get("plan_hash"),
            "platform": pub.get("platform"),
            "account_id": pub.get("account"),
            "title": pub.get("title"), **classified})
    return {"errors": errors, "total_errors": len(errors),
            "retryable": sum(1 for e in errors if e["retryable"]),
            "network_used": False,
            "note_fr": "Erreurs de publication classées depuis le "
                       "journal local (917) : catégorie, "
                       "réessayable et action utilisateur ; "
                       "secrets masqués, aucune plateforme "
                       "contactée."}


def retry_view(records: Sequence[Mapping], plan_hash: Any,
               attempt: Any = 1,
               max_attempts: Any = 3) -> dict:
    """918 : décision de réessai mesurée sur le journal."""
    from yourcut.catalogue.agent_105.publish_checks import (
        plan_retry)
    if not isinstance(plan_hash, str) or not plan_hash:
        raise _invalid(
            "view=retry : plan_hash requis (918).")
    try:
        decision = plan_retry(
            list(records), plan_hash, int(attempt or 1),
            int(max_attempts or 3))
    except (TypeError, ValueError) as exc:
        raise _invalid(f"view=retry : {exc}") from None
    return {"plan_hash": plan_hash, **decision,
            "auto_retry": False, "network_used": False,
            "note_fr": "Réessai décidé sur le journal local "
                       "(918) : backoff plafonné, même plan "
                       "approuvé, jamais de renvoi automatique "
                       "ni de doublon (already_published/"
                       "outcome_unknown refusés)."}


def oauth_check(intention: Optional[Mapping] = None) -> dict:
    """901 : état OAuth honnête + intention PKCE validée
    localement. Aucun navigateur, aucun échange de code, aucun
    jeton : la connexion réelle exige le connecteur officiel de
    la plateforme et l'utilisateur."""
    from yourcut.catalogue.agent_103.publish_plan import (
        PLATFORMS, PlanError, build_oauth_intention)
    platforms = [{
        "platform": name, "scopes": list(spec["scopes"]),
        "connected": False}
        for name, spec in sorted(PLATFORMS.items())]
    result: dict[str, Any] = {
        "family": "oauth", "connected": False,
        "browser_opened": False, "token_stored": False,
        "external_provider_connected": False,
        "external_call_made": False, "platforms": platforms,
        "pkce_method": "S256",
        "note_fr": "Connexion OAuth (901) : aucun compte "
                   "plateforme connecté, aucun connecteur "
                   "officiel branché. L'intention PKCE S256 "
                   "peut être validée localement (scopes "
                   "minimaux) ; l'ouverture navigateur, "
                   "l'échange du code et le jeton au coffre "
                   "restent au connecteur officiel, jamais à "
                   "l'IA."}
    if intention is not None:
        if not isinstance(intention, Mapping):
            raise _invalid("oauth_intention : objet requis.")
        unknown = sorted(set(intention) - {
            "platform", "redirect_uri", "state",
            "code_challenge"})
        if unknown:
            raise _invalid(
                "oauth_intention champs inconnus : "
                + ", ".join(unknown))
        try:
            built = build_oauth_intention(
                intention.get("platform"),
                intention.get("redirect_uri"),
                intention.get("state"),
                intention.get("code_challenge"))
        except PlanError as exc:
            raise _invalid(
                f"oauth_intention : {exc}") from None
        state = built.pop("state")
        built["state_sha256"] = hashlib.sha256(
            str(state).encode("utf-8")).hexdigest()
        built["state_length"] = len(str(state))
        result["intention"] = built
        result["intention_valid"] = True
    return result
