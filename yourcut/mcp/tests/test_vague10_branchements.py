"""Vague 10 : heartbeat honnête + cap lanceur SoundCraft.

- ``poll_loop(on_cycle=...)`` notifie chaque cycle, erreurs comprises,
  pour que ``heartbeat.json`` soit écrit pendant le régime normal
  (avant : seulement au retour de la boucle, donc ``heartbeat_age_s``
  nul/périmé alors que l'appareil pollait).
- ``health_payload`` calcule l'âge depuis l'horodatage ``at`` du
  fichier, repli mtime, absent = None honnête.
- Cap lanceur SoundCraft : sémaphore 2 processus, attente bornée puis
  refus typé ``engine_busy`` ; plafond de taille des arguments ;
  catalogue commandes mis en cache par binaire (lecture coûteuse).
"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp import soundcraft_tools
from yourcut.mcp.cloud_relay import CloudConfig, health_payload
from yourcut.mcp.soundcraft_tools import SoundcraftError
from yourcut.mcp.tests.test_relay_service import make_service


class HeartbeatCycleTests(unittest.TestCase):
    def _paired(self, tmp, poll_fn):
        svc, _ = make_service(
            tmp, claim_fn=lambda code, device_name: {
                "device_id": "yc_1", "device_token": "t"},
            poll_fn=poll_fn)
        svc.pair("CODE-1234")
        return svc

    def test_on_cycle_chaque_cycle_erreurs_comprises(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcomes = iter([{"status": "done"}, RuntimeError("down"),
                             {"status": "idle"}])

            def poll(device_id, token, execute, **kw):
                item = next(outcomes)
                if isinstance(item, Exception):
                    raise item
                return item

            svc = self._paired(tmp, poll)
            seen = []
            result = svc.poll_loop(lambda a, args: {}, max_cycles=3,
                                   on_cycle=seen.append)
            self.assertEqual(result["cycles"], 3)
            self.assertEqual([s["last_status"] for s in seen],
                             ["done", "error", "idle"])
            self.assertEqual(seen[-1]["errors"], 1)
            self.assertEqual(seen[-1]["cycles"], 3)

    def test_on_cycle_exception_jamais_fatale(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = self._paired(
                tmp, lambda d, t, e, **kw: {"status": "idle"})

            def boom(stats):
                raise RuntimeError("disque plein")

            result = svc.poll_loop(lambda a, args: {}, max_cycles=2,
                                   on_cycle=boom)
            self.assertEqual(result["cycles"], 2)


class HealthHeartbeatTests(unittest.TestCase):
    def _config(self, tmp):
        return CloudConfig(state_dir=Path(tmp) / "state",
                           root=Path(tmp) / "projects")

    def test_age_depuis_horodatage_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._config(tmp)
            cfg.state_dir.mkdir(parents=True)
            (cfg.state_dir / "heartbeat.json").write_text(json.dumps(
                {"at": int(time.time()) - 42, "cycles": 7}),
                encoding="utf-8")
            payload = health_payload(
                cfg, {"status": "adopted", "device_id": "d",
                      "error": None}, lambda: True)
            self.assertGreaterEqual(payload["heartbeat_age_s"], 42)
            self.assertLess(payload["heartbeat_age_s"], 50)

    def test_absent_age_none_honnete(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = health_payload(
                self._config(tmp),
                {"status": "waiting_pairing", "device_id": None,
                 "error": None}, lambda: False)
            self.assertIsNone(payload["heartbeat_age_s"])

    def test_contenu_illisible_repli_mtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._config(tmp)
            cfg.state_dir.mkdir(parents=True)
            (cfg.state_dir / "heartbeat.json").write_text(
                "pas du json", encoding="utf-8")
            payload = health_payload(
                cfg, {"status": "adopted", "device_id": "d",
                      "error": None}, lambda: True)
            self.assertIsNotNone(payload["heartbeat_age_s"])
            self.assertLess(payload["heartbeat_age_s"], 10)


class CapLanceurSoundcraftTests(unittest.TestCase):
    def test_args_trop_volumineux_refus_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SoundcraftError) as cm:
                soundcraft_tools._run_cli(
                    ["run", "--cmd", "x=" + "a" * (1024 * 1024 + 1)],
                    cwd=Path(tmp))
            self.assertEqual(cm.exception.code, "invalid_argument")

    def test_saturation_refus_engine_busy(self):
        sem = soundcraft_tools._ENGINE_SEMAPHORE
        acquired = [sem.acquire(blocking=False)
                    for _ in range(soundcraft_tools._MAX_ENGINE_PROCS)]
        try:
            self.assertTrue(all(acquired))
            with tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(soundcraft_tools,
                                      "_ENGINE_WAIT_S", 0.05):
                with self.assertRaises(SoundcraftError) as cm:
                    soundcraft_tools._run_cli(["commands", "--json"],
                                              cwd=Path(tmp))
                self.assertEqual(cm.exception.code, "engine_busy")
        finally:
            for ok in acquired:
                if ok:
                    sem.release()

    def test_catalogue_commandes_cache_par_binaire(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "soundcraft-cli"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            calls = []

            def fake_run(args, *, cwd):
                calls.append(args)
                return json.dumps([{"id": "a"}, {"id": "midi_export"}])

            soundcraft_tools._CATALOG_CACHE.pop("commands_key", None)
            soundcraft_tools._CATALOG_CACHE.pop("commands", None)
            try:
                with mock.patch.object(soundcraft_tools, "_binary",
                                       lambda: fake_bin), \
                        mock.patch.object(soundcraft_tools, "_run_cli",
                                          fake_run):
                    first = soundcraft_tools.command_catalog(Path(tmp))
                    second = soundcraft_tools.command_catalog(
                        Path(tmp), query="midi")
                self.assertEqual(len(calls), 1)  # 2e lecture = cache
                self.assertEqual(first["engine_commands_total"], 2)
                self.assertEqual(
                    [c["id"] for c in second["engine_commands"]],
                    ["midi_export"])
            finally:
                soundcraft_tools._CATALOG_CACHE.pop("commands_key", None)
                soundcraft_tools._CATALOG_CACHE.pop("commands", None)


if __name__ == "__main__":
    unittest.main()
