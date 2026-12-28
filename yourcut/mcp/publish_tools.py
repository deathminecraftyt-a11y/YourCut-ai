"""Outils ``yourcut.publish_*`` restants : connecteurs honnêtes.

Zone publication (2026-12-22, revue critic-loop). Quatre canoniques
du registre gelé restaient non branchés : ``publish_create``,
``publish_metric_get``, ``publish_update``, ``publish_cancel``
(``publish_list`` et ``publish_metadata_generate`` sont déjà
branchés, locaux, sans plateforme).

Ce module est le **cœur d'exécution directe** de ces quatre
outils. Depuis le 2026-12-22, les 4 sont branchés au serveur local
en mode honnête sans connecteur (P1-10 A, ``registry_tools``) :
``publish_create`` y prépare un paquet local approuvé
(``published=false``, aucun envoi), les 3 autres refusent
``connector_unavailable``. L'**envoi direct** ci-dessous reste
fermé et ne déploie rien. Deux portes restent fermées par
décision produit (P0-3, ``approval.py``) :

1. **Aucun connecteur plateforme par défaut.** Un connecteur est
   injecté par le processus hôte (:class:`ConnectorRegistry`),
   jamais chargé depuis un paramètre, une variable d'environnement
   ou un fichier du bundle : un agent ne peut ni fournir un compte,
   ni un jeton, ni du code. Sans connecteur pour le couple exact
   (plateforme, compte) et la capacité demandée, refus typé
   ``connector_unavailable`` **avant** toute demande d'approbation —
   jamais d'approbation demandée pour une action impossible, jamais
   de faux succès.
2. **Approbation publication fermée hors-ligne.** Le scope
   d'approbation ``yourcut.publish.approve`` n'est pas couvert par
   la clé appareil locale ; sa réouverture exige l'assertion
   Quantum en ligne avec step-up. Ici, cela se traduit par un
   ``step_up_verifier`` injecté par l'hôte : absent, toute écriture
   refuse ``approval_scope_closed`` même avec un connecteur présent.
   Présent, il doit rendre des claims vérifiés liés au hash exact
   de l'action, à l'outil, au projet, à une expiration courte et à
   un nonce à usage unique (rejeu refusé au journal). La preuve
   transite hors paramètres MCP (argument Python séparé) : aucun
   champ ``approved``/``consent``/``token`` n'est accepté dans les
   arguments de l'outil.

Scopes MCP (alignés registre gelé, à brancher tels quels le jour du
branchement) : ``publish_metric_get`` = ``quantum:yourcut:read``,
approbation aucune ; les trois écritures =
``quantum:yourcut:write``, approbation **renforcée** (scope ≠
approbation : ``quantum:full`` ne suffit jamais).

Limite assumée : update/cancel n'ont pas d'événement ``started``
(un crash entre l'appel connecteur et la journalisation peut faire
rejouer l'appel ; update est idempotent par champs, un second
cancel refusé par la plateforme journalise ``cancel_failed``,
jamais un faux ``cancelled``). Create, lui, journalise
``started`` avant l'appel et bloque tout renvoi en
``outcome_unknown``.

Limites par plateforme (matrice 920, agent-28) : vérifiées dans
``validate()`` **avant** le connecteur et avant toute demande
d'approbation — jamais d'approbation demandée pour une action
impossible, jamais de troncature silencieuse du titre ou de la
description. Seules les limites YouTube sont codées (premier
connecteur prévu, un par un) ; ``publish_create``/``publish_update``
vers une autre plateforme refusent ``platform_limits_unverified``
tant que ses limites n'ont pas été vérifiées contre la
documentation officielle de la plateforme et prouvées par test.
``publish_metric_get``/``publish_cancel`` ne portent pas de
métadonnées : ils ne sont pas bloqués par les limites.

Honnêteté des résultats : une création n'est journalisée
``publish.done`` que si le connecteur rend un ``id`` ou une ``url``
https sans identifiants ; une réponse vide, une exception ou un
statut inconnu journalisent l'échec et lèvent ``publisher_failed``.
``publish_update``/``publish_cancel``/``publish_metric_get`` ne
visent qu'une publication ``publish.done`` du journal du bundle
(``remote_id`` + plateforme + compte exacts) : pas de manipulation
d'un identifiant distant arbitraire. Les métriques rendues sont
celles du connecteur, validées et bornées ; une métrique absente
reste absente, jamais remplacée par zéro. Aucune publication réelle
n'est faite par ce module sans connecteur hôte injecté.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Protocol
from urllib.parse import urlsplit

from yourcut.core.journal import Journal, JournalError, file_lock
from yourcut.export.publish import (
    PublishError, PublishRequest, compute_plan_hash, file_sha256)
from yourcut.mcp import registry
from yourcut.mcp.guard import check_dispatch_name, check_no_raw_arguments
from yourcut.core.licence_guards import (
    LicenceGuardError, evaluate_licence_guards)

__all__ = [
    "APPROVAL_SCOPE", "PLATFORM_LIMITS", "PLATFORMS", "TOOL_APPROVAL",
    "PACKAGE_PLATFORM_LIMITS", "PACKAGE_PLATFORMS",
    "PLATFORM_PRESETS",
    "package_platform_limits", "check_package_limits",
    "TOOL_SCOPES", "check_platform_limits", "platform_limits",
    "ConnectorDescriptor", "ConnectorRegistry", "PublishConnector",
    "PublishToolError", "PublishTools", "tool_specs",
]

#: Scope d'approbation publication : fermé pour la clé appareil
#: hors-ligne (approval.CLOSED_SCOPES), step-up en ligne requis.
APPROVAL_SCOPE = "yourcut.publish.approve"
# Connecteur direct : catalogue historique strict. Lot36
# (894-900) : le paquet local accepte plus de plateformes
# (PACKAGE_PLATFORMS, pré-vol prudent) sans ouvrir l'envoi
# direct, bloqué hors YouTube (limites officielles non
# vérifiées, voir PLATFORM_LIMITS).
PLATFORMS = ("youtube", "tiktok", "instagram", "x", "facebook")
PACKAGE_PLATFORMS = ("youtube", "youtube_shorts",
                     "tiktok", "instagram",
                     "instagram_reels", "facebook",
                     "facebook_reels", "x", "linkedin",
                     "vimeo", "twitch", "other")
VISIBILITIES = ("private", "unlisted", "public")
CAPABILITIES = frozenset({"create", "update", "cancel", "metric"})

TOOL_SCOPES: Mapping[str, str] = {
    "yourcut.publish_create": registry.WRITE,
    "yourcut.publish_metric_get": registry.READ,
    "yourcut.publish_update": registry.WRITE,
    "yourcut.publish_cancel": registry.WRITE,
}
#: Niveau d'approbation par outil (indépendant du scope MCP).
TOOL_APPROVAL: Mapping[str, str] = {
    "yourcut.publish_create": "enhanced",
    "yourcut.publish_metric_get": "none",
    "yourcut.publish_update": "enhanced",
    "yourcut.publish_cancel": "enhanced",
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_ARTIFACT_RE = re.compile(r"^art_[0-9a-f]{24}$")
_VIDEO_FORMATS = frozenset({"mp4", "mov", "webm", "mkv"})
_METRIC_KEYS = frozenset({
    "views", "likes", "comments", "shares", "watch_time_s",
    "subscribers_gained"})
_FORBIDDEN_ARG_KEYS = frozenset({
    "approved", "approval", "consent", "user_approved", "token",
    "access_token", "refresh_token", "password", "secret", "api_key",
    "credential", "credentials", "path", "file_path", "url",
    "command", "shell"})
_MAX_PROOF_TTL_S = 600

#: Limites métadonnées par plateforme (920). Bornes prudentes
#: YourCut, à revérifier contre la documentation officielle de la
#: plateforme avant le branchement réel du connecteur (quotas,
#: durée et poids max dépendent du compte : non codés ici, donc
#: non promis). Une plateforme absente = limites non vérifiées =
#: create/update refusés, jamais devinés.
PLATFORM_LIMITS: Mapping[str, Mapping[str, Any]] = {
    "youtube": {
        "title_max_chars": 100,
        "description_max_chars": 5000,
        "hashtags_max": 15,
        "visibilities": VISIBILITIES,
        "formats": tuple(sorted(_VIDEO_FORMATS)),
        "duration_max_s": None,   # dépend du compte : non vérifié
        "file_size_max_bytes": None,  # idem : non vérifié
    },
}


#: Lot36 (920) : limites de PRÉ-VOL du paquet local, par
#: plateforme. Bornes prudentes YourCut pour préparer un paquet
#: téléversable manuellement — PAS une promesse d'acceptation par
#: la plateforme (les limites officielles dépendent du compte et
#: évoluent ; à revérifier avant tout envoi officiel/connecteur).
#: aspect = largeur/hauteur accepté au pré-vol (avertissement
#: bloquant seulement hors bornes larges, jamais de recadrage
#: silencieux). duration/file_size None = non borné au pré-vol.
def _pkg(title, desc, tags, vis, duration=None, size_mb=None,
         aspect=(0.25, 4.0)):
    return {
        "title_max_chars": title,
        "description_max_chars": desc,
        "hashtags_max": tags,
        "visibilities": vis,
        "formats": ("mp4", "mov"),
        "duration_max_s": duration,
        "file_size_max_bytes": (size_mb * 1024 * 1024
                                if size_mb else None),
        "aspect_min": aspect[0], "aspect_max": aspect[1],
        "source_fr": "bornes prudentes paquet local YourCut, "
                     "à revérifier contre la doc officielle de "
                     "la plateforme avant envoi",
    }


PACKAGE_PLATFORM_LIMITS: Mapping[str, Mapping[str, Any]] = {
    "youtube": _pkg(100, 5000, 15, VISIBILITIES),
    # 892 YouTube Shorts (wave6) : vertical, 180 s prudent.
    "youtube_shorts": _pkg(100, 5000, 15, VISIBILITIES,
                           duration=180, aspect=(0.4, 0.8)),
    "tiktok": _pkg(2200, 2200, 30, ("private", "public"),
                   duration=3600, aspect=(0.4, 1.0)),
    # 894 Instagram fil : ratio 4:5..1.91:1 au pré-vol.
    "instagram": _pkg(2200, 2200, 30, ("public",),
                      duration=3600, aspect=(0.8, 1.91)),
    "instagram_reels": _pkg(2200, 2200, 30, ("public",),
                            duration=900, aspect=(0.4, 0.8)),
    # 896 Facebook / 897 Facebook Reels (vertical).
    "facebook": _pkg(255, 5000, 30, VISIBILITIES,
                     duration=14400, aspect=(0.25, 4.0)),
    "facebook_reels": _pkg(255, 2200, 30, ("public",),
                           duration=90, aspect=(0.4, 0.8)),
    # 898 X : titre court, durée prudente compte standard.
    "x": _pkg(280, 280, 10, ("public",), duration=140,
              size_mb=512, aspect=(0.25, 4.0)),
    # 899 LinkedIn.
    "linkedin": _pkg(200, 3000, 10, ("public", "private"),
                     duration=1800, size_mb=5120,
                     aspect=(0.4, 2.4)),
    # 900 autres plateformes compatibles (paquet générique).
    "vimeo": _pkg(128, 5000, 20, VISIBILITIES),
    "twitch": _pkg(140, 5000, 10, ("public", "private"),
                   aspect=(1.0, 2.4)),
    "other": _pkg(200, 5000, 30, VISIBILITIES),
}

#: Preset de livraison recommandé par plateforme (catalogue fermé
#: existant ; aucun nouveau preset catalogue créé au lot36).
PLATFORM_PRESETS: Mapping[str, str] = {
    "youtube": "yourcut-youtube-1080p",
    "youtube_shorts": "yourcut-shorts",
    "tiktok": "yourcut-tiktok",
    # Wave6 : presets dédiés 894/896/897/898/899.
    "instagram": "yourcut-instagram",
    "instagram_reels": "yourcut-reels",
    "facebook": "yourcut-facebook",
    "facebook_reels": "yourcut-facebook-reels",
    "x": "yourcut-x",
    "linkedin": "yourcut-linkedin",
    "vimeo": "yourcut-youtube-1080p",
    "twitch": "yourcut-youtube-1080p",
    "other": "yourcut-youtube-1080p",
}


def package_platform_limits(platform: str) -> Optional[dict]:
    limits = PACKAGE_PLATFORM_LIMITS.get(platform)
    return dict(limits) if limits is not None else None


def check_package_limits(params: Mapping[str, Any], *,
                         duration_s: Any = None,
                         file_size: Any = None,
                         width: Any = None,
                         height: Any = None) -> dict:
    """Pré-vol paquet local (920) : refus avant approbation.

    Contrôle titre/description/hashtags/visibilité et, quand ils
    sont mesurés sur l'artefact réel, durée/poids/ratio. Aucune
    troncature ni recadrage silencieux : l'utilisateur corrige.
    Retourne le rapport de pré-vol à figer dans le paquet.
    """
    platform = params["platform"]
    limits = package_platform_limits(platform)
    if limits is None:
        raise PublishToolError(
            "platform_limits_unverified",
            f"Plateforme {platform!r} hors catalogue paquet : "
            "refusé avant approbation, rien n'est préparé.")
    checks = []

    def _check(field_name, actual, maximum, label):
        ok = maximum is None or actual is None \
            or actual <= maximum
        checks.append({"field": field_name, "actual": actual,
                       "max": maximum, "ok": bool(ok)})
        if not ok:
            raise PublishToolError(
                "platform_limit_exceeded",
                f"Limite paquet {platform} dépassée : {label} "
                f"{actual} (max {maximum}) : refusé avant "
                "approbation, aucune troncature silencieuse.")

    _check("title_chars", len(params.get("title") or ""),
           limits["title_max_chars"], "titre (caractères)")
    _check("description_chars",
           len(params.get("description") or ""),
           limits["description_max_chars"],
           "description (caractères)")
    _check("hashtags", len(params.get("hashtags") or []),
           limits["hashtags_max"], "hashtags")
    visibility = params.get("visibility") or "private"
    vis_ok = visibility in limits["visibilities"]
    checks.append({"field": "visibility", "actual": visibility,
                   "allowed": list(limits["visibilities"]),
                   "ok": vis_ok})
    if not vis_ok:
        raise PublishToolError(
            "platform_limit_exceeded",
            f"Visibilité {visibility!r} non acceptée au pré-vol "
            f"{platform} (acceptées : "
            f"{', '.join(limits['visibilities'])}) : refusé avant "
            "approbation.")
    _check("duration_s",
           round(float(duration_s), 3)
           if isinstance(duration_s, (int, float)) else None,
           limits["duration_max_s"], "durée (s)")
    _check("file_size_bytes", file_size,
           limits["file_size_max_bytes"], "poids (octets)")
    aspect = None
    if isinstance(width, (int, float)) \
            and isinstance(height, (int, float)) and height:
        aspect = round(float(width) / float(height), 4)
        aspect_ok = limits["aspect_min"] <= aspect \
            <= limits["aspect_max"]
        checks.append({"field": "aspect_ratio", "actual": aspect,
                       "min": limits["aspect_min"],
                       "max": limits["aspect_max"],
                       "ok": aspect_ok})
        if not aspect_ok:
            raise PublishToolError(
                "platform_limit_exceeded",
                f"Ratio {aspect} hors pré-vol {platform} "
                f"[{limits['aspect_min']}, {limits['aspect_max']}]"
                " : refusé avant approbation, aucun recadrage "
                "silencieux (rendre au bon format d'abord).")
    return {"platform": platform, "limits": {
                k: (list(v) if isinstance(v, tuple) else v)
                for k, v in limits.items()},
            "checks": checks, "ok": True,
            "recommended_preset_id":
                PLATFORM_PRESETS.get(platform),
            "note_fr": "Pré-vol paquet local seulement : rien "
                       "n'est envoyé, acceptation plateforme "
                       "non promise."}


def platform_limits(platform: str) -> Optional[dict]:
    """Limites codées de la plateforme (copie), ou None si non
    vérifiées — l'appelant ne doit alors rien promettre."""
    limits = PLATFORM_LIMITS.get(platform)
    return dict(limits) if limits is not None else None


