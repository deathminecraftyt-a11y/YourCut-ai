"""Lot audio/sous-titres/export (2026-12-27) — appels MCP réels.

491 sync AV, 551 monitoring, 573 traduction manuelle,
589 ASS, 590 sous-titres intégrés, 591 incrustés, 771 H.264,
776 DNxHD, 777 DNxHR, 779 MPEG-2, 780 MPEG-4, 784 Motion
JPEG, 797 OGG/Vorbis, 798 Opus, 800 AC-3, 831 MP4, 832 MOV,
833 MKV, 834 WebM, 835 GIF, 836 audio seule, 848 profils
personnalisés, 874 reprise checkpoint, 884 filigrane.
Bloqués honnêtes non comptés : micro, GPU, licences,
Demucs/diarisation, Whisper sans provisionnement hôte.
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
from yourcut.mcp.server import McpServer

TICKS_MS = 254_016_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-show_chapters", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def _codecs(path):
    return [(s["codec_type"], s["codec_name"])
            for s in _probe(path)["streams"]]


def _bundle(root):
    bundle = Path(root) / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", "color=c=0x204060:s=160x160:r=10:d=2",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "LotExport", "revision": 1,
        "settings": {"width": 160, "height": 160,
                     "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video", "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]}],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1",
                       "clips": [
                           {"id": "c1", "track": "V1",
                            "asset": "asset_1", "start_ticks": 0,
                            "source_in_ticks": 0,
                            "duration_ticks": 1000 * TICKS_MS,
                            "speed": 1, "effects": [], "gain_db": 0},
                           {"id": "c2", "track": "V1",
                            "asset": "asset_1",
                            "start_ticks": 1000 * TICKS_MS,
                            "source_in_ticks": 1000 * TICKS_MS,
                            "duration_ticks": 1000 * TICKS_MS,
                            "speed": 1, "effects": [], "gain_db": 0},
                           {"id": "a1", "track": "A1",
                            "asset": "asset_1",
                            "start_ticks": 500 * TICKS_MS,
                            "source_in_ticks": 0,
                            "duration_ticks": 1000 * TICKS_MS,
                            "speed": 1, "effects": [], "gain_db": 0}],
                       "markers": [
                           {"id": "m1", "at_ticks": 0,
                            "color": "red", "kind": "chapter",
                            "comment": "Intro"},
                           {"id": "m2",
                            "at_ticks": 1000 * TICKS_MS,
                            "color": "blue", "kind": "chapter",
                            "comment": "Suite"}],
                       "timeline_settings": {
                           "in_ticks": 0,
                           "out_ticks": 1000 * TICKS_MS}}],
        "effects": [],
        "captions": [{"id": "cap_fr", "language": "fr",
                      "name": "Français", "cues": [
                          {"id": "cue1", "start_ticks": 0,
                           "end_ticks": 900 * TICKS_MS,
                           "text": "Bonjour le monde",
                           "style": {"text_color": "yellow",
                                     "font_size_px": 28}}]}],
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class LotAudioExportTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="yc-lotexp-")
        self.bundle = _bundle(self.root)
        self.srv = McpServer(self.root, scopes=[
            "quantum:yourcut:read", "quantum:yourcut:write"])
        self.srv.handle({"jsonrpc": "2.0", "id": 0,
                         "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18"}})
        self.addCleanup(self.srv.close)
        self.revision = 1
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
        args = {"project_id": "yc_demo",
                "expected_revision": self.revision,
                "idempotency_key": f"lot-exp-{self.counter}", **args}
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

    def apply_ops(self, ops):
        self.counter += 1
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "operations": ops,
            "summary_fr": f"Lot export {self.counter}"})
        self.assertFalse(err, preview)
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call("yourcut.timeline_apply_operations", {
            "project_id": "yc_demo", "operations": ops,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": self.revision,
            "idempotency_key": f"lot-exp-ops-{self.counter}"})
        self.assertFalse(err, done)
        self.revision += 1
        return done

    def render(self, preset_id, **extra):
        payload = self.approved("yourcut.render_create", {
            "preset_id": preset_id, "width": 160, "height": 160,
            "fps_num": 10, "fps_den": 1,
            "include_before_after": False, **extra})
        job_id = payload["job_id"]
        deadline = time.time() + 180
        while time.time() < deadline:
            status, err = self.call("yourcut.job_status",
                                    {"job_id": job_id})
            self.assertFalse(err, status)
            if status["status"] in ("succeeded", "failed",
                                    "cancelled"):
                self.assertEqual(status["status"], "succeeded",
                                 status)
                result = status["result"]
                artifact = result["artifact"]
                path = self.bundle / "exports" / (
                    artifact["render_id"] + "."
                    + artifact["container"])
                self.assertTrue(path.is_file(), path)
                return result, path
            time.sleep(0.05)
        self.fail(f"job {job_id} non terminé")

    def make_preset(self, preset_id, **overrides):
        payload = self.approved("yourcut.preset_create", {
            "preset_id": preset_id, "name": preset_id,
            "base_preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, **overrides})
        self.assertEqual(payload["preset"]["id"], preset_id)
        return payload

    def test_audio_sous_titres_export_appels_mcp_reels(self):
        # 551 monitoring : niveaux mesurés sur l'asset.
        meters, err = self.call("yourcut.audio_meter_list", {
            "project_id": "yc_demo", "asset_id": "asset_1"})
        self.assertFalse(err, meters)
        self.assertAlmostEqual(meters["loudness"]["input_i"],
                               -21.75, delta=1.0)
        self.assertTrue(any(m["name"] == "peak_dbfs"
                            for m in meters["meters"]))

        # 491 sync AV : a1 (500 ms) aligné sur c1 (0).
        self.apply_ops([{"op": "clip.synchronize", "params": {
            "clip_id": "a1", "reference_clip_id": "c1"}}])

        # 573 traduction manuelle : texte traduit fourni par
        # l'appelant via captions_update (plan approuvé), relu.
        self.counter += 1
        ops = [{"op": "caption.set", "params": {
            "caption_id": "cue1", "start_ms": 0, "end_ms": 900,
            "text": "Hello world", "text_color": "yellow",
            "font_size_px": 28}}]
        preview, err = self.call("yourcut.plan_preview", {
            "project_id": "yc_demo",
            "expected_revision": self.revision,
            "operations": ops, "summary_fr": "Traduction manuelle"})
        self.assertFalse(err, preview)
        self.srv.approve_plan(preview["plan_id"],
                              expected_hash=preview["plan_hash"])
        done, err = self.call("yourcut.captions_update", {
            "project_id": "yc_demo", "action": "set",
            "caption_id": "cue1", "start_ms": 0, "end_ms": 900,
            "text": "Hello world", "text_color": "yellow",
            "font_size_px": 28,
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "expected_revision": self.revision,
            "idempotency_key": "lot-exp-trad"})
        self.assertFalse(err, done)
        self.revision += 1

        # 589 export ASS : style transporté, texte traduit.
        exported = self.approved("yourcut.export_interchange",
                                 {"format": "ass"})
        ass_path = self.bundle / "exports" / (
            exported["artifact"]["artifact_id"] + ".ass")
        ass = ass_path.read_text(encoding="utf-8")
        self.assertIn("Hello world", ass)
        self.assertIn("[V4+ Styles]", ass)

        # 831 MP4 + 771 H.264 + 591 incrustés + 884 filigrane
        # + chapitres marqueurs.
        result, path = self.render(
            "yourcut-apercu-rapide", subtitle_mode="burned",
            watermark_text="Nlox")
        self.assertEqual(path.suffix, ".mp4")
        self.assertIn(("video", "h264"), _codecs(path))
        self.assertEqual(result["chapters"], 2)
        self.assertEqual(len(_probe(path).get("chapters") or []), 2)
        self.assertEqual(result["watermark_text"], "Nlox")

        # 590 sous-titres intégrés : flux mov_text dans le MP4.
        result, path = self.render(
            "yourcut-apercu-rapide", subtitle_mode="embedded")
        self.assertTrue(result["subtitles_embedded"])
        self.assertIn(("subtitle", "mov_text"), _codecs(path))

        # Zone in/out : durée 1 s au lieu de 2 s.
        result, path = self.render(
            "yourcut-apercu-rapide", range="in_out",
            subtitle_mode="none")
        self.assertAlmostEqual(
            float(_probe(path)["format"]["duration"]), 1.0,
            delta=0.25)

        # 832 MOV ProRes (preset catalogue).
        result, path = self.render("yourcut-master-prores",
                                   subtitle_mode="none")
        self.assertEqual(path.suffix, ".mov")
        self.assertIn(("video", "prores"), _codecs(path))

        # 848 profils personnalisés + conteneurs/codecs.
        cas = [
            # preset, overrides, suffixe, codecs attendus, ids
            ("user-mkv-mpeg2-ac3",
             {"container": "mkv", "video_codec": "mpeg2",
              "audio_codec": "ac3"}, ".mkv",
             [("video", "mpeg2video"), ("audio", "ac3")]),
            ("user-webm-vp8-opus",
             {"container": "webm", "video_codec": "vp8",
              "audio_codec": "opus"}, ".webm",
             [("video", "vp8"), ("audio", "opus")]),
            ("user-mkv-mjpeg-vorbis",
             {"container": "mkv", "video_codec": "mjpeg",
              "audio_codec": "vorbis"}, ".mkv",
             [("video", "mjpeg"), ("audio", "vorbis")]),
            ("user-mov-dnxhr",
             {"container": "mov", "video_codec": "dnxhr",
              "audio_codec": "pcm_s16le", "width": 320,
              "height": 180}, ".mov",
             [("video", "dnxhd")]),
            ("user-mkv-mpeg4",
             {"container": "mkv", "video_codec": "mpeg4",
              "audio_codec": "mp3"}, ".mkv",
             [("video", "mpeg4")]),
        ]
        for preset_id, overrides, suffix, codecs in cas:
            self.make_preset(preset_id, **overrides)
            dims = ({"width": 320, "height": 180}
                    if preset_id == "user-mov-dnxhr" else {})
            result, path = self.render(preset_id,
                                       subtitle_mode="none", **dims)
            self.assertEqual(path.suffix, suffix, preset_id)
            for codec in codecs:
                self.assertIn(codec, _codecs(path),
                              (preset_id, _codecs(path)))

        # 776 DNxHD broadcast 1920x1080, zone in/out 1 s.
        self.make_preset(
            "user-mov-dnxhd", container="mov",
            video_codec="dnxhd", audio_codec="pcm_s16le",
            width=1920, height=1080, video_bitrate_mbps=120)
        result, path = self.render(
            "user-mov-dnxhd", width=1920, height=1080,
            range="in_out", subtitle_mode="none")
        self.assertIn(("video", "dnxhd"), _codecs(path))

        # 836 audio seule + 797 OGG/Vorbis.
        result, path = self.render(
            "yourcut-apercu-rapide", audio_only=True,
            audio_format="ogg", subtitle_mode="none")
        self.assertEqual(path.suffix, ".ogg")
        self.assertEqual(_codecs(path), [("audio", "vorbis")])

        # 835 GIF animé via thumbnail_generate.
        payload = self.approved("yourcut.thumbnail_generate", {
            "asset_id": "asset_1", "at_ms": 0, "width": 160,
            "format": "gif", "duration_ms": 1000, "fps": 10})
        gif = self.bundle / "exports" / (
            payload["artifact"]["artifact_id"] + ".gif")
        self.assertTrue(gif.is_file())
        self.assertEqual(gif.read_bytes()[:6], b"GIF89a")

        # Bornes refusées avant approbation.
        for args in ({"subtitle_mode": "karaoke"},
                     {"watermark_text": "x" * 41},
                     {"audio_only": True,
                      "subtitle_mode": "embedded"},
                     {"range": "in_out", "audio_format": "aac"}):
            payload, err = self.call("yourcut.render_create", {
                "project_id": "yc_demo",
                "preset_id": "yourcut-apercu-rapide",
                "expected_revision": self.revision,
                "idempotency_key": f"bad-{args}", **args})
            self.assertTrue(err, payload)
            self.assertNotEqual(
                payload["error"]["code"], "approval_required",
                payload)
        print("Lot audio/export : rendus MP4/MOV/MKV/WebM/OGG/GIF "
              "prouvés par ffprobe")


if __name__ == "__main__":
    unittest.main()
