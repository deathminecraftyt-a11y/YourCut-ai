"""Lot wave6 GPU (2026-12-27) — IDs 767, 857, 859, 992, 1107,
1109, 1110, 556, 802, via outils EXISTANTS (0 nouvel outil, 169).

Preuve par appel MCP réel + exécution ffmpeg réelle sur cette
machine : system_capability_list include_gpu_wave6 sonde chaque
encodeur matériel du catalogue fermé (listé != utilisable),
appareils DRM/nvidia-smi, surveillance GPU (992, null honnête
sans GPU), repli libx264 mesuré. Compatibilités NVIDIA/Intel/
ARM64 = verdict d'exécution ici seulement. AAX (556) et Dolby
Atmos (802) : portes licence fermées, refus typés, NON promus.
Aucun ID GPU promu sans preuve matérielle réelle sur la machine
de test : les assertions vérifient la cohérence du verdict avec
les sondes, pas une absence supposée.
"""
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yourcut.mcp.server import McpServer

IDS = [767, 857, 859, 992, 1107, 1109, 1110, 556, 802]


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    img = b"\x89PNG\r\n\x1a\n" + b"z" * 256
    (bundle / "media" / "asset_img.png").write_bytes(img)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave6 GPU",
        "revision": 3,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "assets": [{"id": "asset_img", "kind": "image",
                    "name": "photo",
                    "sha256": hashlib.sha256(img).hexdigest(),
                    "paths": ["media/asset_img.png"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "clips": [{"id": "clip_1", "track": "V1",
                                  "start_ticks": 0,
                                  "duration_ticks": 1000}]}],
        "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class LotWave6GpuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="yc-w6gpu-")
        cls.root = Path(cls.tmp.name) / "root"
        cls.bundle = _bundle(cls.root)
        cls.srv = McpServer(cls.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        cls.srv.handle({"jsonrpc": "2.0", "id": 0,
                        "method": "initialize", "params": {
                            "protocolVersion": "2025-06-18"}})
        cls._n = 0

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()
        cls.tmp.cleanup()

    def call(self, name, args):
        type(self)._n += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._n,
                             "method": "tools/call", "params": {
                                 "name": name, "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def ok(self, name, args):
        payload, err = self.call(name, args)
        self.assertFalse(err, payload)
        return payload

    def refuse_write(self, name, args, code):
        type(self)._n += 1
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"w6gpu-{self._n}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"], code, payload)
        self.assertNotIn("approval_request_id",
                         json.dumps(payload), payload)
        return payload["error"]

    def test_aucun_nouvel_outil_169(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 900,
                               "method": "tools/list",
                               "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        names = {t["name"] for t in tools}
        for forbidden in ("yourcut.export_encoders_list",
                          "yourcut.export_encoding_plan",
                          "yourcut.gpu_status",
                          "yourcut.perf_gpu_snapshot",
                          "yourcut.render_gpu_create"):
            self.assertNotIn(forbidden, names)
        cap = next(t for t in tools if t["name"]
                   == "yourcut.system_capability_list")
        self.assertIn("include_gpu_wave6",
                      cap["inputSchema"]["properties"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg absent")
    def test_detection_reelle_encodeurs_et_verdicts(self):
        payload = self.ok("yourcut.system_capability_list", {
            "include_gpu_wave6": True, "include_perf": True,
            "perf_samples": 2, "sample_ms": 50})
        g = payload["gpu_wave6"]
        self.assertEqual(g["matrix_ids"], IDS)
        self.assertEqual(g["machine"]["architecture"],
                         platform.machine())
        self.assertEqual(g["machine"]["is_arm64"],
                         platform.machine().lower()
                         in ("aarch64", "arm64"))
        # Vérité terrain indépendante : ffmpeg -encoders relu ici.
        listing = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=30).stdout
        listed_real = set(re.findall(
            r"^\s*[VAS.][A-Z.]{5}\s+(\S+)\s", listing, re.M))
        self.assertEqual(len(g["encoders"]), 14)
        for row in g["encoders"]:
            self.assertEqual(row["listed"],
                             row["encoder"] in listed_real, row)
            if row["usable"]:
                self.assertTrue(row["listed"], row)
                self.assertEqual(row["reason"], "", row)
            elif row["listed"]:
                self.assertTrue(row["reason"], row)
        wired = {r["encoder"] for r in g["encoders"]
                 if r["wired_closed_table"]}
        self.assertEqual(wired, {
            "h264_nvenc", "h264_qsv", "h264_videotoolbox",
            "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox",
            "av1_nvenc", "av1_qsv"})
        usable_wired = [r["encoder"] for r in g["encoders"]
                        if r["usable"] and r["wired_closed_table"]]
        self.assertEqual(g["usable_wired_encoders"], usable_wired)
        self.assertEqual(g["hardware_proven"], bool(usable_wired))
        # Repli logiciel réellement exécuté et mesuré.
        fb = g["fallback_software"]
        self.assertEqual(fb["encoder"], "libx264")
        self.assertIs(fb["hardware_used"], False)
        if "libx264" in listed_real:
            self.assertTrue(fb["works"], fb)
            self.assertEqual(fb["frames"], 10)
            self.assertGreater(fb["duration_ms"], 0)
            self.assertGreater(fb["fps"], 0)
        # Surveillance 992 : numérique mesuré ou null honnête.
        perf = payload["perf"]
        self.assertEqual(len(perf["gpu_series"]
                             ["utilization_percent"]), 2)
        numeric = isinstance(
            g["surveillance_gpu"].get("utilization_percent"),
            (int, float))
        if not numeric:
            self.assertIsNone(
                g["surveillance_gpu"]["utilization_percent"])
            self.assertEqual(perf["gpu_series"]["avg_percent"],
                             None)
        # Verdicts par ID cohérents avec les sondes, licences
        # fermées dans tous les cas.
        by_id = {i["matrix_id"]: i for i in g["ids"]}
        self.assertEqual(sorted(by_id), sorted(IDS))
        self.assertFalse(by_id[767]["promotable"])
        self.assertEqual(by_id[857]["promotable"],
                         g["hardware_proven"])
        self.assertEqual(by_id[859]["promotable"],
                         g["hardware_proven"])
        self.assertEqual(by_id[992]["promotable"], numeric)
        self.assertEqual(
            by_id[1107]["promotable"],
            g["vendors"]["nvidia"]["status"] == "encode_proven")
        self.assertEqual(
            by_id[1109]["promotable"],
            g["vendors"]["intel"]["status"] == "encode_proven")
        self.assertEqual(by_id[1110]["promotable"],
                         g["machine"]["is_arm64"])
        for mid in (556, 802):
            self.assertFalse(by_id[mid]["promotable"])
        for gate in ("aax", "dolby_atmos"):
            self.assertFalse(g["licence_gates"][gate]["supported"])
            self.assertFalse(g["licence_gates"][gate]["licensed"])
            self.assertFalse(g["licence_gates"][gate]
                             ["promotable"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg absent")
    def test_include_hardware_h264_sonde(self):
        payload = self.ok("yourcut.system_capability_list",
                          {"include_hardware": True})
        gpu = payload["hardware"]["gpu"]
        for vendor, names in (
                ("nvidia", {"h264_nvenc", "hevc_nvenc",
                            "av1_nvenc"}),
                ("intel", {"h264_qsv", "hevc_qsv", "av1_qsv"})):
            rows = {r["encoder"] for r in gpu[vendor]["encoders"]}
            self.assertEqual(rows, names, gpu[vendor])

    def test_refus_types_gpu_hardware_atmos(self):
        err = self.refuse_write("yourcut.scene3d_render_create", {
            "fallback": {"kind": "render_gpu"}},
            "engine_unavailable")
        self.assertIn("767", err["message"])
        for pref, mid in (("gpu", "859"), ("hardware", "857")):
            err = self.refuse_write("yourcut.render_create", {
                "preset_id": "yourcut-apercu-rapide",
                "encoder_preference": pref}, "engine_unavailable")
            self.assertIn(mid, err["message"])
            self.assertIn("non promouvable", err["message"])
        err = self.refuse_write("yourcut.audio_bounce_create", {
            "mode": "mix", "format": "wav",
            "source_kind": "atmos", "asset_id": "asset_img"},
            "engine_unavailable")
        self.assertIn("802", err["message"])
        self.assertIn("licence", err["message"].lower())

    def test_aax_refuse_declaratif_et_catalogue(self):
        from yourcut.mcp import soundcraft_tools as sc
        from yourcut.mcp.declarative_plugin_host_z14 import (
            DeclarativePluginError, validate_manifest)
        manifest = {
            "schema": "yourcut.declarative-plugin/1",
            "id": "aax-deguise", "version": "1.0.0",
            "name_fr": "Plugin evil.aax", "vendor": "Test",
            "compatibility": "third_party", "license": "MIT",
            "rights_declared": True,
            "effects": [{"effect_id": "gain-test",
                         "domain": "audio", "operation": "gain",
                         "params": {"gain_db": 1.0}}]}
        with self.assertRaises(DeclarativePluginError):
            validate_manifest(manifest)
        with mock.patch.object(sc, "_plugins_cached",
                               return_value=[]):
            catalog = sc.plugin_catalog(self.root)
        self.assertFalse(catalog["formats"]["aax"]["supported"])
        self.assertFalse(catalog["formats"]["aax"]["promotable"])
        self.assertIn("Avid", catalog["formats"]["aax"]
                      ["licence_required_fr"])

    def test_rapport_injecte_gpu_prouve_et_arm64(self):
        # Chemin positif prouvé par injection (machine GPU/ARM64
        # simulée au niveau sonde, jamais revendiquée ici) :
        # le verdict bascule seulement sur usable=true.
        from yourcut.mcp.gpu_wave6 import gpu_wave6_report
        g = gpu_wave6_report(
            perf_gpu={"available": True,
                      "utilization_percent": 42.0,
                      "devices": [], "source": "nvidia-smi"},
            listed=frozenset({"libx264", "h264_nvenc",
                              "hevc_qsv"}),
            probe=lambda name: (name == "h264_nvenc",
                                "pas de GPU"),
            devices=[{"card": "card0", "vendor": "nvidia",
                      "vendor_id": "0x10de"}],
            architecture="aarch64", system="Linux",
            fallback={"encoder": "libx264", "works": True,
                      "hardware_used": False, "frames": 10,
                      "duration_ms": 100.0, "fps": 100.0})
        self.assertTrue(g["hardware_proven"])
        self.assertEqual(g["usable_wired_encoders"],
                         ["h264_nvenc"])
        by_id = {i["matrix_id"]: i["promotable"]
                 for i in g["ids"]}
        self.assertTrue(by_id[857] and by_id[859])
        self.assertTrue(by_id[992] and by_id[1107])
        self.assertFalse(by_id[1109])  # qsv listé mais inutilisable
        self.assertTrue(by_id[1110])
        self.assertFalse(by_id[556] or by_id[802] or by_id[767])


if __name__ == "__main__":
    unittest.main()
