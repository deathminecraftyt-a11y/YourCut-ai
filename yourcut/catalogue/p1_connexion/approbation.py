"""Pont d'approbation appareil — contrat pur (P1).

Le pont achemine une demande d'approbation vers l'appareil appairé
de l'utilisateur et rapporte sa décision. Règles centrales
(docs/connexion-quantum.md §6 : « scope ≠ approbation ») :

- une écriture n'est approuvée que pour le **plan exact** présenté :
  la décision ré-écho le ``plan_hash`` et il doit correspondre au
  caractère près (comparaison à temps constant) ;
- seul l'appareil destinataire peut décider, une seule fois ;
- expiration courte, et **timeout = refus** : jamais d'auto-approbation,
  « livré » / « vu » ne valent pas « approuvé » ;
- séquence monotone par appareil : un message rejoué ou réordonné
  (``seq`` déjà vu) est refusé par le pont.

Aucun secret ici : le ``plan_hash`` est l'empreinte du plan, pas le
plan ; la preuve cryptographique de l'appareil (signature) relève
de la couche transport qui branchera ce contrat.
"""
from __future__ import annotations

import hmac
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Optional

from .commun import (
    CONTRACT_VERSION,
    check_id,
    check_label,
    check_now,
    check_scopes,
    fail,
    iso,
    parse_iso,
    strict_keys,
)

__all__ = [
    "MAX_APPROVAL_TTL_SECONDS",
    "ApprovalBridge",
    "ApprovalDecision",
    "ApprovalRequest",
    "ApprovalStatus",
    "DecisionKind",
    "approval_from_dict",
    "approval_status_at",
    "approval_to_dict",
    "create_approval_request",
    "decide",
    "is_approved_for",
]

MAX_APPROVAL_TTL_SECONDS = 300   # 5 min : une carte d'approbation vieillit vite
_PLAN_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

# Actions pouvant passer par le pont. Liste fermée : une action
# inconnue n'obtient pas de carte « générique » à faire approuver.
ACTION_KINDS = (
    "plan_apply",        # appliquer un plan de montage prévisualisé
    "render_start",      # lancer un rendu
    "export_publish",    # exporter / publier un fichier
    "scope_escalation",  # passer de read à write
    "device_pairing",    # appairer un nouvel appareil
)


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"     # timeout = refus, jamais approbation


class DecisionKind(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


@dataclass(frozen=True)
class ApprovalRequest:
    approval_id: str
    account_id: str
    approver_device_id: str     # seul cet appareil peut décider
    requester_id: str           # client IA / app à l'origine (référence)
    action_kind: str
    plan_hash: str              # sha256:<hex> du plan exact présenté
    summary_fr: str             # résumé affiché, borné, sans contrôle/bidi
    required_scopes: tuple
    seq: int                    # séquence monotone par appareil destinataire
    created_at: datetime
    expires_at: datetime
    status: ApprovalStatus = ApprovalStatus.PENDING
    decided_at: Optional[datetime] = None
    decided_by_device_id: Optional[str] = None

    def __post_init__(self) -> None:
        for field in ("approval_id", "account_id", "approver_device_id",
                      "requester_id"):
            object.__setattr__(self, field,
                               check_id(getattr(self, field), field))
        if self.action_kind not in ACTION_KINDS:
            raise fail("unknown_action",
                       "Action non approuvable via le pont : %r."
                       % (self.action_kind,))
        if not isinstance(self.plan_hash, str) \
                or not _PLAN_HASH_RE.match(self.plan_hash):
            raise fail("invalid_plan_hash",
                       "plan_hash attendu au format sha256:<64 hex>.")
        object.__setattr__(self, "summary_fr",
                           check_label(self.summary_fr, "summary_fr", 200))
        object.__setattr__(self, "required_scopes",
                           check_scopes(self.required_scopes))
        if "quantum:yourcut:write" not in self.required_scopes \
                and self.action_kind != "device_pairing":
            # Une écriture présentée comme lecture = consentement trompeur.
            raise fail("scope_understated",
                       "Cette action exige le scope write, annoncé tel quel.")
        if isinstance(self.seq, bool) or not isinstance(self.seq, int) \
                or self.seq < 1:
            raise fail("invalid_seq", "Séquence invalide.")
        created = check_now(self.created_at, "created_at")
        expires = check_now(self.expires_at, "expires_at")
        if not created < expires or (expires - created).total_seconds() \
                > MAX_APPROVAL_TTL_SECONDS:
            raise fail("invalid_ttl", "Fenêtre d'approbation invalide.")
        object.__setattr__(self, "created_at", created)
        object.__setattr__(self, "expires_at", expires)
        if not isinstance(self.status, ApprovalStatus):
            raise fail("invalid_status", "Statut d'approbation inconnu.")
        if self.status in (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED):
            if self.decided_at is None or self.decided_by_device_id is None:
                raise fail("invalid_status",
                           "Décision sans auteur ni horodatage : refusée.")
            object.__setattr__(self, "decided_at",
                               check_now(self.decided_at, "decided_at"))
            object.__setattr__(
                self, "decided_by_device_id",
                check_id(self.decided_by_device_id, "decided_by_device_id"))
            if self.decided_by_device_id != self.approver_device_id:
                raise fail("wrong_approver",
                           "Décidé par un autre appareil que le destinataire.")
            if not created <= self.decided_at < expires:
                raise fail("invalid_status",
                           "Décision hors de la fenêtre d'approbation.")
        elif self.decided_at is not None \
                or self.decided_by_device_id is not None:
            raise fail("invalid_status",
                       "Auteur de décision sur une demande non décidée.")


def create_approval_request(*, ttl_seconds: int = MAX_APPROVAL_TTL_SECONDS,
                            now: datetime, **kwargs: Any) -> ApprovalRequest:
    created = check_now(now)
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) \
            or not 1 <= ttl_seconds <= MAX_APPROVAL_TTL_SECONDS:
        raise fail("invalid_ttl",
                   "Durée d'approbation : 1-%d secondes."
                   % MAX_APPROVAL_TTL_SECONDS)
    return ApprovalRequest(created_at=created,
                           expires_at=created + timedelta(seconds=ttl_seconds),
                           **kwargs)


