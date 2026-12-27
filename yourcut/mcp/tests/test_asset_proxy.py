"""Tests L15 : proxies natifs bundle asset_proxy_status/create/toggle.

Média réel généré par ffmpeg (1920x1080, 2 s, ton), bundle jetable,
vrai serveur MCP JSON-RPC + approbation renforcée signée (patron
test_asset_import). Compteur dispatch 85 -> 88 (L15), puis 90 (L16),
92 (L18) ; signalé ici et dans
les tests de parité/compteurs du même lot.
"""

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _make_video(path, color="red", size="1920x1080", duration=2):
    subprocess.run(
        [FFMPEG, "-y", "-hide_banner", "-nostdin",
         "-f", "lavfi", "-i",
         f"color={color}:s={size}:r=25:d={duration}",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
         "-map", "0:v", "-map", "1:a", "-shortest",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         str(path)], check=True, capture_output=True)


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe requis")
class AssetProxyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        (self.bundle / "media").mkdir(parents=True)
        video = self.bundle / "media" / "source.mp4"
        _make_video(video)
        self.video_sha = _sha(video)
        # Asset audio (refus proxy_not_applicable) : même fichier,
        # kind audio déclaré — le refus est sur le kind, avant probe.
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo proxy",
            "revision": 3,
            "settings": {"width": 1920, "height": 1080},
            "documents": [],
            "assets": [
                {"id": "asset_video1", "kind": "video",
                 "sha256": self.video_sha,
                 "paths": ["media/source.mp4"],
                 "probe": {"width": 1920, "height": 1080}},
                {"id": "asset_audio1", "kind": "audio",
                 "sha256": self.video_sha,
                 "paths": ["media/source.mp4"], "probe": {}},
            ],
            "timelines": [], "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
        }
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device" / "device.key"
        env = mock.patch.dict(
            os.environ, {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-proxy"}}})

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
        from yourcut.mcp import scopes
        self.assertEqual(scopes.TOOL_APPROVAL[name], "enhanced")
        request_id = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(
            request_id,
            expected_hash=inbox.pending(request_id)["action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": request_id})
        self.assertFalse(is_error, payload)
        return payload

    def create_args(self, key="proxy-1", **extra):
        return {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key, "asset_id": "asset_video1",
                **extra}

    def status(self):
        payload, is_error = self.call(
            "yourcut.asset_proxy_status",
            {"project_id": "yc_demo", "asset_id": "asset_video1"})
        self.assertFalse(is_error, payload)
        return payload

    def test_listing_92_et_status_avant(self):
        self._mid += 1
        tools = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid,
            "method": "tools/list"})["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(len(tools), 129)  # 127 + 2 médias/timeline 2026-12-27
        for name in ("yourcut.asset_proxy_status",
                     "yourcut.asset_proxy_create",
                     "yourcut.asset_proxy_toggle"):
            self.assertIn(name, names)
        status = self.status()
        self.assertIsNone(status["proxy"])
        self.assertEqual(status["mode_actif"], "original")
        self.assertEqual(status["source_used"], "original")
        self.assertEqual(status["original"]["width"], 1920)
        self.assertNotIn("path", json.dumps(status))
        self.assertNotIn(str(self.bundle), json.dumps(status))

    def test_toggle_proxy_sans_proxy_refus_type(self):
        payload, is_error = self.call(
            "yourcut.asset_proxy_toggle",
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": "toggle-0", "mode": "proxy"})
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"], "proxy_missing")
        self.assertIn("asset_proxy_create",
                      payload["error"]["message"])

    def test_create_approuve_status_toggle_et_rejeu(self):
        # Sans approbation : demande déposée, aucun fichier proxies/.
        payload, is_error = self.call(
            "yourcut.asset_proxy_create", self.create_args())
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required")
        self.assertFalse((self.bundle / "proxies").exists())
        # Après approbation : proxy 960x540 relu, non périmé.
        created = self.approved(
            "yourcut.asset_proxy_create",
            self.create_args(key="proxy-2"))
        self.assertFalse(created["already_created"])
        self.assertEqual(
            (created["proxy"]["width"], created["proxy"]["height"]),
            (960, 540))
        status = self.status()
        self.assertEqual(status["proxy"]["preset"], "proxy-540p")
        self.assertFalse(status["proxy"]["stale"])
        self.assertTrue(status["proxy"]["online"])
        self.assertEqual(status["source_used"], "original")
        proxy_files = list((self.bundle / "proxies").glob("*.mp4"))
        self.assertEqual(len(proxy_files), 1)
        probe = json.loads(subprocess.run(
            [FFPROBE, "-v", "error", "-show_streams", "-of", "json",
             str(proxy_files[0])],
            check=True, capture_output=True, text=True).stdout)
        video = next(s for s in probe["streams"]
                     if s["codec_type"] == "video")
        self.assertEqual((video["width"], video["height"]), (960, 540))
        # Rejeu même source+preset (nouvelle approbation) : pas de
        # second fichier, already_created honnête.
        replay = self.approved(
            "yourcut.asset_proxy_create",
            self.create_args(key="proxy-3"))
        self.assertTrue(replay["already_created"])
        self.assertEqual(
            len(list((self.bundle / "proxies").glob("*.mp4"))), 1)
        # Toggle proxy : lecture servie par le proxy (status +
        # asset_probe), export toujours original.
        toggled = self.approved(
            "yourcut.asset_proxy_toggle",
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": "toggle-1", "mode": "proxy"})
        self.assertEqual(toggled["mode_actif"], "proxy")
        self.assertTrue(toggled["export_toujours_original"])
        self.assertEqual(self.status()["source_used"], "proxy")
        payload, is_error = self.call(
            "yourcut.asset_probe",
            {"project_id": "yc_demo", "asset_id": "asset_video1"})
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["source_used"], "proxy")
        self.assertEqual(payload["proxy"]["width"], 960)
        # La résolution d'asset du rendu ne suit jamais proxy_mode :
        # elle ne lit que assets[].paths (original 1920x1080).
        from yourcut.mcp.jobs_render import RenderEngine
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        _asset, resolved = RenderEngine(self.root)._asset_file(
            self.bundle, doc, "asset_video1")
        self.assertEqual(resolved.name, "source.mp4")
        # Retour original : source relue originale, fichier conservé.
        self.approved(
            "yourcut.asset_proxy_toggle",
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": "toggle-2", "mode": "original"})
        self.assertEqual(self.status()["source_used"], "original")
        self.assertEqual(
            len(list((self.bundle / "proxies").glob("*.mp4"))), 1)

    def test_refus_honnetes_avant_approbation(self):
        # Asset audio : proxy_not_applicable, aucune demande déposée.
        payload, is_error = self.call(
            "yourcut.asset_proxy_create",
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": "proxy-audio",
             "asset_id": "asset_audio1"})
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "proxy_not_applicable")
        # Preset hors catalogue fermé : refus schéma.
        payload, is_error = self.call(
            "yourcut.asset_proxy_create",
            self.create_args(key="proxy-preset",
                             preset="prores_proxy_quarter"))
        self.assertTrue(is_error, payload)
        # path libre : argument non autorisé.
        payload, is_error = self.call(
            "yourcut.asset_proxy_create",
            self.create_args(key="proxy-path", path="/tmp/x.mp4"))
        self.assertTrue(is_error, payload)
        self.assertFalse((self.bundle / "proxies").exists())

    def test_proxy_perime_apres_changement_source(self):
        self.approved("yourcut.asset_proxy_create",
                      self.create_args(key="proxy-stale-1"))
        self.approved(
            "yourcut.asset_proxy_toggle",
            {"project_id": "yc_demo", "expected_revision": 3,
             "idempotency_key": "toggle-stale", "mode": "proxy"})
        self.assertEqual(self.status()["source_used"], "proxy")
        # Source remplacée (nouveau contenu + nouveau hash déclaré).
        video = self.bundle / "media" / "source.mp4"
        _make_video(video, color="blue")
        doc_path = self.bundle / "yourcut.json"
        doc = json.loads(doc_path.read_text())
        doc["assets"][0]["sha256"] = _sha(video)
        doc_path.write_text(json.dumps(doc), encoding="utf-8")
        status = self.status()
        self.assertTrue(status["proxy"]["stale"])
        self.assertEqual(status["source_used"], "original")
        self.assertEqual(status["source_fallback_reason"],
                         "proxy_stale")
        payload, is_error = self.call(
            "yourcut.asset_probe",
            {"project_id": "yc_demo", "asset_id": "asset_video1"})
        self.assertFalse(is_error, payload)
        self.assertEqual(payload["source_used"], "original")
        self.assertEqual(payload["source_fallback_reason"],
                         "proxy_stale")

    def test_bundle_validation_proxy_et_ancien_bundle(self):
        from yourcut.core.bundle import (
            ValidationError, new_project, validate_document)
        doc = new_project("Démo", project_id="yc_demo")
        doc["assets"] = [{
            "id": "asset_video1", "kind": "video",
            "sha256": self.video_sha,
            "paths": ["media/source.mp4"]}]
        validate_document(doc)  # ancien bundle : valide inchangé
        doc["settings"]["proxy_mode"] = "turbo"
        doc["assets"][0]["proxy"] = {
            "preset": "proxy-540p", "path": "../evil.mp4",
            "sha256": "xyz", "source_sha256": self.video_sha,
            "width": 0, "height": 540}
        with self.assertRaises(ValidationError) as ctx:
            validate_document(doc)
        proxy_issues = [i for i in ctx.exception.issues
                        if "proxy" in i]
        self.assertGreaterEqual(len(proxy_issues), 4,
                                ctx.exception.issues)
        # Enregistrement proxy valide : accepté.
        doc["settings"]["proxy_mode"] = "proxy"
        doc["assets"][0]["proxy"] = {
            "preset": "proxy-540p",
            "path": f"proxies/{self.video_sha}.mp4",
            "sha256": self.video_sha,
            "source_sha256": self.video_sha,
            "width": 960, "height": 540}
        validate_document(doc)


if __name__ == "__main__":
    unittest.main()
