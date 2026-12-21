"""Publication seulement approuvée, hash vérifié, journalisée.

Audit étape 10 §4, règle non négociable : **rien n'est publié sans
l'approbation explicite de Nlox sur le contenu exact.**

Flux encodé ici (aucune publication réelle dans ce module : le
``publisher`` est injecté par l'appelant, absent = refus) :

1. :func:`publish_preview` — fige le fichier exact (SHA-256 des octets),
   le titre/description/hashtags/plateforme/compte/visibilité exacts,
   le preset et la révision du projet ; calcule le hash du plan et
   journalise ``publish.preview``.
2. :func:`approve` — l'approbation humaine explicite, journalisée
   ``publish.approved`` avec qui et quand, liée au hash du plan.
3. :func:`publish` — revérifie avant tout envoi : hash approuvé =
   hash du plan (comparaison constante), fichier inchangé octet pour
   octet depuis l'aperçu, approbation présente au journal, plan non
   expiré, jamais déjà publié ni en cours inconnu (usage unique).
   Journalise ``publish.started`` avant l'appel, puis
   ``publish.done`` (avec l'URL/id retourné) ou ``publish.failed``.

Le journal est celui du noyau (``yourcut.core.journal.Journal``,
append-only chaîné par hash) via duck-typing : ``append_event`` +
``records``. Le hash prouve l'identité du contenu, pas le consentement :
c'est l'événement d'approbation au journal qui porte le consentement.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Protocol, Sequence

from .presets import get_preset

PLAN_SCHEMA = "yourcut.publish/v1"
PLAN_TTL_SECONDS = 3600  # aperçu → publication : 1 h max, puis re-aperçu
_VISIBILITIES = ("private", "unlisted", "public")

__all__ = [
    "PLAN_SCHEMA", "PLAN_TTL_SECONDS", "PublishError", "PublishRequest",
    "PublishPlan", "publish_preview", "approve", "publish",
    "file_sha256", "compute_plan_hash",
]


class PublishError(Exception):
    """Refus typé ; ``code`` est le contrat stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class JournalLike(Protocol):
    def append_event(self, payload: Mapping) -> dict: ...
    def records(self) -> list[dict]: ...


@dataclass(frozen=True)
class PublishRequest:
    platform: str
    account: str
    title: str
    description: str = ""
    hashtags: tuple[str, ...] = ()
    visibility: str = "private"
    preset_id: str = "yourcut-youtube-1080p"
    project_revision: str = ""

    def __post_init__(self) -> None:
        for name in ("platform", "account", "title"):
            if not str(getattr(self, name)).strip():
                raise PublishError("invalid_request", f"{name} requis")
        if self.visibility not in _VISIBILITIES:
            raise PublishError(
                "invalid_request",
                f"visibility doit être {_VISIBILITIES}, reçu "
                f"{self.visibility!r}")
        try:
            get_preset(self.preset_id)
        except ValueError as exc:
            raise PublishError("invalid_request", str(exc)) from None
        object.__setattr__(self, "hashtags", tuple(
            str(h).lstrip("#") for h in self.hashtags))


@dataclass(frozen=True)
class PublishPlan:
    request: PublishRequest
    file_path: str
    file_sha256: str
    file_size: int
    plan_hash: str
    created_at: str  # ISO 8601 UTC

    def to_dict(self) -> dict:
        return {"schema": PLAN_SCHEMA, "request": asdict(self.request),
                "file_path": self.file_path,
                "file_sha256": self.file_sha256,
                "file_size": self.file_size,
                "plan_hash": self.plan_hash, "created_at": self.created_at}


def _now(now: Optional[datetime]) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def file_sha256(path: str | Path) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return "sha256:" + digest.hexdigest(), size


