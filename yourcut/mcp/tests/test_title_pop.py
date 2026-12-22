"""Titre pop sans fondu paramétrable (opt-in ``reveal: "pop"``).

Lancer : python3 -m unittest yourcut.mcp.tests.test_title_pop -v

Preuves par frames : à la première image du titre, le pop est déjà
à opacité pleine (pixels clairs mesurés) là où le titre historique
en fondu est encore quasi invisible ; l'échelle croît du départ
vers l'overshoot puis se stabilise à 100 %. Sans ``reveal``
explicite, le rendu historique (fondu + tracking) est inchangé :
aucun texte décoratif imposé.
"""
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from yourcut.core import bundle as bundle_mod
from yourcut.core.operations import (AtomicHistory, Operation,
                                     OperationValidationError)
from yourcut.core.tests.test_transitions_titres_keyframes import \
    bundle_doc
from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.title_render import (TitleRenderError,
                                      build_titles_ass,
                                      parse_bundle_texts)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg")


def entry(start=0.0, end=3.0, **kw):
    base = {"id": "t", "track": "T1",
            "start_ticks": int(start * TICKS),
            "end_ticks": int(end * TICKS), "text": "IMPACT",
            "position": "center"}
    base.update(kw)
    return base


def dialogue(ass):
    return [line for line in ass.splitlines()
            if line.startswith("Dialogue")][0]


def scale_pcts(ass):
    """Échelle initiale puis cibles des segments \\t, en %."""
    line = dialogue(ass)
    return [int(v) for v in re.findall(r"\\fscx(\d+)", line)]


