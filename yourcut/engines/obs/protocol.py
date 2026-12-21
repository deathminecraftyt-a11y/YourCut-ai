"""Protocole obs-websocket v5 : fonctions pures, testables sans réseau.

Format des messages : ``{"op": <int>, "d": {...}}`` en JSON texte.
Authentification (Hello → Identify) :

    secret         = base64(sha256(mot_de_passe + salt))
    authentication = base64(sha256(secret + challenge))

Le mot de passe n'apparaît dans aucun message construit ici ; seule la
valeur ``authentication`` (hachée, salée, à usage unique par challenge)
transite, et elle ne doit jamais être journalisée par l'appelant.
"""
from __future__ import annotations

import base64
import hashlib
import json
import uuid

from .types import EventSubscription, ObsProtocolError, OpCode

RPC_VERSION = 1
_MAX_FIELD = 512  # borne des chaînes serveur acceptées (versions, salt…)


def compute_authentication(password: str, salt: str, challenge: str) -> str:
    """Calcule la réponse d'authentification obs-websocket v5."""
    secret = base64.b64encode(
        hashlib.sha256((password + salt).encode("utf-8")).digest()).decode("ascii")
    return base64.b64encode(
        hashlib.sha256((secret + challenge).encode("utf-8")).digest()).decode("ascii")


def encode_message(op: OpCode, data: dict) -> str:
    return json.dumps({"op": int(op), "d": data}, separators=(",", ":"))


def build_identify(authentication: str | None,
                   subscriptions: EventSubscription) -> str:
    """Message Identify (op 1). ``authentication=None`` si le serveur
    n'exige pas d'authentification : on n'envoie alors aucun hachage."""
    data: dict = {"rpcVersion": RPC_VERSION,
                  "eventSubscriptions": int(subscriptions)}
    if authentication is not None:
        data["authentication"] = authentication
    return encode_message(OpCode.IDENTIFY, data)


def build_request(request_type: str, request_data: dict | None = None) -> tuple[str, str]:
    """Message Request (op 6) ; retourne ``(request_id, texte_json)``."""
    request_id = uuid.uuid4().hex
    data: dict = {"requestType": request_type, "requestId": request_id}
    if request_data is not None:
        data["requestData"] = request_data
    return request_id, encode_message(OpCode.REQUEST, data)


def parse_message(text: str) -> tuple[OpCode, dict]:
    """Valide et décode un message serveur. Lève ObsProtocolError sinon.

    Ne recopie jamais le contenu fautif dans l'erreur (il pourrait
    contenir n'importe quoi, y compris des données sensibles).
    """
    if not isinstance(text, str) or len(text) > 16 * 1024**2:
        raise ObsProtocolError("message OBS trop grand")
    try:
        msg = json.loads(text)
    except (ValueError, RecursionError):
        raise ObsProtocolError("message OBS non-JSON") from None
    if not isinstance(msg, dict):
        raise ObsProtocolError("message OBS malformé")
    op = msg.get("op")
    data = msg.get("d")
    if not isinstance(op, int) or isinstance(op, bool) or not isinstance(data, dict):
        raise ObsProtocolError("message OBS malformé")
    try:
        return OpCode(op), data
    except ValueError:
        raise ObsProtocolError("code d'opération OBS inconnu") from None


def _bounded_str(value, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > _MAX_FIELD:
        raise ObsProtocolError(f"champ {field} invalide dans Hello")
    return value


def parse_hello(data: dict) -> tuple[str, int, tuple[str, str] | None]:
    """Valide Hello (op 0).

    Retourne ``(obs_websocket_version, rpc_version, (challenge, salt)|None)``.
    """
    version = _bounded_str(data.get("obsWebSocketVersion"), "obsWebSocketVersion")
    rpc = data.get("rpcVersion")
    if not isinstance(rpc, int) or isinstance(rpc, bool) or rpc < 1:
        raise ObsProtocolError("rpcVersion invalide dans Hello")
    auth = data.get("authentication")
    if auth is None:
        return version, rpc, None
    if not isinstance(auth, dict):
        raise ObsProtocolError("bloc authentication invalide dans Hello")
    challenge = _bounded_str(auth.get("challenge"), "challenge")
    salt = _bounded_str(auth.get("salt"), "salt")
    return version, rpc, (challenge, salt)
