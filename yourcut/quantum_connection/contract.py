"""Contrat local de connexion Quantum pour YourCut (préparation, hors MCP).

Ce module décrit, en local et sans aucun réseau, l'état de connexion
d'un appareil YourCut au compte Quantum unique :

- **état des services** : pour chaque service Quantum (hub, releases,
  chat, wiki, search, ecosystem, yourcut), l'accès effectif de
  l'appareil (non connecté / lecture / écriture / révoqué / expiré) ;
- **appairage d'appareil** : demande à durée de vie courte, confirmée
  par l'utilisateur en comparant l'empreinte de clé *publique* de
  l'appareil (``sha256:<hex>``) — jamais un mot de passe, jamais un
  code secret partagé ;
- **scopes et consentement** : réutilise ``yourcut.mcp.scopes`` comme
  source unique (Tout accepter / Tout refuser / Choisir, jamais au-delà
  du demandé, ``quantum:full`` jamais accordé en douce) ;
- **révocation** : terminale et idempotente ; un appareil révoqué ne
  redevient connecté que par un nouvel appairage complet.

Garanties et limites honnêtes :

- **aucun secret** : ce contrat n'a aucun champ mot de passe, jeton,
  clé privée ou cookie, et la désérialisation rejette récursivement
  tout champ de ce type ainsi que tout champ inconnu. Les identifiants
  et l'empreinte ont des formats stricts et bornés, donc pas de place
  pour y glisser un jeton ;
- **ce n'est pas une authentification** : comparer une empreinte
  publique prouve la continuité d'identité de l'appareil dans ce
  contrat local, pas la possession d'une clé privée. La preuve
  cryptographique et le transport relèvent de la couche qui branchera
  ce contrat — en toute dernière étape, dans le MCP Quantum unique
  (décision Nlox) : rien ici ne déploie ni n'appelle le MCP ;
- **scope ≠ approbation** : comme dans ``yourcut.mcp.scopes``, un scope
  accordé ici ne vaut jamais approbation d'une écriture YourCut ;
- horloge injectée partout (``now`` explicite, timezone obligatoire)
  pour des tests déterministes ; aucun état global, aucun fichier.
"""

from __future__ import annotations

import hmac
import re
import threading
import unicodedata
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Mapping, Optional

from yourcut.mcp.scopes import (
    CONSENT_LABELS_FR,
    SERVICES,
    ConsentChoice,
    ScopeError,
    expand_scopes,
    has_scope,
    resolve_consent,
    validate_scopes,
)

__all__ = [
    "CONTRACT_VERSION",
    "MAX_CONNECTION_TTL_SECONDS",
    "MAX_PAIRING_TTL_SECONDS",
    "PLATFORMS",
    "REVOCATION_REASONS",
    "ConnectionRegistry",
    "ConnectionStatus",
    "DeviceConnection",
    "PairingRequest",
    "PairingStatus",
    "QuantumConnectionError",
    "assert_no_secret_fields",
    "cancel_pairing",
    "confirm_pairing",
    "connection_from_dict",
    "connection_status_at",
    "connection_to_dict",
    "create_pairing_request",
    "has_granted_scope",
    "pairing_from_dict",
    "pairing_status_at",
    "pairing_to_dict",
    "reduce_scopes",
    "revoke_connection",
    "service_states",
]

CONTRACT_VERSION = 1
MAX_PAIRING_TTL_SECONDS = 900          # 15 min : appairage éphémère
MAX_CONNECTION_TTL_SECONDS = 366 * 24 * 3600
PLATFORMS = ("android", "ios", "windows", "macos", "linux", "web")
REVOCATION_REASONS = (
    "user_revoked", "device_lost", "consent_withdrawn", "replaced",
    "security",
)

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
_FINGERPRINT_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

# Noms de champs interdits partout dans ce contrat (comparés après
# normalisation : minuscules, sans ``-``/``_``/`` ``). Un payload qui en
# contient un, même imbriqué, est rejeté plutôt qu'ignoré : un secret
# ne doit ni transiter ni être stocké par cette couche.
_FORBIDDEN_KEYS = frozenset({
    "password", "passwd", "pwd", "passphrase", "secret", "token",
    "accesstoken", "refreshtoken", "idtoken", "apikey", "authorization",
    "privatekey", "credential", "credentials", "cookie", "sessioncookie",
    "otp", "pin", "pairingcode", "sharedsecret",
})


