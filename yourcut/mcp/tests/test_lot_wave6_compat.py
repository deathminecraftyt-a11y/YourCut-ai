"""Lot wave6 COMPAT (2026-12-27) — IDs 1097-1100, 1105/1106/1108.

Appel MCP réel via l'outil existant
``yourcut.system_capability_list`` (aucun nouvel outil, 169) :
détection lecture seule comptée, mappings bornés mesurés
(stylet/surface/clavier/écrans), classification réseau/NAS
sans connexion ni identifiant échoé, simulation confinée
mesurée (atomique/hash/verrou/reprise/débit), détection GPU
AMD réelle. Limite honnête : aucun appareil, réseau/NAS ni
GPU AMD réel n'est promu sans mesure réelle ; sur cette
machine promotable doit rester faux partout.
"""
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.compat_wave6 import compat_wave6_report
from yourcut.mcp.server import McpServer

IDS = [1097, 1098, 1099, 1100, 1105, 1106, 1108]


class LotWave6CompatTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-wave6-compat-")
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)

    def call(self, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {
                                 "name":
                                 "yourcut.system_capability_list",
                                 "arguments": args}})
        return r["result"]["structuredContent"]

    def test_detection_mappings_simulation_mesures(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                               "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 169)
        out = self.call({
            "include_compat_wave6": True,
            "compat_wave6_input": {
                "stylus_samples": [
                    {"pointer_type": "pen", "pressure": 0,
                     "tilt_x": 0, "tilt_y": 0, "x": 0, "y": 0},
                    {"pointer_type": "pen", "pressure": 0.5,
                     "tilt_x": 30, "tilt_y": 40,
                     "x": 300, "y": 400},
                    {"pointer_type": "pen", "pressure": 1,
                     "tilt_x": 0, "tilt_y": 0,
                     "x": 300, "y": 400}],
                "start_frame": 100,
                "control_events": [
                    {"kind": "jog", "delta_frames": 12},
                    {"kind": "shuttle", "speed": -2},
                    {"kind": "button", "action": "mark_in"},
                    {"kind": "jog", "delta_frames": -200}],
                "keymap": [
                    {"key": "J", "action": "play_reverse"},
                    {"key": "K", "action": "pause"},
                    {"key": "J", "action": "play_forward"}],
                "key_presses": ["J", "K", "X"],
                "screens": [
                    {"id": "principal", "w": 1920, "h": 1080,
                     "scale": 1, "primary": True},
                    {"id": "externe", "w": 3840, "h": 2160,
                     "scale": 2}],
                "storage_paths": [
                    "\\\\nas\\partage\\clip.mp4",
                    "smb://nas/partage/clip.mp4",
                    "nfs://nas/export/clip.mp4",
                    "smb://utilisateur:secret@nas/partage",
                    "../hors-racine.mp4",
                    "exports/clip.mp4"],
                "gpu_vendor_ids": ["0x1002", "0x10de", "0x9999"],
                # Opt-in explicite : sans lui, aucune écriture.
                "simulate_network": True,
            }})
        self.assertNotIn("error", out, out)
        # Aucun identifiant échoé nulle part dans la réponse.
        self.assertNotIn("secret", json.dumps(out))
        self.assertNotIn("utilisateur", json.dumps(out))
        compat = out["compat_wave6"]
        rows = {r["id"]: r for r in compat["ids"]}
        self.assertEqual(sorted(rows), IDS)
        for fid in IDS:
            self.assertEqual(
                rows[fid]["statut"],
                "codee_non_prouvee_appareil_reel", fid)
            self.assertTrue(rows[fid]["limite_fr"], fid)
        # Promotable seulement si la mesure réelle le dit ;
        # mappings/simulation ne promeuvent jamais.
        self.assertFalse(rows[1097]["promotable"])
        self.assertFalse(rows[1098]["promotable"])
        self.assertFalse(rows[1099]["promotable"])
        self.assertFalse(rows[1100]["promotable"])
        self.assertEqual(rows[1105]["promotable"],
                         compat["storage"]
                         ["real_network_disk_proven"])
        self.assertEqual(rows[1106]["promotable"],
                         compat["storage"]["real_nas_proven"])
        self.assertEqual(rows[1108]["promotable"],
                         compat["gpu"]["real_amd_proven"])
        # Détection réelle comptée, sans nom ni série.
        det = compat["detection"]
        self.assertIsInstance(
            det["input"]["input_event_nodes"], int)
        self.assertIsInstance(
            det["input"]["stylus_like_devices"], int)
        self.assertTrue(
            det["input"]["web_stylus_pressure_tilt_handler"])
        self.assertFalse(
            det["input"]["names_or_serials_exposed"])
        self.assertIsInstance(
            det["displays"]["connectors_connected"], int)
        self.assertFalse(
            det["displays"]["external_preview_proven"])
        self.assertIn("network_disk_detected",
                      det["storage_real"])
        self.assertIn("amd_gpu_detected", det["gpu_amd_real"])
        self.assertIn("hardware_encoding_works",
                      det["gpu_amd_real"])
        # Mappings mesurés depuis l'entrée fournie.
        m = compat["mappings"]
        self.assertEqual(m["stylus"]["samples"], 3)
        self.assertEqual(m["stylus"]["brush_size_px_min"], 2.0)
        self.assertEqual(m["stylus"]["brush_size_px_max"], 50.0)
        self.assertEqual(m["stylus"]["pressure_mean"], 0.5)
        self.assertEqual(m["stylus"]["stroke_length_px"], 500.0)
        self.assertEqual(
            m["stylus"]["points"][1]["tilt_magnitude_deg"], 50.0)
        self.assertEqual(m["control"]["jog_total_frames"], -188)
        self.assertEqual(
            m["control"]["final_frame_clamped_min_0"], 0)
        self.assertEqual(m["control"]["shuttle_speeds"], [-2.0])
        self.assertFalse(m["control"]["shell_executed"])
        self.assertEqual(m["keymap"]["conflicts"], ["J"])
        self.assertFalse(m["keymap"]["ok"])
        self.assertEqual(m["keymap"]["unmapped_presses"], 1)
        self.assertEqual(
            m["keymap"]["dispatch"][1]["action"], "pause")
        self.assertEqual(m["display"]["preview_screen"],
                         "externe")
        self.assertTrue(
            m["display"]["external_preview_possible"])
        self.assertEqual(
            m["display"]["logical_sizes"][1]["logical_w"], 1920)
        # Classification réseau/NAS sans connexion ni écho.
        classes = compat["storage"]["classifications"]
        self.assertEqual(
            [c["kind"] for c in classes],
            ["network_disk", "nas", "nas", "refuse", "refuse",
             "local_relative"])
        for c in classes:
            self.assertFalse(c["path_echoed"])
            self.assertFalse(c["connection_attempted"])
            self.assertFalse(c["credentials_accepted"])
        # Simulation confinée mesurée et nettoyée.
        sim = compat["storage"]["simulation"]
        self.assertTrue(sim["simulated"])
        self.assertFalse(sim["real_network"])
        self.assertTrue(sim["confined_to_root"])
        self.assertEqual(sim["bytes"], 262144)
        self.assertTrue(sim["atomic_rename"])
        self.assertTrue(sim["fsync"])
        self.assertTrue(sim["readback_ok"])
        self.assertEqual(sim["readback_sha256"],
                         sim["expected_sha256"])
        self.assertEqual(len(sim["expected_sha256"]), 64)
        self.assertTrue(sim["lock_exclusive"])
        self.assertTrue(sim["interrupted_write_final_intact"])
        self.assertTrue(sim["interrupted_tmp_cleaned"])
        self.assertGreater(sim["elapsed_ms"], 0)
        self.assertGreater(sim["throughput_mib_s"], 0)
        self.assertTrue(sim["probe_files_cleaned"])
        share = Path(self.root) / "compat-wave6-sim" / "share"
        self.assertEqual(list(share.iterdir()), [])
        # Classification GPU : AMD reconnu, rien de prouvé.
        gpu = compat["gpu"]["vendor_classification"]
        self.assertEqual([g["vendor"] for g in gpu],
                         ["amd", "nvidia", "inconnu"])
        for g in gpu:
            self.assertFalse(g["hardware_proven"])

    def test_defauts_synthetiques_et_refus_bornes(self):
        out = self.call({"include_compat_wave6": True})
        self.assertNotIn("error", out, out)
        compat = out["compat_wave6"]
        self.assertTrue(
            compat["synthetic_defaults_used"]["stylus_samples"])
        self.assertEqual(
            compat["mappings"]["stylus"]["samples"], 5)
        self.assertEqual(
            compat["mappings"]["control"]
            ["final_frame_clamped_min_0"], 10)
        self.assertFalse(
            compat["mappings"]["display"]
            ["external_preview_possible"])
        bad = [
            {"stylus_samples": [{"pressure": 2}]},
            {"stylus_samples": [{"pressure": 0.5,
                                 "tilt_x": 200}]},
            {"control_events": [{"kind": "button",
                                 "action": "shell"}]},
            {"control_events": [{"kind": "jog",
                                 "delta_frames": 100000}]},
            {"control_events": [{"kind": "shuttle",
                                 "speed": 99}]},
            {"keymap": [{"key": "J", "action": "rm_rf"}]},
            {"screens": [{"id": "a", "w": 1, "h": 1}]},
            {"storage_paths": [""]},
            {"gpu_vendor_ids": ["amd"]},
            {"simulate_network": "oui"},
            {"inconnu": {}},
        ]
        for payload in bad:
            r = self.call({"include_compat_wave6": True,
                           "compat_wave6_input": payload})
            self.assertEqual(r["error"]["code"],
                             "invalid_argument",
                             f"{payload}: {r}")
        r = self.call({"include_compat_wave6": "oui"})
        self.assertEqual(r["error"]["code"], "invalid_argument")

    def test_defaut_sans_simulation_ni_ecriture(self):
        # Outil de lecture : sans opt-in explicite
        # simulate_network=true, aucune simulation, aucun
        # répertoire/fichier créé sous la racine.
        for args in ({"include_compat_wave6": True},
                     {"include_compat_wave6": True,
                      "compat_wave6_input": {}},
                     {"include_compat_wave6": True,
                      "compat_wave6_input":
                      {"simulate_network": False}}):
            out = self.call(args)
            self.assertNotIn("error", out, out)
            self.assertIsNone(
                out["compat_wave6"]["storage"]["simulation"])
            self.assertFalse(
                (Path(self.root) / "compat-wave6-sim").exists())

    def test_simulation_explicite_repetable(self):
        for _ in range(2):
            out = self.call({
                "include_compat_wave6": True,
                "compat_wave6_input": {"simulate_network": True}})
            self.assertNotIn("error", out, out)
            sim = out["compat_wave6"]["storage"]["simulation"]
            self.assertTrue(sim["readback_ok"])
            self.assertTrue(sim["probe_files_cleaned"])

    def test_symlinks_et_fichiers_preexistants_refuses(self):
        # Attaque : un lien symbolique (ou un fichier déjà là)
        # sur un nom fixe de la sonde ne doit jamais être
        # suivi, écrasé ni supprimé ; refus avant tout effet.
        noms = ["probe.bin", "probe.bin.tmp",
                "probe.bin.partial", "probe.lock"]
        for nom in noms:
            for genre in ("symlink", "regulier"):
                with self.subTest(nom=nom, genre=genre):
                    racine = Path(tempfile.mkdtemp(
                        prefix="yc-wave6-compat-atk-"))
                    dehors = Path(tempfile.mkdtemp(
                        prefix="yc-wave6-compat-victime-"))
                    victime = dehors / "victime.txt"
                    victime.write_bytes(b"intact")
                    share = (racine / "compat-wave6-sim"
                             / "share")
                    share.mkdir(parents=True)
                    cible = share / nom
                    if genre == "symlink":
                        cible.symlink_to(victime)
                    else:
                        cible.write_bytes(b"intact")
                    with self.assertRaises(ValueError):
                        compat_wave6_report(
                            racine, {"simulate_network": True})
                    self.assertEqual(victime.read_bytes(),
                                     b"intact")
                    if genre == "symlink":
                        self.assertTrue(cible.is_symlink())
                    else:
                        self.assertEqual(cible.read_bytes(),
                                         b"intact")
                    # Aucun autre fichier de sonde créé/supprimé.
                    self.assertEqual(
                        [p.name for p in share.iterdir()], [nom])

    def test_symlinks_repertoires_refuses(self):
        for niveau in ("compat-wave6-sim", "share"):
            with self.subTest(niveau=niveau):
                racine = Path(tempfile.mkdtemp(
                    prefix="yc-wave6-compat-atk-"))
                dehors = Path(tempfile.mkdtemp(
                    prefix="yc-wave6-compat-victime-"))
                (dehors / "share").mkdir()
                if niveau == "compat-wave6-sim":
                    (racine / niveau).symlink_to(
                        dehors, target_is_directory=True)
                else:
                    (racine / "compat-wave6-sim").mkdir()
                    (racine / "compat-wave6-sim" / niveau
                     ).symlink_to(dehors / "share",
                                  target_is_directory=True)
                with self.assertRaises(ValueError):
                    compat_wave6_report(
                        racine, {"simulate_network": True})
                self.assertEqual(
                    list((dehors / "share").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