def check_platform_limits(tool: str, params: Mapping[str, Any]) -> dict:
    """Refuse avant approbation toute métadonnée hors limites.

    ``tool`` = publish_create/publish_update ; seuls les champs
    présents sont contrôlés (update partiel). Rend les limites
    appliquées, pour l'écran d'approbation. Aucune troncature :
    l'utilisateur corrige, puis nouvel aperçu + nouvel accord.
    """
    platform = params["platform"]
    limits = platform_limits(platform)
    if limits is None:
        raise PublishToolError(
            "platform_limits_unverified",
            f"Limites {platform} non vérifiées (matrice 920) : "
            f"{tool} refusé avant toute approbation, rien n'est "
            "publié. Vérifier les limites officielles de la "
            "plateforme, les coder et les prouver par test, "
            "plateforme par plateforme (YouTube d'abord).")
    checks = (
        ("title", "title_max_chars", "titre"),
        ("description", "description_max_chars", "description"),
        ("hashtags", "hashtags_max", "hashtags"),
    )
    for field_name, limit_key, label in checks:
        if field_name not in params:
            continue
        actual = len(params[field_name])
        if actual > limits[limit_key]:
            raise PublishToolError(
                "platform_limit_exceeded",
                f"Limite {platform} dépassée : {label} de "
                f"{actual} (max {limits[limit_key]}) : refusé "
                "avant approbation, aucune troncature silencieuse. "
                "Corriger puis redemander un aperçu.")
    if "visibility" in params \
            and params["visibility"] not in limits["visibilities"]:
        raise PublishToolError(
            "platform_limit_exceeded",
            f"Visibilité {params['visibility']!r} non acceptée "
            f"par {platform} (acceptées : "
            f"{', '.join(limits['visibilities'])}) : refusé avant "
            "approbation.")
    return limits
