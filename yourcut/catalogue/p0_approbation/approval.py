"""Contrat pur d'approbation authentifiée Quantum (proposition P0).

Principe : l'identité de l'approbateur n'est JAMAIS un paramètre.
Elle vient du ``sub`` d'une assertion signée par le serveur Quantum
(Ed25519/JWS en production ; ici la vérification de signature est
injectée, ``verify_fn(signing_input, signature, kid) -> bool``, pour
rester de la logique pure testable sans clé ni réseau).

L'assertion lie, dans un seul objet signé : émetteur, audience, sujet
authentifié, session, scope exact (write_path OU publish, jamais
interchangeables), plan + hash exacts, projet, outil/niveau, acteur
demandeur (distinct de l'approbateur), instant d'authentification
(step-up), émission/expiration courtes et ``jti`` à usage unique.

Fail-closed partout : champ manquant/inconnu, type faux, signature
absente ou fausse, expiration, rejeu => refus typé, rien consommé
sauf le ``jti`` d'une assertion valide présentée une seconde fois
(rejeu détecté, pas ré-exécuté).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

ISSUER = "https://quantum-mcp-nlox.vercel.app"  # domaine d'auth unique
AUDIENCE = "yourcut"
SCOPES = frozenset({
    "yourcut.mcp.write_path.approve",
    "yourcut.export.publish.approve",
})
# TTL max de l'assertion (secondes) : courte, et <= expiration du plan.
MAX_TTL = {"yourcut.mcp.write_path.approve": 600,
           "yourcut.export.publish.approve": 300}
# Step-up : auth_time récent exigé pour publish et niveau enhanced.
STEP_UP_MAX_AGE = 300
CLOCK_SKEW = 30
_LEVELS = frozenset({"plan", "enhanced"})
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_CLAIMS = frozenset({
    "v", "iss", "aud", "sub", "sid", "scope", "plan_id", "plan_hash",
    "project_id", "tool", "approval_level", "actor_id", "decision",
    "auth_time", "amr", "iat", "nbf", "exp", "jti", "kid",
})


class ApprovalError(Exception):
    """Refus typé ; ``code`` est le contrat stable, sans secret dedans."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _err(message: str) -> ApprovalError:
    return ApprovalError("approval_unverified", message)


@dataclass(frozen=True)
class Challenge:
    """Ce que le serveur a figé à l'aperçu ; l'assertion doit y coller.

    Émis côté serveur/YourCut à la preview, jamais reconstruit depuis
    les paramètres de l'appel d'approbation ou d'application.
    """
    scope: str
    plan_id: str
    plan_hash: str
    project_id: str
    actor_id: str            # agent demandeur, != approbateur
    expires_at: int          # epoch s, expiration du plan
    tool: Optional[str] = None
    approval_level: str = "plan"


