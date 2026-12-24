"""Relais toujours actif : coffre fichier 0600, racine init, statut."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.relay_daemon import (
    FileVault, _heartbeat_payload, choose_vault, ensure_root, main)
from yourcut.mcp.system_vault import VaultError


class FileVaultTests(unittest.TestCase):
    def test_store_load_delete_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            vault = FileVault(state)
            self.assertEqual(vault.backend_name(), "file-0600")
            self.assertIsNone(vault.load("device-token"))
            vault.store("device-token", "jeton-test-0123456789")
            token_file = state / "device-token"
            self.assertEqual(stat.S_IMODE(token_file.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)
            self.assertEqual(vault.load("device-token"),
                             "jeton-test-0123456789")
            self.assertTrue(vault.delete("device-token"))
            self.assertIsNone(vault.load("device-token"))
            self.assertFalse(vault.delete("device-token"))

    def test_secret_invalide_refuse_sans_fuite(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = FileVault(Path(tmp))
            with self.assertRaises(VaultError) as ctx:
                vault.store("device-token", "mauvais\nsecret")
            self.assertNotIn("mauvais", str(ctx.exception))

    def test_choose_vault_file_explicite(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsInstance(choose_vault(tmp, "file"), FileVault)


class EnsureRootTests(unittest.TestCase):
    def test_init_if_empty_cree_un_vrai_projet_listable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = ensure_root(Path(tmp) / "projets", init_if_empty=True)
            from yourcut.core.read_tools import ReadTools
            listing = ReadTools(root).project_list()
            self.assertEqual(listing["total"], 1)
            self.assertIn("relais", listing["projects"][0]["name"])
            # Idempotent : pas de deuxième projet au redémarrage.
            ensure_root(root, init_if_empty=True)
            self.assertEqual(ReadTools(root).project_list()["total"], 1)

    def test_sans_init_racine_vide_honnete(self):
        # Vague 2 : racine existante sans bundle = liste vide
        # honnête (total 0), plus yourcut_not_linked.
        with tempfile.TemporaryDirectory() as tmp:
            root = ensure_root(Path(tmp) / "projets")
            from yourcut.core.read_tools import ReadTools
            listing = ReadTools(root).project_list()
            self.assertEqual(listing["projects"], [])
            self.assertEqual(listing["total"], 0)


class DaemonCliTests(unittest.TestCase):
    def test_status_non_appaire_sans_secret(self):
        import io
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(["--state-dir", tmp, "--vault", "file",
                           "--root", str(Path(tmp) / "projets"), "status"])
            self.assertEqual(rc, 0)
            status = json.loads(out.getvalue())
            self.assertFalse(status["paired"])
            self.assertEqual(status["vault_backend"], "file-0600")
            self.assertGreater(status["capabilities_count"], 0)
            self.assertIn("project_list", status["capabilities"])

    def test_run_non_appaire_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc = main(["--state-dir", tmp, "--vault", "file",
                       "--root", str(Path(tmp) / "projets"),
                       "run", "--max-cycles", "1"])
            self.assertEqual(rc, 2)


class HeartbeatWarningCycle16Tests(unittest.TestCase):
    # F3 : motif allowliste dans heartbeat.json, invente jete, nominal
    # sans cle warning (lecteurs existants inchanges).
    def test_warning_allowliste_et_nominal(self):
        payload = _heartbeat_payload(
            {"cycles": 3, "failed": 1, "last_status": "failed",
             "relay_warning": "subject_hash_unavailable",
             "relay_warnings": ["subject_hash_unavailable", "invente"]},
            cycles=10, device_id="yc_1", now=1_800_000_000.9)
        self.assertEqual(payload["cycles"], 13)
        self.assertEqual(payload["relay_warning"],
                         "subject_hash_unavailable")
        self.assertEqual(payload["relay_warnings"],
                         ["subject_hash_unavailable"])
        nominal = _heartbeat_payload({}, cycles=0, device_id="yc_1", now=1)
        self.assertNotIn("relay_warning", nominal)
        self.assertEqual(nominal["last_status"], "starting")

if __name__ == "__main__":
    unittest.main()
