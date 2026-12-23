"""Tests L18 : Lottie typé MCP (import/export EffectCraft réel).

Dépôt kind=lottie sondé par contenu (JSON Lottie / dotLottie),
outils en approbation renforcée signée, moteur effectcraft-cli réel
quand présent (sinon refus typé testé, exécution sautée honnêtement).
"""

import hashlib
import io
import json
import os
import pathlib
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

from yourcut.core.assets import sniff_content
from yourcut.mcp.asset_import import AssetImportError, deposit
from yourcut.mcp.lottie_tools import (
    LottieToolError, validate_lottie_export, validate_lottie_import)
from yourcut.mcp.scopes import TOOL_APPROVAL, TOOL_SCOPES
from yourcut.mcp.server import McpServer

LOTTIE = {
    "v": "5.7.4", "fr": 30, "ip": 0, "op": 30, "w": 200, "h": 200,
    "nm": "test", "ddd": 0, "assets": [],
    "layers": [{
        "ddd": 0, "ind": 1, "ty": 4, "nm": "ball", "sr": 1,
        "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0},
               "p": {"a": 1, "k": [
                   {"i": {"x": 0.67, "y": 1}, "o": {"x": 0.33, "y": 0},
                    "t": 0, "s": [100, 40, 0], "e": [100, 160, 0]},
                   {"t": 30, "s": [100, 160, 0]}]},
               "a": {"a": 0, "k": [0, 0, 0]},
               "s": {"a": 0, "k": [100, 100, 100]}},
        "ao": 0, "shapes": [{
            "ty": "gr", "nm": "g", "it": [
                {"ty": "el", "p": {"a": 0, "k": [0, 0]},
                 "s": {"a": 0, "k": [40, 40]}},
                {"ty": "fl", "c": {"a": 0, "k": [1, 0, 0, 1]},
                 "o": {"a": 0, "k": 100}},
                {"ty": "tr", "p": {"a": 0, "k": [0, 0]},
                 "a": {"a": 0, "k": [0, 0]},
                 "s": {"a": 0, "k": [100, 100]},
                 "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}}]}],
        "ip": 0, "op": 30, "st": 0, "bm": 0}],
}


def dotlottie_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("manifest.json", json.dumps(
            {"version": "1", "animations": [{"id": "a"}]}))
        archive.writestr("animations/a.json", json.dumps(LOTTIE))
    return buf.getvalue()


def engine_binary():
    raw = os.environ.get("YOURCUT_EFFECTCRAFT_CLI")
    if raw and pathlib.Path(raw).is_file():
        return raw
    found = shutil.which("effectcraft-cli")
    if found:
        return found
    candidate = (pathlib.Path(__file__).resolve().parents[3]
                 / "craft/effectcraft/target/debug/effectcraft-cli")
    return str(candidate) if candidate.is_file() else None


class LottieSniffTest(unittest.TestCase):
    def test_sniff_json_et_dotlottie(self):
        data = json.dumps(LOTTIE).encode()
        sniffed = sniff_content(data)
        self.assertEqual(sniffed.format, "lottie-json")
        self.assertEqual(sniffed.kinds, frozenset({"lottie"}))
        sniffed = sniff_content(dotlottie_bytes())
        self.assertEqual(sniffed.format, "dotlottie")

    def test_sniff_refuse_json_quelconque_et_zip(self):
        self.assertEqual(sniff_content(b'{"a": 1}').format, "json")
        self.assertIsNone(sniff_content(b"PK\x03\x04" + b"x" * 200))
        fake = io.BytesIO()
        with zipfile.ZipFile(fake, "w") as archive:
            archive.writestr("manifest.json", "{}")
            archive.writestr("animations/a.json", '{"pas": "lottie"}')
        self.assertEqual(sniff_content(fake.getvalue()).format,
                         "dotlottie")  # sniff seul, validation tranche


class LottieToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        self.bundle.mkdir(parents=True)
        doc = {"format": "yourcut.project", "schema_version": 1,
               "project_id": "yc_demo", "name": "Démo Lottie",
               "revision": 3, "settings": {"width": 1080,
                                           "height": 1920},
               "documents": [], "assets": [], "timelines": [],
               "effects": [], "captions": [],
               "history": {"head": None, "operations": []}}
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        self.source = pathlib.Path(self.tmp.name) / "anim.json"
        self.source.write_text(json.dumps(LOTTIE), encoding="utf-8")
        env = {"YOURCUT_APPROVAL_KEY_FILE":
               str(pathlib.Path(self.tmp.name) / "device.key")}
        binary = engine_binary()
        if binary:
            env["YOURCUT_EFFECTCRAFT_CLI"] = binary
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-lottie"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved(self, name, args):
        from yourcut.mcp.agent_loop import ApprovalInbox
        payload, is_error = self.call(name, args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def test_outils_enregistres_enhanced_92(self):
        # Base L15+L16 (90, 42/48) + L18 Lottie = 92 dispatch, 42/50.
        self.assertEqual(len(TOOL_SCOPES), 92)
        for name in ("yourcut.lottie_import", "yourcut.lottie_export"):
            self.assertEqual(TOOL_APPROVAL[name], "enhanced")

    def test_deposit_kind_lottie_et_refus_asset_import(self):
        dep = deposit(self.root, "yc_demo", self.source,
                      kind="lottie")
        self.assertEqual(dep["kind"], "lottie")
        self.assertEqual(dep["format"], "lottie-json")
        payload, is_error = self.call("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "x1", "asset_id": dep["asset_id"],
            "kind": "image", "sha256": dep["sha256"]})
        self.assertTrue(is_error, payload)  # kind divergent refusé

    def test_deposit_refuse_faux_lottie(self):
        fake = pathlib.Path(self.tmp.name) / "fake.json"
        fake.write_text('{"v":"5","fr":30,"ip":0,"op":1,"w":0,'
                        '"h":10,"layers":[]}')
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", fake, kind="lottie")
        fake_zip = pathlib.Path(self.tmp.name) / "fake.lottie"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", "{}")
            archive.writestr("animations/a.json", '{"pas": 1}')
        fake_zip.write_bytes(buf.getvalue())
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", fake_zip, kind="lottie")

    def test_validate_negatifs_sans_approbation(self):
        dep = deposit(self.root, "yc_demo", self.source,
                      kind="lottie")
        base = {"project_id": "yc_demo", "expected_revision": 3,
                "asset_id": dep["asset_id"], "sha256": dep["sha256"]}
        with mock.patch.dict(os.environ,
                             {"YOURCUT_EFFECTCRAFT_CLI": "/bin/true"}):
            with self.assertRaises(LottieToolError) as ctx:
                validate_lottie_import(self.root, base)
            self.assertEqual(ctx.exception.code, "write_not_available")
        if engine_binary() is None:
            self.skipTest("effectcraft-cli absent")
        with self.assertRaises(LottieToolError) as ctx:
            validate_lottie_import(
                self.root, {**base, "sha256": "0" * 64})
        self.assertEqual(ctx.exception.code, "asset_hash_mismatch")
        with self.assertRaises(LottieToolError) as ctx:
            validate_lottie_export(self.root, {
                "project_id": "yc_demo", "expected_revision": 3,
                "format": "json"})
        self.assertEqual(ctx.exception.code, "lottie_project_missing")

    @unittest.skipUnless(engine_binary(), "effectcraft-cli absent")
    def test_import_export_roundtrip_approuve(self):
        dep = deposit(self.root, "yc_demo", self.source,
                      kind="lottie")
        payload = self.approved("yourcut.lottie_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "lottie-import-1",
            "asset_id": dep["asset_id"], "sha256": dep["sha256"]})
        self.assertRegex(payload["comp_id"], r"^comp_[0-9]+$")
        self.assertEqual(payload["warnings"], [])
        self.assertNotIn(str(self.root), json.dumps(payload))
        for fmt in ("json", "lottie"):
            out = self.approved("yourcut.lottie_export", {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"lottie-export-{fmt}",
                "comp_id": payload["comp_id"], "format": fmt})
            self.assertGreater(out["bytes"], 0)
            produced = list((self.bundle / "exports").glob(
                out["export_id"] + ".*"))
            self.assertEqual(len(produced), 1)
            data = produced[0].read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             out["sha256"])
            if fmt == "json":
                doc = json.loads(data)
                self.assertEqual(len(doc["layers"]), 1)
                self.assertEqual((doc["w"], doc["h"]), (200, 200))
            else:
                self.assertTrue(data.startswith(b"PK\x03\x04"))
        # Chemin libre refusé avant approbation.
        payload, is_error = self.call("yourcut.lottie_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "lottie-path",
            "asset_id": dep["asset_id"], "sha256": dep["sha256"],
            "path": "/etc/passwd"})
        self.assertTrue(is_error, payload)


if __name__ == "__main__":
    unittest.main()