def _canonical(value: Any) -> bytes:
    def norm(node: Any) -> Any:
        if isinstance(node, str):
            return unicodedata.normalize("NFC", node)
        if isinstance(node, Mapping):
            return {unicodedata.normalize("NFC", str(k)): norm(v)
                    for k, v in node.items()}
        if isinstance(node, (list, tuple)):
            return [norm(v) for v in node]
        if node is None or isinstance(node, (bool, int)):
            return node
        raise PublishError("invalid_request",
                           f"type non canonique dans le plan: {type(node)}")
    return json.dumps(norm(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def compute_plan_hash(request: PublishRequest, file_hash: str,
                      file_size: int) -> str:
    """Hash du contenu exact approuvable : métadonnées + octets du fichier
    (via leur SHA-256) + preset + révision. Le chemin n'y est pas : seul
    le contenu compte."""
    body = {"schema": PLAN_SCHEMA, "request": asdict(request),
            "file_sha256": file_hash, "file_size": file_size}
    return "sha256:" + hashlib.sha256(_canonical(body)).hexdigest()


def _events(journal: JournalLike, kind: str, plan_hash: str) -> list[dict]:
    found = []
    for rec in journal.records():
        payload = rec.get("payload") or {}
        if (rec.get("type") == "event"
                and payload.get("kind") == kind
                and payload.get("plan_hash") == plan_hash):
            found.append(payload)
    return found


def publish_preview(file_path: str | Path, request: PublishRequest,
                    journal: JournalLike,
                    now: Optional[datetime] = None) -> PublishPlan:
    """Étape 1 : figer le contenu exact et journaliser l'aperçu.
    Ne publie rien, ne contacte aucune plateforme."""
    path = Path(file_path)
    if not path.is_file():
        raise PublishError("file_not_found", f"fichier introuvable: {path}")
    file_hash, size = file_sha256(path)
    if size == 0:
        raise PublishError("invalid_request", "fichier vide, rien à publier")
    plan = PublishPlan(
        request=request, file_path=str(path), file_sha256=file_hash,
        file_size=size,
        plan_hash=compute_plan_hash(request, file_hash, size),
        created_at=_now(now).isoformat())
    journal.append_event({
        "kind": "publish.preview", "plan_hash": plan.plan_hash,
        "file_sha256": file_hash, "file_size": size,
        "platform": request.platform, "account": request.account,
        "title": request.title, "visibility": request.visibility,
        "preset_id": request.preset_id,
        "project_revision": request.project_revision,
        "created_at": plan.created_at})
    return plan


def approve(plan: PublishPlan, approver: str, journal: JournalLike,
            now: Optional[datetime] = None) -> dict:
    """Étape 2 : approbation humaine explicite sur le hash exact.
    À n'appeler que sur le geste de l'utilisateur, jamais en automatique."""
    if not str(approver).strip():
        raise PublishError("invalid_request", "approver requis (qui approuve)")
    if not _events(journal, "publish.preview", plan.plan_hash):
        raise PublishError(
            "unknown_plan",
            "aucun aperçu journalisé pour ce hash : refaire publish_preview")
    payload = {"kind": "publish.approved", "plan_hash": plan.plan_hash,
               "approver": str(approver),
               "approved_at": _now(now).isoformat()}
    journal.append_event(payload)
    return payload


def publish(plan: PublishPlan, approved_hash: str, journal: JournalLike,
            publisher: Optional[Callable[[dict], Mapping]] = None,
            now: Optional[datetime] = None) -> dict:
    """Étape 3 : publier **seulement** si tout revérifie.

    ``publisher`` est le connecteur officiel de la plateforme, injecté ;
    sans lui, refus (aucune publication réelle par défaut). Il reçoit le
    payload exact approuvé et doit retourner ``{url|id, ...}``.
    """
    moment = _now(now)
    if publisher is None:
        raise PublishError(
            "no_publisher",
            "aucun connecteur de publication branché : rien n'est publié")
    if not hmac.compare_digest(str(approved_hash), plan.plan_hash):
        raise PublishError(
            "hash_mismatch",
            "le hash approuvé ne correspond pas au plan : refus")
    created = datetime.fromisoformat(plan.created_at)
    if moment - created > timedelta(seconds=PLAN_TTL_SECONDS):
        raise PublishError(
            "plan_expired",
            "aperçu expiré (> 1 h) : refaire publish_preview + approbation")
    if not _events(journal, "publish.approved", plan.plan_hash):
        raise PublishError(
            "not_approved",
            "aucune approbation journalisée pour ce hash : refus")
    if _events(journal, "publish.done", plan.plan_hash):
        raise PublishError(
            "already_published",
            "ce plan exact a déjà été publié : usage unique, refus")
    started = _events(journal, "publish.started", plan.plan_hash)
    failed = _events(journal, "publish.failed", plan.plan_hash)
    if len(started) > len(failed):
        raise PublishError(
            "outcome_unknown",
            "une publication précédente a un résultat inconnu : vérifier "
            "la plateforme avant tout nouvel envoi (anti-doublon)")
    # Fichier inchangé octet pour octet depuis l'aperçu approuvé.
    path = Path(plan.file_path)
    if not path.is_file():
        raise PublishError("file_not_found",
                           "le fichier approuvé a disparu : refus")
    file_hash, size = file_sha256(path)
    if (not hmac.compare_digest(file_hash, plan.file_sha256)
            or size != plan.file_size
            or not hmac.compare_digest(
                compute_plan_hash(plan.request, file_hash, size),
                plan.plan_hash)):
        raise PublishError(
            "file_changed",
            "le fichier a changé depuis l'approbation : nouvel aperçu "
            "et nouvelle approbation requis")
    journal.append_event({
        "kind": "publish.started", "plan_hash": plan.plan_hash,
        "platform": plan.request.platform, "account": plan.request.account,
        "started_at": moment.isoformat()})
    payload = {"file_path": plan.file_path,
               "file_sha256": plan.file_sha256,
               "plan_hash": plan.plan_hash, **asdict(plan.request)}
    try:
        result = dict(publisher(payload))
    except Exception as exc:  # journaliser l'échec, jamais le masquer
        journal.append_event({
            "kind": "publish.failed", "plan_hash": plan.plan_hash,
            "error": f"{type(exc).__name__}: {exc}",
            "failed_at": _now(now).isoformat()})
        raise PublishError(
            "publisher_failed",
            f"le connecteur a échoué, rien n'est marqué publié: {exc}"
        ) from exc
    if not (result.get("url") or result.get("id")):
        journal.append_event({
            "kind": "publish.failed", "plan_hash": plan.plan_hash,
            "error": "réponse connecteur sans url ni id",
            "failed_at": _now(now).isoformat()})
        raise PublishError(
            "publisher_failed",
            "réponse du connecteur sans url/id : non marqué publié")
    journal.append_event({
        "kind": "publish.done", "plan_hash": plan.plan_hash,
        "platform": plan.request.platform, "account": plan.request.account,
        "url": result.get("url"), "remote_id": result.get("id"),
        "published_at": _now(now).isoformat()})
    return result
