"""Lot wave47 encodage (852,853,854,855,856,858,859,860,861,862,
863) : preuve par appel MCP réel sur les outils EXISTANTS
(plafond 130, aucun nouvel outil, pas d'export_encoders_list /
export_encoding_plan).

Moteur local ffmpeg/libx264 présent : preset_create (débit 853,
CBR 854, VBR 855, multipasse 861, audio 862, fréquence 863) +
render_create (FPS 852, CRF 856, logiciel/CPU 858/860) rendent de
vrais fichiers sondés ffprobe. GPU (859) : aucun encodeur matériel
branché ni GPU mesuré ici = refus typé engine_unavailable avant
approbation, non promouvable, aucun fichier. Serveur local réel,
aucun réseau, rien téléchargé.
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
from yourcut.mcp.encoding_engines import MATRIX_IDS, detect
from yourcut.mcp.server import McpServer

IDS = [852, 853, 854, 855, 856, 858, 859, 860, 861, 862, 863]
TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def run(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args],
                   check=True, capture_output=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)], check=True, capture_output=True)
    return json.loads(out.stdout)


def stream(data, kind):
    return next(s for s in data["streams"]
                if s["codec_type"] == kind)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_bundle(root: Path) -> Path:
    bundle = root / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip.mp4"
    # Mouvement + bruit : débit/CRF mesurables, pas une image fixe.
    run("-f", "lavfi", "-i",
        "testsrc2=size=320x180:rate=30:duration=2",
        "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=2",
        "-vf", "noise=alls=18:allf=t",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        "-c:a", "aac", "-shortest", str(src))
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Démo wave47",
        "revision": 3,
        "settings": {"width": 320, "height": 180,
                     "fps": {"num": 30, "den": 1}},
        "assets": [{"id": "asset_1", "kind": "video",
                    "sha256": sha(src),
                    "paths": ["media/clip.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 2 * TICKS, "speed": 1,
                           "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [], "history": {"head": None},
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class LotWave47EncodageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bundle = make_bundle(self.root)
        self.srv = McpServer(
            self.root, scopes=["quantum:yourcut:read",
                               "quantum:yourcut:write"])
        self.addCleanup(self.srv.close)
        self._mid = 0
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})

    def call(self, name, args):
        self._mid += 1
        r = self.srv.handle({"jsonrpc": "2.0", "id": self._mid,
                             "method": "tools/call",
                             "params": {"name": name,
                                        "arguments": args}})
        result = r["result"]
        return result["structuredContent"], result["isError"]

    def write(self, name, args, key):
        args = {"project_id": "yc_demo", "expected_revision": 3,
                "idempotency_key": key, **args}
        payload, is_error = self.call(name, args)
        self.assertTrue(is_error, payload)
        self.assertEqual(payload["error"]["code"],
                         "approval_required", payload)
        req = payload["error"]["approval_request_id"]
        inbox = ApprovalInbox(self.root)
        inbox.approve(req, expected_hash=inbox.pending(req)[
            "action_hash"])
        payload, is_error = self.call(
            name, {**args, "approval_request_id": req})
        self.assertFalse(is_error, payload)
        return payload

    def render(self, args, key):
        payload = self.write(
            "yourcut.render_create",
            {**args, "include_before_after": False}, key)
        job_id = payload["job_id"]
        deadline = time.time() + 300
        while time.time() < deadline:
            payload, is_error = self.call(
                "yourcut.job_status", {"job_id": job_id})
            self.assertFalse(is_error, payload)
            if payload["status"] in ("succeeded", "failed",
                                     "cancelled"):
                break
            time.sleep(0.1)
        self.assertEqual(payload["status"], "succeeded", payload)
        return payload["result"]

    def rendered_path(self, result):
        path = (self.bundle / "exports" / (
            result["artifact"]["render_id"] + "."
            + result["artifact"]["container"]))
        self.assertTrue(path.is_file(), path)
        self.assertEqual("sha256:" + sha(path),
                         result["artifact"]["sha256"])
        return path

    def test_plafond_130_aucun_nouvel_outil(self):
        lst = self.srv.handle({"jsonrpc": "2.0", "id": 99,
                               "method": "tools/list", "params": {}})
        tools = lst["result"]["tools"]
        self.assertEqual(len(tools), 169)
        names = {t["name"] for t in tools}
        for forbidden in ("yourcut.export_encoders_list",
                          "yourcut.export_encoding_plan"):
            self.assertNotIn(forbidden, names)
        by_name = {t["name"]: t for t in tools}
        render_props = by_name["yourcut.render_create"][
            "inputSchema"]["properties"]
        self.assertIn("encoder_preference", render_props)
        self.assertIn("fps_num", render_props)
        self.assertIn("crf", render_props)
        preset_props = by_name["yourcut.preset_create"][
            "inputSchema"]["properties"]
        self.assertIn("audio_sample_rate_hz", preset_props)
        self.assertEqual(
            preset_props["audio_sample_rate_hz"]["enum"],
            [22050, 32000, 44100, 48000, 88200, 96000])

    def test_capabilities_11_ids_etat_mesure(self):
        payload, is_error = self.call(
            "yourcut.system_capability_list", {})
        self.assertFalse(is_error, payload)
        states = payload["encoding_engines"]
        self.assertEqual([s["matrix_id"] for s in states], IDS)
        self.assertEqual(list(MATRIX_IDS), IDS)
        # Lot41 + wave2-z06 intacts : leurs 12 IDs toujours là
        # (65/76 ajoutés par z06), non écrasés.
        self.assertEqual(
            [s["matrix_id"] for s in payload["external_engines"]],
            [65, 76, 290, 291, 327, 330, 331, 332, 335, 341, 343,
             421])
        for state in states:
            self.assertEqual(
                state["promotable"],
                bool(state["engine_present"]
                     and state["code_wired"]), state)
        gpu = next(s for s in states if s["matrix_id"] == 859)
        self.assertFalse(gpu["promotable"], gpu)
        self.assertFalse(gpu["code_wired"], gpu)
        self.assertFalse(
            gpu["evidence"]["hw_encoder_wired_in_render"], gpu)
        for matrix_id in IDS:
            if matrix_id != 859:
                self.assertTrue(detect(matrix_id)["promotable"],
                                matrix_id)

    def test_859_gpu_refus_type_avant_approbation(self):
        before = set((self.bundle / "exports").glob("*")) \
            if (self.bundle / "exports").is_dir() else set()
        payload, is_error = self.call("yourcut.render_create", {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "expected_revision": 3,
            "idempotency_key": "wave47-gpu",
            "encoder_preference": "gpu"})
        self.assertTrue(is_error, payload)
        err = payload["error"]
        self.assertEqual(err["code"], "engine_unavailable", payload)
        message = json.dumps(payload, ensure_ascii=False)
        self.assertIn("859", message)
        self.assertIn("non promouvable", message)
        self.assertNotIn("approval_request_id", message)
        after = set((self.bundle / "exports").glob("*")) \
            if (self.bundle / "exports").is_dir() else set()
        self.assertEqual(before, after)

    def test_863_frequence_incompatible_refusee(self):
        payload, is_error = self.call("yourcut.preset_create", {
            "project_id": "yc_demo", "expected_revision": 3,
            "idempotency_key": "wave47-rate-bad",
            "preset_id": "user-wave47-bad", "name": "Bad rate",
            "base_preset_id": "yourcut-apercu-rapide",
            "container": "webm", "video_codec": "vp9",
            "audio_codec": "opus", "audio_sample_rate_hz": 96000})
        self.assertTrue(is_error, payload)
        self.assertNotIn("approval_request_id",
                         json.dumps(payload, ensure_ascii=False))

    def test_852_853_854_858_860_861_862_863_cbr_2passes(self):
        created = self.write("yourcut.preset_create", {
            "preset_id": "user-wave47-cbr", "name": "Wave47 CBR",
            "base_preset_id": "yourcut-apercu-rapide",
            "width": 320, "height": 180, "container": "mp4",
            "video_codec": "h264", "video_bitrate_mbps": 1.0,
            "bitrate_mode": "cbr", "passes": 2,
            "audio_codec": "aac", "audio_bitrate_kbps": 128,
            "audio_sample_rate_hz": 44100}, "wave47-preset-cbr")
        preset = created["preset"]
        self.assertEqual(preset["audio_sample_rate_hz"], 44100)
        self.assertEqual(preset["bitrate_mode"], "cbr")
        self.assertEqual(preset["passes"], 2)
        listed, is_error = self.call("yourcut.preset_list", {})
        self.assertFalse(is_error, listed)
        self.assertIn("user-wave47-cbr",
                      json.dumps(listed, ensure_ascii=False))

        result = self.render({
            "project_id": "yc_demo",
            "preset_id": "user-wave47-cbr",
            "expected_revision": 3,
            "fps_num": 47, "fps_den": 2,
            "encoder_preference": "cpu"}, "wave47-render-cbr")
        encoding = result["encoding"]
        self.assertEqual(encoding["encoder_preference"], "cpu")
        self.assertEqual(encoding["encoder_used"], "libx264")
        self.assertFalse(encoding["hardware_encoder_used"])
        self.assertEqual(encoding["bitrate_mode"], "cbr")
        self.assertEqual(encoding["passes"], 2)
        self.assertEqual(encoding["audio_sample_rate_hz"], 44100)
        self.assertEqual(
            encoding["measured_audio_sample_rate_hz"], 44100)
        data = probe(self.rendered_path(result))
        video, audio = stream(data, "video"), stream(data, "audio")
        self.assertEqual(video["codec_name"], "h264")
        self.assertEqual(video["avg_frame_rate"], "47/2")
        # CBR cible 1 Mb/s mesuré ffprobe (filler x264).
        self.assertAlmostEqual(int(video["bit_rate"]), 1_000_000,
                               delta=250_000)
        self.assertEqual(audio["codec_name"], "aac")
        self.assertEqual(audio["sample_rate"], "44100")

    def test_855_856_vbr_crf_qualite(self):
        self.write("yourcut.preset_create", {
            "preset_id": "user-wave47-vbr", "name": "Wave47 VBR",
            "base_preset_id": "yourcut-apercu-rapide",
            "width": 320, "height": 180, "container": "mp4",
            "video_codec": "h264", "video_bitrate_mbps": 8.0,
            "bitrate_mode": "vbr", "passes": 1,
            "audio_codec": "aac", "audio_bitrate_kbps": 96,
            "audio_sample_rate_hz": 48000}, "wave47-preset-vbr")
        sizes = {}
        for crf in (12, 32):
            result = self.render({
                "project_id": "yc_demo",
                "preset_id": "user-wave47-vbr",
                "expected_revision": 3, "crf": crf,
                "encoder_preference": "software"},
                f"wave47-render-crf{crf}")
            self.assertEqual(result["crf_used"], crf)
            self.assertEqual(result["encoding"]["bitrate_mode"],
                             "vbr")
            self.assertEqual(result["encoding"]["passes"], 1)
            self.assertEqual(
                result["encoding"]["encoder_preference"],
                "software")
            path = self.rendered_path(result)
            sizes[crf] = path.stat().st_size
            video = stream(probe(path), "video")
            self.assertEqual(video["codec_name"], "h264")
        # Contrôle qualité réel : CRF bas = fichier plus gros.
        self.assertGreater(sizes[12], sizes[32], sizes)

    def test_862_863_pcm_96000(self):
        self.write("yourcut.preset_create", {
            "preset_id": "user-wave47-pcm", "name": "Wave47 PCM",
            "base_preset_id": "yourcut-master-prores",
            "width": 320, "height": 180, "container": "mov",
            "video_codec": "h264", "video_bitrate_mbps": 2.0,
            "bitrate_mode": "vbr", "passes": 1,
            "audio_codec": "pcm_s24le",
            "audio_sample_rate_hz": 96000}, "wave47-preset-pcm")
        result = self.render({
            "project_id": "yc_demo",
            "preset_id": "user-wave47-pcm",
            "expected_revision": 3,
            "encoder_preference": "cpu"}, "wave47-render-pcm")
        self.assertEqual(result["encoding"]["audio_codec"],
                         "pcm_s24le")
        self.assertEqual(
            result["encoding"]["measured_audio_sample_rate_hz"],
            96000)
        audio = stream(probe(self.rendered_path(result)), "audio")
        self.assertEqual(audio["codec_name"], "pcm_s24le")
        self.assertEqual(audio["sample_rate"], "96000")


if __name__ == "__main__":
    unittest.main()
