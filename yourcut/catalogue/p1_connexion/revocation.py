"""Révocation serveur — contrat pur (P1, docs/connexion-quantum.md §7).

Modèle : la déconnexion efface le coffre local **immédiatement** et
met la révocation serveur en file ; tant que le serveur n'a pas
accusé réception (``acknowledged``), l'état honnête est
« révocation en attente », jamais « déconnecté confirmé ». L'accès
local est nié dès la demande (fail-closed), y compris hors-ligne.

Ce module ne contient aucun jeton : seulement des références
(``device_id``, ``token_family_id``) et une clé d'idempotence
(``revocation_id``). Le transport (``POST /revoke``) et le coffre OS
relèvent de la couche qui branchera ce contrat.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Optional

from .commun import (
    CONTRACT_VERSION,
    check_id,
    check_now,
    fail,
    iso,
    parse_iso,
    strict_keys,
)

__all__ = [
    "MAX_RETRY_DELAY_SECONDS",
    "RevocationAck",
    "RevocationReason",
    "RevocationRequest",
    "RevocationScope",
    "RevocationState",
    "RevocationStatus",
    "apply_ack",
    "apply_send_failure",
    "create_revocation",
    "local_access_allowed",
    "next_retry_delay_seconds",
    "revocation_from_dict",
    "revocation_to_dict",
    "token_epoch_valid",
    "ui_state",
]

MAX_RETRY_DELAY_SECONDS = 3600   # plafond du backoff : 1 h
_BASE_RETRY_DELAY_SECONDS = 30
# Au-delà, l'état demande l'attention de l'utilisateur — mais la
# révocation reste en file, elle n'est jamais abandonnée en silence.
ATTENTION_AFTER_ATTEMPTS = 8


class RevocationScope(str, Enum):
    TOKEN_FAMILY = "token_family"   # une famille (refresh + descendants)
    DEVICE = "device"               # toutes les familles de l'appareil
    ALL_DEVICES = "all_devices"     # tout le compte (vol, reset…)


class RevocationReason(str, Enum):
    USER_SIGN_OUT = "user_sign_out"
    USER_REVOKED_DEVICE = "user_revoked_device"
    DEVICE_LOST = "device_lost"
    CONSENT_WITHDRAWN = "consent_withdrawn"
    PASSWORD_CHANGED = "password_changed"
    TWO_FACTOR_RESET = "two_factor_reset"
    REFRESH_REUSE_DETECTED = "refresh_reuse_detected"
    SECURITY = "security"


class RevocationStatus(str, Enum):
    PENDING = "pending"               # en file, pas encore accusée
    ACKNOWLEDGED = "acknowledged"     # serveur a confirmé (terminal)
    NEEDS_ATTENTION = "needs_attention"  # toujours en file, échecs répétés


# Raisons qui imposent la révocation de tout le compte (§7 : changement
# de mot de passe, reset 2FA, réutilisation de refresh = vol présumé).
_ALL_DEVICES_REASONS = frozenset({
    RevocationReason.PASSWORD_CHANGED,
    RevocationReason.TWO_FACTOR_RESET,
    RevocationReason.REFRESH_REUSE_DETECTED,
})

_REQUESTED_BY = ("device", "account_page", "security_system")


@dataclass(frozen=True)
class RevocationRequest:
    """Demande de révocation, clé d'idempotence = ``revocation_id``."""

    revocation_id: str
    account_id: str
    device_id: Optional[str]        # None seulement si scope=all_devices
    token_family_id: Optional[str]  # requis seulement si scope=token_family
    scope: RevocationScope
    reason: RevocationReason
    requested_by: str
    requested_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "revocation_id",
                           check_id(self.revocation_id, "revocation_id"))
        object.__setattr__(self, "account_id",
                           check_id(self.account_id, "account_id"))
        if not isinstance(self.scope, RevocationScope):
            raise fail("invalid_scope", "Portée de révocation inconnue.")
        if not isinstance(self.reason, RevocationReason):
            raise fail("invalid_reason", "Motif de révocation inconnu.")
        if self.requested_by not in _REQUESTED_BY:
            raise fail("invalid_requested_by", "Origine de la demande inconnue.")
        if self.scope is RevocationScope.ALL_DEVICES:
            if self.device_id is not None or self.token_family_id is not None:
                raise fail("invalid_scope",
                           "all_devices ne cible ni appareil ni famille.")
        elif self.scope is RevocationScope.DEVICE:
            object.__setattr__(self, "device_id",
                               check_id(self.device_id, "device_id"))
            if self.token_family_id is not None:
                raise fail("invalid_scope",
                           "device ne cible pas une famille précise.")
        else:
            object.__setattr__(self, "device_id",
                               check_id(self.device_id, "device_id"))
            object.__setattr__(self, "token_family_id",
                               check_id(self.token_family_id, "token_family_id"))
        if self.reason in _ALL_DEVICES_REASONS \
                and self.scope is not RevocationScope.ALL_DEVICES:
            raise fail("scope_too_narrow",
                       "Ce motif impose la révocation de tous les appareils.")
        object.__setattr__(self, "requested_at",
                           check_now(self.requested_at, "requested_at"))


