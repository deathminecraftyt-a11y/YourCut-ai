"""YourCut cloud sans machine : bootstrap secrets + santé sans fuite."""

import json
import os
import stat
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from yourcut.mcp.cloud_relay import (CloudConfig, _handler, bootstrap,
                                     health_payload)
from yourcut.mcp.relay import RelayError
from yourcut.mcp.relay_daemon import FileVault
from yourcut.mcp.relay_service import RelayService


class FakeService:
    def __init__(self, paired=False, pair_error=None):
        self._paired = paired
        self._pair_error = pair_error
        self.pair_calls = []

    def status(self):
        return {"paired": self._paired,
                "device_id": "ycdev_cloud" if self._paired else None}

    def pair(self, code, device_name="YourCut local"):
        self.pair_calls.append((code, device_name))
        if self._pair_error:
            raise RelayError(self._pair_error)
        self._paired = True
        return {"status": "paired", "device_id": "ycdev_cloud"}


class TestCloudRelay(unittest.TestCase):
    def config(self, tmp, **kw):
        return CloudConfig(state_dir=Path(tmp) / "state",
                           root=Path(tmp) / "projects", **kw)

    def test_sans_secret_attente_honnete(self):
        with tempfile.TemporaryDirectory() as tmp:
            boot = bootstrap(self.config(tmp), service=FakeService())
            self.assertEqual(boot["status"], "waiting_pairing")
            self.assertIsNone(boot["device_id"])

    def test_code_appairage_unique(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = FakeService()
            boot = bootstrap(self.config(tmp, pairing_code="ABCD-1234"),
                             service=fake)
            self.assertEqual(boot["status"], "paired")
            self.assertEqual(fake.pair_calls,
                             [("ABCD-1234", "YourCut (cloud)")])

    def test_code_expire_echec_honnete_sans_fuite(self):
        with tempfile.TemporaryDirectory() as tmp:
            boot = bootstrap(
                self.config(tmp, pairing_code="ABCD-1234"),
                service=FakeService(pair_error="pairing_expired"))
            self.assertEqual(boot["status"], "pairing_failed")
            self.assertEqual(boot["error"], "pairing_expired")
            self.assertNotIn("ABCD-1234", json.dumps(boot))

    def test_adoption_depuis_secrets_reel(self):
        # Vrai RelayService + coffre fichier : réinjection après
        # redéploiement sur disque éphémère.
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self.config(tmp, device_id="ycdev_cloud",
                              device_token="jeton-test-non-secret")
            boot = bootstrap(cfg)
            self.assertEqual(boot["status"], "adopted")
            service = RelayService(cfg.state_dir,
                                   vault=FileVault(cfg.state_dir))
            status = service.status()
            self.assertTrue(status["paired"])
            self.assertEqual(status["device_id"], "ycdev_cloud")
            token_file = cfg.state_dir / "device-token"
            self.assertEqual(stat.S_IMODE(token_file.stat().st_mode), 0o600)
            self.assertNotIn("jeton-test", json.dumps(boot))
            # Deuxième démarrage (disque conservé) : déjà appairé.
            self.assertEqual(bootstrap(cfg)["status"], "paired")

    def test_adoption_autre_appareil_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self.config(tmp, device_id="ycdev_a",
                              device_token="jeton-a")
            bootstrap(cfg)
            cfg2 = self.config(tmp, device_id="ycdev_b",
                               device_token="jeton-b")
            boot = bootstrap(cfg2)
            self.assertEqual(boot["status"], "pairing_failed")
            self.assertEqual(boot["error"], "already_paired")

    def test_sante_http_sans_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self.config(tmp, device_token="ne-doit-pas-fuiter")
            boot = {"status": "adopted", "device_id": "ycdev_cloud",
                    "error": None}
            payload = health_payload(cfg, boot, lambda: True)
            self.assertEqual(payload["status"], "online")
            self.assertNotIn("ne-doit-pas-fuiter", json.dumps(payload))
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), _handler(cfg, boot, lambda: True))
            threading.Thread(target=server.serve_forever,
                             daemon=True).start()
            try:
                port = server.server_address[1]
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/health",
                        timeout=5) as resp:
                    body = json.loads(resp.read())
                self.assertEqual(body["service"], "yourcut-cloud")
                self.assertTrue(body["relay_alive"])
            finally:
                server.shutdown()

    def test_config_env(self):
        cfg = CloudConfig.from_env({
            "PORT": "10000", "YOURCUT_PAIRING_CODE": " ABCD-1234 ",
            "YOURCUT_CLOUD_HOME": "/data/yc",
            "YOURCUT_CLOUD_RELAY": "off"})
        self.assertEqual(cfg.port, 10000)
        self.assertEqual(cfg.pairing_code, "ABCD-1234")
        self.assertEqual(cfg.state_dir, Path("/data/yc/state"))
        self.assertFalse(cfg.relay_enabled)
        self.assertNotIn("ABCD", repr(cfg.device_name))



class TestLogTerminal(unittest.TestCase):
    def test_logs_relay_et_cloud_sans_controle_brut(self):
        import io
        from contextlib import redirect_stdout
        from yourcut.mcp import cloud_relay, relay_daemon
        for module, prefix in ((cloud_relay, "yourcut-cloud"),
                               (relay_daemon, "yourcut-relay")):
            out = io.StringIO()
            with redirect_stdout(out):
                module._log("device yc\x1b[2J\u202e\u009b31m\rforge")
            text = out.getvalue()
            self.assertIn(prefix, text)
            for raw in ("\x1b", "\r", "\u202e", "\u009b"):
                self.assertNotIn(raw, text)
            self.assertIn("<U+001B>", text)

if __name__ == "__main__":
    unittest.main()