class QuantumConnectionError(ValueError):
    """Refus typé du contrat ; ``code`` stable, message sans secret."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


class PairingStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"      # consentement refusé / empreinte fausse
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ConnectionStatus(str, Enum):
    CONNECTED = "connected"
    REVOKED = "revoked"
    EXPIRED = "expired"


# --- Validation de base ---------------------------------------------------

def _fail(code: str, message: str) -> QuantumConnectionError:
    return QuantumConnectionError(code, message)


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or ".." in value:
        raise _fail("invalid_%s" % field,
                    "%s invalide (3-64 caractères [A-Za-z0-9._-], "
                    "sans « .. »)." % field)
    return value


def _check_label(value: Any) -> str:
    if not isinstance(value, str):
        raise _fail("invalid_device_label", "Libellé d'appareil invalide.")
    label = value.strip()
    if not 1 <= len(label) <= 64 or any(
            unicodedata.category(ch) in ("Cc", "Cf") for ch in label):
        raise _fail("invalid_device_label",
                    "Libellé d'appareil : 1-64 caractères, sans "
                    "caractère de contrôle ou de formatage.")
    return label


def _check_platform(value: Any) -> str:
    if value not in PLATFORMS:
        raise _fail("invalid_platform",
                    "Plateforme inconnue : %r (attendues : %s)."
                    % (value, ", ".join(PLATFORMS)))
    return value


def _check_fingerprint(value: Any) -> str:
    if not isinstance(value, str) or not _FINGERPRINT_RE.match(value):
        raise _fail("invalid_fingerprint",
                    "Empreinte de clé publique attendue au format "
                    "« sha256:<64 hex minuscules> ».")
    return value


def _check_now(value: Any, field: str = "now") -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None \
            or value.utcoffset() is None:
        raise _fail("invalid_timestamp",
                    "%s doit être un datetime avec timezone." % field)
    return value.astimezone(timezone.utc)


def _check_scopes(scopes: Iterable[Any], *, allow_empty: bool) -> tuple:
    if isinstance(scopes, Mapping):
        raise _fail("invalid_scope",
                    "Scopes attendus en liste, pas en objet.")
    try:
        validated = validate_scopes(scopes)
    except ScopeError as exc:
        raise _fail(exc.code, str(exc)) from None
    except TypeError:
        raise _fail("invalid_scope",
                    "Scopes attendus en liste de chaînes.") from None
    if not validated and not allow_empty:
        raise _fail("empty_scopes",
                    "Au moins un scope doit être demandé/accordé.")
    return tuple(sorted(validated))


def assert_no_secret_fields(payload: Any, _path: str = "$",
                            _depth: int = 0) -> None:
    """Rejette tout champ secret, récursivement, dans un payload.

    Ne détecte que les *noms* de champs : la vraie garantie est que ce
    contrat n'a aucun champ capable de porter un secret (formats
    stricts et bornés partout). Ceci attrape les payloads étrangers
    qui tenteraient d'en faire transiter un.
    """
    if _depth > 32:
        raise _fail("invalid_payload", "Payload trop profondément imbriqué.")
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            if isinstance(key, str):
                normalized = re.sub(r"[-_ ]", "", key.lower())
                if normalized in _FORBIDDEN_KEYS:
                    raise _fail(
                        "secret_field_forbidden",
                        "Champ interdit dans le contrat de connexion "
                        "Quantum (aucun secret/mot de passe) : %s.%s"
                        % (_path, key))
            assert_no_secret_fields(value, "%s.%s" % (_path, key), _depth + 1)
    elif isinstance(payload, (list, tuple)):
        for index, value in enumerate(payload):
            assert_no_secret_fields(value, "%s[%d]" % (_path, index),
                                    _depth + 1)


# --- Appairage --------------------------------------------------------------

@dataclass(frozen=True)
class PairingRequest:
    """Demande d'appairage en attente de confirmation utilisateur."""

    pairing_id: str
    device_id: str
    device_label: str
    platform: str
    public_key_fingerprint: str
    requested_scopes: tuple
    created_at: datetime
    expires_at: datetime
    status: PairingStatus = PairingStatus.PENDING

    def __post_init__(self) -> None:
        # Invariants vérifiés même en construction directe : pas de
        # demande « fabriquée » contournant create_pairing_request.
        object.__setattr__(self, "pairing_id",
                           _check_id(self.pairing_id, "pairing_id"))
        object.__setattr__(self, "device_id",
                           _check_id(self.device_id, "device_id"))
        object.__setattr__(self, "device_label",
                           _check_label(self.device_label))
        object.__setattr__(self, "platform",
                           _check_platform(self.platform))
        object.__setattr__(self, "public_key_fingerprint",
                           _check_fingerprint(self.public_key_fingerprint))
        object.__setattr__(self, "requested_scopes",
                           _check_scopes(self.requested_scopes,
                                         allow_empty=False))
        created = _check_now(self.created_at, "created_at")
        expires = _check_now(self.expires_at, "expires_at")
        if not created < expires or (expires - created).total_seconds() \
                > MAX_PAIRING_TTL_SECONDS:
            raise _fail("invalid_pairing_ttl",
                        "Fenêtre d'appairage invalide ou trop longue.")
        object.__setattr__(self, "created_at", created)
        object.__setattr__(self, "expires_at", expires)
        if not isinstance(self.status, PairingStatus):
            raise _fail("invalid_status",
                        "Statut d'appairage inconnu : %r." % (self.status,))


