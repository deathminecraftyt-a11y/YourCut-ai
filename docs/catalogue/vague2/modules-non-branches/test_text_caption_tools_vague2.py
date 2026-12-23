"""Vague 2 agent 8 : text_list/text_get, export captions
vert/alpha, animation des 6 templates (preuves réelles ffmpeg)."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.text_caption_tools import (
    TEMPLATE_IDS, TextCaptionError, build_captions_ass,
    render_captions_export, render_template_animation,
    text_get_from_doc, text_list_from_doc)

TPM = 254_016_000
DOC = {"texts": [
    {"id": "txt_2", "track": "T1", "start_ticks": 3000 * TPM,
     "end_ticks": 5000 * TPM, "text": "Deuxième",
     "template": "lower-third-royal-glass", "position": "lower_third",
     "chemin_secret": "/ne/doit/pas/fuir"},
    {"id": "txt_1", "track": "T1", "start_ticks": 0,
     "end_ticks": 2500 * TPM, "text": "Premier",
     "template": "title-royal-center", "position": "center",
     "reveal": "pop", "pop_frames": 6},
]}
CUES = [{"start_ms": 0, "end_ms": 900, "text": "BONJOUR QUANTUM"},
        {"start_ms": 1000, "end_ms": 1900, "text": "ON COMMENCE"}]


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,pix_fmt,width,height,"
         "nb_frames", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def frame_pixels(path, at_s, tmp):
    png = Path(tmp) / "frame.png"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", str(at_s),
         "-i", str(path), "-frames:v", "1", str(png)],
        capture_output=True, check=True)
    from PIL import Image
    return Image.open(png).convert("RGBA")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe requis")
class TextCaptionVague2Tests(unittest.TestCase):
    def test_text_list_get_tri_filtres_pagination_sans_fuite(self):
        result = text_list_from_doc(DOC, "yc_demo")
        self.assertEqual([t["text_id"] for t in result["texts"]],
                         ["txt_1", "txt_2"])
        self.assertEqual(result["texts"][0]["start_ms"], 0)
        self.assertEqual(result["texts"][0]["end_ms"], 2500)
        self.assertNotIn("chemin_secret", json.dumps(result))
        page = text_list_from_doc(DOC, "yc_demo", limit=1)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["total"], 2)
        filtered = text_list_from_doc(
            DOC, "yc_demo", template_id="lower-third-royal-glass")
        self.assertEqual(filtered["total"], 1)
        one = text_get_from_doc(DOC, "yc_demo", "txt_2")
        self.assertEqual(one["text"]["position"], "lower_third")
        self.assertEqual(text_list_from_doc({}, "yc_demo")["total"], 0)
        with self.assertRaises(TextCaptionError) as ctx:
            text_get_from_doc(DOC, "yc_demo", "txt_absent")
        self.assertEqual(ctx.exception.code, "text_not_found")
        with self.assertRaises(TextCaptionError):
            text_list_from_doc(DOC, "yc_demo", template_id="inconnu")

    def test_ass_captions_style_ferme_mot_cle_injection(self):
        ass = build_captions_ass(
            [{"start_ms": 0, "end_ms": 900,
              "text": r"BONJOUR {\pos(0,0)} QUANTUM"}],
            1080, 1920, keywords=["quantum"])
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn(r"\pos(540,1373)", ass)  # 71,5 % de 1920
        self.assertIn(",61,", ass)  # police 3,2 % de 1920 = 61
        self.assertIn(r"{\c&H0000FFFF&}QUANTUM", ass)
        self.assertNotIn(r"{\pos(0,0)}", ass)

    def test_export_vert_et_alpha_reels(self):
        with tempfile.TemporaryDirectory() as tmp:
            green = Path(tmp) / "captions_green.mp4"
            info = render_captions_export(
                CUES, green, mode="green", width=540, height=960,
                keywords=["quantum"])
            self.assertEqual(info["background"], "#00FF00")
            stream = probe(green)["streams"][0]
            self.assertEqual(
                (stream["codec_name"], stream["pix_fmt"],
                 stream["width"], stream["height"]),
                ("h264", "yuv420p", 540, 960))
            corner = frame_pixels(green, 0.4, tmp).getpixel((2, 2))
            self.assertLess(corner[0], 40)   # vert pur #00FF00
            self.assertGreater(corner[1], 200)
            self.assertLess(corner[2], 40)

            alpha = Path(tmp) / "captions_alpha.mov"
            info = render_captions_export(
                CUES, alpha, mode="alpha", width=540, height=960)
            self.assertEqual(info["codec"], "prores_4444")
            stream = probe(alpha)["streams"][0]
            self.assertEqual(stream["codec_name"], "prores")
            self.assertIn("yuva", stream["pix_fmt"])
            image = frame_pixels(alpha, 0.4, tmp)
            self.assertEqual(image.getpixel((2, 2))[3], 0)
            alphas = image.getchannel("A")
            self.assertGreater(alphas.getextrema()[1], 200)

            with self.assertRaises(TextCaptionError):
                render_captions_export(
                    CUES, Path(tmp) / "x.mov", mode="green",
                    width=540, height=960)
            with self.assertRaises(TextCaptionError):
                render_captions_export(
                    [{"start_ms": 0, "end_ms": 1000, "text": "A"},
                     {"start_ms": 500, "end_ms": 1500, "text": "B"}],
                    Path(tmp) / "y.mp4", width=540, height=960)

    def test_animation_six_templates_reelle(self):
        with tempfile.TemporaryDirectory() as tmp:
            for template_id in TEMPLATE_IDS:
                out = Path(tmp) / f"{template_id}.mp4"
                info = render_template_animation(
                    template_id, [], out, width=320)
                self.assertGreater(info["frames"], 50, template_id)
                self.assertEqual(info["codec"], "h264")
                stream = probe(out)["streams"][0]
                self.assertEqual(stream["codec_name"], "h264")
                self.assertEqual(stream["width"], 320)
                # Animation prouvée : début (enter) != milieu.
                early = frame_pixels(out, 0.05, tmp).convert("RGB")
                mid = frame_pixels(
                    out, info["duration_ms"] / 2000, tmp).convert("RGB")
                diff = sum(abs(a - b) for a, b in zip(
                    early.resize((32, 18)).tobytes(),
                    mid.resize((32, 18)).tobytes()))
                self.assertGreater(diff, 1000, template_id)

    def test_animation_reduced_motion_et_refus(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "reduced.mp4"
            info = render_template_animation(
                "title-royal-center",
                [{"name": "title", "value": "Titre test"}], out,
                width=320, reduced_motion=True)
            self.assertEqual(info["animation"], "fade-only")
            with self.assertRaises(TextCaptionError):
                render_template_animation(
                    "title-royal-center", [], Path(tmp) / "z.mp4",
                    width=320, duration_frames=10)
            with self.assertRaises(TextCaptionError):
                render_template_animation(
                    "inconnu", [], Path(tmp) / "z.mp4", width=320)


if __name__ == "__main__":
    unittest.main()
