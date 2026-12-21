"""Tests du client OBS contre un faux serveur obs-websocket v5 local.

Le faux serveur (socket stdlib, 127.0.0.1, port éphémère) parle le vrai
protocole : handshake RFC 6455, Hello/Identify avec vérification de
l'authentification, réponses op 7, événements op 5, fermeture 4009 si
l'auth est fausse. Il enregistre chaque requête reçue pour prouver que
les refus d'approbation n'envoient **rien** sur le réseau.

Le mot de passe ci-dessous est une valeur de test fictive, jamais un
vrai secret ; il sert aussi à vérifier qu'il n'apparaît ni dans les
logs, ni dans les erreurs, ni dans le repr du client.
"""
import base64
import contextlib
import hashlib
import json
import logging
import os
import socket
import struct
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.obs import (ObsApprovalRequired, ObsAuthError, ObsClient,
                                 ObsConnectionError, ObsProtocolError,
                                 ObsRequestError, ObsStateError, approve_record,
                                 approve_stream)
from yourcut.engines.obs.protocol import compute_authentication

TEST_PASSWORD = "faux-mot-de-passe-de-test"
SALT, CHALLENGE = "sel-de-test", "defi-de-test"
_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class FakeObsServer(threading.Thread):
    """Faux obs-websocket v5 : une connexion, état record/stream simulé."""

    def __init__(self, password=None, *, bad_accept=False,
                 fail_requests=None, event_before=None, fragment_event=False,
                 ping_before_event=False):
        super().__init__(daemon=True)
        self.password = password
        self.bad_accept = bad_accept
        self.fail_requests = fail_requests or {}  # type -> (code, comment)
        self.event_before = event_before or set()  # types précédés d'un événement
        self.fragment_event = fragment_event
        self.ping_before_event = ping_before_event
        self.received = []          # requestType reçus, dans l'ordre
        self.identify = None
        self.pongs = 0
        self.record_active = False
        self.stream_active = False
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(1)
        self.port = self._listener.getsockname()[1]
        self._conn = None

    # -- trames serveur (non masquées) / lecture trames client (masquées)
    def _send_frame(self, opcode, payload: bytes, fin=True):
        length = len(payload)
        head = bytes([(0x80 if fin else 0) | opcode])
        if length < 126:
            head += bytes([length])
        elif length < 65536:
            head += bytes([126]) + struct.pack("!H", length)
        else:
            head += bytes([127]) + struct.pack("!Q", length)
        self._conn.sendall(head + payload)

    def _send_json(self, op, data):
        self._send_frame(1, json.dumps({"op": op, "d": data}).encode())

    def _recv_exact(self, n):
        data = b""
        while len(data) < n:
            chunk = self._conn.recv(n - len(data))
            if not chunk:
                raise ConnectionError("client parti")
            data += chunk
        return data

    def _recv_message(self):
        payload = b""
        while True:
            b0, b1 = self._recv_exact(2)
            fin, opcode = bool(b0 & 0x80), b0 & 0x0F
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if b1 & 0x80 else b"\0" * 4
            raw = self._recv_exact(length) if length else b""
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(raw))
            if opcode == 8:
                raise ConnectionError("fermeture client")
            if opcode == 9:
                self._send_frame(10, data)
                continue
            if opcode == 10:
                self.pongs += 1
                continue
            payload += data
            if fin:
                return payload.decode()

    def run(self):
        try:
            self._serve()
        except (ConnectionError, OSError):
            pass
        finally:
            for sock in (self._conn, self._listener):
                if sock is not None:
                    with contextlib.suppress(OSError):
                        sock.close()

    def _serve(self):
        self._conn, _ = self._listener.accept()
        self._conn.settimeout(10)
        request = b""
        while b"\r\n\r\n" not in request:
            chunk = self._conn.recv(4096)
            if not chunk:
                return
            request += chunk
        key = next(line.split(":", 1)[1].strip()
                   for line in request.decode("latin-1").split("\r\n")
                   if line.lower().startswith("sec-websocket-key"))
        accept = base64.b64encode(
            hashlib.sha1((key + _GUID).encode()).digest()).decode()
        if self.bad_accept:
            accept = base64.b64encode(b"mauvais-accept-000").decode()
        self._conn.sendall((
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n"
            "Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())

        hello = {"obsWebSocketVersion": "5.5.2", "rpcVersion": 1}
        if self.password is not None:
            hello["authentication"] = {"challenge": CHALLENGE, "salt": SALT}
        self._send_json(0, hello)

        identify = json.loads(self._recv_message())
        self.identify = identify["d"]
        if self.password is not None:
            expected = compute_authentication(self.password, SALT, CHALLENGE)
            if self.identify.get("authentication") != expected:
                self._send_frame(8, struct.pack("!H", 4009))
                return
        self._send_json(2, {"negotiatedRpcVersion": 1})

        while True:
            msg = json.loads(self._recv_message())
            data = msg["d"]
            request_type = data["requestType"]
            self.received.append(request_type)
            if request_type in self.event_before:
                self._send_event()
            result, code, response = self._handle(request_type)
            self._send_json(7, {
                "requestType": request_type,
                "requestId": data["requestId"],
                "requestStatus": {"result": result, "code": code,
                                  **({"comment": response} if not result else {})},
                **({"responseData": response} if result else {}),
            })

    def _send_event(self):
        if self.ping_before_event:
            self._send_frame(9, b"ping-test")
        text = json.dumps({"op": 5, "d": {
            "eventType": "RecordStateChanged", "eventIntent": 64,
            "eventData": {"outputActive": True,
                          "outputState": "OBS_WEBSOCKET_OUTPUT_STARTED"}}}).encode()
        if self.fragment_event:
            cut = len(text) // 2
            self._send_frame(1, text[:cut], fin=False)
            self._send_frame(0, text[cut:], fin=True)
        else:
            self._send_frame(1, text)

    def _handle(self, request_type):
        if request_type in self.fail_requests:
            code, comment = self.fail_requests[request_type]
            return False, code, comment
        if request_type == "GetVersion":
            return True, 100, {"obsVersion": "31.0.0",
                               "obsWebSocketVersion": "5.5.2", "rpcVersion": 1,
                               "platform": "linux"}
        if request_type == "GetRecordStatus":
            return True, 100, {"outputActive": self.record_active,
                               "outputPaused": False,
                               "outputTimecode": "00:00:03.000",
                               "outputDuration": 3000, "outputBytes": 12345}
        if request_type == "GetStreamStatus":
            return True, 100, {"outputActive": self.stream_active,
                               "outputReconnecting": False,
                               "outputTimecode": "00:00:05.000",
                               "outputDuration": 5000, "outputCongestion": 0.01,
                               "outputBytes": 99999, "outputSkippedFrames": 2,
                               "outputTotalFrames": 300}
        if request_type == "GetSceneList":
            return True, 100, {"currentProgramSceneName": "Scène 1",
                               "currentPreviewSceneName": None,
                               "scenes": [{"sceneName": "Scène 1", "sceneIndex": 0},
                                          {"sceneName": "Caméra", "sceneIndex": 1}]}
        if request_type == "StartRecord":
            self.record_active = True
        elif request_type == "StopRecord":
            self.record_active = False
            return True, 100, {"outputPath": "/tmp/faux/enregistrement.mkv"}
        elif request_type == "StartStream":
            self.stream_active = True
        elif request_type == "StopStream":
            self.stream_active = False
        return True, 100, {}


@contextlib.contextmanager
def obs_password_env(value):
    """Pose/retire YOURCUT_OBS_PASSWORD sans toucher au reste de l'env."""
    with mock.patch.dict(os.environ, {}, clear=False):
        if value is None:
            os.environ.pop("YOURCUT_OBS_PASSWORD", None)
        else:
            os.environ["YOURCUT_OBS_PASSWORD"] = value
        yield


class ClientTestCase(unittest.TestCase):
    def start_server(self, **kwargs):
        server = FakeObsServer(**kwargs)
        server.start()
        self.addCleanup(server.join, 2)
        return server

    def connect(self, server, password=TEST_PASSWORD):
        client = ObsClient("127.0.0.1", server.port)
        with obs_password_env(password):
            client.connect()
        self.addCleanup(client.close)
        return client


class ConnectionTests(ClientTestCase):
    def test_sans_auth_lectures_typees(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        self.assertNotIn("authentication", server.identify)
        version = client.version()
        self.assertEqual(version.obs_version, "31.0.0")
        self.assertEqual(version.rpc_version, 1)
        status = client.record_status()
        self.assertFalse(status.active)
        self.assertEqual(status.bytes_written, 12345)
        scenes = client.scene_list()
        self.assertEqual(scenes.current_program_scene, "Scène 1")
        self.assertEqual([s.name for s in scenes.scenes], ["Scène 1", "Caméra"])
        client.set_program_scene("Caméra")
        self.assertIn("SetCurrentProgramScene", server.received)

    def test_avec_auth_via_env_secret_jamais_expose(self):
        server = self.start_server(password=TEST_PASSWORD)
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        logger = logging.getLogger("yourcut.engines.obs.client")
        logger.addHandler(Capture())
        logger.setLevel(logging.DEBUG)
        self.addCleanup(logger.removeHandler, logger.handlers[-1])
        client = self.connect(server)
        client.start_stream(approve_stream("Nlox"))
        client.stop_stream()
        auth_value = compute_authentication(TEST_PASSWORD, SALT, CHALLENGE)
        logs = "\n".join(records)
        self.assertNotIn(TEST_PASSWORD, logs)
        self.assertNotIn(auth_value, logs)
        self.assertNotIn(TEST_PASSWORD, repr(client))
        self.assertEqual(server.identify["authentication"], auth_value)

    def test_auth_exigee_sans_env_refusee(self):
        server = self.start_server(password=TEST_PASSWORD)
        client = ObsClient("127.0.0.1", server.port)
        with obs_password_env(None):
            with self.assertRaises(ObsAuthError) as ctx:
                client.connect()
        self.assertIn("YOURCUT_OBS_PASSWORD", str(ctx.exception))
        self.assertIsNone(server.identify)  # aucun Identify envoyé

    def test_mauvais_mot_de_passe_4009(self):
        server = self.start_server(password=TEST_PASSWORD)
        client = ObsClient("127.0.0.1", server.port)
        with obs_password_env("mauvais-mdp-de-test"):
            with self.assertRaises(ObsAuthError) as ctx:
                client.connect()
        self.assertNotIn("mauvais-mdp-de-test", str(ctx.exception))

    def test_handshake_accept_invalide_refuse(self):
        server = self.start_server(bad_accept=True)
        client = ObsClient("127.0.0.1", server.port)
        with self.assertRaises(ObsProtocolError):
            client.connect()

    def test_hote_distant_refuse_par_defaut(self):
        with self.assertRaises(ObsConnectionError):
            ObsClient("192.168.1.50", 4455)
        with self.assertRaises(ObsConnectionError):  # distant en clair
            ObsClient("192.168.1.50", 4455, allow_remote=True)
        ObsClient("192.168.1.50", 4455, allow_remote=True, use_tls=True)
        ObsClient("localhost", 4455)

    def test_parametres_invalides(self):
        for kwargs in ({"host": "http://x"}, {"port": 0}, {"port": 70000},
                       {"password_env": "minuscule"}, {"password_env": "A B"}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                ObsClient(**kwargs)


class ApprovalEnforcementTests(ClientTestCase):
    def test_direct_sans_approbation_refuse_rien_envoye(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        for bad in (None, approve_record("Nlox"), "oui", True):
            with self.assertRaises(ObsApprovalRequired, msg=repr(bad)):
                client.start_stream(bad)
        self.assertNotIn("StartStream", server.received)
        self.assertFalse(server.stream_active)

    def test_enregistrement_avec_approbation_direct_refuse(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        with self.assertRaises(ObsApprovalRequired):
            client.start_record(approve_stream("Nlox"))
        self.assertNotIn("StartRecord", server.received)

    def test_direct_approuve_usage_unique(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        approval = approve_stream("Nlox")
        client.start_stream(approval)
        self.assertTrue(server.stream_active)
        self.assertTrue(client.stream_status().active)
        client.stop_stream()  # arrêt sans approbation
        self.assertFalse(server.stream_active)
        with self.assertRaises(ObsApprovalRequired):  # rejeu refusé
            client.start_stream(approval)
        self.assertEqual(server.received.count("StartStream"), 1)

    def test_approbation_expiree_refusee_rien_envoye(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        approval = approve_stream("Nlox", ttl_s=60)
        approval._expires_at -= 3600
        with self.assertRaises(ObsApprovalRequired):
            client.start_stream(approval)
        self.assertNotIn("StartStream", server.received)

    def test_enregistrement_approuve_puis_arret_libre(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        client.start_record(approve_record("Nlox"))
        self.assertTrue(client.record_status().active)
        path = client.stop_record()
        self.assertEqual(path, "/tmp/faux/enregistrement.mkv")
        self.assertFalse(server.record_active)

    def test_double_demarrage_refuse_sans_consumer_approbation(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        client.start_stream(approve_stream("Nlox"))
        approval = approve_stream("Nlox")
        with self.assertRaises(ObsStateError):
            client.start_stream(approval)
        approval._check()  # toujours valide : non consommée
        self.assertEqual(server.received.count("StartStream"), 1)

    def test_reprise_enregistrement_exige_approbation(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        with self.assertRaises(ObsApprovalRequired):
            client.resume_record(None)
        client.resume_record(approve_record("Nlox"))
        self.assertIn("ResumeRecord", server.received)


class RobustnessTests(ClientTestCase):
    def test_evenement_pendant_requete_mis_en_file(self):
        server = self.start_server(password=None, event_before={"GetVersion"},
                                   fragment_event=True, ping_before_event=True)
        client = self.connect(server, password=None)
        client.version()  # événement fragmenté + ping avant la réponse
        events = client.poll_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "RecordStateChanged")
        self.assertTrue(events[0].data["outputActive"])
        self.assertEqual(client.poll_events(), [])
        client.version()  # force un aller-retour pour laisser le pong arriver
        self.assertGreaterEqual(server.pongs, 1)

    def test_erreur_requete_typee_commentaire_borne(self):
        server = self.start_server(
            password=None,
            fail_requests={"StartStream": (500, "échec\x00\x1f" + "x" * 500)})
        client = self.connect(server, password=None)
        with self.assertRaises(ObsRequestError) as ctx:
            client.start_stream(approve_stream("Nlox"))
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertLess(len(str(ctx.exception)), 300)
        self.assertNotIn("\x00", str(ctx.exception))

    def test_nom_scene_valide(self):
        server = self.start_server(password=None)
        client = self.connect(server, password=None)
        for bad in ("", "a\nb", "x" * 300, None):
            with self.assertRaises(ValueError):
                client.set_program_scene(bad)
        self.assertNotIn("SetCurrentProgramScene", server.received)

    def test_requete_sans_connexion(self):
        client = ObsClient("127.0.0.1", 4455)
        with self.assertRaises(ObsStateError):
            client.version()


if __name__ == "__main__":
    unittest.main()