def create_pairing_request(*, pairing_id: str, device_id: str,
                           device_label: str, platform: str,
                           public_key_fingerprint: str,
                           requested_scopes: Iterable[Any],
                           now: datetime,
                           ttl_seconds: int = 600) -> PairingRequest:
    """Crée une demande d'appairage éphémère (≤ 15 min).

    ``requested_scopes`` non vide et validé par ``yourcut.mcp.scopes`` :
    un service inconnu ou un joker est refusé dès la demande.
    """
    created = _check_now(now)
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) \
            or not 1 <= ttl_seconds <= MAX_PAIRING_TTL_SECONDS:
        raise _fail("invalid_pairing_ttl",
                    "Durée d'appairage : 1-%d secondes."
                    % MAX_PAIRING_TTL_SECONDS)
    return PairingRequest(
        pairing_id=_check_id(pairing_id, "pairing_id"),
        device_id=_check_id(device_id, "device_id"),
        device_label=_check_label(device_label),
        platform=_check_platform(platform),
        public_key_fingerprint=_check_fingerprint(public_key_fingerprint),
        requested_scopes=_check_scopes(requested_scopes, allow_empty=False),
        created_at=created,
        expires_at=created + timedelta(seconds=ttl_seconds),
    )


def pairing_status_at(request: PairingRequest,
                      now: datetime) -> PairingStatus:
    """Statut effectif : un ``pending`` dépassé vaut ``expired``."""
    moment = _check_now(now)
    if request.status is PairingStatus.PENDING \
            and moment >= request.expires_at:
        return PairingStatus.EXPIRED
    return request.status


def cancel_pairing(request: PairingRequest,
                   now: datetime) -> PairingRequest:
    """Annule une demande en attente ; idempotent sur les terminaux."""
    if pairing_status_at(request, now) is not PairingStatus.PENDING:
        return replace(request, status=pairing_status_at(request, now))
    return replace(request, status=PairingStatus.CANCELLED)


# --- Connexion d'appareil ---------------------------------------------------