@dataclass(frozen=True)
class RevocationAck:
    """Accusé serveur. ``revocation_epoch`` : compteur monotone du
    compte ; tout jeton émis à une époque < celle-ci est mort."""

    revocation_id: str
    account_id: str
    device_id: Optional[str]
    token_family_id: Optional[str]
    scope: RevocationScope
    revoked_at: datetime
    revocation_epoch: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "revocation_id",
                           check_id(self.revocation_id, "revocation_id"))
        object.__setattr__(self, "account_id",
                           check_id(self.account_id, "account_id"))
        if self.device_id is not None:
            object.__setattr__(self, "device_id",
                               check_id(self.device_id, "device_id"))
        if self.token_family_id is not None:
            object.__setattr__(self, "token_family_id",
                               check_id(self.token_family_id, "token_family_id"))
        if not isinstance(self.scope, RevocationScope):
            raise fail("invalid_scope", "Portée de révocation inconnue.")
        if isinstance(self.revocation_epoch, bool) \
                or not isinstance(self.revocation_epoch, int) \
                or self.revocation_epoch < 1:
            raise fail("invalid_epoch", "Époque de révocation invalide.")
        object.__setattr__(self, "revoked_at",
                           check_now(self.revoked_at, "revoked_at"))


@dataclass(frozen=True)
class RevocationState:
    """État local d'une révocation en file (persistable, sans secret)."""

    request: RevocationRequest
    status: RevocationStatus = RevocationStatus.PENDING
    attempts: int = 0
    next_retry_at: Optional[datetime] = None
    ack: Optional[RevocationAck] = None
    last_error_code: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, RevocationRequest):
            raise fail("invalid_request", "Demande de révocation invalide.")
        if not isinstance(self.status, RevocationStatus):
            raise fail("invalid_status", "Statut de révocation inconnu.")
        if isinstance(self.attempts, bool) \
                or not isinstance(self.attempts, int) or self.attempts < 0:
            raise fail("invalid_attempts", "Compteur de tentatives invalide.")
        if self.next_retry_at is not None:
            object.__setattr__(self, "next_retry_at",
                               check_now(self.next_retry_at, "next_retry_at"))
        if self.status is RevocationStatus.ACKNOWLEDGED and self.ack is None:
            raise fail("invalid_status",
                       "acknowledged sans accusé serveur : refusé.")
        if self.status is not RevocationStatus.ACKNOWLEDGED \
                and self.ack is not None:
            raise fail("invalid_status",
                       "Accusé présent sans statut acknowledged : refusé.")


def create_revocation(**kwargs: Any) -> RevocationState:
    """Crée l'état initial : pending, accès local déjà nié."""
    return RevocationState(request=RevocationRequest(**kwargs))


def local_access_allowed(state: RevocationState) -> bool:
    """Fail-closed : dès la demande, l'appareil ne doit plus agir.

    Toujours ``False`` pour tout état de révocation existant — la
    fonction existe pour que l'appelant n'ait pas à réinterpréter le
    statut (``pending`` n'est pas « encore connecté »).
    """
    if not isinstance(state, RevocationState):
        raise fail("invalid_state", "État de révocation invalide.")
    return False


