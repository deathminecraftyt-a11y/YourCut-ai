"""Lot wave04 ids 106,107,108,109,112,113,114 — appels MCP réels.

Aucun nouvel outil (129 inchangés, registre/matrice/manifeste non
touchés) : extensions de media_organize (action=audio_playback/
temp_cleanup/collect/consolidate), asset_import (auto_proxy) et
asset_proxy_status/create/toggle existants. Médias réels ffmpeg,
fichiers/effets vérifiés sur disque + ffprobe, pas de plan seul.
"""

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest
import wave
from unittest import mock

from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
TICKS = 254_016_000_000


def _run(args):
    subprocess.run(args, check=True, capture_output=True)


def _video(path, color="red", freq=440):
    _run([FFMPEG, "-y", "-hide_banner", "-nostdin",
          "-f", "lavfi", "-i", f"color={color}:s=1280x720:r=25:d=2",
          "-f", "lavfi", "-i", f"sine=frequency={freq}:duration=2",
          "-map", "0:v", "-map", "1:a", "-shortest",
          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
          str(path)])


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe requis")
class LotWave04Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = pathlib.Path(self.tmp.name)
        self.root = base / "root"
        self.bundle = self.root / "demo.yourcut"
        (self.bundle / "media").mkdir(parents=True)
        video = self.bundle / "media" / "rush.mp4"
        _video(video)
        audio = self.bundle / "media" / "voix.wav"
        _run([FFMPEG, "-y", "-hide_banner", "-nostdin", "-f", "lavfi",
              "-i", "sine=frequency=880:duration=2",
              "-c:a", "pcm_s16le", str(audio)])
        image = self.bundle / "media" / "affiche.png"
        _run([FFMPEG, "-y", "-hide_banner", "-nostdin", "-f", "lavfi",
              "-i", "color=blue:s=640x480:d=1", "-frames:v", "1",
              str(image)])
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Démo wave04",
            "revision": 3,
            "settings": {"width": 1920, "height": 1080},
            "documents": [],
            "assets": [
                {"id": "asset_video1", "kind": "video",
                 "sha256": _sha(video), "paths": ["media/rush.mp4"],
                 "probe": {"width": 1280, "height": 720}},
                {"id": "asset_audio1", "kind": "audio",
                 "sha256": _sha(audio), "paths": ["media/voix.wav"],
                 "probe": {}},
                {"id": "asset_image1", "kind": "image",
                 "sha256": _sha(image),
                 "paths": ["media/affiche.png"], "probe": {}},
            ],
            "timelines": [{
                "id": "tl1", "name": "Montage",
                "clips": [
                    {"id": "clip_v", "asset": "asset_video1",
                     "track": "V1", "start_ticks": 0,
                     "source_in_ticks": TICKS // 2,
                     "duration_ticks": TICKS},
                    {"id": "clip_a", "asset": "asset_audio1",
                     "track": "A1", "start_ticks": 0,
                     "source_in_ticks": 0,
                     "duration_ticks": TICKS},
                ]}],
            "effects": [], "captions": [],
            "history": {"head": None, "operations": []},
        }
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        env = mock.patch.dict(os.environ, {
            "YOURCUT_APPROVAL_KEY_FILE":
                str(base / "device" / "device.key")})
        env.start()
        self.addCleanup(env.stop)
        self.server = McpServer(self.root, ["quantum:yourcut:write"])
        self.addCleanup(self.server.close)
        self._mid = 0
        self.server.handle({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "test-wave04"}}})
        self._key = 0

    def call(self, name, args):
        self._mid += 1
        result = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid, "method": "tools/call",
            "params": {"name": name, "arguments": args}})["result"]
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

    def media(self, **args):
        self._key += 1
        return self.approved("yourcut.media_organize", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": f"wave04-{self._key}", **args})

    def test_106_107_109_lecture_audio_proxy_puis_original(self):
        # 107 : création + statut proxy existants, fichier réel.
        created = self.approved("yourcut.asset_proxy_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-proxy",
            "asset_id": "asset_video1"})
        self.assertEqual(
            (created["proxy"]["width"], created["proxy"]["height"]),
            (960, 540))
        self.approved("yourcut.asset_proxy_toggle", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-toggle-proxy", "mode": "proxy"})
        # 106 : lecture directe décodée depuis le proxy.
        play = self.media(action="audio_playback",
                          asset_id="asset_video1",
                          start_ms=0, duration_ms=1000)
        self.assertEqual(play["source_used"], "proxy")
        self.assertEqual(play["sample_rate"], 48000)
        self.assertEqual(play["channels"], 2)
        self.assertGreaterEqual(play["duration_ms"], 900)
        self.assertGreater(play["rms_dbfs"], -40)
        wav_path = (self.bundle / "previews" / "playback"
                    / f"{play['playback_id']}.wav")
        self.assertTrue(wav_path.is_file())
        self.assertEqual(_sha(wav_path), play["sha256"])
        with wave.open(str(wav_path), "rb") as wav:
            self.assertEqual(wav.getframerate(), 48000)
            self.assertGreater(wav.getnframes(), 40000)
        probe = json.loads(subprocess.run(
            [FFPROBE, "-v", "error", "-show_streams", "-of", "json",
             str(wav_path)], check=True, capture_output=True,
            text=True).stdout)
        self.assertEqual(probe["streams"][0]["codec_name"],
                         "pcm_s16le")
        self.assertNotIn(str(self.bundle), json.dumps(play))
        # Lecture d'un asset audio pur aussi.
        play_audio = self.media(action="audio_playback",
                                asset_id="asset_audio1",
                                duration_ms=500)
        self.assertEqual(play_audio["source_used"], "original")
        self.assertEqual(
            play_audio["source_fallback_reason"], "proxy_missing")
        # 109 : retour original, lecture servie par l'original,
        # proxy conservé, résolution export = original.
        self.approved("yourcut.asset_proxy_toggle", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-toggle-original",
            "mode": "original"})
        play2 = self.media(action="audio_playback",
                           asset_id="asset_video1", duration_ms=1000)
        self.assertEqual(play2["source_used"], "original")
        self.assertEqual(
            len(list((self.bundle / "proxies").glob("*.mp4"))), 1)
        from yourcut.mcp.jobs_render import RenderEngine
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        _asset, resolved = RenderEngine(self.root)._asset_file(
            self.bundle, doc, "asset_video1")
        self.assertEqual(resolved.name, "rush.mp4")
        # Refus honnêtes avant approbation : image, start hors durée.
        for args, code in (
                ({"action": "audio_playback",
                  "asset_id": "asset_image1"}, "audio_unavailable"),
                ({"action": "audio_playback",
                  "asset_id": "asset_audio1", "start_ms": 99999},
                 "invalid_argument")):
            self._key += 1
            payload, is_error = self.call("yourcut.media_organize", {
                "project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": f"w04-refus-{self._key}", **args})
            self.assertTrue(is_error, payload)
            self.assertEqual(payload["error"]["code"], code, payload)

    def test_108_proxy_automatique_a_import(self):
        from yourcut.mcp.asset_import import deposit
        base = pathlib.Path(self.tmp.name)
        src1, src2 = base / "auto1.mp4", base / "auto2.mp4"
        _video(src1, color="green", freq=660)
        _video(src2, color="yellow", freq=770)
        dep1 = deposit(self.root, "yc_demo", src1)
        imported = self.approved("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-import-auto",
            "asset_id": dep1["asset_id"], "kind": "video",
            "sha256": dep1["sha256"], "auto_proxy": True})
        self.assertTrue(imported["auto_proxy"])
        self.assertEqual(
            (imported["proxy"]["proxy"]["width"],
             imported["proxy"]["proxy"]["height"]), (960, 540))
        status, is_error = self.call("yourcut.asset_proxy_status", {
            "project_id": "yc_demo", "asset_id": dep1["asset_id"]})
        self.assertFalse(is_error, status)
        self.assertTrue(status["proxy"]["online"])
        self.assertFalse(status["proxy"]["stale"])
        doc = json.loads((self.bundle / "yourcut.json").read_text())
        self.assertTrue(doc["settings"]["proxy_auto_on_import"])
        # Import suivant sans flag : automatique via le réglage.
        dep2 = deposit(self.root, "yc_demo", src2)
        imported2 = self.approved("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-import-auto2",
            "asset_id": dep2["asset_id"], "kind": "video",
            "sha256": dep2["sha256"]})
        self.assertTrue(imported2["auto_proxy"])
        self.assertTrue(imported2["proxy"]["proxy"]["online"])
        self.assertEqual(
            len(list((self.bundle / "proxies").glob("*.mp4"))), 2)
        # auto_proxy sur audio : refus avant approbation.
        payload, is_error = self.call("yourcut.asset_import", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-import-refus",
            "asset_id": dep1["asset_id"], "kind": "audio",
            "sha256": dep1["sha256"], "auto_proxy": True})
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "proxy_not_applicable", payload)

    def test_112_113_114_nettoyage_collecte_consolidation(self):
        # Proxy pour include_proxies.
        self.approved("yourcut.asset_proxy_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "w04-proxy2",
            "asset_id": "asset_video1"})
        # 114 collecte : tous les médias + proxy, manifeste hashé.
        collect = self.media(action="collect", label="livraison",
                             include_proxies=True)
        self.assertEqual(collect["assets_total"], 3)
        self.assertEqual(collect["proxies_copied"], 1)
        self.assertTrue(collect["manifest_verified"])
        dest = self.bundle / "collected" / "livraison"
        manifest = json.loads(
            (dest / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(_sha(dest / "manifest.json"),
                         collect["manifest_sha256"])
        for entry in manifest["assets"]:
            self.assertEqual(_sha(dest / entry["stored_as"]),
                             entry["sha256"])
        # Rejeu même label/contenu : déjà fait, pas d'écrasement.
        again = self.media(action="collect", label="livraison",
                           include_proxies=True)
        self.assertTrue(again["already_done"])
        # Même label, autre contenu : refus avant approbation.
        self._key += 1
        payload, is_error = self.call("yourcut.media_organize", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": f"w04-conflict-{self._key}",
            "action": "collect", "label": "livraison",
            "exclude_unused": True})
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"], "label_conflict")
        # 113 consolidation : seuls utilisés (vidéo+audio, pas
        # l'image), handles par clip au manifeste.
        consol = self.media(action="consolidate", label="archive",
                            handles_ms=250, include_proxies=True)
        self.assertEqual(consol["assets_total"], 2)
        self.assertEqual(consol["files_total"], 2)
        self.assertTrue(consol["manifest_verified"])
        cmanifest = json.loads((
            self.bundle / "consolidated" / "archive"
            / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(
            {e["asset_id"] for e in cmanifest["assets"]},
            {"asset_video1", "asset_audio1"})
        clip_v = next(c for c in cmanifest["clips"]
                      if c["clip_id"] == "clip_v")
        self.assertEqual(clip_v["source_in_ms"], 500)
        self.assertEqual(clip_v["consolidated_in_ms"], 250)
        self.assertEqual(clip_v["consolidated_out_ms"], 1750)
        # 112 nettoyage : vieux temporaires supprimés, récents et
        # médias/proxies/document intacts.
        tmp_dir = self.bundle / "tmp"
        tmp_dir.mkdir()
        old = tmp_dir / "vieux.bin"
        old.write_bytes(b"x" * 1234)
        recent = tmp_dir / "recent.bin"
        recent.write_bytes(b"y" * 10)
        root_tmp = self.bundle / ".yourcut.json.abc.tmp"
        root_tmp.write_bytes(b"z" * 5)
        past = time.time() - 30 * 86400
        os.utime(old, (past, past))
        os.utime(root_tmp, (past, past))
        clean = self.media(action="temp_cleanup", older_than_days=7)
        self.assertEqual(clean["deleted_files"], 2)
        self.assertEqual(clean["bytes_freed"], 1239)
        self.assertEqual(clean["kept_recent_files"], 1)
        self.assertFalse(old.exists())
        self.assertFalse(root_tmp.exists())
        self.assertTrue(recent.is_file())
        self.assertTrue((self.bundle / "media" / "rush.mp4").is_file())
        self.assertEqual(
            len(list((self.bundle / "proxies").glob("*.mp4"))), 1)
        self.assertTrue((self.bundle / "yourcut.json").is_file())
        self.assertTrue((dest / "manifest.json").is_file())

    def test_outils_129_et_specs_wave04(self):
        self._mid += 1
        tools = self.server.handle({
            "jsonrpc": "2.0", "id": self._mid,
            "method": "tools/list"})["result"]["tools"]
        self.assertEqual(len(tools), 169)
        by_name = {t["name"]: t for t in tools}
        media = by_name["yourcut.media_organize"]
        self.assertIn("audio_playback", json.dumps(media))
        self.assertIn("temp_cleanup", json.dumps(media))
        self.assertIn("auto_proxy",
                      json.dumps(by_name["yourcut.asset_import"]))


if __name__ == "__main__":
    unittest.main()