@dataclass(frozen=True)
class DeviceConnection:
    """Appareil appairé et scopes consentis (aucun secret stocké)."""

    connection_id: str
    device_id: str
    device_label: str
    platform: str
    public_key_fingerprint: str
    granted_scopes: tuple
    paired_at: datetime
    expires_at: Optional[datetime] = None
    status: ConnectionStatus = ConnectionStatus.CONNECTED
    revoked_at: Optional[datetime] = None
    revocation_reason: Optional[str] = None

    def __post_init__(self) -> None:
        # Invariants vérifiés même en construction directe : une
        # connexion « fabriquée » (scopes élargis, révocation
        # incohérente) ne peut pas exister dans ce contrat.
        object.__setattr__(self, "connection_id",
                           _check_id(self.connection_id, "connection_id"))
        object.__setattr__(self, "device_id",
                           _check_id(self.device_id, "device_id"))
        object.__setattr__(self, "device_label",
                           _check_label(self.device_label))
        object.__setattr__(self, "platform",
                           _check_platform(self.platform))
        object.__setattr__(self, "public_key_fingerprint",
                           _check_fingerprint(self.public_key_fingerprint))
        object.__setattr__(self, "granted_scopes",
                           _check_scopes(self.granted_scopes,
                                         allow_empty=False))
        paired = _check_now(self.paired_at, "paired_at")
        object.__setattr__(self, "paired_at", paired)
        if self.expires_at is not None:
            expires = _check_now(self.expires_at, "expires_at")
            if not paired < expires or (expires - paired).total_seconds() \
                    > MAX_CONNECTION_TTL_SECONDS:
                raise _fail("invalid_connection_ttl",
                            "Fenêtre de connexion invalide ou trop "
                            "longue.")
            object.__setattr__(self, "expires_at", expires)
        if not isinstance(self.status, ConnectionStatus) \
                or self.status is ConnectionStatus.EXPIRED:
            raise _fail("invalid_status",
                        "Statut de connexion invalide : %r (« expired » "
                        "se dérive de l'horloge)." % (self.status,))
        revoked_at = (_check_now(self.revoked_at, "revoked_at")
                      if self.revoked_at is not None else None)
        object.__setattr__(self, "revoked_at", revoked_at)
        if self.status is ConnectionStatus.REVOKED:
            if revoked_at is None \
                    or self.revocation_reason not in REVOCATION_REASONS \
                    or revoked_at < paired:
                raise _fail("inconsistent_revocation",
                            "Connexion révoquée sans date/motif "
                            "cohérents.")
        elif revoked_at is not None or self.revocation_reason is not None:
            raise _fail("inconsistent_revocation",
                        "Date/motif de révocation sur une connexion "
                        "active.")


def confirm_pairing(request: PairingRequest, *,
                    confirmed_fingerprint: str,
                    consent: ConsentChoice,
                    connection_id: str,
                    now: datetime,
                    connection_ttl_seconds: Optional[int] = None
                    ) -> DeviceConnection:
    """Confirme l'appairage après consentement explicite.

    Refus typés : demande non ``pending`` (déjà confirmée/annulée/
    expirée — pas de rejeu), empreinte confirmée différente de celle
    de la demande, consentement refusé ou vide (aucune connexion
    créée), consentement au-delà du demandé (garanti par
    ``resolve_consent``). Le scope accordé ne vaut pas approbation
    d'écriture (couche plan, hors de ce contrat).
    """
    moment = _check_now(now)
    status = pairing_status_at(request, moment)
    if status is not PairingStatus.PENDING:
        raise _fail("pairing_not_pending",
                    "Appairage %s : statut %s, confirmation impossible."
                    % (request.pairing_id, status.value))
    fingerprint = _check_fingerprint(confirmed_fingerprint)
    if not hmac.compare_digest(fingerprint,
                               request.public_key_fingerprint):
        raise _fail("fingerprint_mismatch",
                    "L'empreinte confirmée ne correspond pas à "
                    "l'appareil qui demande l'appairage.")
    if connection_ttl_seconds is not None and (
            isinstance(connection_ttl_seconds, bool)
            or not isinstance(connection_ttl_seconds, int)
            or not 1 <= connection_ttl_seconds
            <= MAX_CONNECTION_TTL_SECONDS):
        raise _fail("invalid_connection_ttl",
                    "Durée de connexion : 1-%d secondes ou None."
                    % MAX_CONNECTION_TTL_SECONDS)
    try:
        granted = resolve_consent(request.requested_scopes, consent)
    except ScopeError as exc:
        raise _fail(exc.code, str(exc)) from None
    except (TypeError, ValueError, AttributeError):
        raise _fail("invalid_consent",
                    "Consentement malformé.") from None
    if not granted:
        raise _fail("consent_refused",
                    "Consentement refusé ou vide : aucune connexion "
                    "créée, aucun scope accordé.")
    return DeviceConnection(
        connection_id=_check_id(connection_id, "connection_id"),
        device_id=request.device_id,
        device_label=request.device_label,
        platform=request.platform,
        public_key_fingerprint=request.public_key_fingerprint,
        granted_scopes=tuple(sorted(granted)),
        paired_at=moment,
        expires_at=(moment + timedelta(seconds=connection_ttl_seconds)
                    if connection_ttl_seconds is not None else None),
    )


