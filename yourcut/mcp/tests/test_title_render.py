"""Titres du bundle rendus visuellement (centre translucide, tuto).

Lancer : python3 -m unittest yourcut.mcp.tests.test_title_render -v

Preuve par frames : un vrai bundle (fond bleu uni) avec 3 titres
(center / lower_third / top) est rendu par ``RenderEngine``, puis des
frames extraites sont mesurées en pixels — centroïde vertical du
texte clair à la position attendue, cartouche translucide (pixel
mélangé, ni fond pur ni noir opaque), aucun titre hors de sa fenêtre.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.title_render import (TitleRenderError,
                                      build_titles_ass,
                                      check_titles_within,
                                      parse_bundle_texts)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
BG = (32, 64, 192)  # fond uni 0x2040C0


def doc_with(texts):
    return {"texts": texts}


def entry(tid, start, end, text, **kw):
    return {"id": tid, "track": "T1",
            "start_ticks": int(start * TICKS),
            "end_ticks": int(end * TICKS), "text": text, **kw}


class ParseTitlesTest(unittest.TestCase):
    def test_positions_et_template_inferes(self):
        cues = parse_bundle_texts(doc_with([
            entry("a", 0, 1, "Centre",
                  template="title-royal-center"),
            entry("b", 1, 2, "Bas",
                  template="lower-third-royal-glass"),
            entry("c", 2, 3, "Haut", position="top"),
            entry("d", 3, 4, "Défaut"),
        ]), TICKS)
        self.assertEqual([c.position for c in cues],
                         ["center", "lower_third", "top", "center"])

    def test_refus_honnetes(self):
        cases = [
            [entry("a", 1, 1, "x")],                       # bornes
            [entry("a", 0, 1, "  ")],                      # vide
            [entry("a", 0, 1, "x", template="libre")],     # style libre
            [entry("a", 0, 1, "x", position="coin")],      # position
            [entry("a", 0, 2, "x"), entry("b", 1, 3, "y")],  # overlap
        ]
        for texts in cases:
            with self.assertRaises(TitleRenderError, msg=str(texts)):
                parse_bundle_texts(doc_with(texts), TICKS)
        with self.assertRaises(TitleRenderError):
            parse_bundle_texts({"texts": "pas une liste"}, TICKS)
        self.assertEqual(parse_bundle_texts({}, TICKS), [])

    def test_hors_timeline_refuse_depassement_averti(self):
        cues = parse_bundle_texts(
            doc_with([entry("a", 5, 6, "Tard")]), TICKS)
        with self.assertRaises(TitleRenderError):
            check_titles_within(cues, 2.0)
        cues = parse_bundle_texts(
            doc_with([entry("a", 1.5, 3, "Long")]), TICKS)
        self.assertEqual(len(check_titles_within(cues, 2.0)), 1)


class BuildAssTest(unittest.TestCase):
    def test_centre_translucide_fondu_tracking(self):
        cues = parse_bundle_texts(doc_with([
            entry("a", 0.3, 1.7, "IMPACT",
                  template="title-royal-center")]), TICKS)
        ass = build_titles_ass(cues, 1080, 1920)
        # Centre exact, fondu opacité + tracking qui se resserre.
        self.assertIn(r"\pos(540,960)", ass)
        self.assertIn(r"\fad(160,160)", ass)
        self.assertIn(r"\fsp8\t(0,240,\fsp0)", ass)
        # Texte 82 % -> alpha ASS 0x2E ; cartouche 45 % -> 0x8C.
        self.assertIn("&H2EFCFAF8", ass)   # #F8FAFC à 82 % (BGR)
        self.assertIn("&H8C2A170F", ass)   # #0F172A à 45 %
        self.assertIn("YourCutTitle-center,Arial,104,", ass)
        self.assertIn(",3,", ass)          # BorderStyle cartouche

    def test_positions_zone_sure(self):
        cues = parse_bundle_texts(doc_with([
            entry("a", 0, 1, "Bas", position="lower_third"),
            entry("b", 1, 2, "Haut", position="top")]), TICKS)
        ass = build_titles_ass(cues, 1080, 1920)
        self.assertIn(r"\pos(540,1344)", ass)   # 70 % < bande 78 %
        self.assertIn(r"\pos(540,230)", ass)    # 12 % > barre 8 %

    def test_injection_ass_neutralisee(self):
        cues = parse_bundle_texts(doc_with([
            entry("a", 0, 1, r"{\c&HFF&}Titre")]), TICKS)
        ass = build_titles_ass(cues, 1080, 1920)
        dialogue = [l for l in ass.splitlines()
                    if l.startswith("Dialogue")][0]
        self.assertNotIn(r"\c&HFF&", dialogue)
        self.assertIn("(c&HFF&)Titre", dialogue)

    def test_texte_trop_long_refuse_pas_de_debordement(self):
        cues = parse_bundle_texts(doc_with([
            entry("a", 0, 2, " ".join(["mot"] * 40))]), TICKS)
        with self.assertRaises(TitleRenderError):
            build_titles_ass(cues, 1080, 1920)
        cues = parse_bundle_texts(doc_with([
            entry("a", 0, 2, "x" * 60)]), TICKS)
        with self.assertRaises(TitleRenderError):
            build_titles_ass(cues, 1080, 1920)

    def test_wrap_multiligne(self):
        cues = parse_bundle_texts(doc_with([
            entry("a", 0, 2, "Le titre de la vidéo Quantum")]), TICKS)
        ass = build_titles_ass(cues, 1080, 1920)
        self.assertIn(r"\N", ass)


class _Ctx:
    job_id = "job_titres-test"
    cancelled = False

    def progress(self, fraction, message):
        pass


def make_titled_bundle(root: Path) -> Path:
    bundle = root / "titres.yourcut"
    (bundle / "media").mkdir(parents=True)
    src = bundle / "media" / "fond.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         "color=c=0x2040C0:size=360x640:rate=30:duration=2.4",
         "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=2.4",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(src)], check=True, capture_output=True)
    doc = {
        "format": "yourcut.project", "schema_version": 1,
        "project_id": "yc_titres", "name": "Titres", "revision": 1,
        "settings": {"width": 360, "height": 640,
                     "fps": {"num": 30, "den": 1}},
        "assets": [{"id": "asset_1", "kind": "video",
                    "sha256": hashlib.sha256(
                        src.read_bytes()).hexdigest(),
                    "paths": ["media/fond.mp4"]}],
        "timelines": [{"id": "tl_1", "clips": [
            {"id": "clip_1", "track": "V1", "asset": "asset_1",
             "start_ticks": 0, "source_in_ticks": 0,
             "duration_ticks": int(2.4 * TICKS), "speed": 1,
             "effects": [], "gain_db": 0}]}],
        "effects": [], "captions": [],
        "texts": [
            entry("t_centre", 0.2, 0.9, "IMPACT",
                  template="title-royal-center"),
            entry("t_bas", 1.0, 1.6, "Nom invite",
                  template="lower-third-royal-glass"),
            entry("t_haut", 1.7, 2.3, "Chapitre 1", position="top"),
        ],
    }
    (bundle / "yourcut.json").write_text(
        json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return bundle


def frame_pixels(video: Path, at_s: float, width=360, height=640):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at_s), "-i", str(video),
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    assert len(raw) == width * height * 3, len(raw)
    return raw


def bright_centroid_y(raw, width=360, height=640):
    """Centroïde vertical (fraction) des pixels texte clair."""
    total, weighted = 0, 0
    for i in range(0, len(raw), 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        if r > 170 and g > 170 and b > 170:
            y = (i // 3) // width
            total += 1
            weighted += y
    return (weighted / total / height) if total else None, total


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe requis")
class RenderTitlesFramesTest(unittest.TestCase):
    """Preuve frames : positions, translucidité, fenêtres temporelles."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.bundle = make_titled_bundle(root)
        engine = RenderEngine(root)
        cls.result = engine.render(_Ctx(), {
            "project_id": "yc_titres", "preset_id": "yourcut-shorts",
            "width": 360, "height": 640, "expected_revision": 1,
            "include_before_after": False})
        cls.video = (cls.bundle / "exports"
                     / f"{cls.result['artifact']['render_id']}.mp4")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_resultat_annonce_titres_rendus(self):
        self.assertEqual(self.result["titles"]["count"], 3)
        self.assertTrue(self.result["titles"]["rendered"])
        self.assertEqual(self.result["titles"]["positions"],
                         ["center", "lower_third", "top"])

    def test_frames_positions(self):
        for at_s, expected in ((0.55, 0.50), (1.3, 0.70),
                               (2.0, 0.12)):
            centroid, count = bright_centroid_y(
                frame_pixels(self.video, at_s))
            self.assertGreater(count, 100, f"t={at_s} texte absent")
            self.assertAlmostEqual(centroid, expected, delta=0.06,
                                   msg=f"t={at_s}")

    def test_frame_hors_fenetre_sans_titre(self):
        _, count = bright_centroid_y(frame_pixels(self.video, 0.05))
        self.assertEqual(count, 0)

    def test_cartouche_translucide(self):
        raw = frame_pixels(self.video, 0.55)
        # Mélange attendu : 45 % #0F172A sur fond (32,64,192)
        # ≈ (17, 45, 124) — ni fond pur, ni cartouche opaque.
        blended = opaque = 0
        for i in range(0, len(raw), 3):
            r, g, b = raw[i], raw[i + 1], raw[i + 2]
            if abs(r - 17) < 25 and abs(g - 45) < 30 \
                    and abs(b - 124) < 35:
                blended += 1
            if r < 30 and g < 40 and b < 70:
                opaque += 1
        self.assertGreater(blended, 500,
                           "cartouche translucide non mesuré")
        self.assertLess(opaque, blended // 4,
                        "cartouche trop opaque")


if __name__ == "__main__":
    unittest.main()
