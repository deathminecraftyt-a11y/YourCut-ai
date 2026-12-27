"""Lot wave2-z11 (2026-12-27) — correction des limites z02.

1. fps rationnels NTSC 24000/1001 (23,976) et 30000/1001 (29,97)
   exprimables via render_create (bornes z02 : 1..1000, refusés) et
   rendus mesurés ffprobe avg_frame_rate exact. Bornes nouvelles
   alignées sur le ratio déjà appliqué au rendu (_fps : [1, 120]) :
   fps_num 1..120120 (= 120*1001), fps_den 1..1001, ratio [1, 120]
   refusé avant approbation sinon.
2. Preset catalogue 8K yourcut-youtube-8k (7680x4320, alias
   youtube-8k) : cohérent car le rendu 8K explicite z02 (810) a
   réussi et les bornes width/height vont déjà à 7680 ; prouvé par
   preset_list + rendu MCP réel court mesuré ffprobe.
3. Source > 4K : import borné d'un MP4 5120x2880 (5K, 1 s, généré
   localement) déposé en confiné, asset_import approuvé, probe
   relu via asset_list. 6K/8K source non testés dans ce lot.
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
from yourcut.mcp.jobs import JobError
from yourcut.mcp.jobs_render import validate_render_params
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _ff(*argv):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *argv],
                   check=True, capture_output=True, timeout=300)


def _video(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    return next(s for s in json.loads(out)["streams"]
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
        "project_id": "yc_demo", "name": "Wave2z11", "revision": 1,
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
        "effects": [], "captions": [],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


class ValidateFpsBoundsTest(unittest.TestCase):
    """Bornes unitaires, sans ffmpeg : RED avant correction z11."""

    def _params(self, num, den):
        return {"project_id": "yc_demo",
                "preset_id": "yourcut-apercu-rapide",
                "expected_revision": 1,
                "fps_num": num, "fps_den": den}

    def test_ntsc_ratios_accepted(self):
        for num, den in ((24000, 1001), (30000, 1001),
                         (60000, 1001), (120000, 1001), (47, 2)):
            clean = validate_render_params(self._params(num, den))
            self.assertEqual((clean["fps_num"], clean["fps_den"]),
                             (num, den))

    def test_out_of_bounds_refused(self):
        for num, den in ((240240, 1001),   # ratio 240 > 120
                         (121, 1),          # ratio > 120
                         (24000, 1002),     # den > 1001
                         (120121, 1001),    # num > 120120
                         (1, 2)):           # ratio < 1
            with self.assertRaises(JobError, msg=f"{num}/{den}"):
                validate_render_params(self._params(num, den))

    def test_preset_8k_known(self):
        clean = validate_render_params(
            {"project_id": "yc_demo", "expected_revision": 1,
             "preset_id": "yourcut-youtube-8k"})
        self.assertEqual(clean["preset_id"], "yourcut-youtube-8k")
        clean = validate_render_params(
            {"project_id": "yc_demo", "expected_revision": 1,
             "preset_id": "youtube-8k"})
        self.assertEqual(clean["preset_id"], "youtube-8k")


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotWave2Z11Test(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-z11-")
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
                "idempotency_key": f"z11-{self.counter}", **args}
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

    def test_fps_ntsc_rendus_mesures(self):
        for num, den in ((24000, 1001), (30000, 1001)):
            result, path = self.render(
                "yourcut-apercu-rapide", width=160, height=90,
                fps_num=num, fps_den=den,
                ranges=[{"start_s": 0, "end_s": 1}])
            stream = _video(path)
            print(f"z11 fps {num}/{den}:",
                  "avg", stream.get("avg_frame_rate"),
                  "r", stream.get("r_frame_rate"),
                  "frames", stream.get("nb_frames"),
                  "octets", path.stat().st_size)
            self.assertEqual(stream["avg_frame_rate"],
                             f"{num}/{den}", stream)

    def test_fps_hors_bornes_refuse_avant_approbation(self):
        payload, err = self.call("yourcut.render_create", {
            "project_id": "yc_demo", "expected_revision": 1,
            "idempotency_key": "z11-ratio240",
            "preset_id": "yourcut-apercu-rapide",
            "fps_num": 240240, "fps_den": 1001})
        print("z11 refus ratio 240:", payload)
        self.assertTrue(err, payload)
        self.assertNotEqual(payload["error"]["code"],
                            "approval_required", payload)

    def test_preset_8k_catalogue_et_rendu(self):
        listed, err = self.call("yourcut.preset_list", {})
        self.assertFalse(err, listed)
        found = [p for p in listed["presets"]
                 if p["id"] == "yourcut-youtube-8k"]
        print("z11 preset_list 8k:", found,
              "total", listed.get("total"))
        self.assertEqual(len(found), 1, listed)
        self.assertEqual((found[0]["width"], found[0]["height"]),
                         (7680, 4320), found[0])
        result, path = self.render(
            "yourcut-youtube-8k", fps_num=10, fps_den=1, crf=32,
            ranges=[{"start_s": 0, "end_s": 0.4}])
        stream = _video(path)
        print("z11 rendu preset 8k:", stream["width"], "x",
              stream["height"], stream["codec_name"],
              path.stat().st_size)
        self.assertEqual((stream["width"], stream["height"]),
                         (7680, 4320), stream)
        self.assertEqual(stream["codec_name"], "h264")

    def test_import_source_5k_borne(self):
        hires = Path(self.root) / "hires5k.mp4"
        _ff("-f", "lavfi", "-i",
            "color=c=0x402060:s=5120x2880:r=10:d=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "32",
            str(hires))
        dep = deposit(self.root, "yc_demo", hires, kind="video")
        print("z11 5k deposit:", dep, hires.stat().st_size)
        res = self.approved("yourcut.asset_import", {
            "asset_id": dep["asset_id"], "kind": "video",
            "sha256": dep["sha256"]})
        print("z11 5k import:", res)
        listing, err = self.call("yourcut.asset_list",
                                 {"project_id": "yc_demo"})
        self.assertFalse(err, listing)
        found = [a for a in listing["assets"]
                 if a["id"] == dep["asset_id"]]
        self.assertEqual(len(found), 1, listing)
        probe = found[0].get("probe") or {}
        print("z11 5k asset probe:", probe)
        width = probe.get("width") or (
            probe.get("video") or {}).get("width")
        height = probe.get("height") or (
            probe.get("video") or {}).get("height")
        self.assertEqual((width, height), (5120, 2880), found[0])


if __name__ == "__main__":
    unittest.main()
