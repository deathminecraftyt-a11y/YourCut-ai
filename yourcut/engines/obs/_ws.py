"""Transport WebSocket client minimal (RFC 6455), bibliothèque standard seule.

Aucune dépendance tierce : le dépôt n'embarque pas de lib websocket et
obs-websocket ne demande que des messages texte JSON. Durcissement :

- handshake validé (101, Upgrade, Sec-WebSocket-Accept recalculé,
  sous-protocole ``obswebsocket.json`` si le serveur en renvoie un) ;
- trames client toujours masquées (obligation RFC 6455 §5.3) ;
- trames serveur masquées, bits RSV, trames de contrôle fragmentées ou
  > 125 octets, messages binaires : refusés (obs-websocket = JSON texte) ;
- taille de message assemblé bornée, délais sur chaque lecture/écriture ;
- ping → pong automatique, fragmentation réassemblée ;
- aucun contenu de trame n'est journalisé (il peut contenir l'auth).
"""
from __future__ import annotations

import base64
import hashlib
import os
import socket
import ssl
import struct
import time

from .types import ObsConnectionError, ObsProtocolError

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_SUBPROTOCOL = "obswebsocket.json"
_MAX_HEADER_BYTES = 16 * 1024

_OP_CONT, _OP_TEXT, _OP_BINARY, _OP_CLOSE, _OP_PING, _OP_PONG = 0, 1, 2, 8, 9, 10


class WsClosed(ObsConnectionError):
    """Le serveur a fermé la connexion (code de fermeture RFC 6455)."""

    def __init__(self, close_code: int | None):
        self.close_code = close_code
        super().__init__(f"connexion OBS fermée par le serveur (code {close_code})")


