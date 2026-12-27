"""Lot wave2-z14 (2026-12-27) — IDs 62/290/291 plugins déclaratifs.

62 importer des effets/plugins, 290 plugins tiers, 291 VST vidéo /
extensions compatibles (OpenFX) : hôte déclaratif local sûr via les
outils MCP EXISTANTS yourcut.asset_import (kind=plugin, manifeste
JSON yourcut.declarative-plugin/1 validé fermé au dépôt et à
l'import, approbation renforcée) et yourcut.plugin_list
(project_id + declarative_run : effet fermé exécuté localement sur
pixels/échantillons fournis, sortie + mesures relues).

Jamais de code tiers : aucun binaire .vst/.vst3/.aex/.ofx chargé,
aucune clé code/script/url/path, opérations fermées bornées
seulement. Le natif VST/OpenFX reste non promouvable ; seul le
déclaratif importé+exécuté+mesuré est promu. MATRICE/manifestes
intacts, 0 nouvel outil.
"""
import hashlib
import json
import math
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.external_engines import detect
from yourcut.mcp.server import McpServer


def make_bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Z14", "revision": 3,
        "parent_revision_hash": "sha256:" + "0" * 64,
        "generator": "test",
        "settings": {"width": 320, "height": 240,
                     "fps": {"num": 25, "den": 1},
                     "color": {"working": "rec709",
                               "output": "rec709"},
                     "language": "fr", "export_preset": "default"},
        "documents": [], "assets": [],
        "timelines": [{"id": "tl_01", "name": "Principale",
                       "sequence_id": "seq1", "clips": []}],
        "effects": [], "captions": [], "ai_generations": [],
        "history": {"head": None,
                    "journal_path": "history/journal.jsonl"},
        "extensions": {},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


def manifest(compatibility="vst_video"):
    return {
        "schema": "yourcut.declarative-plugin/1",
        "id": "royal-declaratif", "version": "1.2.0",
        "name_fr": "Royal déclaratif", "vendor": "Communauté Quantum",
        "compatibility": compatibility, "license": "MIT",
        "rights_declared": True,
        "effects": [
            {"effect_id": "inverse-royal", "domain": "visual",
             "operation": "invert", "params": {"amount": 1.0}},
            {"effect_id": "gain-royal", "domain": "audio",
             "operation": "gain", "params": {"gain_db": 6.0}},
        ],
    }


