"""Tests unitaires du protocole obs-websocket v5 et des approbations.

Aucun réseau : fonctions pures de protocol.py + modèle d'approbation.
"""
import base64
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.obs.protocol import (build_identify, build_request,
                                          compute_authentication, parse_hello,
                                          parse_message)
from yourcut.engines.obs.types import (DEFAULT_SUBSCRIPTIONS, ObsApprovalRequired,
                                       ObsProtocolError, OpCode, RecordApproval,
                                       StreamApproval, approve_record,
                                       approve_stream)


class AuthenticationTests(unittest.TestCase):
    def test_vecteur_conforme_spec_v5(self):
        # Recalcul indépendant selon la spec obs-websocket v5.
        password, salt, challenge = "faux-mdp-test", "sel-test", "defi-test"
        secret = base64.b64encode(
            hashlib.sha256((password + salt).encode()).digest()).decode()
        expected = base64.b64encode(
            hashlib.sha256((secret + challenge).encode()).digest()).decode()
        self.assertEqual(
            compute_authentication(password, salt, challenge), expected)

    def test_identify_sans_auth_ne_contient_aucun_secret(self):
        msg = json.loads(build_identify(None, DEFAULT_SUBSCRIPTIONS))
        self.assertEqual(msg["op"], 1)
        self.assertNotIn("authentication", msg["d"])
        self.assertEqual(msg["d"]["rpcVersion"], 1)

    def test_identify_avec_auth(self):
        msg = json.loads(build_identify("aGFzaA==", DEFAULT_SUBSCRIPTIONS))
        self.assertEqual(msg["d"]["authentication"], "aGFzaA==")


class ParseMessageTests(unittest.TestCase):
    def test_message_valide(self):
        op, data = parse_message('{"op": 5, "d": {"eventType": "X"}}')
        self.assertIs(op, OpCode.EVENT)
        self.assertEqual(data["eventType"], "X")

    def test_messages_malformes_refuses_sans_recopie(self):
        for bad in ("pas du json", "[]", '{"op": "6", "d": {}}',
                    '{"op": true, "d": {}}', '{"op": 6}',
                    '{"op": 6, "d": []}', '{"op": 99, "d": {}}'):
            with self.assertRaises(ObsProtocolError, msg=bad):
                parse_message(bad)

    def test_hello_avec_et_sans_auth(self):
        version, rpc, auth = parse_hello(
            {"obsWebSocketVersion": "5.5.2", "rpcVersion": 1})
        self.assertEqual((version, rpc, auth), ("5.5.2", 1, None))
        _, _, auth = parse_hello({
            "obsWebSocketVersion": "5.5.2", "rpcVersion": 1,
            "authentication": {"challenge": "c", "salt": "s"}})
        self.assertEqual(auth, ("c", "s"))

    def test_hello_malforme_refuse(self):
        for bad in ({}, {"obsWebSocketVersion": "5", "rpcVersion": 0},
                    {"obsWebSocketVersion": "5", "rpcVersion": 1,
                     "authentication": {"challenge": "c"}},
                    {"obsWebSocketVersion": "x" * 9999, "rpcVersion": 1}):
            with self.assertRaises(ObsProtocolError):
                parse_hello(bad)

    def test_build_request_ids_uniques(self):
        id1, text1 = build_request("GetVersion")
        id2, _ = build_request("GetVersion")
        self.assertNotEqual(id1, id2)
        msg = json.loads(text1)
        self.assertEqual(msg["d"]["requestId"], id1)
        self.assertNotIn("requestData", msg["d"])


class ApprovalTests(unittest.TestCase):
    def test_types_non_interchangeables(self):
        self.assertNotIsInstance(approve_record("Nlox"), StreamApproval)
        self.assertNotIsInstance(approve_stream("Nlox"), RecordApproval)

    def test_usage_unique(self):
        approval = approve_stream("Nlox")
        approval._consume()
        with self.assertRaises(ObsApprovalRequired):
            approval._consume()

    def test_expiration(self):
        approval = approve_record("Nlox", ttl_s=60)
        approval._expires_at -= 3600  # simule l'écoulement du temps
        with self.assertRaises(ObsApprovalRequired):
            approval._check()

    def test_parametres_bornes(self):
        for bad_by in ("", "  ", "a\nb", "x" * 200, None):
            with self.assertRaises(ValueError):
                approve_record(bad_by)
        for bad_ttl in (0, -5, 10_000, "60", True):
            with self.assertRaises(ValueError):
                approve_stream("Nlox", ttl_s=bad_ttl)


if __name__ == "__main__":
    unittest.main()