def connection_status_at(connection: DeviceConnection,
                         now: datetime) -> ConnectionStatus:
    """Statut effectif : ``connected`` dépassé vaut ``expired``.

    ``revoked`` est terminal et prime sur l'expiration.
    """
    moment = _check_now(now)
    if connection.status is ConnectionStatus.CONNECTED \
            and connection.expires_at is not None \
            and moment >= connection.expires_at:
        return ConnectionStatus.EXPIRED
    return connection.status


def has_granted_scope(connection: DeviceConnection, required: str,
                      now: datetime) -> bool:
    """Vrai seulement si connecté (ni révoqué ni expiré) et couvert."""
    if connection_status_at(connection, now) \
            is not ConnectionStatus.CONNECTED:
        return False
    try:
        return has_scope(connection.granted_scopes, required)
    except ScopeError as exc:
        raise _fail(exc.code, str(exc)) from None


def revoke_connection(connection: DeviceConnection, *, now: datetime,
                      reason: str = "user_revoked") -> DeviceConnection:
    """Révoque définitivement ; idempotent si déjà révoqué.

    Les scopes accordés restent lisibles pour l'audit, mais
    ``has_granted_scope``/``service_states`` les traitent comme nuls.
    Reconnecter exige un nouvel appairage complet.
    """
    moment = _check_now(now)
    if reason not in REVOCATION_REASONS:
        raise _fail("invalid_revocation_reason",
                    "Motif de révocation inconnu : %r (attendus : %s)."
                    % (reason, ", ".join(REVOCATION_REASONS)))
    if connection.status is ConnectionStatus.REVOKED:
        return connection
    if moment < connection.paired_at:
        raise _fail("invalid_timestamp",
                    "Révocation antérieure à l'appairage.")
    return replace(connection, status=ConnectionStatus.REVOKED,
                   revoked_at=moment, revocation_reason=reason)


def reduce_scopes(connection: DeviceConnection,
                  new_scopes: Iterable[Any], *,
                  now: datetime) -> DeviceConnection:
    """Réduit les scopes consentis, sans jamais les élargir.

    Le nouvel ensemble doit être non vide (sinon : révoquer) et couvert
    par l'expansion des scopes actuels — passer de ``quantum:full`` à
    des scopes par service, ou de write à read, est une réduction ;
    l'inverse est refusé et exige un nouvel appairage/consentement.
    """
    moment = _check_now(now)
    if connection_status_at(connection, moment) \
            is not ConnectionStatus.CONNECTED:
        raise _fail("connection_not_active",
                    "Connexion %s : réduction impossible."
                    % connection_status_at(connection, moment).value)
    reduced = _check_scopes(new_scopes, allow_empty=False)
    if not set(reduced) <= set(expand_scopes(connection.granted_scopes)):
        raise _fail("scope_escalation",
                    "Réduction refusée : %s dépasse les scopes "
                    "consentis. Un nouvel appairage est requis pour "
                    "élargir l'accès." % (", ".join(reduced),))
    return replace(connection, granted_scopes=reduced)


# --- État des services --------------------------------------------------------

def service_states(connection: Optional[DeviceConnection],
                   now: datetime) -> list:
    """État par service Quantum pour l'écran « Connexion » local.

    Une entrée par service, dans l'ordre de ``SERVICES`` : ``state``
    vaut ``not_connected`` / ``read`` / ``write`` / ``revoked`` /
    ``expired``, avec les libellés FR du consentement. Un appareil
    révoqué/expiré affiche l'état terminal pour tous les services,
    jamais un accès résiduel.
    """
    moment = _check_now(now)
    status = (connection_status_at(connection, moment)
              if connection is not None else None)
    states = []
    for service in SERVICES:
        if connection is None:
            state = "not_connected"
        elif status is ConnectionStatus.REVOKED:
            state = "revoked"
        elif status is ConnectionStatus.EXPIRED:
            state = "expired"
        elif has_scope(connection.granted_scopes,
                       "quantum:%s:write" % service):
            state = "write"
        elif has_scope(connection.granted_scopes,
                       "quantum:%s:read" % service):
            state = "read"
        else:
            state = "not_connected"
        states.append({
            "service": service,
            "state": state,
            "label_read_fr": CONSENT_LABELS_FR[service]["read"],
            "label_write_fr": CONSENT_LABELS_FR[service]["write"],
        })
    return states