class LotWave2Z14PluginDeclaratifTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.fixtures = Path(self.tmp.name) / "fixtures"
        self.fixtures.mkdir()
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self._id = 0
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        self._id += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._id,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        result = r["result"]
        return result["structuredContent"], result["isError"]

    def import_plugin(self, doc, filename, key):
        path = self.fixtures / filename
        path.write_text(json.dumps(doc), encoding="utf-8")
        deposited = deposit(self.root, "yc_demo", path, kind="plugin")
        self.assertEqual(deposited["kind"], "plugin", deposited)
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "asset_id": deposited["asset_id"], "kind": "plugin",
                "sha256": deposited["sha256"],
                "idempotency_key": key}
        payload, err = self.call("yourcut.asset_import", args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        payload, err = self.call(
            "yourcut.asset_import",
            {**args, "approval_request_id": req})
        self.assertFalse(err, payload)
        return deposited, payload

    def test_62_290_291_import_execution_mesuree(self):
        start = time.perf_counter()
        deposited, done = self.import_plugin(
            manifest("vst_video"), "royal.json", "z14-royal")
        # 62 : importé dans le bundle, manifeste résumé, hash relu.
        self.assertEqual(done["kind"], "plugin")
        self.assertEqual(done["plugin"]["id"], "royal-declaratif")
        self.assertEqual(done["plugin"]["compatibility"], "vst_video")
        self.assertEqual(done["plugin"]["matrix_ids"], [62, 291])
        self.assertEqual(
            [e["effect_id"] for e in done["plugin"]["effects"]],
            ["inverse-royal", "gain-royal"])
        doc = json.loads((self.bundle / "yourcut.json").read_text(
            encoding="utf-8"))
        entry = next(a for a in doc["assets"]
                     if a["id"] == deposited["asset_id"])
        self.assertEqual(entry["kind"], "plugin")
        stored = self.bundle / entry["paths"][0]
        self.assertEqual(
            hashlib.sha256(stored.read_bytes()).hexdigest(),
            deposited["sha256"])
        catalog = json.loads(
            (self.bundle / "catalogs" / "plugins.json").read_text(
                encoding="utf-8"))
        self.assertEqual(catalog["entries"][0]["id"],
                         "royal-declaratif")

        # 291 : exécution visuelle fermée mesurée via plugin_list.
        payload, err = self.call("yourcut.plugin_list", {
            "project_id": "yc_demo",
            "declarative_run": {
                "asset_id": deposited["asset_id"],
                "effect_id": "inverse-royal",
                "input_pixels": [[0, 10, 255], [100, 150, 200]]}})
        self.assertFalse(err, payload)
        run = payload["declarative_run"]
        self.assertEqual(run["output_pixels"],
                         [[255, 245, 0], [155, 105, 55]])
        self.assertEqual(run["measurements"]["changed_pixels"], 2)
        self.assertEqual(run["measurements"]["input_pixels"], 2)
        self.assertFalse(run["third_party_code_executed"])
        self.assertFalse(run["native_binary_loaded"])
        self.assertTrue(run["declarative_promotable"])
        self.assertEqual(
            [p["id"] for p in payload["project_plugins"]],
            ["royal-declaratif"])

        # Audio fermé mesuré : +6 dB = facteur ~1,995, RMS relue.
        payload, err = self.call("yourcut.plugin_list", {
            "project_id": "yc_demo",
            "declarative_run": {
                "asset_id": deposited["asset_id"],
                "effect_id": "gain-royal",
                "input_samples": [0.1, -0.2, 0.0]}})
        self.assertFalse(err, payload)
        run = payload["declarative_run"]
        factor = 10 ** (6.0 / 20.0)
        for got, src in zip(run["output_samples"],
                            [0.1, -0.2, 0.0]):
            self.assertAlmostEqual(got, src * factor, places=6)
        m = run["measurements"]
        self.assertAlmostEqual(
            m["output_rms"] / m["input_rms"], factor, places=5)
        self.assertEqual(m["changed_samples"], 2)
        print(f"z14 import+2 exécutions MCP réelles "
              f"{time.perf_counter() - start:.3f}s ; audio "
              f"{run['output_samples']} RMS x"
              f"{m['output_rms'] / m['input_rms']:.4f}")

        # 290 : plugin tiers déclaratif importé aussi.
        doc290 = manifest("third_party")
        doc290["id"] = "tiers-declaratif"
        deposited290, done290 = self.import_plugin(
            doc290, "tiers.json", "z14-tiers")
        self.assertEqual(done290["plugin"]["matrix_ids"], [62, 290])
        payload, err = self.call("yourcut.plugin_list", {
            "project_id": "yc_demo",
            "declarative_run": {
                "asset_id": deposited290["asset_id"],
                "effect_id": "inverse-royal",
                "input_pixels": [[10, 20, 30]],
                "params": {"amount": 0.5}}})
        self.assertFalse(err, payload)
        # amount 0,5 : moyenne entrée/inversée, arrondi mesuré.
        self.assertEqual(
            payload["declarative_run"]["output_pixels"],
            [[128, 128, 128]])

        # État honnête moteur : déclaratif branché, natif non promu.
        for matrix_id in (290, 291):
            state = detect(matrix_id)
            self.assertTrue(
                state["evidence"]["declarative_host_wired"], state)
            self.assertFalse(state["promotable"], state)

    def test_refus_code_binaire_et_hors_bornes(self):
        bad_docs = []
        doc = manifest()
        doc["code"] = "evil"
        bad_docs.append(doc)
        doc = manifest()
        doc["effects"][0]["operation"] = "exec_shell"
        bad_docs.append(doc)
        doc = manifest()
        doc["effects"][0]["params"] = {"amount": 99}
        bad_docs.append(doc)
        doc = manifest()
        doc["compatibility"] = "vst3_native"
        bad_docs.append(doc)
        doc = manifest()
        doc["rights_declared"] = False
        bad_docs.append(doc)
        for i, bad in enumerate(bad_docs):
            path = self.fixtures / f"bad{i}.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(AssetImportError, msg=str(bad)):
                deposit(self.root, "yc_demo", path, kind="plugin")
        for name in ("evil.vst3", "evil.ofx", "evil.aex"):
            path = self.fixtures / name
            path.write_bytes(b"MZ" + b"\x00" * 512)
            with self.assertRaises(AssetImportError, msg=name):
                deposit(self.root, "yc_demo", path, kind="plugin")

        deposited, _done = self.import_plugin(
            manifest("openfx"), "openfx.json", "z14-openfx")
        for run in (
                {"asset_id": deposited["asset_id"],
                 "effect_id": "inconnu",
                 "input_pixels": [[1, 2, 3]]},
                {"asset_id": deposited["asset_id"],
                 "effect_id": "inverse-royal",
                 "input_samples": [0.1]},
                {"asset_id": deposited["asset_id"],
                 "effect_id": "inverse-royal",
                 "input_pixels": [[1, 2, 999]]},
                {"asset_id": deposited["asset_id"],
                 "effect_id": "inverse-royal",
                 "input_pixels": [[1, 2, 3]],
                 "params": {"amount": 2}},
                {"asset_id": deposited["asset_id"],
                 "effect_id": "inverse-royal",
                 "input_pixels": [[1, 2, 3]],
                 "params": {"script": "x"}}):
            payload, err = self.call("yourcut.plugin_list", {
                "project_id": "yc_demo", "declarative_run": run})
            self.assertTrue(err, payload)
            # La clé script est refusée encore plus tôt par le
            # garde anti-commande-brute existant.
            self.assertIn(payload["error"]["code"],
                          ("invalid_argument", "raw_command_refused"),
                          payload)
        self.assertTrue(math.isfinite(1.0))


if __name__ == "__main__":
    unittest.main()