@dataclass(frozen=True)
class ApprovalDecision:
    """Décision rapportée par le pont, telle que reçue de l'appareil."""

    approval_id: str
    kind: DecisionKind
    decided_by_device_id: str
    plan_hash: str      # ré-écho obligatoire du plan présenté
    decided_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "approval_id",
                           check_id(self.approval_id, "approval_id"))
        object.__setattr__(self, "decided_by_device_id",
                           check_id(self.decided_by_device_id,
                                    "decided_by_device_id"))
        if not isinstance(self.kind, DecisionKind):
            raise fail("invalid_decision", "Décision inconnue.")
        if not isinstance(self.plan_hash, str) \
                or not _PLAN_HASH_RE.match(self.plan_hash):
            raise fail("invalid_plan_hash",
                       "plan_hash attendu au format sha256:<64 hex>.")
        object.__setattr__(self, "decided_at",
                           check_now(self.decided_at, "decided_at"))


def approval_status_at(request: ApprovalRequest,
                       now: datetime) -> ApprovalStatus:
    moment = check_now(now)
    if request.status is ApprovalStatus.PENDING \
            and moment >= request.expires_at:
        return ApprovalStatus.EXPIRED
    return request.status


def decide(request: ApprovalRequest,
           decision: ApprovalDecision) -> ApprovalRequest:
    """Applique une décision ; tout écart = refus, état inchangé.

    Rejouer la *même* décision est idempotent ; une seconde décision
    différente (approve après reject, ou l'inverse) est un conflit.
    """
    if not isinstance(decision, ApprovalDecision):
        raise fail("invalid_decision", "Décision invalide.")
    if decision.approval_id != request.approval_id:
        raise fail("decision_mismatch",
                   "Décision pour une autre demande d'approbation.")
    if decision.decided_by_device_id != request.approver_device_id:
        raise fail("wrong_approver",
                   "Seul l'appareil destinataire peut décider.")
    if not hmac.compare_digest(decision.plan_hash, request.plan_hash):
        raise fail("plan_hash_mismatch",
                   "Le plan décidé n'est pas le plan présenté.")
    effective = approval_status_at(request, decision.decided_at)
    if effective is ApprovalStatus.EXPIRED:
        raise fail("approval_expired",
                   "Demande expirée : timeout vaut refus.")
    if decision.decided_at < request.created_at:
        raise fail("decision_before_request",
                   "Décision antérieure à la demande : refusée.")
    wanted = (ApprovalStatus.APPROVED if decision.kind is DecisionKind.APPROVE
              else ApprovalStatus.REJECTED)
    if effective is not ApprovalStatus.PENDING:
        if effective is wanted \
                and request.decided_at == decision.decided_at:
            return request
        raise fail("already_decided",
                   "Demande déjà décidée : seconde décision refusée.")
    return replace(request, status=wanted,
                   decided_at=decision.decided_at,
                   decided_by_device_id=decision.decided_by_device_id)


def is_approved_for(request: ApprovalRequest, *, plan_hash: str,
                    now: datetime) -> bool:
    """Vrai seulement si approuvé, non expiré à la décision, plan exact.

    À appeler au moment d'exécuter, avec le hash du plan qu'on
    s'apprête réellement à appliquer — pas celui qu'on espérait.
    """
    if not isinstance(plan_hash, str) or not _PLAN_HASH_RE.match(plan_hash):
        raise fail("invalid_plan_hash",
                   "plan_hash attendu au format sha256:<64 hex>.")
    check_now(now)
    return request.status is ApprovalStatus.APPROVED \
        and hmac.compare_digest(plan_hash, request.plan_hash)


