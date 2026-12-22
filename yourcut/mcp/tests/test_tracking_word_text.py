"""P2-10 tracking sujet/recentrage + P2-11 texte mot par mot.

Lancer : python3 -m unittest \
    yourcut.mcp.tests.test_tracking_word_text -v

Preuves par frames : sujet texturé en mouvement synthétique suivi
exactement (NCC), rendu crop recentré mesuré au centroïde vs non
suivi ; texte mot par mot translucide mesuré en pixels éclairés
croissants sur le sélecteur 20 images. Aucun texte par défaut :
sans ``reveal`` explicite, pas de ``\\kf``.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from yourcut.core.operations import (EFFECT_KINDS, Operation,
                                     OperationValidationError)
from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.subject_tracking import (TrackingError, crop_filter,
                                          recenter_offsets,
                                          track_frames)
from yourcut.mcp.title_render import (TitleRenderError,
                                      build_titles_ass,
                                      parse_bundle_texts)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg")


def moving_frames(n=30, w=320, h=180):
    rng = np.random.default_rng(7)
    bg = rng.integers(0, 60, (h, w)).astype(float)
    patch = rng.integers(150, 255, (40, 40)).astype(float)
    frames = []
    for i in range(n):
        frame = bg.copy()
        x = 20 + i * 5
        frame[70:110, x:x + 40] = patch
        frames.append(frame)
    return frames, (20 / w, 70 / h, 40 / w, 40 / h)


class TrackingUnitTest(unittest.TestCase):
    def test_suivi_exact_et_confiance(self):
        frames, seed = moving_frames()
        result = track_frames(frames, seed, fps=30)
        self.assertEqual(result.lost_ratio, 0.0)
        self.assertGreater(result.mean_confidence, 0.99)
        self.assertAlmostEqual(result.points[-1].cx,
                               (20 + 29 * 5 + 20) / 320, places=3)

    def test_refus_sans_seed_honnete(self):
        frames, _ = moving_frames(3)
        with self.assertRaises(TrackingError) as ctx:
            track_frames(frames, None)
        self.assertEqual(ctx.exception.code,
                         "tracking_seed_required")
        self.assertIn("modèle libre léger", ctx.exception.message)

    def test_refus_template_plat_et_sujet_perdu(self):
        flat = [np.full((90, 160), 128.0) for _ in range(3)]
        with self.assertRaises(TrackingError):
            track_frames(flat, (0.4, 0.4, 0.2, 0.2))
        frames, seed = moving_frames(10)
        rng = np.random.default_rng(99)
        frames += [rng.integers(0, 255, (180, 320)).astype(float)
                   for _ in range(20)]
        with self.assertRaises(TrackingError) as ctx:
            track_frames(frames, seed, fps=30)
        self.assertIn("perdu", ctx.exception.message)

    def test_deadzone_lissage_prezoom(self):
        frames, seed = moving_frames()
        result = track_frames(frames, seed, fps=30)
        offsets = recenter_offsets(result, 1080, 1920, 320, 180)
        # Sujet parti à gauche : offset clampé à 0, jamais négatif ;
        # arrivé à droite : offset positif dans la marge overscan.
        self.assertTrue(all(0 <= x <= 1080 * 0.18 + 1
                            for _t, x, _y in offsets))
        self.assertGreater(offsets[-1][1], offsets[0][1])
        zoomed = recenter_offsets(result, 1080, 1920, 320, 180,
                                  pre_zoom=1.5)
        self.assertGreaterEqual(zoomed[-1][1], offsets[-1][1])
        with self.assertRaises(TrackingError):
            recenter_offsets(result, 1080, 1920, 320, 180,
                             smooth_frames=99)

    def test_kind_operation_et_rendu_sans_passe_refuse(self):
        self.assertIn("subject_track", EFFECT_KINDS)
        segment = {"duration_s": 2.0, "keyframes": {},
                   "effects": [("subject_track", 0.5, {})]}
        with self.assertRaises(ValueError):
            RenderEngine._video_effects(segment, 540, 960)
        segment["tracking"] = {
            "offsets": [(0.0, 10.0, 20.0), (1.0, 40.0, 20.0)],
            "overscan": 1.18}
        chain = RenderEngine._video_effects(segment, 540, 960)
        self.assertTrue(any("crop=540:960" in f for f in chain))


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class TrackingFramesTest(unittest.TestCase):
    def test_recentrage_mesure_centroide(self):
        # Déplacement réaliste autour du centre (cx 0,34 -> 0,62) :
        # le recentrage est borné par la marge d'overscan, un sujet
        # collé au bord ne peut pas être centré sans zoom massif.
        rng = np.random.default_rng(7)
        bg = rng.integers(0, 60, (180, 320)).astype(float)
        patch = rng.integers(150, 255, (40, 40)).astype(float)
        frames = []
        for i in range(45):
            frame = bg.copy()
            frame[70:110, 90 + i * 2:130 + i * 2] = patch
            frames.append(frame)
        seed = (90 / 320, 70 / 180, 40 / 320, 40 / 180)
        result = track_frames(frames, seed, fps=30)
        width, height = 320, 180
        offsets = recenter_offsets(result, width, height, 320, 180,
                                   deadzone_px=10)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.mp4"
            raw = b"".join(
                np.clip(f, 0, 255).astype(np.uint8).tobytes()
                for f in frames)
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "rawvideo",
                 "-pix_fmt", "gray", "-s", "320x180", "-r", "30",
                 "-i", "-", "-c:v", "libx264", "-pix_fmt",
                 "yuv420p", str(src)],
                input=raw, check=True)

            def centroid_x(vf, at_frame):
                out = subprocess.run(
                    ["ffmpeg", "-v", "error", "-i", str(src),
                     "-vf", vf + f",select='eq(n\\,{at_frame})'",
                     "-frames:v", "1", "-f", "rawvideo",
                     "-pix_fmt", "gray", "-"],
                    capture_output=True, check=True)
                img = np.frombuffer(out.stdout, np.uint8) \
                    .reshape(height, width).astype(float)
                mask = img > 120
                return float(np.nonzero(mask)[1].mean())

            tracked = crop_filter(offsets, width, height)
            # Dernière frame : sujet source très à droite.
            cx_plain = centroid_x("null", 44)
            cx_tracked = centroid_x(tracked, 44)
            self.assertGreater(cx_plain, width * 0.58)
            self.assertLess(abs(cx_tracked - width / 2), 25)
            self.assertLess(abs(cx_tracked - width / 2),
                            abs(cx_plain - width / 2) - 15)


def entry(**kw):
    base = {"id": "t", "track": "T1", "start_ticks": 0,
            "end_ticks": 3 * TICKS, "text": "QUANTUM CHANGE TOUT",
            "position": "center"}
    base.update(kw)
    return base


class WordTextTest(unittest.TestCase):
    def test_defaut_aucun_mot_par_mot(self):
        cues = parse_bundle_texts({"texts": [entry()]}, TICKS)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        self.assertNotIn(r"\kf", ass)

    def test_selecteur_20_images_parametres(self):
        cues = parse_bundle_texts({"texts": [entry(
            reveal="word_by_word")]}, TICKS)
        self.assertEqual(cues[0].reveal_frames, 20)
        self.assertEqual(cues[0].opacity, 0.82)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        self.assertEqual(ass.count(r"\kf"), 3)
        # 20 images à 30 fps = 667 ms = 67 cs répartis sur les mots.
        import re
        total_cs = sum(int(v) for v in
                       re.findall(r"\\kf(\d+)", ass))
        self.assertTrue(60 <= total_cs <= 70, total_cs)
        # Paramètres explicites bornés.
        cues = parse_bundle_texts({"texts": [entry(
            reveal="word_by_word", reveal_frames=30,
            opacity=0.9, dim_opacity=0.1)]}, TICKS)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        total_cs = sum(int(v) for v in
                       re.findall(r"\\kf(\d+)", ass))
        self.assertTrue(95 <= total_cs <= 105, total_cs)

    def test_refus_parametres_invalides(self):
        for kw in ({"reveal": "libre"},
                   {"reveal": "word_by_word", "reveal_frames": 0},
                   {"reveal": "word_by_word", "opacity": 2},
                   {"reveal": "word_by_word", "opacity": 0.5,
                    "dim_opacity": 0.8}):
            with self.assertRaises(TitleRenderError, msg=str(kw)):
                parse_bundle_texts({"texts": [entry(**kw)]}, TICKS)
        # Sélecteur plus long que le titre : refus, pas de mot coupé.
        cues = parse_bundle_texts({"texts": [entry(
            reveal="word_by_word", reveal_frames=120,
            end_ticks=TICKS // 2)]}, TICKS)
        with self.assertRaises(TitleRenderError):
            build_titles_ass(cues, 540, 960, fps=30)

    def test_operation_text_set_reveal(self):
        op = Operation("text.set", {
            "text_id": "t1", "track_id": "T1", "start_ms": 0,
            "end_ms": 3000, "text": "Quantum",
            "reveal": "word_by_word", "reveal_frames": 20,
            "opacity": 0.82})
        self.assertEqual(op.params["reveal_frames"], 20)
        with self.assertRaises(OperationValidationError):
            Operation("text.set", {
                "text_id": "t1", "track_id": "T1", "start_ms": 0,
                "end_ms": 3000, "text": "Quantum",
                "reveal": "decoratif"})


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class WordTextFramesTest(unittest.TestCase):
    def test_pixels_eclaires_croissants(self):
        cues = parse_bundle_texts({"texts": [entry(
            reveal="word_by_word", reveal_frames=20)]}, TICKS)
        ass = build_titles_ass(cues, 540, 960, fps=30)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.ass"
            path.write_text(ass, encoding="utf-8")

            def bright(frame_no):
                out = subprocess.run(
                    ["ffmpeg", "-v", "error", "-f", "lavfi",
                     "-i", "color=c=black:s=540x960:r=30:d=3",
                     "-vf", f"ass={path},"
                            f"select='eq(n\\,{frame_no})'",
                     "-frames:v", "1", "-f", "rawvideo",
                     "-pix_fmt", "gray", "-"],
                    capture_output=True, check=True)
                img = np.frombuffer(out.stdout, np.uint8)
                return int((img > 120).sum()), \
                    int(((img > 20) & (img <= 120)).sum())

            early, early_ghost = bright(1)
            mid, _ = bright(10)
            late, late_ghost = bright(45)
            # Mot par mot : éclairés croissants, fantôme décroissant.
            self.assertLess(early, mid)
            self.assertLess(mid, late)
            self.assertGreater(early_ghost, late_ghost)


class _Ctx:
    job_id = "job_tracking-test"
    cancelled = False

    def progress(self, fraction, message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class RenderEndToEndTest(unittest.TestCase):
    """Bundle réel : shake + subject_track + texte mot par mot
    rendus par le moteur principal, rapport tracking/word_by_word."""

    def test_rendu_principal_tracking_et_mot_par_mot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "track.yourcut"
            (bundle / "media").mkdir(parents=True)
            src = bundle / "media" / "sujet.mp4"
            # Sujet texturé clair qui traverse le cadre 360x640.
            rng = np.random.default_rng(3)
            # Fond lisse + sujet en blocs structurés (le bruit
            # pixel est détruit par x264, un vrai sujet a des
            # formes) : template NCC stable après compression.
            bg = np.tile(np.linspace(10, 50, 640, dtype=np.uint8)
                         [:, None, None], (1, 360, 3))
            blocks = rng.integers(170, 255, (6, 6, 3)) \
                .astype(np.uint8)
            patch = np.repeat(np.repeat(blocks, 15, 0), 15, 1)
            raw_frames = []
            for i in range(60):
                frame = bg.copy()
                x = 60 + i * 3
                frame[275:365, x:x + 90] = patch
                raw_frames.append(frame.tobytes())
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo",
                 "-pix_fmt", "rgb24", "-s", "360x640", "-r", "30",
                 "-i", "-", "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", str(src)],
                input=b"".join(raw_frames), check=True,
                capture_output=True)
            doc = {
                "format": "yourcut.project", "schema_version": 1,
                "project_id": "yc_track", "name": "Track",
                "revision": 1,
                "settings": {"width": 360, "height": 640,
                             "fps": {"num": 30, "den": 1}},
                "assets": [{"id": "asset_1", "kind": "video",
                            "sha256": hashlib.sha256(
                                src.read_bytes()).hexdigest(),
                            "paths": ["media/sujet.mp4"]}],
                "timelines": [{"id": "tl_1", "clips": [
                    {"id": "clip_1", "track": "V1",
                     "asset": "asset_1", "start_ticks": 0,
                     "source_in_ticks": 0,
                     "duration_ticks": int(2 * TICKS),
                     "speed": 1,
                     "effects": ["fx_shake", "fx_track"],
                     "gain_db": 0}]}],
                "effects": [
                    {"id": "fx_shake", "clip_id": "clip_1",
                     "effect_kind": "shake", "intensity": 0.3,
                     "params": {"amplitude_px": 8}},
                    {"id": "fx_track", "clip_id": "clip_1",
                     "effect_kind": "subject_track",
                     "intensity": 0.5,
                     "params": {"seed_x": 60 / 360,
                                "seed_y": 275 / 640,
                                "seed_w": 90 / 360,
                                "seed_h": 90 / 640}}],
                "captions": [],
                "texts": [entry(reveal="word_by_word",
                                reveal_frames=20,
                                end_ticks=int(1.8 * TICKS))],
            }
            (bundle / "yourcut.json").write_text(
                json.dumps(doc), encoding="utf-8")
            result = RenderEngine(root).render(_Ctx(), {
                "project_id": "yc_track",
                "preset_id": "yourcut-shorts", "width": 360,
                "height": 640, "expected_revision": 1,
                "include_before_after": False})
            self.assertEqual(result["titles"]["word_by_word"], 1)
            self.assertEqual(len(result["tracking"]), 1)
            report = result["tracking"][0]
            self.assertGreater(report["mean_confidence"], 0.75)
            self.assertLess(report["lost_ratio"], 0.35)
            video = (bundle / "exports"
                     / f"{result['artifact']['render_id']}.mp4")
            self.assertTrue(video.is_file())
            # Frame tardive : sujet clair présent près du centre
            # horizontal malgré sa dérive source vers la droite.
            out = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", "1.7", "-i",
                 str(video), "-frames:v", "1", "-f", "rawvideo",
                 "-pix_fmt", "gray", "-"],
                capture_output=True, check=True)
            img = np.frombuffer(out.stdout, np.uint8) \
                .reshape(640, 360)
            mask = img > 150
            self.assertGreater(int(mask.sum()), 500)
            cx = float(np.nonzero(mask)[1].mean())
            self.assertLess(abs(cx - 180), 70, f"cx={cx}")


if __name__ == "__main__":
    unittest.main()