# --- Sérialisation stricte ----------------------------------------------------

def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace(
        "+00:00", "Z")


def _parse_iso(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise _fail("invalid_timestamp", "%s : chaîne ISO attendue."
                    % field)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise _fail("invalid_timestamp",
                    "%s : horodatage ISO invalide." % field) from None
    return _check_now(parsed, field)


def _strict_keys(payload: Any, expected: frozenset, what: str) -> Mapping:
    assert_no_secret_fields(payload)
    if not isinstance(payload, Mapping):
        raise _fail("invalid_payload", "%s : objet attendu." % what)
    keys = set(payload)
    if keys != set(expected):
        raise _fail("invalid_payload",
                    "%s : champs attendus %s, reçus %s (aucun champ "
                    "supplémentaire accepté)."
                    % (what, sorted(expected), sorted(map(str, keys))))
    version = payload.get("contract_version")
    if isinstance(version, bool) or version != CONTRACT_VERSION:
        raise _fail("unsupported_contract_version",
                    "Version de contrat non supportée : %r."
                    % (payload.get("contract_version"),))
    return payload


_PAIRING_KEYS = frozenset({
    "contract_version", "pairing_id", "device_id", "device_label",
    "platform", "public_key_fingerprint", "requested_scopes",
    "created_at", "expires_at", "status",
})
_CONNECTION_KEYS = frozenset({
    "contract_version", "connection_id", "device_id", "device_label",
    "platform", "public_key_fingerprint", "granted_scopes", "paired_at",
    "expires_at", "status", "revoked_at", "revocation_reason",
})


def pairing_to_dict(request: PairingRequest) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "pairing_id": request.pairing_id,
        "device_id": request.device_id,
        "device_label": request.device_label,
        "platform": request.platform,
        "public_key_fingerprint": request.public_key_fingerprint,
        "requested_scopes": list(request.requested_scopes),
        "created_at": _iso(request.created_at),
        "expires_at": _iso(request.expires_at),
        "status": request.status.value,
    }


def pairing_from_dict(payload: Any) -> PairingRequest:
    """Relit une demande en revérifiant tous les invariants.

    Un payload trafiqué (durée d'appairage allongée, scope inconnu,
    statut incohérent, champ secret ou inconnu) est refusé, pas
    réparé silencieusement.
    """
    data = _strict_keys(payload, _PAIRING_KEYS, "Demande d'appairage")
    created = _parse_iso(data["created_at"], "created_at")
    expires = _parse_iso(data["expires_at"], "expires_at")
    if not created < expires or (expires - created).total_seconds() \
            > MAX_PAIRING_TTL_SECONDS:
        raise _fail("invalid_pairing_ttl",
                    "Fenêtre d'appairage invalide ou trop longue.")
    try:
        status = PairingStatus(data["status"])
    except ValueError:
        raise _fail("invalid_status",
                    "Statut d'appairage inconnu : %r."
                    % (data["status"],)) from None
    return PairingRequest(
        pairing_id=_check_id(data["pairing_id"], "pairing_id"),
        device_id=_check_id(data["device_id"], "device_id"),
        device_label=_check_label(data["device_label"]),
        platform=_check_platform(data["platform"]),
        public_key_fingerprint=_check_fingerprint(
            data["public_key_fingerprint"]),
        requested_scopes=_check_scopes(data["requested_scopes"],
                                       allow_empty=False),
        created_at=created, expires_at=expires, status=status)


def connection_to_dict(connection: DeviceConnection) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "connection_id": connection.connection_id,
        "device_id": connection.device_id,
        "device_label": connection.device_label,
        "platform": connection.platform,
        "public_key_fingerprint": connection.public_key_fingerprint,
        "granted_scopes": list(connection.granted_scopes),
        "paired_at": _iso(connection.paired_at),
        "expires_at": (_iso(connection.expires_at)
                       if connection.expires_at else None),
        "status": connection.status.value,
        "revoked_at": (_iso(connection.revoked_at)
                       if connection.revoked_at else None),
        "revocation_reason": connection.revocation_reason,
    }