def ui_state(state: RevocationState) -> str:
    """Libellé honnête pour l'interface, jamais en avance sur le serveur."""
    return {
        RevocationStatus.PENDING: "revocation_en_attente",
        RevocationStatus.NEEDS_ATTENTION: "revocation_a_verifier",
        RevocationStatus.ACKNOWLEDGED: "deconnecte_confirme",
    }[state.status]


def next_retry_delay_seconds(attempts: int) -> int:
    """Backoff exponentiel borné, déterministe (jitter = couche transport)."""
    if isinstance(attempts, bool) or not isinstance(attempts, int) \
            or attempts < 0:
        raise fail("invalid_attempts", "Compteur de tentatives invalide.")
    return min(MAX_RETRY_DELAY_SECONDS,
               _BASE_RETRY_DELAY_SECONDS * (2 ** min(attempts, 10)))


def apply_send_failure(state: RevocationState, *, now: datetime,
                       error_code: str) -> RevocationState:
    """Échec d'envoi (réseau, 5xx) : on reste en file, on réessaiera.

    ``error_code`` est un code stable de la couche transport, jamais
    le message serveur brut (pas de fuite, pas d'affichage tel quel).
    """
    moment = check_now(now)
    if state.status is RevocationStatus.ACKNOWLEDGED:
        return state  # terminal : un échec tardif ne ressuscite rien
    if not isinstance(error_code, str) or not error_code \
            or len(error_code) > 64 \
            or not all(c.isalnum() or c in "_-" for c in error_code):
        raise fail("invalid_error_code", "Code d'erreur invalide.")
    attempts = state.attempts + 1
    status = (RevocationStatus.NEEDS_ATTENTION
              if attempts >= ATTENTION_AFTER_ATTEMPTS
              else RevocationStatus.PENDING)
    return replace(
        state, status=status, attempts=attempts,
        next_retry_at=moment + timedelta(
            seconds=next_retry_delay_seconds(attempts)),
        last_error_code=error_code)


def apply_ack(state: RevocationState, ack: RevocationAck) -> RevocationState:
    """Applique l'accusé serveur ; tout écart avec la demande = refus.

    Idempotent : rejouer le même accusé rend le même état. Un accusé
    différent pour une révocation déjà confirmée est un conflit
    (possible réponse d'un autre compte/appareil : ne pas écraser).
    """
    if not isinstance(ack, RevocationAck):
        raise fail("invalid_ack", "Accusé serveur invalide.")
    req = state.request
    if (ack.revocation_id, ack.account_id, ack.device_id,
            ack.token_family_id, ack.scope) != (
            req.revocation_id, req.account_id, req.device_id,
            req.token_family_id, req.scope):
        raise fail("ack_mismatch",
                   "L'accusé ne correspond pas à la demande de révocation.")
    if ack.revoked_at < req.requested_at:
        raise fail("ack_before_request",
                   "Accusé antérieur à la demande : refusé.")
    if state.status is RevocationStatus.ACKNOWLEDGED:
        if state.ack == ack:
            return state
        raise fail("ack_conflict",
                   "Révocation déjà confirmée par un autre accusé.")
    return replace(state, status=RevocationStatus.ACKNOWLEDGED,
                   ack=ack, next_retry_at=None, last_error_code=None)


def token_epoch_valid(*, issued_epoch: int, revocation_epoch: int) -> bool:
    """Un jeton émis avant l'époque de révocation est mort, point.

    Comparaison d'entiers seulement : le serveur reste l'autorité,
    ce prédicat sert au client/relais pour ne pas rejouer un jeton
    qu'il sait révoqué.
    """
    for value in (issued_epoch, revocation_epoch):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise fail("invalid_epoch", "Époque invalide.")
    return issued_epoch >= revocation_epoch


# --- Sérialisation stricte (file persistée, aucun secret) ---------------

