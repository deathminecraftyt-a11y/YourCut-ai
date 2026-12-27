"""Lot wave45 (relance après lot38, w10) — moteur séparé, 11 IDs.

IDs MATRICE moteur_separe : 763, 764, 765, 766, 771, 772, 773,
797, 798, 800, 831. Aucun nouvel outil :
- ``yourcut.system_capability_list`` include_moteur_separe :
  sonde réelle Blender/FFmpeg, statut promouvable ou refus typé
  non promouvable par ID (763-766 Blender absent ici).
- ``yourcut.preset_create`` + ``yourcut.render_create``
  existants : rendus réels FFmpeg relus ffprobe sur fichier
  (771 h264, 772 hevc/hvc1, 773 av1, 797 ogg theora+vorbis,
  798 opus 48 kHz, 800 ac3, 831 mp4), approbation renforcée
  réelle via ApprovalInbox, QA du job (codecs vidéo+audio).
Limites : AC-3 stéréo (pas 5.1), OGG theora+vorbis/opus (pas
audio seul), HEVC/AV1/theora VBR seulement (CBR refusé typé).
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
from unittest import mock

from yourcut.core.bundle import create_bundle
from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.server import McpServer

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
TICKS = 254_016_000_000
IDS = [763, 764, 765, 766, 771, 772, 773, 797, 798, 800, 831]


def _probe(path):
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    return json.loads(out.stdout)


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe requis")
class LotWave45MoteurSepareTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / "root"
        self.bundle = self.root / "demo.yourcut"
        (self.bundle / "media").mkdir(parents=True)
        src = self.bundle / "media" / "clip.mp4"
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
             "-i", "testsrc2=size=640x360:rate=25:duration=2",
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", str(src)],
            check=True, capture_output=True)
        self.revision = 3
        doc = create_bundle(
            self.bundle, "Démo wave45",
            settings={"width": 640, "height": 360,
                      "fps": {"num": 25, "den": 1}})
        doc["project_id"] = "yc_demo"
        doc["revision"] = self.revision
        doc["assets"] = [{
            "id": "asset_1", "kind": "video",
            "sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
            "paths": ["media/clip.mp4"],
            "probe": {"width": 640, "height": 360}}]
        doc["timelines"] = [{
            "id": "tl_1", "name": "Principale",
            "sequence_id": "tl_1",
            "clips": [{"id": "clip_1", "track": "V1",
                       "asset": "asset_1", "start_ticks": 0,
                       "source_in_ticks": 0,
                       "duration_ticks": 2 * TICKS, "speed": 1,
                       "effects": [], "gain_db": 0}]}]
        doc["captions"] = []
        (self.bundle / "yourcut.json").write_text(
            json.dumps(doc), encoding="utf-8")
        key_file = pathlib.Path(self.tmp.name) / "device.key"
        env = mock.patch.dict(
            os.environ, {"YOURCUT_APPROVAL_KEY_FILE": str(key_file)})
        env.start()
        self.addCleanup(env.stop)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        resp = self.srv.handle({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        return resp["result"]["structuredContent"]

    def approved(self, name, args, key):
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision,
                "idempotency_key": key, **args}
        first = self.call(name, args)
        err = first.get("error") or {}
        self.assertEqual(err.get("code"), "approval_required",
                         f"{name}: {first}")
        req = err["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        done = self.call(name, {**args,
                                "approval_request_id": req})
        self.assertNotIn("error", done, f"{name}: {done}")
        return done

    def render_preset(self, preset_id, key, **overrides):
        created = self.approved("yourcut.preset_create", {
            "preset_id": preset_id, "name": preset_id,
            "base_preset_id": "yourcut-apercu-rapide",
            "width": 640, "height": 360,
            "video_bitrate_mbps": 4.0, **overrides},
            f"w45-preset-{key}")
        self.assertEqual(created["preset"]["id"], preset_id)
        started = self.approved("yourcut.render_create", {
            "project_id": "yc_demo", "preset_id": preset_id},
            f"w45-render-{key}")
        job_id = started["job_id"]
        deadline = time.time() + 180
        payload = {}
        while time.time() < deadline:
            payload = self.call("yourcut.job_status",
                                {"job_id": job_id})
            if payload.get("status") in (
                    "succeeded", "failed", "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(payload.get("status"), "succeeded",
                         payload)
        result = payload["result"]
        artifact = result["artifact"]
        path = (self.bundle / "exports"
                / f"{artifact['render_id']}.{artifact['container']}")
        self.assertTrue(path.is_file(), path)
        self.assertGreater(path.stat().st_size, 0)
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                path.read_bytes()).hexdigest(),
            artifact["sha256"])
        return result, path, _probe(path)

    @staticmethod
    def _codecs(probe):
        streams = probe["streams"]
        video = next(s for s in streams
                     if s["codec_type"] == "video")
        audio = next(s for s in streams
                     if s["codec_type"] == "audio")
        return video, audio

    # 763-766 + sonde complète des 11 IDs
    def test_sonde_moteur_separe_11_ids(self):
        result = self.call("yourcut.system_capability_list",
                           {"include_moteur_separe": True})
        self.assertNotIn("error", result, result)
        report = result["moteur_separe"]
        self.assertEqual(report["ids"], IDS)
        self.assertEqual(report["total"], 11)
        by_id = {e["id_matrice"]: e for e in report["entries"]}
        self.assertEqual(sorted(by_id), IDS)
        for ident in (763, 764, 765, 766):
            entry = by_id[ident]
            # Blender absent ici ou template non allowlisté :
            # jamais promouvable sans moteur + template audité.
            self.assertEqual(entry["statut"], "non_promouvable",
                             entry)
            self.assertIn(entry["refus"]["code"],
                          ("engine_unavailable",
                           "template_not_allowlisted"))
            self.assertTrue(entry["refus"]["message_fr"])
        for ident in (771, 772, 773, 797, 798, 800, 831):
            entry = by_id[ident]
            if entry["statut"] == "promouvable":
                self.assertIn("preset_create",
                              entry["mcp_existant"])
            else:  # encodeur absent = refus typé, pas un succès
                self.assertEqual(entry["refus"]["code"],
                                 "encoder_unavailable")

    # 771 H.264 + 831 MP4
    def test_h264_mp4_771_831(self):
        result, path, probe = self.render_preset(
            "user-w45-h264", "h264", container="mp4",
            video_codec="h264", audio_codec="aac",
            audio_bitrate_kbps=128)
        video, audio = self._codecs(probe)
        self.assertEqual(path.suffix, ".mp4")
        self.assertEqual(video["codec_name"], "h264")
        self.assertEqual(audio["codec_name"], "aac")
        self.assertEqual(result["qa"]["probe"]["video_codec"],
                         "h264")
        self.assertIn("mp4", probe["format"]["format_name"])

    # 772 HEVC hvc1 + 800 AC-3 (même fichier réel)
    def test_hevc_ac3_772_800(self):
        result, path, probe = self.render_preset(
            "user-w45-hevc", "hevc", container="mp4",
            video_codec="hevc", audio_codec="ac3",
            audio_bitrate_kbps=192)
        video, audio = self._codecs(probe)
        self.assertEqual(video["codec_name"], "hevc")
        self.assertEqual(video.get("codec_tag_string"), "hvc1")
        self.assertEqual(audio["codec_name"], "ac3")
        self.assertEqual(int(audio["sample_rate"]), 48000)
        self.assertEqual(audio["channels"], 2)
        self.assertEqual(result["qa"]["probe"]["audio_codec"],
                         "ac3")

    # 773 AV1
    def test_av1_773(self):
        result, path, probe = self.render_preset(
            "user-w45-av1", "av1", container="mp4",
            video_codec="av1", audio_codec="aac",
            audio_bitrate_kbps=128)
        video, audio = self._codecs(probe)
        self.assertEqual(video["codec_name"], "av1")
        self.assertEqual((video["width"], video["height"]),
                         (640, 360))
        self.assertEqual(result["qa"]["probe"]["video_codec"],
                         "av1")

    # 797 OGG vorbis + 798 Opus (conteneur ogg, theora)
    def test_ogg_vorbis_opus_797_798(self):
        _, path, probe = self.render_preset(
            "user-w45-ogg", "ogg", container="ogg",
            video_codec="theora", audio_codec="vorbis",
            audio_bitrate_kbps=128)
        video, audio = self._codecs(probe)
        self.assertEqual(path.suffix, ".ogg")
        self.assertEqual(video["codec_name"], "theora")
        self.assertEqual(audio["codec_name"], "vorbis")
        self.assertIn("ogg", probe["format"]["format_name"])

        _, path, probe = self.render_preset(
            "user-w45-opus", "opus", container="ogg",
            video_codec="theora", audio_codec="opus",
            audio_bitrate_kbps=128)
        video, audio = self._codecs(probe)
        self.assertEqual(audio["codec_name"], "opus")
        self.assertEqual(int(audio["sample_rate"]), 48000)

    # Refus fermés : combinaisons et CBR hevc, avant approbation
    def test_refus_types(self):
        for key, overrides in (
                ("bad-combo", {"container": "ogg",
                               "video_codec": "h264",
                               "audio_codec": "aac"}),
                ("bad-cbr", {"container": "mp4",
                             "video_codec": "hevc",
                             "audio_codec": "aac",
                             "bitrate_mode": "cbr"})):
            refused = self.call("yourcut.preset_create", {
                "project_id": "yc_demo",
                "expected_revision": self.revision,
                "idempotency_key": f"w45-{key}",
                "preset_id": f"user-w45-{key}", "name": key,
                "base_preset_id": "yourcut-apercu-rapide",
                **overrides})
            self.assertIn("error", refused, refused)
            self.assertNotEqual(
                refused["error"].get("code"), "approval_required",
                refused)
        listed = self.call("yourcut.preset_list",
                           {"container": "ogg"})
        self.assertNotIn("error", listed, listed)


if __name__ == "__main__":
    unittest.main()