class ApprovalBridge:
    """État du pont : demandes en vol + dernière séquence par appareil.

    En mémoire seulement dans ce contrat ; la persistance et le
    transport (push, relais) sont hors périmètre. Une seule demande
    ``pending`` par appareil : pas d'empilement de cartes qui noie
    l'utilisateur jusqu'au clic réflexe.
    """

    def __init__(self) -> None:
        self._requests: dict[str, ApprovalRequest] = {}
        self._last_seq: dict[str, int] = {}

    def submit(self, request: ApprovalRequest,
               *, now: datetime) -> ApprovalRequest:
        moment = check_now(now)
        if moment < request.created_at:
            raise fail("request_from_future",
                       "Demande datée dans le futur : refusée.")
        if approval_status_at(request, moment) is not ApprovalStatus.PENDING:
            raise fail("not_pending", "Seule une demande en attente s'envoie.")
        if request.approval_id in self._requests:
            raise fail("approval_id_reused",
                       "approval_id déjà utilisé : %s." % request.approval_id)
        last = self._last_seq.get(request.approver_device_id, 0)
        if request.seq <= last:
            raise fail("seq_replayed",
                       "Séquence déjà vue pour cet appareil : rejeu refusé.")
        for other in self._requests.values():
            if other.approver_device_id == request.approver_device_id \
                    and approval_status_at(other, moment) \
                    is ApprovalStatus.PENDING:
                raise fail("approval_already_pending",
                           "Une approbation est déjà en attente sur cet "
                           "appareil.")
        self._requests[request.approval_id] = request
        self._last_seq[request.approver_device_id] = request.seq
        return request

    def decide(self, decision: ApprovalDecision) -> ApprovalRequest:
        request = self._requests.get(decision.approval_id)
        if request is None:
            raise fail("unknown_approval",
                       "Approbation inconnue : %r." % (decision.approval_id,))
        updated = decide(request, decision)
        self._requests[decision.approval_id] = updated
        return updated

    def get(self, approval_id: str, *, now: datetime) -> ApprovalRequest:
        request = self._requests.get(approval_id)
        if request is None:
            raise fail("unknown_approval",
                       "Approbation inconnue : %r." % (approval_id,))
        effective = approval_status_at(request, now)
        if effective is not request.status:
            request = replace(request, status=effective)
            self._requests[approval_id] = request
        return request


# --- Sérialisation stricte ------------------------------------------------

_KEYS = frozenset({
    "v", "approval_id", "account_id", "approver_device_id", "requester_id",
    "action_kind", "plan_hash", "summary_fr", "required_scopes", "seq",
    "created_at", "expires_at", "status", "decided_at",
    "decided_by_device_id",
})


def approval_to_dict(request: ApprovalRequest) -> dict:
    return {
        "v": CONTRACT_VERSION,
        "approval_id": request.approval_id,
        "account_id": request.account_id,
        "approver_device_id": request.approver_device_id,
        "requester_id": request.requester_id,
        "action_kind": request.action_kind,
        "plan_hash": request.plan_hash,
        "summary_fr": request.summary_fr,
        "required_scopes": list(request.required_scopes),
        "seq": request.seq,
        "created_at": iso(request.created_at),
        "expires_at": iso(request.expires_at),
        "status": request.status.value,
        "decided_at": iso(request.decided_at) if request.decided_at else None,
        "decided_by_device_id": request.decided_by_device_id,
    }


def approval_from_dict(payload: Any) -> ApprovalRequest:
    data = strict_keys(payload, _KEYS, "Demande d'approbation")
    if data["v"] != CONTRACT_VERSION:
        raise fail("unsupported_version", "Version de contrat non supportée.")
    try:
        status = ApprovalStatus(data["status"])
    except ValueError:
        raise fail("invalid_payload", "status inconnu : %r." % (data["status"],))
    return ApprovalRequest(
        approval_id=data["approval_id"],
        account_id=data["account_id"],
        approver_device_id=data["approver_device_id"],
        requester_id=data["requester_id"],
        action_kind=data["action_kind"],
        plan_hash=data["plan_hash"],
        summary_fr=data["summary_fr"],
        required_scopes=data["required_scopes"],
        seq=data["seq"],
        created_at=parse_iso(data["created_at"], "created_at"),
        expires_at=parse_iso(data["expires_at"], "expires_at"),
        status=status,
        decided_at=(parse_iso(data["decided_at"], "decided_at")
                    if data["decided_at"] is not None else None),
        decided_by_device_id=data["decided_by_device_id"],
    )
