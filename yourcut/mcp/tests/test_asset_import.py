"""Tests lot import : asset_import confiné branché (2026-12-21).

Dépôt utilisateur via la CLI locale (registre core, sniff par
contenu) puis enregistrement MCP en approbation renforcée signée.
Refus honnêtes avant toute demande : non déposé, kind/hash
divergents, kind=police, exécutable déguisé.
"""

import base64
import contextlib
import hashlib
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from yourcut.cli.main import main as cli_main
from yourcut.mcp.asset_import import (
    AssetImportError, deposit, list_deposited)
from yourcut.mcp.server import McpServer

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8"
    "AAwMCAO+ip1sAAAAASUVORK5CYII=")


def make_bundle(root):
    bundle = pathlib.Path(root) / "demo.yourcut"
    bundle.mkdir(parents=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo import", "revision": 3,
        "settings": {"width": 1080, "height": 1920},
        "documents": [], "assets": [], "timelines": [], "effects": [],
        "captions": [], "history": {"head": None, "operations": []},
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class AssetImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = make_bundle(self.root)
        self.source = pathlib.Path(self.tmp.name) / "photo.png"
        self.source.write_bytes(PNG_1PX)
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ,
            {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-import"}}})

    def call(self, name, args):
        self._mid += 1
        response = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        result = response["result"]
        return result["structuredContent"], result["isError"]

    def approved_import(self, args):
        from yourcut.mcp.agent_loop import ApprovalInbox
        before = (self.bundle / "yourcut.json").read_bytes()
        payload, is_error = self.call("yourcut.asset_import", args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        request_id = payload["error"]["approval_request_id"]
        # Rien enregistré avant approbation humaine.
        self.assertEqual(
            (self.bundle / "yourcut.json").read_bytes(), before)
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            "yourcut.asset_import",
            {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def base_args(self, deposited, key="import-1"):
        return {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key,
                "asset_id": deposited["asset_id"],
                "kind": deposited["kind"],
                "sha256": deposited["sha256"]}

    # -- dépôt CLI / registre confiné ------------------------------------

    def test_deposit_cli_puis_list(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["--root", str(self.root), "--json",
                             "import", "deposit", str(self.source),
                             "--project-id", "yc_demo"])
        self.assertEqual(code, 0, out.getvalue())
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["asset_id"].startswith("asset_"))
        self.assertEqual(payload["kind"], "image")
        self.assertEqual(payload["format"], "png")
        self.assertEqual(
            payload["sha256"],
            hashlib.sha256(PNG_1PX).hexdigest())
        self.assertNotIn(str(self.source), out.getvalue())
        listed = list_deposited(self.root, "yc_demo")
        self.assertEqual([a["asset_id"] for a in listed],
                         [payload["asset_id"]])

    def test_deposit_refuse_executable_deguise(self):
        fake = pathlib.Path(self.tmp.name) / "piege.png"
        fake.write_bytes(b"MZ" + b"\x00" * 512)
        with self.assertRaises(AssetImportError):
            deposit(self.root, "yc_demo", fake)
        self.assertEqual(list_deposited(self.root, "yc_demo"), [])

    def test_deposit_lut_et_texte(self):
        cube = pathlib.Path(self.tmp.name) / "look.cube"
        cube.write_text(
            'TITLE "test"\nLUT_3D_SIZE 2\n'
            + "0 0 0\n" * 8, encoding="utf-8")
        payload = deposit(self.root, "yc_demo", cube)
        self.assertEqual((payload["kind"], payload["format"]),
                         ("lut", "cube"))
        srt = pathlib.Path(self.tmp.name) / "sous-titres.srt"
        srt.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nBonjour\n",
            encoding="utf-8")
        payload = deposit(self.root, "yc_demo", srt)
        self.assertEqual((payload["kind"], payload["format"]),
                         ("texte", "srt"))

    # -- refus avant demande d'approbation --------------------------------

    def test_non_depose_aucune_demande(self):
        payload, is_error = self.call("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "absent",
            "asset_id": "asset_" + "A" * 32, "kind": "image",
            "sha256": "0" * 64})
        self.assertTrue(is_error)
        self.assertEqual(payload["error"]["code"], "asset_not_found")
        self.assertFalse(
            (self.root / ".yourcut-mcp" / "pending").exists())

    def test_hash_et_kind_divergents_refuses(self):
        deposited = deposit(self.root, "yc_demo", self.source)
        for mutation, code in (
                ({"sha256": "0" * 64}, "asset_hash_mismatch"),
                ({"kind": "video"}, "asset_kind_mismatch"),
                ({"kind": "police"}, "write_not_available"),
                ({"expected_revision": 99}, "revision_conflict")):
            args = {**self.base_args(deposited, key=f"bad-{code}"),
                    **mutation}
            payload, is_error = self.call("yourcut.asset_import", args)
            self.assertTrue(is_error, mutation)
            self.assertEqual(payload["error"]["code"], code, mutation)
        self.assertFalse(
            (self.root / ".yourcut-mcp" / "pending").exists())

    def test_scope_lecture_refuse(self):
        deposited = deposit(self.root, "yc_demo", self.source)
        reader = McpServer(self.root, ["quantum:yourcut:read"])
        self.addCleanup(reader.close)
        reader.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-lecture"}}})
        response = reader.handle({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "yourcut.asset_import",
                       "arguments": self.base_args(deposited)}})
        error = response["result"]["structuredContent"]["error"]
        self.assertEqual(error["code"], "insufficient_scope")

    # -- enregistrement approuvé signé -------------------------------------

    def test_import_approuve_rejeu_et_lecture(self):
        deposited = deposit(self.root, "yc_demo", self.source)
        args = self.base_args(deposited)
        payload = self.approved_import(args)
        self.assertEqual(payload["asset_id"], deposited["asset_id"])
        self.assertEqual(payload["kind"], "image")
        self.assertFalse(payload["already_imported"])
        self.assertEqual(payload["revision"], 3)
        self.assertNotIn(str(self.root), json.dumps(payload))
        # Document + média content-addressed, hash vérifié.
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertEqual(doc["revision"], 3)
        self.assertEqual(len(doc["assets"]), 1)
        entry = doc["assets"][0]
        self.assertEqual(entry["id"], deposited["asset_id"])
        media = self.bundle / entry["paths"][0]
        self.assertEqual(media.read_bytes(), PNG_1PX)
        # Lecture réelle via les outils de base.
        listed, is_error = self.call(
            "yourcut.asset_list", {"project_id": "yc_demo"})
        self.assertFalse(is_error, listed)
        self.assertEqual([a["id"] for a in listed["assets"]],
                         [deposited["asset_id"]])
        self.assertTrue(listed["assets"][0]["online"])
        probe, is_error = self.call(
            "yourcut.asset_probe",
            {"project_id": "yc_demo",
             "asset_id": deposited["asset_id"]})
        self.assertFalse(is_error, probe)
        self.assertTrue(probe["online"])
        self.assertTrue(probe["hash_verified"])
        # Rejeu même clé : résultat stocké, aucun doublon.
        replay, is_error = self.call("yourcut.asset_import", args)
        self.assertFalse(is_error, replay)
        self.assertTrue(replay["replayed"])
        # Nouvelle clé, même asset : no-op honnête already_imported.
        again = self.approved_import(
            self.base_args(deposited, key="import-2"))
        self.assertTrue(again["already_imported"])
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertEqual(len(doc["assets"]), 1)

    def test_plan_preview_toujours_possible_apres_import(self):
        # La révision inchangée garde la synchro journal WritePath :
        # un plan de montage reste présentable après l'import.
        deposited = deposit(self.root, "yc_demo", self.source)
        self.approved_import(self.base_args(deposited))
        payload, is_error = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo", "expected_revision": 3,
            "operations": [{"op": "clip.add", "params": {
                "clip_id": "clip_1", "track_id": "V1",
                "asset_id": deposited["asset_id"],
                "start_ms": 0, "duration_ms": 1000}}]})
        self.assertFalse(is_error, payload)
        self.assertIn("plan_id", payload)


if __name__ == "__main__":
    unittest.main()