_SECRET_RE = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization|bearer)"
    r"\s*[:=]?\s*\S+")


class PublishToolError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR honnête."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> PublishToolError:
    return PublishToolError("invalid_argument", message)


@dataclass(frozen=True)
class ConnectorDescriptor:
    """Identité publique d'un connecteur hôte (aucun secret)."""

    connector_id: str
    platform: str
    account_id: str
    capabilities: frozenset = field(default_factory=lambda: CAPABILITIES)

    def __post_init__(self) -> None:
        if not _ID_RE.match(self.connector_id or ""):
            raise ValueError("connector_id invalide")
        if self.platform not in PLATFORMS:
            raise ValueError(f"plateforme hors catalogue : {self.platform}")
        if not _ID_RE.match(self.account_id or ""):
            raise ValueError("account_id invalide")
        caps = frozenset(self.capabilities)
        if not caps or not caps <= CAPABILITIES:
            raise ValueError(f"capacités invalides : {sorted(caps)}")
        object.__setattr__(self, "capabilities", caps)


class PublishConnector(Protocol):
    """Contrat connecteur plateforme, implémenté côté hôte seulement.

    Chaque méthode reçoit le payload exact approuvé (jamais de
    secret : l'authentification du compte vit dans le connecteur
    hôte) et rend un mapping. ``create`` doit rendre ``id`` et/ou
    ``url`` ; ``update``/``cancel`` un ``status`` explicite ;
    ``metric`` des métriques numériques. Tout le reste est un échec
    journalisé, pas un succès.
    """

    descriptor: ConnectorDescriptor

    def create(self, payload: Mapping[str, Any]) -> Mapping: ...
    def update(self, payload: Mapping[str, Any]) -> Mapping: ...
    def cancel(self, payload: Mapping[str, Any]) -> Mapping: ...
    def metric(self, payload: Mapping[str, Any]) -> Mapping: ...