class NonceStore:
    """``jti`` à usage unique, consommation atomique.

    Production : contrainte UNIQUE en base / journal append-only,
    partagée entre processus — pas un set en mémoire par processus
    (un redémarrage ne doit pas rouvrir le rejeu tant que l'assertion
    n'a pas expiré). Ici : référence pure, thread-safe.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._used: dict[str, int] = {}  # jti -> exp

    def consume(self, jti: str, exp: int, now: int) -> bool:
        """True si première présentation ; False si rejeu."""
        with self._lock:
            self._used = {j: e for j, e in self._used.items() if e > now}
            if jti in self._used:
                return False
            self._used[jti] = exp
            return True


def canonical_signing_input(claims: Mapping[str, Any]) -> bytes:
    """Octets exacts signés : JSON canonique, préfixe de domaine.

    Le préfixe empêche de réutiliser une signature Quantum émise pour
    un autre usage (confusion de protocole).
    """
    body = json.dumps(dict(claims), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")
    return b"yourcut.approval.v1\n" + body


def _check_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or any(unicodedata.category(c).startswith("C") for c in value):
        raise _err(f"{name} invalide")
    return value


def _check_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _err(f"{name} doit être un entier epoch")
    return value


def verify_approval(claims: Any, signature: Any, *,
                    challenge: Challenge, now: int,
                    verify_fn: Optional[Callable[[bytes, Any, str], bool]],
                    nonces: NonceStore,
                    declared_approver: Any = None) -> dict:
    """Vérifie une assertion d'approbation ou lève ``ApprovalError``.

    ``declared_approver`` modélise l'ancien paramètre déclaratif :
    s'il est fourni et diffère du ``sub`` signé, refus (on ne laisse
    pas un appelant renommer l'approbateur) ; l'identité retournée
    vient toujours du ``sub``, jamais du paramètre.
    Retourne l'enregistrement d'audit (sans signature ni secret).
    """
    if verify_fn is None:
        raise _err("aucun vérificateur configuré : refus fail-closed")
    if not isinstance(claims, Mapping) or set(claims) != _CLAIMS:
        raise _err("claims absents, incomplets ou champs inconnus")
    c = dict(claims)
    if c["v"] != 1 or isinstance(c["v"], bool):
        raise _err("version d'assertion inconnue")
    if c["iss"] != ISSUER or c["aud"] != AUDIENCE:
        raise _err("émetteur/audience étrangers")
    if c["scope"] not in SCOPES or c["scope"] != challenge.scope:
        raise _err("scope différent du challenge (pas de cross-scope)")
    if c["decision"] != "approve":
        raise _err("décision != approve")
    sub = _check_id("sub", c["sub"])
    _check_id("sid", c["sid"])
    _check_id("kid", c["kid"])
    jti = _check_id("jti", c["jti"])
    if len(jti) < 16:
        raise _err("jti trop court")
    # Liaison exacte au plan figé à l'aperçu.
    if c["plan_id"] != challenge.plan_id \
            or c["project_id"] != challenge.project_id \
            or c["tool"] != challenge.tool \
            or c["approval_level"] != challenge.approval_level \
            or challenge.approval_level not in _LEVELS \
            or c["actor_id"] != challenge.actor_id:
        raise _err("assertion liée à un autre plan/projet/outil/acteur")
    if not isinstance(c["plan_hash"], str) \
            or not _HASH_RE.match(c["plan_hash"]) \
            or not hmac.compare_digest(c["plan_hash"], challenge.plan_hash):
        raise _err("plan_hash différent du plan présenté")
    if sub == challenge.actor_id:
        raise ApprovalError("approval_refused",
                            "auto-approbation : approbateur == acteur")
    if declared_approver is not None and declared_approver != sub:
        raise _err("approbateur déclaratif != identité signée")
    iat = _check_int("iat", c["iat"])
    nbf = _check_int("nbf", c["nbf"])
    exp = _check_int("exp", c["exp"])
    auth_time = _check_int("auth_time", c["auth_time"])
    if not isinstance(c["amr"], list) or not c["amr"] \
            or not all(isinstance(a, str) and a for a in c["amr"]):
        raise _err("amr (méthodes d'auth) absent")
    if nbf > now + CLOCK_SKEW or iat > now + CLOCK_SKEW:
        raise _err("assertion pas encore valide")
    if exp <= now:
        raise ApprovalError("approval_expired", "assertion expirée")
    if exp - iat > MAX_TTL[challenge.scope] or exp > challenge.expires_at:
        raise _err("TTL trop long ou au-delà de l'expiration du plan")
    if auth_time > iat + CLOCK_SKEW or auth_time < iat - 86400:
        raise _err("auth_time incohérent")
    step_up = challenge.scope.endswith("publish.approve") \
        or challenge.approval_level == "enhanced"
    if step_up and iat - auth_time > STEP_UP_MAX_AGE:
        raise ApprovalError(
            "approval_step_up_required",
            "authentification trop ancienne : ré-authentifier (step-up)")
    # Signature en dernier avant consommation : un jti n'est brûlé que
    # par une assertion authentique, sinon un attaquant brûlerait les
    # jti légitimes en présentant des copies corrompues.
    try:
        ok = verify_fn(canonical_signing_input(c), signature,
                       c["kid"]) is True
    except Exception:
        ok = False
    if not ok:
        raise _err("signature invalide ou kid inconnu/révoqué")
    if not nonces.consume(jti, exp, now):
        raise ApprovalError("approval_replay",
                            "jti déjà utilisé : rejeu refusé")
    return {
        "approver_id": sub,           # dérivé du signé, jamais déclaré
        "scope": c["scope"], "plan_id": c["plan_id"],
        "plan_hash": c["plan_hash"], "project_id": c["project_id"],
        "tool": c["tool"], "approval_level": c["approval_level"],
        "actor_id": c["actor_id"], "jti": jti, "kid": c["kid"],
        "auth_time": auth_time, "amr": list(c["amr"]),
        "issued_at": iat, "expires_at": exp,
        "session_fingerprint": "sha256:" + hashlib.sha256(
            c["sid"].encode("utf-8")).hexdigest(),
    }