class PopUnitTest(unittest.TestCase):
    def test_defaut_historique_inchange(self):
        cues = parse_bundle_texts({"texts": [entry()]}, TICKS)
        self.assertIsNone(cues[0].reveal)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        self.assertIn(r"\fad(160,160)", ass)   # fondu historique
        self.assertNotIn(r"\fscx", ass)        # aucun pop imposé

    def test_pop_defauts_sans_fondu(self):
        cues = parse_bundle_texts(
            {"texts": [entry(reveal="pop")]}, TICKS)
        cue = cues[0]
        self.assertEqual(
            (cue.pop_frames, cue.pop_scale, cue.pop_overshoot,
             cue.pop_easing, cue.opacity),
            (6, 0.6, 0.08, "ease_out", 0.82))
        ass = build_titles_ass(cues, 540, 960, fps=30)
        self.assertNotIn(r"\fad", ass)         # instantané
        self.assertIn(r"\1a&H2E&", ass)        # 82 % dès frame 0
        pcts = scale_pcts(ass)
        self.assertEqual(pcts[0], 60)          # départ 0,6
        self.assertEqual(max(pcts), 108)       # overshoot +0,08
        self.assertEqual(pcts[-1], 100)        # stabilisé
        # 6 images à 30 fps = 200 ms de pop.
        self.assertIn(r"\t(167,200,", ass)

    def test_pop_parametres_explicites(self):
        cues = parse_bundle_texts({"texts": [entry(
            reveal="pop", pop_frames=9, pop_scale=1.4,
            pop_overshoot=0.1, pop_easing="linear",
            opacity=1.0)]}, TICKS)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        self.assertIn(r"\1a&H00&", ass)        # opacité pleine
        pcts = scale_pcts(ass)
        self.assertEqual(pcts[0], 140)         # départ grand
        self.assertEqual(min(pcts), 90)        # creux 1 - 0,1
        self.assertEqual(pcts[-1], 100)
        self.assertIn(r"\t(267,300,", ass)     # 9 images = 300 ms

    def test_pop_easing_change_la_courbe(self):
        first = {}
        for easing in ("ease_in", "linear", "ease_out"):
            cues = parse_bundle_texts({"texts": [entry(
                reveal="pop", pop_easing=easing)]}, TICKS)
            first[easing] = scale_pcts(
                build_titles_ass(cues, 540, 960, fps=30))[1]
        self.assertLess(first["ease_in"], first["linear"])
        self.assertLess(first["linear"], first["ease_out"])

    def test_pop_sans_overshoot_ni_echelle(self):
        cues = parse_bundle_texts({"texts": [entry(
            reveal="pop", pop_scale=1, pop_overshoot=0)]}, TICKS)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        self.assertNotIn(r"\fad", ass)
        self.assertEqual(scale_pcts(ass), [100])  # fixe, instantané

    def test_refus_parametres_invalides(self):
        for kw in ({"reveal": "pop", "pop_frames": 0},
                   {"reveal": "pop", "pop_frames": 121},
                   {"reveal": "pop", "pop_scale": 0.05},
                   {"reveal": "pop", "pop_scale": 2.5},
                   {"reveal": "pop", "pop_overshoot": -0.1},
                   {"reveal": "pop", "pop_overshoot": 0.6},
                   {"reveal": "pop", "pop_easing": "spring"},
                   {"reveal": "pop", "opacity": 0}):
            with self.assertRaises(TitleRenderError, msg=str(kw)):
                parse_bundle_texts({"texts": [entry(**kw)]}, TICKS)
        # Pop plus long que le titre : refus, pas d'échelle coupée.
        cues = parse_bundle_texts({"texts": [entry(
            0, 0.1, reveal="pop", pop_frames=20)]}, TICKS)
        with self.assertRaises(TitleRenderError):
            build_titles_ass(cues, 540, 960, fps=30)

    def test_operation_et_etat(self):
        hist = AtomicHistory()
        hist.apply_batch("pop", [Operation("text.set", {
            "text_id": "t1", "track_id": "T1", "start_ms": 0,
            "end_ms": 2000, "text": "Impact", "reveal": "pop",
            "pop_frames": 8, "pop_scale": 0.5,
            "pop_overshoot": 0.12, "pop_easing": "ease_in_out",
            "opacity": 0.95})])
        state = hist.state["texts"]["t1"]
        self.assertEqual(state["reveal"], "pop")
        self.assertEqual(state["pop_overshoot"], 0.12)
        for bad in ({"pop_easing": "bounce"}, {"pop_scale": 3},
                    {"pop_overshoot": 1}, {"pop_frames": 0}):
            params = {"text_id": "t1", "track_id": "T1",
                      "start_ms": 0, "end_ms": 2000, "text": "x",
                      "reveal": "pop", **bad}
            with self.assertRaises(OperationValidationError,
                                   msg=str(bad)):
                Operation("text.set", params)

    def test_bundle_validation(self):
        doc = bundle_doc()
        doc["texts"][0].update(reveal="pop", pop_frames=6,
                               pop_scale=0.6, pop_overshoot=0.08,
                               pop_easing="ease_out", opacity=0.82)
        bundle_mod.validate_document(doc)  # ne lève pas
        for bad in ({"pop_scale": 0.01}, {"pop_overshoot": 0.9},
                    {"pop_easing": "spring"}, {"pop_frames": 0},
                    {"reveal": "decoratif"}):
            doc = bundle_doc()
            doc["texts"][0].update({"reveal": "pop", **bad})
            with self.assertRaises(bundle_mod.ValidationError,
                                   msg=str(bad)):
                bundle_mod.validate_document(doc)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class PopFramesTest(unittest.TestCase):
    """Pixels : pop opacité pleine dès la frame 0 vs fondu."""

    def _bright(self, ass, frame_no):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.ass"
            path.write_text(ass, encoding="utf-8")
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi",
                 "-i", "color=c=black:s=540x960:r=30:d=3",
                 "-vf", f"ass={path},select='eq(n\\,{frame_no})'",
                 "-frames:v", "1", "-f", "rawvideo",
                 "-pix_fmt", "gray", "-"],
                capture_output=True, check=True)
            img = np.frombuffer(out.stdout, np.uint8)
            return int((img > 120).sum()), int(img.max())

    def test_premiere_frame_pop_contre_fondu(self):
        # Titre à 0,5 s = frame 15 à 30 fps, même texte/position.
        pop = build_titles_ass(parse_bundle_texts(
            {"texts": [entry(0.5, 2.5, reveal="pop")]}, TICKS),
            540, 960, fps=30)
        fade = build_titles_ass(parse_bundle_texts(
            {"texts": [entry(0.5, 2.5)]}, TICKS), 540, 960, fps=30)
        # Avant le titre : rien, dans les deux modes.
        self.assertEqual(self._bright(pop, 14)[0], 0)
        self.assertEqual(self._bright(fade, 14)[0], 0)
        pop_first, pop_max = self._bright(pop, 15)
        fade_first, fade_max = self._bright(fade, 15)
        # Pop : déjà clair à la première image (opacité pleine,
        # échelle de départ 60 %) ; fondu : quasi invisible.
        self.assertGreater(pop_first, 500)
        self.assertGreater(pop_max, 180)
        self.assertLess(fade_first, pop_first // 4)
        self.assertLess(fade_max, pop_max - 60)

    def test_echelle_croit_overshoot_puis_stable(self):
        pop = build_titles_ass(parse_bundle_texts(
            {"texts": [entry(0.5, 2.5, reveal="pop")]}, TICKS),
            540, 960, fps=30)
        first, _ = self._bright(pop, 15)    # échelle 60 %
        peak, _ = self._bright(pop, 19)     # ~overshoot 108 %
        settled, _ = self._bright(pop, 30)  # 100 % stabilisé
        self.assertLess(first, settled)
        self.assertLess(settled, peak)

    def test_opacite_parametrable_mesuree(self):
        full = build_titles_ass(parse_bundle_texts(
            {"texts": [entry(0.5, 2.5, reveal="pop",
                             opacity=1.0)]}, TICKS),
            540, 960, fps=30)
        dim = build_titles_ass(parse_bundle_texts(
            {"texts": [entry(0.5, 2.5, reveal="pop",
                             opacity=0.3)]}, TICKS),
            540, 960, fps=30)
        self.assertGreater(self._bright(full, 30)[1],
                           self._bright(dim, 30)[1] + 80)


class _Ctx:
    job_id = "job_pop-test"
    cancelled = False

    def progress(self, fraction, message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class PopRenderEndToEndTest(unittest.TestCase):
    """Bundle réel rendu par le moteur principal, rapport pop."""

    def test_rendu_principal_pop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "pop.yourcut"
            (bundle / "media").mkdir(parents=True)
            src = bundle / "media" / "fond.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                 "-i", "color=c=black:size=360x640:rate=30:"
                       "duration=2",
                 "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", str(src)],
                check=True, capture_output=True)
            doc = {
                "format": "yourcut.project", "schema_version": 1,
                "project_id": "yc_pop", "name": "Pop",
                "revision": 1,
                "settings": {"width": 360, "height": 640,
                             "fps": {"num": 30, "den": 1}},
                "assets": [{"id": "asset_1", "kind": "video",
                            "sha256": hashlib.sha256(
                                src.read_bytes()).hexdigest(),
                            "paths": ["media/fond.mp4"]}],
                "timelines": [{"id": "tl_1", "clips": [
                    {"id": "clip_1", "track": "V1",
                     "asset": "asset_1", "start_ticks": 0,
                     "source_in_ticks": 0,
                     "duration_ticks": 2 * TICKS, "speed": 1,
                     "effects": [], "gain_db": 0}]}],
                "effects": [], "captions": [],
                "texts": [entry(0.2, 1.5, reveal="pop")],
            }
            (bundle / "yourcut.json").write_text(
                json.dumps(doc), encoding="utf-8")
            result = RenderEngine(root).render(_Ctx(), {
                "project_id": "yc_pop",
                "preset_id": "yourcut-shorts", "width": 360,
                "height": 640, "expected_revision": 1,
                "include_before_after": False})
            self.assertEqual(result["titles"]["pop"], 1)
            self.assertEqual(result["titles"]["word_by_word"], 0)
            video = (bundle / "exports"
                     / f"{result['artifact']['render_id']}.mp4")

            def bright(at_s):
                out = subprocess.run(
                    ["ffmpeg", "-v", "error", "-ss", str(at_s),
                     "-i", str(video), "-frames:v", "1",
                     "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                    capture_output=True, check=True)
                img = np.frombuffer(out.stdout, np.uint8)
                return int((img > 120).sum())

            self.assertEqual(bright(0.1), 0)      # avant le titre
            self.assertGreater(bright(0.21), 100)  # pop immédiat


if __name__ == "__main__":
    unittest.main()