class ConnectorRegistry:
    """Connecteurs injectés par l'hôte, clé (plateforme, compte).

    Aucune découverte automatique : pas d'environnement, pas de
    fichier de configuration lu ici, pas d'import dynamique. Ce qui
    n'a pas été enregistré par le code hôte n'existe pas.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[str, str], PublishConnector] = {}

    def register(self, connector: PublishConnector) -> None:
        descriptor = getattr(connector, "descriptor", None)
        if not isinstance(descriptor, ConnectorDescriptor):
            raise ValueError(
                "connecteur sans ConnectorDescriptor valide : refusé")
        for capability in descriptor.capabilities:
            if not callable(getattr(connector, capability, None)):
                raise ValueError(
                    f"connecteur {descriptor.connector_id} : capacité "
                    f"{capability} déclarée sans méthode callable")
        key = (descriptor.platform, descriptor.account_id)
        if key in self._by_key:
            raise ValueError(
                f"connecteur déjà enregistré pour {key} : refusé "
                "(pas d'écrasement silencieux)")
        self._by_key[key] = connector

    def get(self, platform: str, account_id: str,
            capability: str) -> PublishConnector:
        connector = self._by_key.get((platform, account_id))
        if connector is None:
            raise PublishToolError(
                "connector_unavailable",
                f"Aucun connecteur plateforme injecté pour "
                f"{platform}/{account_id} : rien n'est publié, "
                "aucune approbation n'est demandée. Connecter le "
                "compte côté hôte Quantum (jamais un jeton en "
                "paramètre) puis réessayer.")
        if capability not in connector.descriptor.capabilities:
            raise PublishToolError(
                "connector_unavailable",
                f"Le connecteur {connector.descriptor.connector_id} "
                f"({platform}/{account_id}) ne déclare pas la "
                f"capacité {capability} : refusé, rien n'est fait.")
        return connector

    def descriptors(self) -> list[dict]:
        return [{
            "connector_id": c.descriptor.connector_id,
            "platform": c.descriptor.platform,
            "account_id": c.descriptor.account_id,
            "capabilities": sorted(c.descriptor.capabilities),
        } for c in self._by_key.values()]


# -- schémas (à brancher tels quels ; non listés tant que fermés) -----------

_ID = {"type": "string", "minLength": 1, "maxLength": 128,
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$"}
_ACTION_PROPS = {
    "expected_revision": {"type": "integer", "minimum": 0},
    "idempotency_key": {"type": "string", "minLength": 1,
                        "maxLength": 256},
}
_TARGET_PROPS = {
    "project_id": _ID,
    "platform": {"type": "string", "enum": list(PLATFORMS)},
    "account_id": _ID,
    "remote_id": {"type": "string", "minLength": 1, "maxLength": 256},
}
_NOTE = (" Exige un connecteur plateforme injecté côté hôte pour le "
         "compte exact (absent = refus connector_unavailable avant "
         "toute approbation) et une approbation renforcée step-up "
         "en ligne liée au contenu exact (scope "
         "yourcut.publish.approve, fermé hors-ligne).")


def _spec(name, description, props, required, *, destructive=False):
    scope = TOOL_SCOPES[f"yourcut.{name}"]
    return {
        "name": f"yourcut.{name}",
        "description": description,
        "scope": scope,
        "annotations": {
            "readOnlyHint": scope == registry.READ,
            "destructiveHint": destructive,
            "idempotentHint": False,
            "openWorldHint": True},
        "inputSchema": {"type": "object", "properties": props,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object", "properties": {},
                         "additionalProperties": True},
    }


TOOL_SPECS = [
    _spec("publish_create",
          "Publie un artefact vidéo rendu du bundle (artifact_id, "
          "hash revérifié) sur le compte plateforme exact, avec "
          "titre/description/hashtags/visibilité figés dans le hash "
          "approuvé." + _NOTE,
          {"project_id": _ID,
           "artifact_id": {"type": "string",
                           "pattern": r"^art_[0-9a-f]{24}$"},
           "platform": {"type": "string", "enum": list(PLATFORMS)},
           "account_id": _ID,
           "title": {"type": "string", "minLength": 1,
                     "maxLength": 200},
           "description": {"type": "string", "maxLength": 5000},
           "hashtags": {"type": "array", "maxItems": 30,
                        "items": {"type": "string", "minLength": 1,
                                  "maxLength": 60}},
           "visibility": {"type": "string",
                          "enum": list(VISIBILITIES)},
           "preset_id": _ID, **_ACTION_PROPS},
          ["project_id", "artifact_id", "platform", "account_id",
           "title", "expected_revision", "idempotency_key"]),
    _spec("publish_metric_get",
          "Métriques plateforme d'une publication du journal du "
          "bundle (remote_id exact), lues via le connecteur hôte. "
          "Lecture seule ; métrique absente = absente, jamais "
          "inventée. Sans connecteur : refus connector_unavailable.",
          dict(_TARGET_PROPS),
          ["project_id", "platform", "account_id", "remote_id"]),
    _spec("publish_update",
          "Modifie les métadonnées (titre/description/hashtags/"
          "visibilité, au moins un champ) d'une publication du "
          "journal du bundle, via le connecteur hôte." + _NOTE,
          {**_TARGET_PROPS,
           "title": {"type": "string", "minLength": 1,
                     "maxLength": 200},
           "description": {"type": "string", "maxLength": 5000},
           "hashtags": {"type": "array", "maxItems": 30,
                        "items": {"type": "string", "minLength": 1,
                                  "maxLength": 60}},
           "visibility": {"type": "string",
                          "enum": list(VISIBILITIES)},
           **_ACTION_PROPS},
          ["project_id", "platform", "account_id", "remote_id",
           "expected_revision", "idempotency_key"]),
    _spec("publish_cancel",
          "Annule/retire une publication du journal du bundle via "
          "le connecteur hôte (statut explicite exigé en retour ; "
          "déjà annulée = refus, pas un faux succès)." + _NOTE,
          dict(_TARGET_PROPS, **_ACTION_PROPS),
          ["project_id", "platform", "account_id", "remote_id",
           "expected_revision", "idempotency_key"],
          destructive=True),
]
_SPEC_BY_NAME = {s["name"].removeprefix("yourcut."): s
                 for s in TOOL_SPECS}


def tool_specs() -> list[dict]:
    """Specs directes des 4 outils (copie) — référence du futur
    envoi connecté ; les specs listées du serveur local sont
    celles de ``registry_tools`` (paquet + refus)."""
    return json.loads(json.dumps(TOOL_SPECS))


# -- validation stricte ------------------------------------------------------

def _validate_value(tool, key, value, rule):
    kind = rule.get("type")
    if kind == "integer" and (isinstance(value, bool)
                              or not isinstance(value, int)):
        raise _invalid(f"{tool}.{key} : entier requis")
    if kind == "string" and not isinstance(value, str):
        raise _invalid(f"{tool}.{key} : chaîne requise")
    if kind == "array":
        if not isinstance(value, list) \
                or len(value) > rule.get("maxItems", 10 ** 9):
            raise _invalid(f"{tool}.{key} : tableau borné requis")
        return [_validate_value(tool, f"{key}[{i}]", item,
                                rule.get("items") or {})
                for i, item in enumerate(value)]
    if "enum" in rule and value not in rule["enum"]:
        raise _invalid(f"{tool}.{key} : valeur hors catalogue fermé")
    if isinstance(value, int) and not isinstance(value, bool):
        if value < rule.get("minimum", value):
            raise _invalid(f"{tool}.{key} : sous le minimum")
    if isinstance(value, str):
        if not rule.get("minLength", 0) <= len(value) \
                <= rule.get("maxLength", 10 ** 9):
            raise _invalid(f"{tool}.{key} : longueur hors bornes")
        pattern = rule.get("pattern")
        if pattern and not re.fullmatch(pattern, value):
            raise _invalid(f"{tool}.{key} : format invalide")
        if any(unicodedata.category(c).startswith("C")
               and c not in "\n\t" for c in value):
            raise _invalid(f"{tool}.{key} : caractère de contrôle refusé")
    return value


def _validate(tool: str, args: Mapping[str, Any]) -> dict:
    schema = _SPEC_BY_NAME[tool]["inputSchema"]
    props = schema["properties"]
    forbidden = sorted(set(args) & _FORBIDDEN_ARG_KEYS)
    if forbidden:
        raise _invalid(
            f"{tool} : argument(s) interdit(s) : "
            f"{', '.join(forbidden)}. L'approbation et les secrets "
            "ne se déclarent jamais en paramètre.")
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise _invalid(f"{tool} : arguments non autorisés : "
                       + ", ".join(unknown))
    for key in schema["required"]:
        if key not in args:
            raise _invalid(f"{tool} : argument requis manquant : {key}")
    clean = {k: _validate_value(tool, k, v, props[k])
             for k, v in args.items()}
    if tool == "publish_create":
        clean.setdefault("description", "")
        clean.setdefault("hashtags", [])
        clean.setdefault("visibility", "private")
        clean.setdefault("preset_id", "yourcut-youtube-1080p")
        if not clean["title"].strip():
            raise _invalid("publish_create.title : vide refusé")
        clean["hashtags"] = [h.lstrip("#").strip()
                             for h in clean["hashtags"]]
        if any(not h for h in clean["hashtags"]):
            raise _invalid("publish_create.hashtags : vide refusé")
    if tool == "publish_update":
        fields = [k for k in ("title", "description", "hashtags",
                              "visibility") if k in clean]
        if not fields:
            raise _invalid(
                "publish_update : au moins un champ à modifier "
                "(title/description/hashtags/visibility)")
        if "title" in clean and not clean["title"].strip():
            raise _invalid("publish_update.title : vide refusé")
        if "hashtags" in clean:
            clean["hashtags"] = [h.lstrip("#").strip()
                                 for h in clean["hashtags"]]
            if any(not h for h in clean["hashtags"]):
                raise _invalid("publish_update.hashtags : vide refusé")
    return clean


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _action_hash(tool: str, params: Mapping[str, Any]) -> str:
    body = {"schema": "yourcut.publish-tool/v1", "tool": tool,
            "params": {k: v for k, v in params.items()
                       if k != "idempotency_key"}}
    return "sha256:" + hashlib.sha256(_canonical(body)).hexdigest()


def _sanitize_error(exc: BaseException) -> str:
    text = _SECRET_RE.sub(r"\1=[redacted]", str(exc))
    text = "".join(c if not unicodedata.category(c).startswith("C")
                   else " " for c in text)
    return f"{type(exc).__name__}: {text[:200]}"


class PublishTools:
    """Exécution des 4 outils derrière connecteur + step-up hôte.

    ``step_up_verifier(proof, expected_claims) -> Mapping`` : vérifie
    la signature/exp/step-up côté Quantum en ligne et rend les
    claims ; tout écart avec les claims attendus refuse ici aussi
    (défense en profondeur, jamais confiance aveugle au callback).
    """

    def __init__(self, root: str | Path,
                 connectors: Optional[ConnectorRegistry] = None,
                 step_up_verifier: Optional[Callable] = None,
                 now: Optional[Callable[[], datetime]] = None):
        self.root = Path(root)
        self.connectors = connectors or ConnectorRegistry()
        self.step_up_verifier = step_up_verifier
        self._now = now or (lambda: datetime.now(timezone.utc))

    # -- bundle / journal ----------------------------------------------------

    def _find_bundle(self, project_id: str) -> tuple[Path, dict]:
        candidates = []
        if (self.root / "yourcut.json").is_file() \
                and not self.root.is_symlink():
            candidates = [self.root]
        elif self.root.is_dir():
            candidates = [c for c in sorted(self.root.iterdir())
                          if c.is_dir() and not c.is_symlink()
                          and (c / "yourcut.json").is_file()]
        for bundle in candidates:
            try:
                doc = json.loads((bundle / "yourcut.json").read_text(
                    encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) \
                    and doc.get("format") == "yourcut.project" \
                    and doc.get("project_id") == project_id:
                return bundle, doc
        raise PublishToolError(
            "project_not_found", f"Projet introuvable : {project_id}.")

    def _journal(self, bundle: Path) -> Journal:
        return Journal(bundle / "history" / "journal.jsonl")

    def _events(self, bundle: Path) -> list[dict]:
        path = bundle / "history" / "journal.jsonl"
        if not path.is_file() or path.is_symlink():
            return []
        try:
            records = self._journal(bundle).records()
        except JournalError as exc:
            raise PublishToolError(
                "journal_corrupt",
                f"Journal du bundle illisible : {exc}") from exc
        return [r.get("payload") or {} for r in records
                if r.get("type") == "event"
                and isinstance((r.get("payload") or {}).get("kind"), str)
                and (r.get("payload") or {})["kind"].startswith(
                    "publish.")]

    def _check_revision(self, doc: dict, params: dict) -> None:
        if doc.get("revision") != params["expected_revision"]:
            raise PublishToolError(
                "revision_conflict",
                f"Révision du projet {doc.get('revision')!r} "
                f"différente de expected_revision "
                f"{params['expected_revision']} : relire le projet.")

    def _resolve_artifact(self, bundle: Path,
                          artifact_id: str) -> tuple[Path, str, int]:
        exports = bundle / "exports"
        sidecar_path = exports / f"{artifact_id}.json"
        if sidecar_path.is_symlink() or not sidecar_path.is_file():
            raise PublishToolError(
                "artifact_not_found",
                f"Artefact introuvable dans le bundle : {artifact_id} "
                "(rendre d'abord, publier l'artefact rendu).")
        try:
            sidecar = json.loads(sidecar_path.read_text(
                encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PublishToolError(
                "artifact_invalid",
                f"Sidecar d'artefact illisible : {artifact_id}.") from exc
        artifact = sidecar.get("artifact") \
            if isinstance(sidecar, dict) else None
        if not isinstance(artifact, dict) \
                or artifact.get("artifact_id") != artifact_id:
            raise PublishToolError(
                "artifact_invalid",
                f"Sidecar incohérent pour {artifact_id} : refusé.")
        fmt = str(artifact.get("format") or "").lower()
        if fmt not in _VIDEO_FORMATS:
            raise PublishToolError(
                "artifact_kind_mismatch",
                f"Artefact {artifact_id} au format {fmt!r} : seules "
                f"les vidéos rendues {sorted(_VIDEO_FORMATS)} se "
                "publient.")
        path = exports / f"{artifact_id}.{fmt}"
        if path.is_symlink() or not path.is_file() \
                or bundle.resolve() not in path.resolve().parents:
            raise PublishToolError(
                "artifact_not_found",
                f"Fichier d'artefact absent ou hors bundle : "
                f"{artifact_id}.{fmt}.")
        file_hash, size = file_sha256(path)
        if size == 0:
            raise PublishToolError(
                "artifact_invalid", "Artefact vide : rien à publier.")
        declared = artifact.get("sha256")
        if not isinstance(declared, str) or not hmac.compare_digest(
                declared.removeprefix("sha256:"),
                file_hash.removeprefix("sha256:")):
            raise PublishToolError(
                "artifact_hash_mismatch",
                f"Hash de l'artefact {artifact_id} différent du "
                "sidecar : refusé (contenu changé depuis le rendu).")
        return path, file_hash, size

    def _target_publication(self, bundle: Path,
                            params: dict) -> dict:
        """Publication done exacte du journal, ou refus typé."""
        done = None
        cancelled = False
        for event in self._events(bundle):
            if str(event.get("remote_id")) != params["remote_id"]:
                continue
            if event.get("kind") == "publish.done" \
                    and event.get("platform") == params["platform"] \
                    and event.get("account") == params["account_id"]:
                done = event
            elif event.get("kind") == "publish.cancelled":
                cancelled = True
        if done is None:
            raise PublishToolError(
                "publication_not_found",
                f"Aucune publication done au journal pour "
                f"{params['platform']}/{params['account_id']}/"
                f"{params['remote_id']} : seuls les remote_id "
                "publiés par YourCut sont visés, jamais un "
                "identifiant arbitraire.")
        if cancelled:
            raise PublishToolError(
                "publication_cancelled",
                f"Publication {params['remote_id']} déjà annulée au "
                "journal : refusé, pas un faux succès.")
        return done

    # -- validation publique (avant approbation) ------------------------------

    def validate(self, name: str, args: Mapping[str, Any]) -> dict:
        """Paramètres exacts + hash d'action + connecteur, sans effet.

        Ordre : schéma fermé → bundle → connecteur → révision/cible.
        L'approbation step-up porte sur ``action_hash`` retourné.
        Les clés ``_bundle``/``_extra`` sont internes (chemins) :
        ne jamais relayer ce dict tel quel à un client MCP.
        """
        check_dispatch_name(name)
        check_no_raw_arguments(args)
        short = name.removeprefix("yourcut.")
        if short not in _SPEC_BY_NAME:
            raise PublishToolError(
                "tool_not_available",
                f"{name} n'est pas un des 4 outils publish_* de "
                "cette zone.")
        params = _validate(short, dict(args))
        # Limites plateforme (920) avant bundle/connecteur :
        # une action impossible ne demande jamais d'approbation.
        limits = check_platform_limits(short, params) \
            if short in ("publish_create", "publish_update") else None
        bundle, doc = self._find_bundle(params["project_id"])
        capability = {"publish_create": "create",
                      "publish_metric_get": "metric",
                      "publish_update": "update",
                      "publish_cancel": "cancel"}[short]
        # Connecteur avant artefact/cible : sans connecteur, refus
        # immédiat, aucune sondage du journal ni de l'artefact.
        connector = self.connectors.get(
            params["platform"], params["account_id"], capability)
        extra: dict[str, Any] = {}
        if short == "publish_create":
            self._check_revision(doc, params)
            path, file_hash, size = self._resolve_artifact(
                bundle, params["artifact_id"])
            try:
                request = PublishRequest(
                    platform=params["platform"],
                    account=params["account_id"],
                    title=params["title"],
                    description=params["description"],
                    hashtags=tuple(params["hashtags"]),
                    visibility=params["visibility"],
                    preset_id=params["preset_id"],
                    project_revision=str(params["expected_revision"]))
            except PublishError as exc:
                raise _invalid(str(exc)) from exc
            # Garde-fous licence §3 à la publication : chaque asset
            # du projet portant une preuve est réévalué pour la
            # plateforme cible + crédits de la description ; un
            # refuse bloque avant approbation. Assets sans preuve
            # (fichiers utilisateur) : warn journalisé dans extra,
            # jamais de faux « sans risque ».
            licence_findings = []
            for asset in doc.get("assets") or []:
                rights = asset.get("rights") if isinstance(
                    asset, dict) else None
                if not rights:
                    continue
                verdict = evaluate_licence_guards(
                    rights, phase="publish",
                    target_platform=params["platform"],
                    credits_text=params["description"])
                licence_findings.extend(
                    {**f, "asset_id": asset.get("asset_id")}
                    for f in verdict["findings"])
                if verdict["decision"] == "refuse":
                    raise PublishToolError(
                        "licence_refused",
                        "Publication refusée (garde-fou licence) : "
                        + "; ".join(
                            f["message"] for f in verdict["findings"]
                            if f["severity"] == "refuse"))
            plan_hash = compute_plan_hash(request, file_hash, size)
            extra = {"platform_limits": limits,
                     "licence_findings": licence_findings,
                     "plan_hash": plan_hash, "file_sha256": file_hash,
                     "file_size": size, "_path": str(path)}
            self._check_not_already_published(bundle, plan_hash)
        else:
            if short != "publish_metric_get":
                self._check_revision(doc, params)
            done = self._target_publication(bundle, params)
            extra = {"plan_hash": done.get("plan_hash")}
            if limits is not None:
                extra["platform_limits"] = limits
        return {"tool": f"yourcut.{short}", "params": params,
                "action_hash": _action_hash(short, params),
                "connector_id": connector.descriptor.connector_id,
                "scope": TOOL_SCOPES[f"yourcut.{short}"],
                "approval_level": TOOL_APPROVAL[f"yourcut.{short}"],
                **{k: v for k, v in extra.items()
                   if not k.startswith("_")},
                "_extra": extra, "_bundle": bundle}

    def _check_not_already_published(self, bundle: Path,
                                     plan_hash: str) -> None:
        events = [e for e in self._events(bundle)
                  if e.get("plan_hash") == plan_hash]
        if any(e.get("kind") == "publish.done" for e in events):
            raise PublishToolError(
                "already_published",
                "Ce contenu exact (fichier + métadonnées + compte) "
                "est déjà publié au journal : usage unique, refusé "
                "(anti-doublon).")
        started = sum(e.get("kind") == "publish.started"
                      for e in events)
        failed = sum(e.get("kind") == "publish.failed"
                     for e in events)
        if started > failed:
            raise PublishToolError(
                "outcome_unknown",
                "Une publication précédente de ce contenu a un "
                "résultat inconnu : vérifier la plateforme avant "
                "tout nouvel envoi (anti-doublon).")

    # -- approbation step-up ---------------------------------------------------

    def _verify_step_up(self, validated: dict, proof: Any) -> dict:
        if self.step_up_verifier is None:
            raise PublishToolError(
                "approval_scope_closed",
                "Publication fermée hors-ligne : le scope "
                f"{APPROVAL_SCOPE} exige l'assertion Quantum en "
                "ligne avec step-up, aucun vérificateur n'est "
                "injecté côté hôte. Rien n'est publié.")
        expected = {
            "scope": APPROVAL_SCOPE,
            "tool": validated["tool"],
            "action_hash": validated["action_hash"],
            "plan_hash": validated.get("plan_hash"),
            "project_id": validated["params"]["project_id"],
            "platform": validated["params"]["platform"],
            "account_id": validated["params"]["account_id"],
            "approval_level": "enhanced",
        }
        try:
            claims = self.step_up_verifier(proof, dict(expected))
        except Exception as exc:
            raise PublishToolError(
                "approval_unverified",
                f"Preuve step-up refusée par le vérificateur hôte "
                f"({_sanitize_error(exc)}) : rien n'est publié."
            ) from exc
        if not isinstance(claims, Mapping):
            raise PublishToolError(
                "approval_unverified",
                "Le vérificateur step-up doit rendre les claims "
                "vérifiés, pas un booléen : refusé (fail-closed).")
        moment = self._now()
        exp = claims.get("exp")
        nonce = claims.get("nonce") or claims.get("jti")
        approver = claims.get("sub") or claims.get("approver_id")
        if any(claims.get(k) != v for k, v in expected.items()) \
                or isinstance(exp, bool) or not isinstance(exp, int) \
                or not moment.timestamp() < exp \
                <= moment.timestamp() + _MAX_PROOF_TTL_S \
                or not isinstance(nonce, str) \
                or not 8 <= len(nonce) <= 128 \
                or not isinstance(approver, str) or not approver.strip():
            raise PublishToolError(
                "approval_unverified",
                "Claims step-up invalides, expirés ou liés à une "
                "autre action/compte : refusé, rien n'est publié.")
        for event in self._events(validated["_bundle"]):
            if event.get("nonce") == nonce:
                raise PublishToolError(
                    "approval_replay",
                    "Nonce d'approbation déjà consommé au journal : "
                    "rejeu refusé.")
        return {"approver": approver, "nonce": nonce, "exp": exp}

    # -- exécution ---------------------------------------------------------------

    def call(self, name: str, args: Mapping[str, Any], *,
             approval_proof: Any = None) -> dict:
        """Valide, vérifie connecteur + step-up, exécute, journalise.

        ``approval_proof`` est hors paramètres de l'outil : seul
        l'hôte (assertion Quantum en ligne) la fournit.
        """
        validated = self.validate(name, args)
        short = name.removeprefix("yourcut.")
        if short == "publish_metric_get":
            # Lecture seule : aucun dossier/journal créé, pas de verrou.
            return self._metric(validated)
        bundle: Path = validated["_bundle"]
        history = bundle / "history"
        history.mkdir(parents=True, exist_ok=True)
        # Verrou inter-processus sur toute la séquence
        # contrôle → connecteur → journal : deux créations du même
        # contenu ne peuvent pas passer l'anti-doublon ensemble.
        with file_lock(history / "publish.lock"):
            # Re-validation sous verrou (TOCTOU journal/artefact).
            validated = self.validate(name, args)
            approval = self._verify_step_up(validated, approval_proof)
            handler = {"publish_create": self._create,
                       "publish_update": self._update,
                       "publish_cancel": self._cancel}[short]
            return handler(validated, approval)

    def _connector(self, validated: dict, capability: str):
        params = validated["params"]
        return self.connectors.get(params["platform"],
                                   params["account_id"], capability)

    def _append(self, validated: dict, payload: dict) -> None:
        try:
            self._journal(validated["_bundle"]).append_event(payload)
        except JournalError as exc:
            raise PublishToolError(
                "journal_corrupt",
                f"Journalisation impossible : {exc}. Résultat "
                "plateforme non prouvé localement, vérifier avant "
                "tout nouvel envoi.") from exc

    def _create(self, validated: dict, approval: dict) -> dict:
        params, extra = validated["params"], validated["_extra"]
        plan_hash = extra["plan_hash"]
        # Fichier inchangé depuis la validation (sous verrou).
        file_hash, size = file_sha256(extra["_path"])
        if not hmac.compare_digest(file_hash, extra["file_sha256"]) \
                or size != extra["file_size"]:
            raise PublishToolError(
                "artifact_hash_mismatch",
                "L'artefact a changé depuis la validation : nouvel "
                "aperçu et nouvelle approbation requis.")
        moment = self._now().isoformat()
        self._append(validated, {
            "kind": "publish.preview", "plan_hash": plan_hash,
            "file_sha256": file_hash, "file_size": size,
            "platform": params["platform"],
            "account": params["account_id"], "title": params["title"],
            "visibility": params["visibility"],
            "preset_id": params["preset_id"],
            "project_revision": str(params["expected_revision"]),
            "artifact_id": params["artifact_id"],
            "created_at": moment})
        self._append(validated, {
            "kind": "publish.approved", "plan_hash": plan_hash,
            "approver": approval["approver"],
            "nonce": approval["nonce"], "approved_at": moment})
        self._append(validated, {
            "kind": "publish.started", "plan_hash": plan_hash,
            "platform": params["platform"],
            "account": params["account_id"], "started_at": moment})
        payload = {
            "file_path": extra["_path"], "file_sha256": file_hash,
            "plan_hash": plan_hash, "artifact_id": params["artifact_id"],
            "platform": params["platform"],
            "account_id": params["account_id"],
            "title": params["title"],
            "description": params["description"],
            "hashtags": list(params["hashtags"]),
            "visibility": params["visibility"],
            "preset_id": params["preset_id"],
            "idempotency_key": params["idempotency_key"]}
        try:
            result = self._connector(validated, "create").create(payload)
        except PublishToolError:
            raise
        except Exception as exc:
            error = _sanitize_error(exc)
            self._append(validated, {
                "kind": "publish.failed", "plan_hash": plan_hash,
                "operation": "create", "error": error,
                "failed_at": self._now().isoformat()})
            raise PublishToolError(
                "publisher_failed",
                f"Le connecteur a échoué, rien n'est marqué "
                f"publié : {error}") from exc
        remote_id, url = self._remote_ref(result)
        if remote_id is None and url is None:
            self._append(validated, {
                "kind": "publish.failed", "plan_hash": plan_hash,
                "operation": "create",
                "error": "réponse connecteur sans id ni url valide",
                "failed_at": self._now().isoformat()})
            raise PublishToolError(
                "publisher_failed",
                "Réponse du connecteur sans id/url valide : non "
                "marqué publié (aucun faux succès).")
        published_at = self._now().isoformat()
        self._append(validated, {
            "kind": "publish.done", "plan_hash": plan_hash,
            "platform": params["platform"],
            "account": params["account_id"], "url": url,
            "remote_id": remote_id, "published_at": published_at})
        return {"project_id": params["project_id"],
                "platform": params["platform"],
                "account_id": params["account_id"],
                "remote_id": remote_id, "url": url,
                "plan_hash": plan_hash, "published_at": published_at,
                "connector_id": validated["connector_id"],
                "status": "done"}

    @staticmethod
    def _remote_ref(result: Any) -> tuple[Optional[str], Optional[str]]:
        if not isinstance(result, Mapping):
            return None, None
        remote_id = result.get("id") or result.get("remote_id")
        if not isinstance(remote_id, str) or not remote_id.strip() \
                or len(remote_id) > 256 \
                or any(unicodedata.category(c).startswith("C")
                       for c in remote_id):
            remote_id = None
        url = result.get("url")
        if isinstance(url, str):
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.netloc \
                    or "@" in parts.netloc or len(url) > 2048:
                url = None
        else:
            url = None
        return remote_id, url

    def _update(self, validated: dict, approval: dict) -> dict:
        params = validated["params"]
        fields = {k: params[k] for k in
                  ("title", "description", "hashtags", "visibility")
                  if k in params}
        payload = {"platform": params["platform"],
                   "account_id": params["account_id"],
                   "remote_id": params["remote_id"], **fields,
                   "idempotency_key": params["idempotency_key"]}
        try:
            result = self._connector(validated, "update").update(payload)
        except Exception as exc:
            error = _sanitize_error(exc)
            self._append(validated, {
                "kind": "publish.update_failed",
                "plan_hash": validated.get("plan_hash"),
                "remote_id": params["remote_id"], "error": error,
                "failed_at": self._now().isoformat()})
            raise PublishToolError(
                "publisher_failed",
                f"Mise à jour refusée par le connecteur, rien "
                f"n'est marqué modifié : {error}") from exc
        status = result.get("status") \
            if isinstance(result, Mapping) else None
        if status not in ("updated", "done", "ok"):
            self._append(validated, {
                "kind": "publish.update_failed",
                "plan_hash": validated.get("plan_hash"),
                "remote_id": params["remote_id"],
                "error": f"statut connecteur inconnu : {status!r}",
                "failed_at": self._now().isoformat()})
            raise PublishToolError(
                "publisher_failed",
                "Statut de mise à jour inconnu du connecteur : "
                "non marqué modifié (aucun faux succès).")
        updated_at = self._now().isoformat()
        self._append(validated, {
            "kind": "publish.updated",
            "plan_hash": validated.get("plan_hash"),
            "platform": params["platform"],
            "account": params["account_id"],
            "remote_id": params["remote_id"],
            "fields": sorted(fields), "nonce": approval["nonce"],
            "updated_at": updated_at})
        return {"project_id": params["project_id"],
                "remote_id": params["remote_id"], "status": "updated",
                "fields": sorted(fields), "updated_at": updated_at,
                "connector_id": validated["connector_id"]}

    def _cancel(self, validated: dict, approval: dict) -> dict:
        params = validated["params"]
        payload = {"platform": params["platform"],
                   "account_id": params["account_id"],
                   "remote_id": params["remote_id"],
                   "idempotency_key": params["idempotency_key"]}
        try:
            result = self._connector(validated, "cancel").cancel(payload)
        except Exception as exc:
            error = _sanitize_error(exc)
            self._append(validated, {
                "kind": "publish.cancel_failed",
                "plan_hash": validated.get("plan_hash"),
                "remote_id": params["remote_id"], "error": error,
                "failed_at": self._now().isoformat()})
            raise PublishToolError(
                "publisher_failed",
                f"Annulation refusée par le connecteur, publication "
                f"toujours active au journal : {error}") from exc
        status = result.get("status") \
            if isinstance(result, Mapping) else None
        if status not in ("cancelled", "deleted", "unpublished"):
            self._append(validated, {
                "kind": "publish.cancel_failed",
                "plan_hash": validated.get("plan_hash"),
                "remote_id": params["remote_id"],
                "error": f"statut connecteur inconnu : {status!r}",
                "failed_at": self._now().isoformat()})
            raise PublishToolError(
                "publisher_failed",
                "Statut d'annulation inconnu du connecteur : "
                "publication toujours active au journal (aucun "
                "faux succès).")
        cancelled_at = self._now().isoformat()
        self._append(validated, {
            "kind": "publish.cancelled",
            "plan_hash": validated.get("plan_hash"),
            "platform": params["platform"],
            "account": params["account_id"],
            "remote_id": params["remote_id"], "remote_status": status,
            "nonce": approval["nonce"], "cancelled_at": cancelled_at})
        return {"project_id": params["project_id"],
                "remote_id": params["remote_id"], "status": "cancelled",
                "remote_status": status, "cancelled_at": cancelled_at,
                "connector_id": validated["connector_id"]}

    def _metric(self, validated: dict) -> dict:
        params = validated["params"]
        payload = {"platform": params["platform"],
                   "account_id": params["account_id"],
                   "remote_id": params["remote_id"]}
        try:
            result = self._connector(validated, "metric").metric(payload)
        except Exception as exc:
            raise PublishToolError(
                "publisher_failed",
                f"Lecture des métriques échouée côté connecteur : "
                f"{_sanitize_error(exc)}") from exc
        if not isinstance(result, Mapping):
            raise PublishToolError(
                "publisher_failed",
                "Réponse métriques du connecteur illisible : "
                "aucune métrique inventée.")
        raw = result.get("metrics") \
            if isinstance(result.get("metrics"), Mapping) else result
        metrics: dict[str, float] = {}
        for key, value in raw.items():
            if key not in _METRIC_KEYS:
                continue  # jamais relayer un champ inconnu du connecteur
            if isinstance(value, bool) \
                    or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or value < 0:
                raise PublishToolError(
                    "publisher_failed",
                    f"Métrique {key} invalide du connecteur "
                    f"({value!r}) : refusée plutôt que corrigée.")
            metrics[key] = value
        fetched_at = result.get("fetched_at")
        if not isinstance(fetched_at, str) or not fetched_at \
                or len(fetched_at) > 64 or any(
                    unicodedata.category(c).startswith("C")
                    for c in fetched_at):
            fetched_at = self._now().isoformat()
        return {"project_id": params["project_id"],
                "platform": params["platform"],
                "account_id": params["account_id"],
                "remote_id": params["remote_id"],
                "metrics": metrics,
                "metrics_absentes": sorted(_METRIC_KEYS - set(metrics)),
                "fetched_at": fetched_at,
                "source": validated["connector_id"],
                "note_fr": "Métriques du connecteur hôte, bornées ; "
                           "absente = non fournie par la plateforme, "
                           "jamais zéro inventé."}
