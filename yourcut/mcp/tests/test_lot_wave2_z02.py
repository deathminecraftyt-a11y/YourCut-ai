"""Lot wave2-z02 (2026-12-27) — audit réserve NOT_WIRED, IDs
587,588,792,803,805,807,810,811,812,813,814,815,816,817,818.

Ces IDs étaient marqués NOT_WIRED à l'époque des vagues 6/7/11
(render_create / export_interchange / asset_import non branchés).
Depuis, _NOT_WIRED est vide dans server.py : ce lot re-prouve
chaque ID par un appel MCP réel approuvé + mesure indépendante
(ffprobe / contenu du fichier publié), sans nouvel outil.

Bornes honnêtes à l'époque : 810 = 8K rendu local court (pas de
preset 8K catalogue, width/height explicites bornés 7680) ; 818 =
fps rationnel 47/2, mais 24000/1001 (23,976) inexprimable
(fps_num/fps_den <= 1000) ; 803 = import 4K déposé en confiné.
Ces trois limites sont corrigées par le lot wave2-z11 (fps NTSC
rendus mesurés, preset yourcut-youtube-8k, import source 5K) :
voir test_lot_wave2_z11.py.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from yourcut.mcp.agent_loop import ApprovalInbox
from yourcut.mcp.asset_import import deposit
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _ff(*argv):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=300)


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def _video(path):
    return next(s for s in _probe(path)["streams"]
                if s["codec_type"] == "video")


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    _ff("-f", "lavfi", "-i", "color=c=0x204060:s=320x180:r=10:d=2",
        "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-shortest", str(src))
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Wave2z02", "revision": 1,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video", "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 1000 * TICKS_MS,
                           "speed": 1, "effects": [], "gain_db": 0}]}],
        "effects": [],
        "captions": [{"id": "cap_fr", "language": "fr",
                      "name": "Français", "cues": [{
                          "id": "cue1",
                          "start_ticks": 200 * TICKS_MS,
                          "end_ticks": 900 * TICKS_MS,
                          "text": "Sous-titre wave2-z02"}]}],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Z02Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-z02-")
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.counter = 0

    def call(self, name, args):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        return (r["result"]["structuredContent"],
                r["result"]["isError"])

    def approved(self, name, args):
        self.counter += 1
        args = {"project_id": "yc_demo", "expected_revision": 1,
                "idempotency_key": f"z02-{self.counter}", **args}
        payload, err = self.call(name, args)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(Path(self.root))
        inbox.approve(req, expected_hash=inbox.pending(
            req)["action_hash"])
        payload, err = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(err, payload)
        return payload

    def render(self, preset_id, **extra):
        payload = self.approved("yourcut.render_create", {
            "preset_id": preset_id, "include_before_after": False,
            "subtitle_mode": "none", **extra})
        job_id = payload["job_id"]
        deadline = time.time() + 600
        while time.time() < deadline:
            status, err = self.call("yourcut.job_status",
                                    {"job_id": job_id})
            self.assertFalse(err, status)
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                self.assertEqual(status["status"], "succeeded",
                                 status)
                artifact = status["result"]["artifact"]
                path = self.bundle / "exports" / (
                    artifact["render_id"] + "."
                    + artifact["container"])
                self.assertTrue(path.is_file(), path)
                return status["result"], path
            time.sleep(0.05)
        self.fail(f"job {job_id} non terminé")

    def test_587_588_export_srt_vtt(self):
        srt = self.approved("yourcut.export_interchange",
                            {"format": "srt"})
        path = self.bundle / "exports" / (
            srt["artifact"]["artifact_id"] + ".srt")
        text = path.read_text(encoding="utf-8")
        print("z02 587 srt:", repr(text[:120]))
        self.assertIn("00:00:00,200 --> 00:00:00,900", text)
        self.assertIn("Sous-titre wave2-z02", text)
        self.assertEqual(
            "sha256:" + hashlib.sha256(
                path.read_bytes()).hexdigest(),
            srt["artifact"]["sha256"])

        vtt = self.approved("yourcut.export_interchange",
                            {"format": "vtt"})
        path = self.bundle / "exports" / (
            vtt["artifact"]["artifact_id"] + ".vtt")
        text = path.read_text(encoding="utf-8")
        print("z02 588 vtt:", repr(text[:120]))
        self.assertTrue(text.startswith("WEBVTT"), text[:40])
        self.assertIn("00:00:00.200 --> 00:00:00.900", text)
        self.assertIn("Sous-titre wave2-z02", text)

    def test_792_wav_bounce(self):
        res = self.approved("yourcut.audio_bounce_create", {
            "source_kind": "sfx", "sfx_type": "whoosh",
            "format": "wav", "bit_depth": 24,
            "duration_s": 1.0, "seed": 5})
        art = res["artifact"]
        path = self.bundle / "exports" / (
            f"{art['artifact_id']}.{art['format']}")
        data = path.read_bytes()
        print("z02 792 wav:", art, res.get("measurements"))
        self.assertEqual(art["format"], "wav")
        self.assertTrue(data.startswith(b"RIFF"), data[:12])
        self.assertEqual(data[8:12], b"WAVE")
        streams = _probe(path)["streams"]
        self.assertEqual(streams[0]["codec_name"], "pcm_s24le",
                         streams)

    def test_803_import_haute_resolution(self):
        hires = Path(self.root) / "hires4k.mp4"
        _ff("-f", "lavfi", "-i",
            "color=c=0x402060:s=3840x2160:r=10:d=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "32",
            str(hires))
        dep = deposit(self.root, "yc_demo", hires, kind="video")
        print("z02 803 deposit:", dep)
        res = self.approved("yourcut.asset_import", {
            "asset_id": dep["asset_id"], "kind": "video",
            "sha256": dep["sha256"]})
        print("z02 803 import:", res)
        listing, err = self.call("yourcut.asset_list",
                                 {"project_id": "yc_demo"})
        self.assertFalse(err, listing)
        found = [a for a in listing["assets"]
                 if a["id"] == dep["asset_id"]]
        self.assertEqual(len(found), 1, listing)
        probe = found[0].get("probe") or {}
        print("z02 803 asset probe:", probe)
        width = probe.get("width") or (
            probe.get("video") or {}).get("width")
        height = probe.get("height") or (
            probe.get("video") or {}).get("height")
        self.assertEqual((width, height), (3840, 2160), found[0])

    def test_805_807_810_811_resolutions(self):
        cases = [
            # id, preset, extra, largeur, hauteur
            (805, "yourcut-youtube-1080p", {}, 1920, 1080),
            (807, "yourcut-youtube-4k", {}, 3840, 2160),
            (810, "yourcut-apercu-rapide",
             {"width": 7680, "height": 4320, "fps_num": 10,
              "fps_den": 1, "crf": 32,
              "ranges": [{"start_s": 0, "end_s": 0.4}]},
             7680, 4320),
            (811, "yourcut-apercu-rapide",
             {"width": 1000, "height": 562, "fps_num": 10,
              "fps_den": 1}, 1000, 562),
        ]
        for matrice_id, preset, extra, width, height in cases:
            result, path = self.render(preset, **extra)
            stream = _video(path)
            print(f"z02 {matrice_id} {preset}:",
                  stream["width"], "x", stream["height"],
                  stream["codec_name"], path.stat().st_size)
            self.assertEqual(
                (stream["width"], stream["height"]),
                (width, height), stream)
            self.assertEqual(stream["codec_name"], "h264")

    def test_812_a_818_fps(self):
        cases = [(812, 24, 1), (813, 25, 1), (814, 30, 1),
                 (815, 50, 1), (816, 60, 1), (817, 120, 1),
                 (818, 47, 2)]
        for matrice_id, num, den in cases:
            result, path = self.render(
                "yourcut-apercu-rapide", width=160, height=90,
                fps_num=num, fps_den=den,
                ranges=[{"start_s": 0, "end_s": 0.5}])
            stream = _video(path)
            print(f"z02 {matrice_id} fps {num}/{den}:",
                  "avg", stream.get("avg_frame_rate"),
                  "r", stream.get("r_frame_rate"),
                  "frames", stream.get("nb_frames"))
            self.assertEqual(stream["avg_frame_rate"],
                             f"{num}/{den}", stream)

    def test_818_limite_23976_corrigee_z11(self):
        # z11 : 24000/1001 exprimable (bornes 120120/1001 + ratio
        # [1,120]) ; la demande part en approbation, rendu mesuré
        # dans test_lot_wave2_z11.
        payload, err = self.call("yourcut.render_create", {
            "project_id": "yc_demo", "expected_revision": 1,
            "idempotency_key": "z02-23976",
            "preset_id": "yourcut-apercu-rapide",
            "fps_num": 24000, "fps_den": 1001})
        print("z02 818 limite 24000/1001 corrigée z11:", payload)
        self.assertTrue(err, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)


if __name__ == "__main__":
    unittest.main()