def connection_from_dict(payload: Any) -> DeviceConnection:
    """Relit une connexion en revérifiant tous les invariants.

    Cohérence exigée : ``revoked`` ⇔ ``revoked_at`` + motif présents ;
    scopes accordés non vides et connus ; expiration après appairage
    et dans la borne maximale. ``expired`` n'est pas un statut stocké
    (il se dérive de l'horloge) : le stocker est refusé.
    """
    data = _strict_keys(payload, _CONNECTION_KEYS, "Connexion d'appareil")
    paired = _parse_iso(data["paired_at"], "paired_at")
    expires = (_parse_iso(data["expires_at"], "expires_at")
               if data["expires_at"] is not None else None)
    if expires is not None and (not paired < expires or
                                (expires - paired).total_seconds()
                                > MAX_CONNECTION_TTL_SECONDS):
        raise _fail("invalid_connection_ttl",
                    "Fenêtre de connexion invalide ou trop longue.")
    try:
        status = ConnectionStatus(data["status"])
    except ValueError:
        raise _fail("invalid_status",
                    "Statut de connexion inconnu : %r."
                    % (data["status"],)) from None
    if status is ConnectionStatus.EXPIRED:
        raise _fail("invalid_status",
                    "« expired » se dérive de l'horloge, il ne se "
                    "stocke pas.")
    revoked_at = (_parse_iso(data["revoked_at"], "revoked_at")
                  if data["revoked_at"] is not None else None)
    reason = data["revocation_reason"]
    if status is ConnectionStatus.REVOKED:
        if revoked_at is None or reason not in REVOCATION_REASONS \
                or revoked_at < paired:
            raise _fail("inconsistent_revocation",
                        "Connexion révoquée sans date/motif cohérents.")
    elif revoked_at is not None or reason is not None:
        raise _fail("inconsistent_revocation",
                    "Date/motif de révocation sur une connexion active.")
    return DeviceConnection(
        connection_id=_check_id(data["connection_id"], "connection_id"),
        device_id=_check_id(data["device_id"], "device_id"),
        device_label=_check_label(data["device_label"]),
        platform=_check_platform(data["platform"]),
        public_key_fingerprint=_check_fingerprint(
            data["public_key_fingerprint"]),
        granted_scopes=_check_scopes(data["granted_scopes"],
                                     allow_empty=False),
        paired_at=paired, expires_at=expires, status=status,
        revoked_at=revoked_at, revocation_reason=reason)


# --- Registre local en mémoire ------------------------------------------------

