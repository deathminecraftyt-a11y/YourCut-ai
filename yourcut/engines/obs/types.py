"""Contrat typé du client OBS (obs-websocket v5) — tâche 39, vague 4.

Sécurité (skill vibe-coding-security-audit, points 1, 4, 9, 10) :

- Le mot de passe OBS n'existe que dans une variable d'environnement lue
  au moment de l'identification ; il n'est ni stocké sur le client, ni
  journalisé, ni présent dans un message d'erreur ou un ``repr``.
- Enregistrement et direct exigent des approbations **séparées et non
  interchangeables** (:class:`RecordApproval` ≠ :class:`StreamApproval`),
  à usage unique et à expiration courte. Sans approbation explicite du
  bon type, la requête n'est même pas envoyée — en particulier, aucun
  direct (stream) ne peut démarrer sans :class:`StreamApproval`.
- Arrêter un enregistrement ou un direct ne demande aucune approbation :
  on peut toujours couper.
- Les erreurs portent un ``code`` typé stable et ne recopient jamais de
  valeur fournie par l'appelant ou le serveur au-delà d'un commentaire
  borné et nettoyé.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from enum import IntEnum, IntFlag

# ---------------------------------------------------------------- erreurs


class ObsError(RuntimeError):
    """Erreur OBS typée ; ``code`` est la seule partie stable du message."""

    code = "obs_error"

    def __init__(self, message: str = ""):
        super().__init__(message or self.code)


class ObsConnectionError(ObsError):
    code = "obs_connection"


class ObsProtocolError(ObsError):
    """Le serveur a violé le protocole obs-websocket v5 / RFC 6455."""

    code = "obs_protocol"


class ObsAuthError(ObsError):
    """Authentification impossible ou refusée (sans jamais citer le secret)."""

    code = "obs_auth"


class ObsApprovalRequired(ObsError):
    """Approbation absente, du mauvais type, expirée ou déjà consommée."""

    code = "obs_approval_required"


class ObsStateError(ObsError):
    """État incompatible avec l'action demandée (déjà en cours, etc.)."""

    code = "obs_state"


class ObsRequestError(ObsError):
    """OBS a répondu ``result=false`` à une requête."""

    code = "obs_request_failed"

    def __init__(self, status_code: int, comment: str = ""):
        self.status_code = status_code
        # Commentaire serveur : borné et sans caractères de contrôle, pour
        # ne pas recopier n'importe quoi dans les logs de l'appelant.
        clean = "".join(c for c in comment if c.isprintable())[:200]
        super().__init__(f"requête OBS refusée (code {status_code})"
                         + (f" : {clean}" if clean else ""))


# ---------------------------------------------------------------- protocole


class OpCode(IntEnum):
    """Codes d'opération obs-websocket v5."""

    HELLO = 0
    IDENTIFY = 1
    IDENTIFIED = 2
    REIDENTIFY = 3
    EVENT = 5
    REQUEST = 6
    REQUEST_RESPONSE = 7
    REQUEST_BATCH = 8
    REQUEST_BATCH_RESPONSE = 9


class EventSubscription(IntFlag):
    """Masque d'abonnement aux événements (Identify.eventSubscriptions)."""

    NONE = 0
    GENERAL = 1 << 0
    CONFIG = 1 << 1
    SCENES = 1 << 2
    INPUTS = 1 << 3
    TRANSITIONS = 1 << 4
    FILTERS = 1 << 5
    OUTPUTS = 1 << 6
    SCENE_ITEMS = 1 << 7
    MEDIA_INPUTS = 1 << 8
    VENDORS = 1 << 9
    UI = 1 << 10


#: Abonnement par défaut : le minimum utile à la capture.
DEFAULT_SUBSCRIPTIONS = (EventSubscription.GENERAL | EventSubscription.SCENES
                         | EventSubscription.OUTPUTS)


# ---------------------------------------------------------------- approbations

_GRANTED_BY = re.compile(r"^[^\x00-\x1f\x7f]{1,128}$")
_MAX_TTL_S = 600.0


class _Approval:
    """Approbation explicite, à usage unique, expirant vite.

    Ne pas instancier directement : passer par :func:`approve_record` ou
    :func:`approve_stream`, dont l'appel explicite *est* l'acte
    d'approbation (porté par l'humain ou l'UI qui l'invoque). Le type
    distingue l'action : une approbation d'enregistrement ne vaut jamais
    approbation de direct, et inversement.
    """

    __slots__ = ("granted_by", "_expires_at", "_used")
    action = "?"

    def __init__(self, granted_by: str, ttl_s: float = 120.0):
        if not isinstance(granted_by, str) or not _GRANTED_BY.match(granted_by.strip()):
            raise ValueError("granted_by invalide")
        if not isinstance(ttl_s, (int, float)) or isinstance(ttl_s, bool) \
                or not 0 < float(ttl_s) <= _MAX_TTL_S:
            raise ValueError("ttl_s hors bornes")
        self.granted_by = granted_by.strip()
        self._expires_at = time.monotonic() + float(ttl_s)
        self._used = False

    def __repr__(self) -> str:  # aucun secret ici, juste l'état
        state = "consommée" if self._used else (
            "expirée" if time.monotonic() >= self._expires_at else "valide")
        return f"<{type(self).__name__} {self.action} par {self.granted_by!r} : {state}>"

    def _check(self) -> None:
        if self._used:
            raise ObsApprovalRequired(
                f"approbation {self.action} déjà consommée : en émettre une nouvelle")
        if time.monotonic() >= self._expires_at:
            raise ObsApprovalRequired(
                f"approbation {self.action} expirée : en émettre une nouvelle")

    def _consume(self) -> None:
        self._check()
        self._used = True


class RecordApproval(_Approval):
    """Autorise UN démarrage (ou une reprise) d'enregistrement local."""

    action = "enregistrement"


class StreamApproval(_Approval):
    """Autorise UN démarrage de direct (diffusion publique)."""

    action = "direct"


def approve_record(granted_by: str, *, ttl_s: float = 120.0) -> RecordApproval:
    """Émet une approbation d'enregistrement explicite, à usage unique."""
    return RecordApproval(granted_by, ttl_s)


def approve_stream(granted_by: str, *, ttl_s: float = 120.0) -> StreamApproval:
    """Émet une approbation de direct explicite, à usage unique.

    C'est le seul moyen de démarrer un direct via ce client : sans cet
    appel explicite, ``start_stream`` refuse avant tout envoi réseau.
    """
    return StreamApproval(granted_by, ttl_s)


# ---------------------------------------------------------------- résultats


@dataclass(frozen=True)
class ObsVersion:
    obs_version: str
    obs_websocket_version: str
    rpc_version: int
    platform: str


@dataclass(frozen=True)
class RecordStatus:
    active: bool
    paused: bool
    timecode: str
    duration_ms: int
    bytes_written: int


@dataclass(frozen=True)
class StreamStatus:
    active: bool
    reconnecting: bool
    timecode: str
    duration_ms: int
    congestion: float
    bytes_sent: int
    skipped_frames: int
    total_frames: int


@dataclass(frozen=True)
class Scene:
    name: str
    index: int


@dataclass(frozen=True)
class SceneList:
    current_program_scene: str | None
    current_preview_scene: str | None
    scenes: tuple[Scene, ...]


@dataclass(frozen=True)
class ObsEvent:
    event_type: str
    event_intent: int
    data: dict
