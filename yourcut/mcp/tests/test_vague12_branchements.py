"""Vague 12 — branchements prouvés par rendu/export mesurés.

Candidates matrice non prouvées vague 11 faute d'outil branché :
211/212 flip, 244 netteté, 250 vignettage, 580-582 style
sous-titres, 589 export ASS, 789 JPEG, 835 GIF, 909 chapitres.
Chaque test exécute le chemin réel (opération core, moteur de
rendu, export, handler canonique) et mesure la sortie.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.core.operations import (
    EFFECT_KINDS, Operation, validate_effect_params)
from yourcut.core.read_tools import DEFAULT_EFFECT_CATALOG

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
# Carré blanc décentré : flip mesurable par centroïde.
OFFBOX = ("color=c=black:s=160x160:r=10:d=2,"
          "drawbox=x=10:y=10:w=40:h=40:color=white:t=fill")
GRAY = "color=c=0x808080:s=160x160:r=10:d=2"


class _Ctx:
    job_id = "job_vague12"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


def _bundle(root: Path, source_filter: str, effects=(),
            captions=(), settings=None, assets_extra=()):
    bundle = root / "demo.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "clip1.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         source_filter,
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_demo", "name": "Vague12", "revision": 1,
        "settings": settings or {"width": 160, "height": 160,
                                 "fps": {"num": 10, "den": 1}},
        "documents": [],
        "assets": [{"id": "asset_1", "kind": "video",
                    "name": "intro",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/clip1.mp4"]},
                   *assets_extra],
        "timelines": [{"id": "tl_1", "name": "Principale",
                       "sequence_id": "seq1", "clips": [{
                           "id": "clip_1", "track": "V1",
                           "asset": "asset_1", "start_ticks": 0,
                           "source_in_ticks": 0,
                           "duration_ticks": 2 * TICKS,
                           "speed": 1,
                           "effects": [e["id"] for e in effects],
                           "gain_db": 0}]}],
        "effects": list(effects),
        "captions": list(captions),
        "history": {"head": None, "operations": []},
        "renders": [], "previews": [],
    }
    (bundle / "yourcut.json").write_text(json.dumps(doc),
                                         encoding="utf-8")
    return bundle, doc


def _effect(kind, intensity=0.5, fine=None):
    fine = fine or {}
    Operation("effect.add", {
        "effect_id": "fx_1", "clip_id": "clip_1",
        "effect_kind": kind, "intensity": intensity, **fine})
    return {"id": "fx_1", "clip": "clip_1", "effect_kind": kind,
            "intensity": intensity,
            "params": {"intensity": intensity,
                       **validate_effect_params(kind, fine)}}


def _frames(path, width=160, height=160):
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-vf", "format=rgb24", "-f", "rawvideo", "-"],
        check=True, capture_output=True)
    size = width * height * 3
    return [proc.stdout[i * size:(i + 1) * size]
            for i in range(len(proc.stdout) // size)]


def _pixel(frame, x, y, width=160):
    i = (y * width + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


def _white_centroid(frame, width=160, height=160):
    xs = ys = count = 0
    for y in range(height):
        for x in range(width):
            r, g, _b = _pixel(frame, x, y, width)
            if r > 200 and g > 200:
                xs += x
                ys += y
                count += 1
    return (xs / count, ys / count, count) if count else (0, 0, 0)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class Vague12Test(unittest.TestCase):
    def render(self, source, kind=None, intensity=0.5, fine=None,
               captions=(), preset="yourcut-apercu-rapide",
               width=160, height=160):
        from yourcut.mcp.jobs_render import RenderEngine
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        effects = [_effect(kind, intensity, fine)] if kind else []
        bundle, _doc = _bundle(
            root, source, effects, captions,
            settings={"width": width, "height": height,
                      "fps": {"num": 10, "den": 1}})
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo", "preset_id": preset,
            "width": width, "height": height,
            "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        path = bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        return path, result, bundle, root

    def test_catalogue_27_egal_kinds(self):
        ids = [e["id"] for e in DEFAULT_EFFECT_CATALOG]
        # 22 lot B + 4 vague 12 + shape_morph (339) + wave09/44/x04/z12.
        self.assertEqual(len(ids), 40)
        self.assertEqual(set(ids), EFFECT_KINDS)
        for kind in ("flip_horizontal", "flip_vertical", "sharpen",
                     "vignette", "shape_morph"):
            self.assertIn(kind, EFFECT_KINDS)

    def test_flip_horizontal_mesure(self):
        path, _r, _b, _root = self.render(OFFBOX, "flip_horizontal")
        cx, cy, count = _white_centroid(_frames(path)[5])
        self.assertGreater(count, 1000)
        self.assertGreater(cx, 110)   # carré passé à droite
        self.assertLess(cy, 50)       # toujours en haut

    def test_flip_vertical_mesure(self):
        path, _r, _b, _root = self.render(OFFBOX, "flip_vertical")
        cx, cy, count = _white_centroid(_frames(path)[5])
        self.assertGreater(count, 1000)
        self.assertLess(cx, 50)
        self.assertGreater(cy, 110)   # carré passé en bas

    def test_sharpen_mesure(self):
        # Damier fin flouté à la source : unsharp relève le
        # contraste local (écart-type) vs rendu sans effet.
        # Damier 16 px gris 96/160 flouté : unsharp doit relever
        # le gradient moyen aux frontières.
        src = ("nullsrc=s=160x160:r=10:d=2,geq=lum="
               "'if(eq(mod(floor(X/16)+floor(Y/16),2),0),96,160)'"
               ":cb=128:cr=128,gblur=sigma=1.5,format=yuv420p")
        plain, _r, _b, _root = self.render(src)
        sharp, _r, _b, _root = self.render(
            src, "sharpen", 1.0, {"sharpen_amount": 2.0})

        def gradient(frame):
            total = count = 0
            for y in range(160):
                for x in range(159):
                    total += abs(_pixel(frame, x + 1, y)[0]
                                 - _pixel(frame, x, y)[0])
                    count += 1
            return total / count
        self.assertGreater(gradient(_frames(sharp)[5]),
                           gradient(_frames(plain)[5]) * 1.10)

    def test_vignette_mesure(self):
        path, _r, _b, _root = self.render(
            GRAY, "vignette", 1.0, {"vignette_strength": 1.0})
        frame = _frames(path)[5]
        center = _pixel(frame, 80, 80)[0]
        corner = _pixel(frame, 2, 2)[0]
        self.assertGreater(center, 100)
        self.assertLess(corner, center - 40)

    def test_caption_style_operation_et_refus(self):
        op = Operation("caption.set", {
            "caption_id": "cap_1", "start_ms": 0, "end_ms": 1000,
            "text": "Bonjour", "font_family": "serif",
            "font_size_px": 72, "text_color": "yellow",
            "background_color": "black", "position": "top"})
        self.assertEqual(op.params["text_color"], "yellow")
        with self.assertRaises(Exception):
            Operation("caption.set", {
                "caption_id": "cap_1", "start_ms": 0,
                "end_ms": 1000, "text": "x",
                "text_color": "orange;evil"})

    def test_export_ass_style_transporte(self):
        from yourcut.mcp.jobs_render import RenderEngine
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        captions = [{"id": "cap_mcp", "language": "fr", "cues": [{
            "id": "cap_1", "start_ticks": 0,
            "end_ticks": 1 * TICKS, "text": "Bonjour le monde",
            "style": {"font_family": "mono", "font_size_px": 72,
                      "text_color": "yellow",
                      "background_color": "black",
                      "position": "top"}}]}]
        bundle, _doc = _bundle(root, GRAY, captions=captions)
        result = RenderEngine(root).export({
            "project_id": "yc_demo", "format": "ass",
            "expected_revision": 1})
        self.assertEqual(result["format"], "ass")
        self.assertEqual(result["cue_count"], 1)
        produced = next((bundle / "exports").glob("exp_*.ass"))
        content = produced.read_text(encoding="utf-8")
        self.assertIn("[V4+ Styles]", content)
        self.assertIn("DejaVu Sans Mono,72", content)
        # Jaune RGB FFFF00 -> BGR ASS &H0000FFFF.
        self.assertIn("&H0000FFFF", content)
        self.assertIn("Bonjour le monde", content)

    def test_caption_style_burn_in_mesure(self):
        captions = [{"id": "cap_mcp", "language": "fr", "cues": [{
            "id": "cap_1", "start_ticks": 0,
            "end_ticks": 2 * TICKS, "text": "BONJOUR",
            "style": {"font_family": "sans", "font_size_px": 90,
                      "text_color": "yellow",
                      "background_color": "none",
                      "position": "top"}}]}]
        path, _r, _b, _root = self.render(
            "color=c=black:s=320x320:r=10:d=2", captions=captions,
            preset="yourcut-shorts", width=320, height=320)
        frame = _frames(path, 320, 320)[5]
        yellow_top = 0
        for y in range(120):
            for x in range(320):
                r, g, b = _pixel(frame, x, y, 320)
                if r > 180 and g > 180 and b < 100:
                    yellow_top += 1
        self.assertGreater(yellow_top, 200)

    def test_thumbnail_jpeg_et_gif(self):
        from yourcut.mcp.registry_tools import execute_write
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle, _doc = _bundle(root, OFFBOX)
        base = {"project_id": "yc_demo", "asset_id": "asset_1",
                "at_ms": 200, "width": 160,
                "expected_revision": 1,
                "idempotency_key": "v12-thumb"}
        jpeg = execute_write(
            "yourcut.thumbnail_generate", root,
            {**base, "format": "jpeg", "duration_ms": 2000,
             "fps": 12})
        self.assertEqual(jpeg["artifact"]["format"], "jpeg")
        jpg = bundle / "exports" / (
            jpeg["artifact"]["artifact_id"] + ".jpg")
        self.assertTrue(jpg.read_bytes()[:3] == b"\xff\xd8\xff")
        gif = execute_write(
            "yourcut.thumbnail_generate", root,
            {**base, "format": "gif", "duration_ms": 1000,
             "fps": 10, "idempotency_key": "v12-gif"})
        self.assertEqual(gif["artifact"]["format"], "gif")
        gif_path = bundle / "exports" / (
            gif["artifact"]["artifact_id"] + ".gif")
        self.assertTrue(
            gif_path.read_bytes()[:6] in (b"GIF87a", b"GIF89a"))
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-count_frames",
             "-select_streams", "v:0", "-show_entries",
             "stream=nb_read_frames,codec_name", "-of", "json",
             str(gif_path)], check=True, capture_output=True,
            text=True)
        stream = json.loads(probe.stdout)["streams"][0]
        self.assertEqual(stream["codec_name"], "gif")
        self.assertGreaterEqual(int(stream["nb_read_frames"]), 5)

    def test_publish_chapitres(self):
        from yourcut.mcp.registry_tools import _metadata_build
        doc = {
            "name": "Demo",
            "assets": [{"id": "asset_1", "name": "intro"},
                       {"id": "asset_2", "name": "partie deux"}],
            "timelines": [{"clips": [
                {"id": "clip_1", "asset_id": "asset_1",
                 "start_ticks": 0},
                {"id": "clip_2", "asset_id": "asset_2",
                 "start_ticks": 65 * TICKS}]}],
            "captions": [],
        }
        metadata = _metadata_build(doc, {
            "project_id": "yc_demo", "platform": "youtube",
            "language": "fr", "keywords": []})
        self.assertEqual(len(metadata["chapters"]), 2)
        self.assertEqual(metadata["chapters"][1]["start_s"], 65)
        self.assertIn("00:00 intro", metadata["description"])
        self.assertIn("01:05 partie deux", metadata["description"])


if __name__ == "__main__":
    unittest.main()