class WsClient:
    def __init__(self, host: str, port: int, *, use_tls: bool,
                 connect_timeout_s: float, max_message_bytes: int):
        self._host = host
        self._port = port
        self._use_tls = use_tls
        self._connect_timeout_s = connect_timeout_s
        self._max_message_bytes = max_message_bytes
        self._sock: socket.socket | None = None
        self._buf = bytearray()
        self._frag_opcode: int | None = None
        self._frag_payload = bytearray()
        self._closed = False

    # ------------------------------------------------------------ connexion
    def connect(self) -> None:
        try:
            sock = socket.create_connection(
                (self._host, self._port), timeout=self._connect_timeout_s)
        except OSError:
            raise ObsConnectionError(
                f"OBS injoignable sur {self._host}:{self._port}") from None
        try:
            if self._use_tls:
                context = ssl.create_default_context()
                sock = context.wrap_socket(sock, server_hostname=self._host)
            self._sock = sock
            self._handshake()
        except (ObsConnectionError, ObsProtocolError):
            self._force_close()
            raise
        except (OSError, ssl.SSLError):
            self._force_close()
            raise ObsConnectionError("échec de la poignée de main WebSocket") from None

    def _handshake(self) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        host_header = self._host if ":" not in self._host else f"[{self._host}]"
        request = (
            "GET / HTTP/1.1\r\n"
            f"Host: {host_header}:{self._port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Protocol: {_SUBPROTOCOL}\r\n"
            "\r\n"
        ).encode("ascii")
        self._send_all(request, self._connect_timeout_s)
        raw = self._read_until(b"\r\n\r\n", _MAX_HEADER_BYTES,
                               self._connect_timeout_s)
        head, _, rest = raw.partition(b"\r\n\r\n")
        self._buf += rest  # début éventuel de la première trame (Hello)
        lines = head.decode("latin-1").split("\r\n")
        if not lines or not lines[0].startswith(("HTTP/1.1 101", "HTTP/1.0 101")):
            raise ObsProtocolError("réponse de handshake non-101")
        headers: dict[str, str] = {}
        for line in lines[1:]:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        expected_accept = base64.b64encode(
            hashlib.sha1((key + _GUID).encode("ascii")).digest()).decode("ascii")
        if headers.get("sec-websocket-accept") != expected_accept:
            raise ObsProtocolError("Sec-WebSocket-Accept invalide")
        if headers.get("upgrade", "").lower() != "websocket":
            raise ObsProtocolError("en-tête Upgrade invalide")
        proto = headers.get("sec-websocket-protocol")
        if proto is not None and proto != _SUBPROTOCOL:
            raise ObsProtocolError("sous-protocole WebSocket inattendu")

    # ------------------------------------------------------------ envoi
    def send_text(self, text: str, timeout_s: float) -> None:
        self._send_frame(_OP_TEXT, text.encode("utf-8"), timeout_s)

    def _send_frame(self, opcode: int, payload: bytes, timeout_s: float) -> None:
        if self._sock is None or self._closed:
            raise ObsConnectionError("connexion OBS fermée")
        mask = os.urandom(4)
        length = len(payload)
        if length < 126:
            header = struct.pack("!BB", 0x80 | opcode, 0x80 | length)
        elif length < 65536:
            header = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, length)
        else:
            header = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, length)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._send_all(header + mask + masked, timeout_s)

    def _send_all(self, data: bytes, timeout_s: float) -> None:
        assert self._sock is not None
        self._sock.settimeout(timeout_s)
        try:
            self._sock.sendall(data)
        except OSError:
            raise ObsConnectionError("échec d'envoi vers OBS") from None

    # ------------------------------------------------------------ réception
    def recv_text(self, timeout_s: float) -> str:
        """Retourne le prochain message texte complet.

        Lève ``TimeoutError`` si rien de complet n'arrive dans le délai
        (l'état partiel est conservé pour l'appel suivant), ``WsClosed``
        si le serveur ferme, ``ObsProtocolError`` si une trame viole la RFC.
        """
        deadline = time.monotonic() + timeout_s
        while True:
            frame = self._try_parse_frame()
            if frame is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("délai de lecture OBS dépassé")
                self._fill(remaining)
                continue
            fin, opcode, payload = frame
            if opcode == _OP_PING:
                self._send_frame(_OP_PONG, payload, max(0.1, deadline - time.monotonic()))
                continue
            if opcode == _OP_PONG:
                continue
            if opcode == _OP_CLOSE:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else None
                self._closed = True
                raise WsClosed(code)
            if opcode == _OP_BINARY:
                raise ObsProtocolError("message binaire inattendu (JSON texte attendu)")
            if opcode == _OP_TEXT:
                if self._frag_opcode is not None:
                    raise ObsProtocolError("nouveau message pendant une fragmentation")
                if fin:
                    return self._decode(payload)
                self._frag_opcode = opcode
                self._frag_payload = bytearray(payload)
                continue
            if opcode == _OP_CONT:
                if self._frag_opcode is None:
                    raise ObsProtocolError("continuation sans message initial")
                self._frag_payload += payload
                if len(self._frag_payload) > self._max_message_bytes:
                    raise ObsProtocolError("message OBS trop grand")
                if fin:
                    payload = bytes(self._frag_payload)
                    self._frag_opcode = None
                    self._frag_payload = bytearray()
                    return self._decode(payload)
                continue
            raise ObsProtocolError("opcode WebSocket inconnu")

    def _decode(self, payload: bytes) -> str:
        if len(payload) > self._max_message_bytes:
            raise ObsProtocolError("message OBS trop grand")
        try:
            return payload.decode("utf-8")
        except UnicodeDecodeError:
            raise ObsProtocolError("message OBS non-UTF-8") from None

    def _try_parse_frame(self) -> tuple[bool, int, bytes] | None:
        buf = self._buf
        if len(buf) < 2:
            return None
        b0, b1 = buf[0], buf[1]
        if b0 & 0x70:
            raise ObsProtocolError("bits RSV WebSocket interdits")
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        if b1 & 0x80:
            raise ObsProtocolError("trame serveur masquée (interdit par la RFC 6455)")
        length = b1 & 0x7F
        offset = 2
        if length == 126:
            if len(buf) < offset + 2:
                return None
            length = struct.unpack("!H", buf[offset:offset + 2])[0]
            offset += 2
        elif length == 127:
            if len(buf) < offset + 8:
                return None
            length = struct.unpack("!Q", buf[offset:offset + 8])[0]
            offset += 8
        if opcode >= 8:  # trame de contrôle
            if not fin or length > 125:
                raise ObsProtocolError("trame de contrôle WebSocket invalide")
        elif length > self._max_message_bytes:
            raise ObsProtocolError("message OBS trop grand")
        if len(buf) < offset + length:
            return None
        payload = bytes(buf[offset:offset + length])
        del buf[:offset + length]
        return fin, opcode, payload

    def _fill(self, timeout_s: float) -> None:
        assert self._sock is not None
        self._sock.settimeout(timeout_s)
        try:
            chunk = self._sock.recv(65536)
        except socket.timeout:
            raise TimeoutError("délai de lecture OBS dépassé") from None
        except OSError:
            raise ObsConnectionError("connexion OBS interrompue") from None
        if not chunk:
            self._closed = True
            raise WsClosed(None)
        self._buf += chunk

    def _read_until(self, marker: bytes, cap: int, timeout_s: float) -> bytes:
        deadline = time.monotonic() + timeout_s
        data = bytearray()
        while marker not in data:
            if len(data) > cap:
                raise ObsProtocolError("en-têtes de handshake trop grands")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ObsConnectionError("délai de handshake OBS dépassé")
            assert self._sock is not None
            self._sock.settimeout(remaining)
            try:
                chunk = self._sock.recv(4096)
            except OSError:
                raise ObsConnectionError("connexion OBS interrompue") from None
            if not chunk:
                raise ObsConnectionError("connexion OBS fermée pendant le handshake")
            data += chunk
        return bytes(data)

    # ------------------------------------------------------------ fermeture
    def close(self) -> None:
        if self._sock is not None and not self._closed:
            try:
                self._send_frame(_OP_CLOSE, struct.pack("!H", 1000), 2.0)
            except ObsConnectionError:
                pass
        self._force_close()

    def _force_close(self) -> None:
        self._closed = True
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
