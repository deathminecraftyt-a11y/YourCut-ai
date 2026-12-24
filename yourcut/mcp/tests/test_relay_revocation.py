"""Contrat relais tâche 12c : révocation d'appareil + appairage réel
préparé (docs/plan-concret/tache-12c-revocation.md).

Aucun réseau réel : un faux serveur conforme à la spec (claim/poll/
revoke, erreurs HTTP typées) prouve le comportement client attendu
le jour du déploiement. Le MCP live n'expose toujours aucun
yourcut.* : rien ici ne prétend une preuve live.
"""
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from yourcut.mcp import relay
from yourcut.mcp.relay import RelayError
from yourcut.mcp.relay_service import RelayService
from yourcut.mcp.system_vault import SystemVault
from yourcut.mcp.tests.test_system_vault import FakeRunner


class FakeResponse:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode()

    def read(self, n=-1):
        return self._raw if n < 0 else self._raw[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(status, payload):
    return urllib.error.HTTPError(
        "https://exemple.test/x", status, "err", {},
        io.BytesIO(json.dumps(payload).encode()))


class FakeServer:
    """Serveur conforme au contrat 12c (en mémoire, aucun réseau)."""

    def __init__(self):
        self.requests = []
        self.revoked = False
        self.command = None

    def open(self, req, timeout=30):
        body = json.loads(req.data.decode())
        auth = req.headers.get("Authorization")
        self.requests.append((req.full_url, body, auth))
        path = req.full_url
        if path.endswith("/yourcut/pair/claim"):
            if body["code"] == "EXPIRE":
                raise http_error(410, {"error": {"code": "pairing_code_expired"}})
            if body["code"] != "CODE-1234":
                raise http_error(401, {"error": {"code": "pairing_code_invalid",
                                                 "message": "/chemin/secret"}})
            assert body["capabilities"] == relay.CAPABILITIES
            return FakeResponse({"device_id": "yc_1",
                                 "device_token": "jeton-secret"})
        if auth != "Bearer jeton-secret":
            raise http_error(401, {"error": {"code": "unauthorized"}})
        if path.endswith("/yourcut/device/revoke"):
            if self.revoked:
                raise http_error(410, {"error": {"code": "device_revoked"}})
            self.revoked = True
            return FakeResponse({"status": "revoked",
                                 "device_id": body["device_id"]})
        if path.endswith("/yourcut/device/poll"):
            if self.revoked:
                raise http_error(403, {"error": {"code": "device_revoked"}})
            return FakeResponse({"command": self.command})
        if path.endswith("/yourcut/device/result"):
            if self.revoked:
                raise http_error(403, {"error": {"code": "device_revoked"}})
            return FakeResponse({"status": "recorded"})
        raise AssertionError(path)


def make_service(tmp, server):
    vault = SystemVault(platform="linux", runner=FakeRunner(),
                        which=lambda name: "/usr/bin/secret-tool")
    return RelayService(
        tmp, vault=vault, sleep_fn=lambda s: None,
        claim_fn=lambda code, device_name: relay.claim(
            code, device_name=device_name, opener=server.open),
        revoke_fn=lambda device_id, token: relay.revoke(
            device_id, token, opener=server.open),
        poll_fn=lambda device_id, token, execute, **kw: relay.poll_once(
            device_id, token, execute, opener=server.open, **kw))


class RevocationContractTests(unittest.TestCase):
    def test_appairage_puis_revocation_serveur_bout_en_bout(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = FakeServer()
            svc = make_service(tmp, server)
            self.assertEqual(svc.pair("CODE-1234"),
                             {"status": "paired", "device_id": "yc_1",
                              "subject_bound": False,
                              "subject_fingerprint": None})
            self.assertEqual(svc.status()["revocation"], "not_checked")
            result = svc.revoke()
            self.assertEqual(result["status"], "revoked")
            self.assertEqual(result["server_revocation"], "performed")
            self.assertTrue(result["vault_entry_removed"])
            self.assertFalse(svc.status()["paired"])
            self.assertFalse(Path(tmp, "quantum-connection.json").exists())
            # Le jeton n'a circulé qu'en en-tête Authorization.
            self.assertNotIn("jeton-secret", json.dumps(
                [body for _, body, _ in server.requests]))

    def test_revocation_deja_faite_cote_serveur(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = FakeServer()
            svc = make_service(tmp, server)
            svc.pair("CODE-1234")
            server.revoked = True  # révoqué depuis le compte Quantum
            result = svc.revoke()
            self.assertEqual(result["server_revocation"], "already_revoked")
            self.assertFalse(svc.status()["paired"])

    def test_serveur_injoignable_rien_efface_sauf_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = FakeServer()
            svc = make_service(tmp, server)
            svc.pair("CODE-1234")

            def down(device_id, token):
                raise RelayError("http_error")
            svc._revoke = down
            result = svc.revoke()
            self.assertEqual(result["status"], "still_paired")
            self.assertEqual(result["server_revocation"], "not_performed")
            self.assertTrue(svc.status()["paired"])  # réessayable
            result = svc.revoke(force_local=True)
            self.assertEqual(result["server_revocation"],
                             "not_performed_local_only")
            self.assertFalse(svc.status()["paired"])

    def test_poll_revoque_terminal_aucune_commande_executee(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = FakeServer()
            svc = make_service(tmp, server)
            svc.pair("CODE-1234")
            server.revoked = True
            executed = []
            with self.assertRaises(RelayError) as cm:
                svc.poll_loop(lambda a, args: executed.append(a) or {},
                              max_cycles=5)
            self.assertEqual(cm.exception.code, "device_revoked")
            self.assertEqual(executed, [])
            self.assertFalse(svc.status()["paired"])  # coffre+état effacés

    def test_poll_corps_revoked_200_commande_ignoree(self):
        def opener(req, timeout=30):
            return FakeResponse({"revoked": True, "command": {
                "command_id": "c1", "action": "project_list", "args": {}}})
        executed = []
        with self.assertRaises(RelayError) as cm:
            relay.poll_once("yc_1", "t",
                            lambda a, args: executed.append(a) or {},
                            opener=opener)
        self.assertEqual(cm.exception.code, "device_revoked")
        self.assertEqual(executed, [])

    def test_reappairage_refuse_sans_bruler_le_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = FakeServer()
            svc = make_service(tmp, server)
            svc.pair("CODE-1234")
            before = len(server.requests)
            with self.assertRaises(RelayError) as cm:
                svc.pair("CODE-1234")
            self.assertEqual(cm.exception.code, "already_paired")
            self.assertEqual(len(server.requests), before)  # aucun réseau

    def test_codes_appairage_types_sans_fuite(self):
        server = FakeServer()
        with self.assertRaises(RelayError) as cm:
            relay.claim("MAUVAIS", opener=server.open)
        self.assertEqual(cm.exception.code, "pairing_code_invalid")
        self.assertNotIn("secret", str(cm.exception))
        with self.assertRaises(RelayError) as cm:
            relay.claim("EXPIRE", opener=server.open)
        self.assertEqual(cm.exception.code, "pairing_code_expired")

    def test_erreur_http_inconnue_assainie(self):
        def opener(req, timeout=30):
            raise http_error(500, {"error": {"code": "boom /etc/passwd"}})
        with self.assertRaises(RelayError) as cm:
            relay.revoke("yc_1", "t", opener=opener)
        self.assertEqual(cm.exception.code, "http_error")

    def test_revoke_sans_appairage_honnete(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = make_service(tmp, FakeServer())
            result = svc.revoke()
            self.assertEqual(result["server_revocation"],
                             "not_performed_not_paired")


if __name__ == "__main__":
    unittest.main()