class ConnectionRegistry:
    """État local des appairages/connexions, thread-safe, sans secret.

    En mémoire uniquement : la persistance (et son chiffrement au
    repos) appartient à la couche hôte, pas à ce contrat. Règles :

    - un seul appairage ``pending`` et une seule connexion active par
      appareil ; identifiants jamais réutilisés ;
    - un ``device_id`` reste lié à son empreinte publique : un autre
      appareil ne peut pas reprendre l'identifiant d'un appareil
      révoqué avec une empreinte différente ;
    - après révocation, seul un nouvel appairage complet reconnecte.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pairings: dict[str, PairingRequest] = {}
        self._connections: dict[str, DeviceConnection] = {}

    def create_pairing(self, **kwargs: Any) -> PairingRequest:
        request = create_pairing_request(**kwargs)
        with self._lock:
            if request.pairing_id in self._pairings:
                raise _fail("pairing_id_reused",
                            "pairing_id déjà utilisé : %s."
                            % request.pairing_id)
            self._check_device_binding(request.device_id,
                                       request.public_key_fingerprint)
            for other in self._pairings.values():
                if other.device_id == request.device_id and \
                        pairing_status_at(other, request.created_at) \
                        is PairingStatus.PENDING:
                    raise _fail("pairing_already_pending",
                                "Un appairage est déjà en attente pour "
                                "cet appareil.")
            self._pairings[request.pairing_id] = request
            return request

    def confirm_pairing(self, pairing_id: str, **kwargs: Any
                        ) -> DeviceConnection:
        """Confirme ; un refus de consentement clôt la demande."""
        with self._lock:
            request = self._pairings.get(pairing_id)
            if request is None:
                raise _fail("unknown_pairing",
                            "Appairage inconnu : %r." % (pairing_id,))
            connection_id = kwargs.get("connection_id")
            if connection_id in self._connections:
                raise _fail("connection_id_reused",
                            "connection_id déjà utilisé : %s."
                            % connection_id)
            now = kwargs.get("now")
            for other in self._connections.values():
                if other.device_id == request.device_id and \
                        connection_status_at(other, now) \
                        is ConnectionStatus.CONNECTED:
                    raise _fail("device_already_connected",
                                "Appareil déjà connecté : révoquer "
                                "avant de ré-appairer.")
            try:
                connection = confirm_pairing(request, **kwargs)
            except QuantumConnectionError as exc:
                if exc.code in ("consent_refused",
                                "fingerprint_mismatch"):
                    self._pairings[pairing_id] = replace(
                        request, status=PairingStatus.REJECTED)
                elif exc.code == "pairing_not_pending":
                    self._pairings[pairing_id] = replace(
                        request,
                        status=pairing_status_at(request, now))
                raise
            self._pairings[pairing_id] = replace(
                request, status=PairingStatus.CONFIRMED)
            self._connections[connection.connection_id] = connection
            return connection

    def cancel_pairing(self, pairing_id: str,
                       now: datetime) -> PairingRequest:
        with self._lock:
            request = self._pairings.get(pairing_id)
            if request is None:
                raise _fail("unknown_pairing",
                            "Appairage inconnu : %r." % (pairing_id,))
            cancelled = cancel_pairing(request, now)
            self._pairings[pairing_id] = cancelled
            return cancelled

    def revoke(self, connection_id: str, *, now: datetime,
               reason: str = "user_revoked") -> DeviceConnection:
        with self._lock:
            connection = self._connections.get(connection_id)
            if connection is None:
                raise _fail("unknown_connection",
                            "Connexion inconnue : %r." % (connection_id,))
            revoked = revoke_connection(connection, now=now,
                                        reason=reason)
            self._connections[connection_id] = revoked
            return revoked

    def reduce_scopes(self, connection_id: str,
                      new_scopes: Iterable[Any], *,
                      now: datetime) -> DeviceConnection:
        with self._lock:
            connection = self._connections.get(connection_id)
            if connection is None:
                raise _fail("unknown_connection",
                            "Connexion inconnue : %r." % (connection_id,))
            reduced = reduce_scopes(connection, new_scopes, now=now)
            self._connections[connection_id] = reduced
            return reduced

    def connection_for_device(self, device_id: str, now: datetime
                              ) -> Optional[DeviceConnection]:
        """Connexion active de l'appareil, ou la plus récente terminale."""
        _check_now(now)
        with self._lock:
            candidates = [c for c in self._connections.values()
                          if c.device_id == device_id]
            if not candidates:
                return None
            candidates.sort(key=lambda c: c.paired_at)
            for candidate in reversed(candidates):
                if connection_status_at(candidate, now) \
                        is ConnectionStatus.CONNECTED:
                    return candidate
            return candidates[-1]

    def service_states_for_device(self, device_id: str,
                                  now: datetime) -> list:
        return service_states(
            self.connection_for_device(device_id, now), now)

    def prune_expired_pairings(self, now: datetime) -> int:
        """Retire les demandes expirées/terminales ; retourne le compte.

        Les demandes confirmées sont conservées (trace d'audit locale
        de l'appairage) ; seules ``expired``/``cancelled``/``rejected``
        et les ``pending`` dépassées partent.
        """
        moment = _check_now(now)
        with self._lock:
            doomed = [pid for pid, req in self._pairings.items()
                      if pairing_status_at(req, moment) in (
                          PairingStatus.EXPIRED,
                          PairingStatus.CANCELLED,
                          PairingStatus.REJECTED)]
            for pid in doomed:
                del self._pairings[pid]
            return len(doomed)

    def _check_device_binding(self, device_id: str,
                              fingerprint: str) -> None:
        known = {c.public_key_fingerprint
                 for c in self._connections.values()
                 if c.device_id == device_id}
        known |= {p.public_key_fingerprint
                  for p in self._pairings.values()
                  if p.device_id == device_id}
        if known and fingerprint not in known:
            raise _fail("device_identity_mismatch",
                        "device_id déjà lié à une autre empreinte "
                        "d'appareil : reprise d'identifiant refusée.")