_REQUEST_KEYS = frozenset({
    "v", "revocation_id", "account_id", "device_id", "token_family_id",
    "scope", "reason", "requested_by", "requested_at",
})
_STATE_KEYS = frozenset({
    "v", "request", "status", "attempts", "next_retry_at",
    "last_error_code", "ack",
})
_ACK_KEYS = frozenset({
    "revocation_id", "account_id", "device_id", "token_family_id",
    "scope", "revoked_at", "revocation_epoch",
})


def _request_to_dict(req: RevocationRequest) -> dict:
    return {
        "v": CONTRACT_VERSION,
        "revocation_id": req.revocation_id,
        "account_id": req.account_id,
        "device_id": req.device_id,
        "token_family_id": req.token_family_id,
        "scope": req.scope.value,
        "reason": req.reason.value,
        "requested_by": req.requested_by,
        "requested_at": iso(req.requested_at),
    }


def _ack_to_dict(ack: RevocationAck) -> dict:
    return {
        "revocation_id": ack.revocation_id,
        "account_id": ack.account_id,
        "device_id": ack.device_id,
        "token_family_id": ack.token_family_id,
        "scope": ack.scope.value,
        "revoked_at": iso(ack.revoked_at),
        "revocation_epoch": ack.revocation_epoch,
    }


def revocation_to_dict(state: RevocationState) -> dict:
    return {
        "v": CONTRACT_VERSION,
        "request": _request_to_dict(state.request),
        "status": state.status.value,
        "attempts": state.attempts,
        "next_retry_at": iso(state.next_retry_at) if state.next_retry_at else None,
        "last_error_code": state.last_error_code,
        "ack": _ack_to_dict(state.ack) if state.ack else None,
    }


def _enum(enum_cls, value: Any, field: str):
    try:
        return enum_cls(value)
    except ValueError:
        raise fail("invalid_payload", "%s inconnu : %r." % (field, value))


def revocation_from_dict(payload: Any) -> RevocationState:
    data = strict_keys(payload, _STATE_KEYS, "État de révocation")
    if data["v"] != CONTRACT_VERSION:
        raise fail("unsupported_version", "Version de contrat non supportée.")
    raw_req = strict_keys(data["request"], _REQUEST_KEYS, "Demande")
    if raw_req["v"] != CONTRACT_VERSION:
        raise fail("unsupported_version", "Version de contrat non supportée.")
    request = RevocationRequest(
        revocation_id=raw_req["revocation_id"],
        account_id=raw_req["account_id"],
        device_id=raw_req["device_id"],
        token_family_id=raw_req["token_family_id"],
        scope=_enum(RevocationScope, raw_req["scope"], "scope"),
        reason=_enum(RevocationReason, raw_req["reason"], "reason"),
        requested_by=raw_req["requested_by"],
        requested_at=parse_iso(raw_req["requested_at"], "requested_at"),
    )
    ack = None
    if data["ack"] is not None:
        raw_ack = strict_keys(data["ack"], _ACK_KEYS, "Accusé")
        ack = RevocationAck(
            revocation_id=raw_ack["revocation_id"],
            account_id=raw_ack["account_id"],
            device_id=raw_ack["device_id"],
            token_family_id=raw_ack["token_family_id"],
            scope=_enum(RevocationScope, raw_ack["scope"], "scope"),
            revoked_at=parse_iso(raw_ack["revoked_at"], "revoked_at"),
            revocation_epoch=raw_ack["revocation_epoch"],
        )
    state = RevocationState(
        request=request,
        status=_enum(RevocationStatus, data["status"], "status"),
        attempts=data["attempts"],
        next_retry_at=(parse_iso(data["next_retry_at"], "next_retry_at")
                       if data["next_retry_at"] is not None else None),
        ack=ack,
        last_error_code=data["last_error_code"],
    )
    # Un état restauré « acknowledged » doit porter un accusé cohérent :
    # on le revérifie comme s'il venait d'arriver.
    if ack is not None:
        pending = replace(state, status=RevocationStatus.PENDING, ack=None)
        apply_ack(pending, ack)
    return state
