"""Appairage QR — contrat pur du payload (P1).

Le QR affiché par le nouvel appareil ne contient **aucun secret** :
seulement des références publiques (``pairing_id``, ``device_id``,
empreinte de clé publique, origine serveur, expiration, scopes
demandés) plus une somme de contrôle anti-corruption. Photographier
le QR ne suffit donc pas à appairer : il faut encore, côté serveur,
une session d'appairage vivante créée par l'appareil, la preuve de
possession de la clé privée (couche transport/crypto, hors contrat)
et le consentement de l'utilisateur comparant l'empreinte courte
des deux côtés (docs/connexion-quantum.md §7).

La somme de contrôle détecte une corruption ou une modification
accidentelle du payload ; elle n'authentifie rien (n'importe qui
peut la recalculer) — l'authenticité vient de l'empreinte comparée
et de la session serveur. Ne pas présenter ``chk`` comme une
signature.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote, unquote

from .commun import (
    check_fingerprint,
    check_id,
    check_label,
    check_now,
    check_scopes,
    fail,
    short_fingerprint,
)

__all__ = [
    "MAX_PAIRING_TTL_SECONDS",
    "MAX_QR_PAYLOAD_CHARS",
    "MAX_CLAIM_ATTEMPTS",
    "PAIRING_ORIGIN",
    "QrPairingPayload",
    "build_qr_payload",
    "claim_decision",
    "parse_qr_payload",
]

# Origine unique, codée en dur : un QR pointant ailleurs est un piège
# (docs/connexion-quantum.md P2-6, §8 domaine ressemblant).
PAIRING_ORIGIN = "https://quantum-mcp-nlox.vercel.app"
_PAIRING_PATH = "/pair"
MAX_PAIRING_TTL_SECONDS = 600    # 10 min, aligné §7
MAX_QR_PAYLOAD_CHARS = 512       # densité QR lisible par un téléphone
MAX_CLAIM_ATTEMPTS = 3
_VERSION = "1"
_PARAMS = ("v", "pairing_id", "device_id", "device_label", "platform",
           "fp", "scopes", "exp", "chk")
_PLATFORMS = ("android", "ios", "windows", "macos", "linux", "web")
_SCOPE_CODES = {"quantum:yourcut:read": "r", "quantum:yourcut:write": "w"}
_CODE_SCOPES = {code: scope for scope, code in _SCOPE_CODES.items()}


@dataclass(frozen=True)
class QrPairingPayload:
    pairing_id: str
    device_id: str
    device_label: str
    platform: str
    public_key_fingerprint: str
    requested_scopes: tuple
    expires_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "pairing_id",
                           check_id(self.pairing_id, "pairing_id"))
        object.__setattr__(self, "device_id",
                           check_id(self.device_id, "device_id"))
        object.__setattr__(self, "device_label",
                           check_label(self.device_label, "device_label", 48))
        if self.platform not in _PLATFORMS:
            raise fail("invalid_platform", "Plateforme inconnue.")
        object.__setattr__(self, "public_key_fingerprint",
                           check_fingerprint(self.public_key_fingerprint))
        object.__setattr__(self, "requested_scopes",
                           check_scopes(self.requested_scopes))
        object.__setattr__(self, "expires_at",
                           check_now(self.expires_at, "expires_at"))

    @property
    def short_fingerprint(self) -> str:
        return short_fingerprint(self.public_key_fingerprint)


def _checksum(canonical: str) -> str:
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _canonical(payload: QrPairingPayload) -> str:
    fields = {
        "v": _VERSION,
        "pairing_id": payload.pairing_id,
        "device_id": payload.device_id,
        "device_label": payload.device_label,
        "platform": payload.platform,
        "fp": payload.public_key_fingerprint,
        "scopes": "".join(_SCOPE_CODES[s] for s in payload.requested_scopes),
        "exp": str(int(payload.expires_at.timestamp())),
    }
    return "&".join("%s=%s" % (key, quote(fields[key], safe=""))
                    for key in _PARAMS if key != "chk")


def build_qr_payload(*, now: datetime,
                     ttl_seconds: int = MAX_PAIRING_TTL_SECONDS,
                     **kwargs: Any) -> str:
    """Construit la chaîne à encoder en QR (déterministe, bornée)."""
    created = check_now(now)
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) \
            or not 1 <= ttl_seconds <= MAX_PAIRING_TTL_SECONDS:
        raise fail("invalid_ttl",
                   "Durée d'appairage : 1-%d secondes."
                   % MAX_PAIRING_TTL_SECONDS)
    payload = QrPairingPayload(
        expires_at=created + timedelta(seconds=ttl_seconds), **kwargs)
    canonical = _canonical(payload)
    text = "%s%s?%s&chk=%s" % (PAIRING_ORIGIN, _PAIRING_PATH,
                                canonical, _checksum(canonical))
    if len(text) > MAX_QR_PAYLOAD_CHARS:
        raise fail("payload_too_long",
                   "Payload QR trop long pour être scanné fiablement.")
    return text


def parse_qr_payload(text: Any, *, now: datetime) -> QrPairingPayload:
    """Parse strict : origine exacte, paramètres exacts, non expiré.

    Tout écart est un refus — pas de « meilleur effort » sur un QR
    d'appairage : domaine ressemblant, paramètre en trop ou en double,
    version inconnue, somme de contrôle fausse, expiration dépassée.
    """
    moment = check_now(now)
    if not isinstance(text, str) or not text \
            or len(text) > MAX_QR_PAYLOAD_CHARS:
        raise fail("invalid_qr", "Payload QR invalide ou trop long.")
    prefix = PAIRING_ORIGIN + _PAIRING_PATH + "?"
    if not text.startswith(prefix):
        raise fail("wrong_origin",
                   "Origine d'appairage refusée : seul le domaine "
                   "Quantum officiel est accepté.")
    query = text[len(prefix):]
    if "#" in query or " " in query:
        raise fail("invalid_qr", "Payload QR malformé.")
    pairs = query.split("&")
    fields: dict[str, str] = {}
    for pair in pairs:
        if pair.count("=") != 1:
            raise fail("invalid_qr", "Payload QR malformé.")
        key, raw = pair.split("=")
        if key in fields:
            raise fail("invalid_qr", "Paramètre QR en double : %s." % key)
        fields[key] = unquote(raw)
    if set(fields) != set(_PARAMS):
        raise fail("invalid_qr",
                   "Paramètres QR %s, attendu %s."
                   % (sorted(fields), sorted(_PARAMS)))
    if fields["v"] != _VERSION:
        raise fail("unsupported_version", "Version de QR non supportée.")
    # Somme de contrôle sur la forme canonique reconstruite : toute
    # modification d'un champ (label, scopes, expiration…) la casse.
    canonical = "&".join(
        "%s=%s" % (key, quote(fields[key], safe=""))
        for key in _PARAMS if key != "chk")
    if not hmac.compare_digest(fields["chk"], _checksum(canonical)):
        raise fail("checksum_mismatch",
                   "Payload QR corrompu ou modifié : refusé.")
    if not fields["exp"].isdigit():
        raise fail("invalid_qr", "Expiration QR invalide.")
    expires_at = datetime.fromtimestamp(int(fields["exp"]),
                                        tz=moment.tzinfo)
    if moment >= expires_at:
        raise fail("pairing_expired", "QR d'appairage expiré.")
    if expires_at - moment > timedelta(seconds=MAX_PAIRING_TTL_SECONDS):
        raise fail("invalid_ttl",
                   "QR d'appairage à durée de vie trop longue.")
    codes = fields["scopes"]
    if not codes or any(c not in _CODE_SCOPES for c in codes) \
            or len(set(codes)) != len(codes):
        raise fail("invalid_scopes", "Scopes QR invalides.")
    return QrPairingPayload(
        pairing_id=fields["pairing_id"],
        device_id=fields["device_id"],
        device_label=fields["device_label"],
        platform=fields["platform"],
        public_key_fingerprint=fields["fp"],
        requested_scopes=tuple(_CODE_SCOPES[c] for c in codes),
        expires_at=expires_at,
    )


def claim_decision(payload: QrPairingPayload, *,
                   presented_fingerprint: str,
                   attempts_so_far: int,
                   already_claimed: bool,
                   now: datetime) -> str:
    """Décision de claim côté serveur, en logique pure.

    Rend ``"accept"`` seulement si : non expiré, jamais claimé
    (usage unique), tentatives < plafond, empreinte présentée
    identique à celle du QR (temps constant). Sinon rend le motif
    de refus stable — l'appelant ne doit pas distinguer les motifs
    dans sa réponse à un tiers non authentifié (anti-énumération).
    """
    moment = check_now(now)
    check_fingerprint(presented_fingerprint)
    if isinstance(attempts_so_far, bool) \
            or not isinstance(attempts_so_far, int) or attempts_so_far < 0:
        raise fail("invalid_attempts", "Compteur de tentatives invalide.")
    if already_claimed:
        return "already_claimed"
    if moment >= payload.expires_at:
        return "expired"
    if attempts_so_far >= MAX_CLAIM_ATTEMPTS:
        return "too_many_attempts"
    if not hmac.compare_digest(presented_fingerprint,
                               payload.public_key_fingerprint):
        return "fingerprint_mismatch"
    return "accept"
