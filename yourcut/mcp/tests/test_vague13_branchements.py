"""Vague 13 — branchements prouvés par exécution mesurée.

Candidates matrice non prouvées vague 12 faute d'outil branché :
583 gestion des lignes (max_lines/rewrap), 781 WebM, 783 VP9
(+782 VP8 même surcharge), 793 MP3. Chaque test exécute le chemin
réel et mesure la sortie (lignes, ffprobe codecs, refus fermés).
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import Operation, OperationValidationError

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
LONG = "un deux trois quatre cinq six sept huit neuf dix onze douze"


class _Ctx:
    job_id = "job_vague13"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    return json.loads(out.stdout)


class CaptionsLignesTest(unittest.TestCase):
    def test_operation_max_lines_rewrap_valides_et_refus(self):
        op = Operation("caption.set", {
            "caption_id": "cap_1", "start_ms": 0, "end_ms": 2000,
            "text": LONG, "max_lines": 2, "rewrap": True})
        self.assertEqual(op.params["max_lines"], 2)
        for bad in ({"max_lines": 0}, {"max_lines": 5},
                    {"max_lines": True}, {"rewrap": "oui"}):
            with self.assertRaises(OperationValidationError):
                Operation("caption.set", {
                    "caption_id": "cap_1", "start_ms": 0,
                    "end_ms": 2000, "text": LONG, **bad})

    def test_rewrap_equilibre_sans_perte(self):
        from yourcut.mcp.jobs_render import _cue_display_text
        for max_lines in (1, 2, 3, 4):
            text = _cue_display_text(
                {"text": LONG,
                 "style": {"rewrap": True, "max_lines": max_lines}})
            self.assertLessEqual(len(text.split("\n")), max_lines)
            self.assertEqual(text.replace("\n", " "), LONG)
        # Défaut 2 lignes ; sans rewrap, texte historique inchangé.
        self.assertEqual(len(_cue_display_text(
            {"text": LONG, "style": {"rewrap": True}}).split("\n")), 2)
        self.assertEqual(_cue_display_text(
            {"text": LONG, "style": {"max_lines": 1}}), LONG)

    def test_exports_srt_vtt_ass_rewrappes(self):
        from yourcut.mcp.jobs_render import (
            _ass_content, _srt_content, _vtt_content)
        cue = {"start_s": 0.0, "end_s": 2.0, "text": LONG,
               "style": {"rewrap": True, "max_lines": 2}}
        for content in (_srt_content([cue]), _vtt_content([cue])):
            body = [line for line in content.splitlines()
                    if line and "-->" not in line
                    and line != "WEBVTT" and not line.isdigit()]
            self.assertEqual(len(body), 2, content)
        ass = _ass_content([cue])
        dialogue = [line for line in ass.splitlines()
                    if line.startswith("Dialogue:")][0]
        self.assertEqual(dialogue.count("\\N"), 1)

    def test_schema_captions_update_expose_max_lines_rewrap(self):
        from yourcut.mcp.server import WRITE_TOOL_SPECS
        spec = next(s for s in WRITE_TOOL_SPECS
                    if s["name"] == "yourcut.captions_update")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["max_lines"],
                         {"type": "integer", "minimum": 1,
                          "maximum": 4})
        self.assertEqual(props["rewrap"], {"type": "boolean"})


class PresetCodecsTest(unittest.TestCase):
    def test_matrice_compatibilite_fermee(self):
        from yourcut.mcp.jobs_render import preset_codec_combo_error
        self.assertIsNone(preset_codec_combo_error(
            "webm", "vp9", "opus"))
        self.assertIsNone(preset_codec_combo_error(
            "webm", "vp8", "opus"))
        self.assertIsNone(preset_codec_combo_error(
            "mp4", "h264", "mp3"))
        # Lot wave45 : mp4 hevc/av1 et ogg theora désormais rendus.
        self.assertIsNone(preset_codec_combo_error(
            "mp4", "av1", "aac"))
        self.assertIsNone(preset_codec_combo_error(
            "ogg", "theora", "vorbis"))
        for combo in (("webm", "h264", "aac"), ("mp4", "vp9", "opus"),
                      ("webm", "vp9", "aac"), ("avi", "h264", "aac"),
                      ("mp4", "h265", "aac"), ("ogg", "h264", "aac")):
            self.assertIsNotNone(preset_codec_combo_error(*combo),
                                 combo)

    def test_schema_preset_create_surcharge_bornee(self):
        from yourcut.mcp.registry_tools import tool_specs
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.preset_create")
        props = spec["inputSchema"]["properties"]
        self.assertEqual(props["container"]["enum"],
                         ["mp4", "webm", "mov", "mkv", "ogg"])
        # 12 codecs vidéo réels (intégration wave2 passe 2).
        self.assertEqual(props["video_codec"]["enum"],
                         ["h264", "hevc", "av1", "theora", "vp9",
                          "vp8", "prores_422_hq", "mjpeg", "dnxhd",
                          "dnxhr", "mpeg2", "mpeg4"])
        self.assertIn("opus", props["audio_codec"]["enum"])

    @unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
    def test_rendu_webm_vp9_opus_reel(self):
        from yourcut.export.presets import get_preset
        from yourcut.mcp.jobs_render import RenderEngine
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "demo.yourcut"
            (bundle / "media").mkdir(parents=True)
            src = bundle / "media" / "clip1.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 "color=c=red:s=160x160:r=10:d=1",
                 "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=1",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", str(src)],
                check=True, capture_output=True)
            doc = {
                "format": "yourcut.project", "schema_version": 1,
                "project_id": "yc_demo", "name": "Vague13",
                "revision": 1,
                "settings": {"width": 160, "height": 160,
                             "fps": {"num": 10, "den": 1}},
                "documents": [],
                "assets": [{"id": "asset_1", "kind": "video",
                            "name": "intro",
                            "sha256": hashlib.sha256(
                                src.read_bytes()).hexdigest(),
                            "paths": ["media/clip1.mp4"]}],
                "timelines": [{"id": "tl_1", "name": "Principale",
                               "sequence_id": "seq1", "clips": [{
                                   "id": "clip_1", "track": "V1",
                                   "asset": "asset_1", "start_ticks": 0,
                                   "source_in_ticks": 0,
                                   "duration_ticks": TICKS,
                                   "speed": 1, "effects": [],
                                   "gain_db": 0}]}],
                "effects": [], "captions": [],
                "history": {"head": None, "operations": []},
                "renders": [], "previews": [],
            }
            (bundle / "yourcut.json").write_text(
                json.dumps(doc), encoding="utf-8")
            entry = get_preset("yourcut-apercu-rapide").to_dict()
            entry.update({"id": "user-webm-vp9", "name": "WebM VP9",
                          "version": 1, "source": "user",
                          "base_preset_id": "yourcut-apercu-rapide",
                          "container": "webm", "video_codec": "vp9",
                          "audio_codec": "opus", "width": 160,
                          "height": 160, "scale": None})
            store = root / ".yourcut-mcp"
            store.mkdir()
            (store / "user-presets.json").write_text(
                json.dumps({"presets": [entry]}), encoding="utf-8")
            result = RenderEngine(root).render(_Ctx(), {
                "project_id": "yc_demo",
                "preset_id": "user-webm-vp9",
                "width": 160, "height": 160,
                "fps_num": 10, "fps_den": 1,
                "include_before_after": False,
                "expected_revision": 1})
            artifact = result["artifact"]
            self.assertEqual(artifact["container"], "webm")
            self.assertEqual(artifact["video_codec"], "vp9")
            self.assertEqual(artifact["audio_codec"], "opus")
            path = bundle / "exports" / (
                artifact["render_id"] + ".webm")
            streams = {s["codec_type"]: s["codec_name"]
                       for s in _probe(path)["streams"]}
            self.assertEqual(streams, {"video": "vp9",
                                       "audio": "opus"})


class BounceMp3Test(unittest.TestCase):
    def test_validation_format_mp3_et_refus_ogg(self):
        from yourcut.mcp.soundcraft_bounce_qa import (
            BounceQaError, validate_bounce_request)
        req = validate_bounce_request(
            {"mode": "mix", "format": "mp3", "bit_depth": 24})
        self.assertEqual(req["format"], "mp3")
        with self.assertRaises(BounceQaError):
            validate_bounce_request(
                {"mode": "mix", "format": "ogg", "bit_depth": 24})

    def test_schema_bounce_expose_mp3(self):
        from yourcut.mcp.registry_tools import tool_specs
        spec = next(s for s in tool_specs()
                    if s["name"] == "yourcut.audio_bounce_create")
        self.assertEqual(
            spec["inputSchema"]["properties"]["format"]["enum"],
            ["wav", "aiff", "flac", "mp3"])

    @unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
    def test_transcodage_mp3_mesure(self):
        from yourcut.mcp.soundcraft_tools import _transcode_bounce_mp3
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            wav = work / "bounce.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=1",
                 "-c:a", "pcm_s16le", str(wav)],
                check=True, capture_output=True)
            out = _transcode_bounce_mp3([wav], work)
            self.assertEqual([p.name for p in out], ["bounce.mp3"])
            self.assertFalse(wav.exists())
            stream = _probe(out[0])["streams"][0]
            self.assertEqual(stream["codec_name"], "mp3")
            self.assertGreaterEqual(int(stream["bit_rate"]), 300_000)


if __name__ == "__main__":
    unittest.main()
