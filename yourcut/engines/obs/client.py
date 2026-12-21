"""Client obs-websocket v5 typé, à opérations fermées — tâche 39, vague 4.

Règles de sécurité appliquées (skill vibe-coding-security-audit) :

1. **Mot de passe uniquement via l'environnement** (point 1/2) :
   ``YOURCUT_OBS_PASSWORD`` par défaut, lu au moment de l'identification,
   jamais stocké sur l'objet, jamais journalisé, jamais dans une erreur
   ou un ``repr`` (point 4). Aucun paramètre ``password=`` n'existe.
2. **Approbations séparées** (points 9/10) : ``start_record`` exige une
   :class:`RecordApproval`, ``start_stream`` une :class:`StreamApproval`,
   chacune explicite, à usage unique et expirante. Sans approbation du
   bon type, **rien n'est envoyé** — un direct ne démarre jamais par
   défaut, par confusion de type ou par rejeu d'une ancienne approbation.
   Les arrêts (``stop_*``, ``pause_record``) ne demandent rien : couper
   doit toujours être possible.
3. **Surface fermée** : pas de passe-plat ``request(type_libre)`` ; seules
   les méthodes typées ci-dessous existent. Pas de ``Toggle*`` (état
   ambigu, contournerait l'approbation).
4. **Réseau borné** : loopback par défaut ; un hôte distant exige
   ``allow_remote=True``, et en clair (ws://) en plus
   ``allow_plaintext_remote=True`` — l'auth OBS est hachée mais le reste
   du trafic (scènes, chemins de sortie) ne l'est pas.
5. **Journal sobre** : seuls types de requête/événement et hôte:port
   sont journalisés, jamais les payloads ni l'authentification.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import re
import threading
import time
from collections import deque

from ._ws import WsClient, WsClosed
from .protocol import (build_identify, build_request, compute_authentication,
                       parse_hello, parse_message)
from .types import (DEFAULT_SUBSCRIPTIONS, EventSubscription, ObsApprovalRequired,
                    ObsAuthError, ObsConnectionError, ObsEvent,
                    ObsProtocolError, ObsRequestError, ObsStateError, ObsVersion,
                    OpCode, RecordApproval, RecordStatus, Scene, SceneList,
                    StreamApproval, StreamStatus)

log = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 4455  # port par défaut d'obs-websocket v5
DEFAULT_PASSWORD_ENV = "YOURCUT_OBS_PASSWORD"
HOST_ENV = "YOURCUT_OBS_HOST"
PORT_ENV = "YOURCUT_OBS_PORT"

_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_HOST = re.compile(r"^[A-Za-z0-9._:\[\]-]{1,255}$")
_CLOSE_AUTH_FAILED = 4009  # obs-websocket : authentification refusée
_MAX_EVENTS_QUEUED = 256


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


class ObsClient:
    """Client synchrone obs-websocket v5 (un fil à la fois, verrou interne)."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, *,
                 password_env: str = DEFAULT_PASSWORD_ENV,
                 subscriptions: EventSubscription = DEFAULT_SUBSCRIPTIONS,
                 allow_remote: bool = False,
                 allow_plaintext_remote: bool = False,
                 use_tls: bool = False,
                 connect_timeout_s: float = 5.0,
                 request_timeout_s: float = 10.0,
                 max_message_bytes: int = 1024 * 1024):
        if not isinstance(host, str) or not _HOST.match(host) or "://" in host:
            raise ValueError("hôte OBS invalide")
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            raise ValueError("port OBS invalide")
        if not _ENV_NAME.match(password_env or ""):
            raise ValueError("nom de variable d'environnement invalide")
        if not 0 < connect_timeout_s <= 60 or not 0 < request_timeout_s <= 120:
            raise ValueError("délais hors bornes")
        if not 1024 <= max_message_bytes <= 16 * 1024 * 1024:
            raise ValueError("max_message_bytes hors bornes")
        if not _is_loopback(host):
            if not allow_remote:
                raise ObsConnectionError(
                    "hôte OBS non-loopback refusé (allow_remote=True requis)")
            if not use_tls and not allow_plaintext_remote:
                raise ObsConnectionError(
                    "OBS distant en clair refusé : use_tls=True ou "
                    "allow_plaintext_remote=True explicite requis")
        self._host = host
        self._port = port
        self._password_env = password_env
        self._subscriptions = subscriptions
        self._use_tls = use_tls
        self._connect_timeout_s = connect_timeout_s
        self._request_timeout_s = request_timeout_s
        self._max_message_bytes = max_message_bytes
        self._ws: WsClient | None = None
        self._lock = threading.Lock()
        self._events: deque[ObsEvent] = deque(maxlen=_MAX_EVENTS_QUEUED)
        self.dropped_events = 0
        self.server_version: str | None = None

    @classmethod
    def from_env(cls, **kwargs) -> "ObsClient":
        """Construit depuis YOURCUT_OBS_HOST / YOURCUT_OBS_PORT (optionnels).

        Le mot de passe n'est pas lu ici : seulement à l'identification,
        depuis YOURCUT_OBS_PASSWORD (ou ``password_env=``).
        """
        host = os.environ.get(HOST_ENV) or DEFAULT_HOST
        raw_port = os.environ.get(PORT_ENV)
        if raw_port:
            try:
                port = int(raw_port)
            except ValueError:
                raise ValueError(f"{PORT_ENV} n'est pas un port valide") from None
        else:
            port = DEFAULT_PORT
        return cls(host, port, **kwargs)

    def __repr__(self) -> str:  # jamais de secret, juste la cible et l'état
        state = "connecté" if self._ws is not None else "déconnecté"
        return f"<ObsClient {self._host}:{self._port} {state}>"

    # ------------------------------------------------------------ connexion
    def connect(self) -> None:
        """Connexion + identification (auth si le serveur l'exige)."""
        with self._lock:
            if self._ws is not None:
                raise ObsStateError("déjà connecté à OBS")
            ws = WsClient(self._host, self._port, use_tls=self._use_tls,
                          connect_timeout_s=self._connect_timeout_s,
                          max_message_bytes=self._max_message_bytes)
            ws.connect()
            try:
                self._identify(ws)
            except BaseException:
                ws.close()
                raise
            self._ws = ws
            log.info("OBS connecté (%s:%s, obs-websocket %s)",
                     self._host, self._port, self.server_version)

    def _identify(self, ws: WsClient) -> None:
        op, data = self._recv_message(ws, self._connect_timeout_s)
        if op is not OpCode.HELLO:
            raise ObsProtocolError("premier message OBS : Hello (op 0) attendu")
        version, _rpc, auth = parse_hello(data)
        self.server_version = version
        authentication = None
        if auth is not None:
            challenge, salt = auth
            password = os.environ.get(self._password_env)
            if not password:
                raise ObsAuthError(
                    f"OBS exige un mot de passe : définir {self._password_env} "
                    "dans l'environnement (jamais dans le code)")
            try:
                authentication = compute_authentication(password, salt, challenge)
            finally:
                del password  # ne pas conserver le secret au-delà du hachage
        ws.send_text(build_identify(authentication, self._subscriptions),
                     self._connect_timeout_s)
        del authentication
        try:
            op, _data = self._recv_message(ws, self._connect_timeout_s)
        except WsClosed as exc:
            if exc.close_code == _CLOSE_AUTH_FAILED:
                raise ObsAuthError(
                    "authentification OBS refusée : vérifier le mot de passe "
                    f"dans {self._password_env}") from None
            raise
        if op is not OpCode.IDENTIFIED:
            raise ObsProtocolError("message Identified (op 2) attendu")

    def close(self) -> None:
        with self._lock:
            if self._ws is not None:
                self._ws.close()
                self._ws = None

    def __enter__(self) -> "ObsClient":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ transport
    def _recv_message(self, ws: WsClient, timeout_s: float):
        try:
            text = ws.recv_text(timeout_s)
        except TimeoutError:
            raise ObsConnectionError("délai de réponse OBS dépassé") from None
        return parse_message(text)

    def _queue_event(self, data: dict) -> None:
        event_type = data.get("eventType")
        if not isinstance(event_type, str) or len(event_type) > 128:
            raise ObsProtocolError("événement OBS malformé")
        intent = data.get("eventIntent")
        payload = data.get("eventData")
        if len(self._events) == _MAX_EVENTS_QUEUED:
            self.dropped_events += 1
        self._events.append(ObsEvent(
            event_type=event_type,
            event_intent=intent if isinstance(intent, int) else 0,
            data=payload if isinstance(payload, dict) else {}))

    def _request(self, request_type: str, request_data: dict | None = None) -> dict:
        """Envoie une requête fermée et attend sa réponse (événements mis en file)."""
        if self._ws is None:
            raise ObsStateError("non connecté à OBS")
        request_id, text = build_request(request_type, request_data)
        log.debug("OBS requête %s", request_type)  # type seul, jamais le payload
        self._ws.send_text(text, self._request_timeout_s)
        deadline = time.monotonic() + self._request_timeout_s
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ObsConnectionError("délai de réponse OBS dépassé")
            op, data = self._recv_message(self._ws, remaining)
            if op is OpCode.EVENT:
                self._queue_event(data)
                continue
            if op is not OpCode.REQUEST_RESPONSE:
                raise ObsProtocolError("réponse OBS inattendue")
            if data.get("requestId") != request_id or \
                    data.get("requestType") != request_type:
                raise ObsProtocolError("réponse OBS ne correspondant pas à la requête")
            status = data.get("requestStatus")
            if not isinstance(status, dict) or not isinstance(status.get("result"), bool):
                raise ObsProtocolError("requestStatus OBS malformé")
            if not status["result"]:
                code = status.get("code")
                comment = status.get("comment")
                raise ObsRequestError(
                    code if isinstance(code, int) else -1,
                    comment if isinstance(comment, str) else "")
            response = data.get("responseData")
            return response if isinstance(response, dict) else {}

    def poll_events(self, timeout_s: float = 0.0) -> list[ObsEvent]:
        """Draine les événements reçus ; attend jusqu'à ``timeout_s`` si vide."""
        with self._lock:
            if timeout_s > 0 and not self._events and self._ws is not None:
                deadline = time.monotonic() + min(timeout_s, 60.0)
                while not self._events:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        op, data = self._recv_message(self._ws, remaining)
                    except ObsConnectionError:
                        break
                    if op is OpCode.EVENT:
                        self._queue_event(data)
                    else:
                        raise ObsProtocolError("message OBS inattendu hors requête")
            events = list(self._events)
            self._events.clear()
            return events

    # ------------------------------------------------------------ lectures
    def version(self) -> ObsVersion:
        with self._lock:
            data = self._request("GetVersion")
        return ObsVersion(
            obs_version=_str(data, "obsVersion"),
            obs_websocket_version=_str(data, "obsWebSocketVersion"),
            rpc_version=_int(data, "rpcVersion"),
            platform=_str(data, "platform"))

    def record_status(self) -> RecordStatus:
        with self._lock:
            return self._record_status()

    def _record_status(self) -> RecordStatus:
        data = self._request("GetRecordStatus")
        return RecordStatus(
            active=_bool(data, "outputActive"),
            paused=_bool(data, "outputPaused"),
            timecode=_str(data, "outputTimecode"),
            duration_ms=_int(data, "outputDuration"),
            bytes_written=_int(data, "outputBytes"))

    def stream_status(self) -> StreamStatus:
        with self._lock:
            return self._stream_status()

    def _stream_status(self) -> StreamStatus:
        data = self._request("GetStreamStatus")
        congestion = data.get("outputCongestion")
        return StreamStatus(
            active=_bool(data, "outputActive"),
            reconnecting=_bool(data, "outputReconnecting"),
            timecode=_str(data, "outputTimecode"),
            duration_ms=_int(data, "outputDuration"),
            congestion=(float(congestion) if isinstance(congestion, (int, float))
                        and congestion == congestion
                        and abs(congestion) != float("inf") else 0.0),
            bytes_sent=_int(data, "outputBytes"),
            skipped_frames=_int(data, "outputSkippedFrames"),
            total_frames=_int(data, "outputTotalFrames"))

    def scene_list(self) -> SceneList:
        with self._lock:
            data = self._request("GetSceneList")
        raw_scenes = data.get("scenes")
        scenes = []
        if isinstance(raw_scenes, list):
            for item in raw_scenes[:512]:
                if isinstance(item, dict) and isinstance(item.get("sceneName"), str):
                    index = item.get("sceneIndex")
                    scenes.append(Scene(name=item["sceneName"][:256],
                                        index=index if isinstance(index, int) else -1))
        return SceneList(
            current_program_scene=_opt_str(data, "currentProgramSceneName"),
            current_preview_scene=_opt_str(data, "currentPreviewSceneName"),
            scenes=tuple(scenes))

    def set_program_scene(self, scene_name: str) -> None:
        if not isinstance(scene_name, str) or not 1 <= len(scene_name) <= 256 \
                or any(ord(c) < 0x20 or ord(c) == 0x7F for c in scene_name):
            raise ValueError("nom de scène invalide")
        with self._lock:
            self._request("SetCurrentProgramScene", {"sceneName": scene_name})

    # ------------------------------------------------------------ enregistrement
    def start_record(self, approval: RecordApproval) -> None:
        """Démarre l'enregistrement local. Exige une RecordApproval explicite."""
        _require_approval(approval, RecordApproval, "enregistrement")
        with self._lock:
            if self._record_status().active:
                raise ObsStateError("enregistrement déjà en cours")
            approval._consume()  # usage unique, même si OBS refuse ensuite
            log.info("OBS démarrage enregistrement (approuvé par %s)",
                     approval.granted_by)
            self._request("StartRecord")

    def stop_record(self) -> str:
        """Arrête l'enregistrement (sans approbation) ; retourne le chemin
        de sortie rapporté par OBS (à traiter comme une donnée, pas à ouvrir
        aveuglément)."""
        with self._lock:
            data = self._request("StopRecord")
        return _str(data, "outputPath", limit=4096)

    def pause_record(self) -> None:
        with self._lock:
            self._request("PauseRecord")

    def resume_record(self, approval: RecordApproval) -> None:
        """Reprend un enregistrement en pause : même approbation qu'un démarrage."""
        _require_approval(approval, RecordApproval, "enregistrement")
        with self._lock:
            approval._consume()
            log.info("OBS reprise enregistrement (approuvée par %s)",
                     approval.granted_by)
            self._request("ResumeRecord")

    # ------------------------------------------------------------ direct
    def start_stream(self, approval: StreamApproval) -> None:
        """Démarre le direct. **Refusé sans StreamApproval explicite** :
        une RecordApproval, ``None`` ou une approbation expirée/consommée
        lèvent ObsApprovalRequired avant tout envoi réseau."""
        _require_approval(approval, StreamApproval, "direct")
        with self._lock:
            if self._stream_status().active:
                raise ObsStateError("direct déjà en cours")
            approval._consume()
            log.info("OBS démarrage DIRECT (approuvé par %s)", approval.granted_by)
            self._request("StartStream")

    def stop_stream(self) -> None:
        """Arrête le direct, sans approbation : couper doit toujours marcher."""
        with self._lock:
            self._request("StopStream")


def _require_approval(approval, expected_type, action: str) -> None:
    if not isinstance(approval, expected_type):
        raise ObsApprovalRequired(
            f"{action} refusé : approbation explicite {expected_type.__name__} "
            "requise (les approbations enregistrement/direct ne sont pas "
            "interchangeables)")
    approval._check()


def _str(data: dict, field: str, limit: int = 512) -> str:
    value = data.get(field)
    if not isinstance(value, str) or len(value) > limit:
        raise ObsProtocolError(f"champ {field} invalide dans la réponse OBS")
    return value


def _opt_str(data: dict, field: str) -> str | None:
    value = data.get(field)
    return value[:256] if isinstance(value, str) and value else None


def _int(data: dict, field: str) -> int:
    value = data.get(field)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ObsProtocolError(f"champ {field} invalide dans la réponse OBS")
    return value


def _bool(data: dict, field: str) -> bool:
    value = data.get(field)
    if not isinstance(value, bool):
        raise ObsProtocolError(f"champ {field} invalide dans la réponse OBS")
    return value
