"""Rendu visuel keyframes zoom/rotation/opacité, preuves par frames.

Unitaires : interpolation (linear/hold/bezier, extrémités tenues),
parse strict du bundle (bornes, doublons, hors zone refusé).
Bout en bout : vrais bundles rendus par ``RenderEngine.render``,
frames extraites du MP4 produit, pixels mesurés — le zoom agrandit
le marqueur, la rotation le déplace du haut vers la droite,
l'opacité éteint la couleur vers le noir.

Lancer : python3 -m unittest yourcut.mcp.tests.test_keyframes_render -v
"""

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from yourcut.mcp.jobs import JobError
from yourcut.mcp.jobs_render import RenderEngine
from yourcut.mcp.keyframe_render import (
    KeyframeRenderError, keyframe_expr, keyframe_filters,
    parse_effect_keyframes, sample_keyframes)

TICKS = 254_016_000_000
HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


def kf(ticks_s, value_milli, interpolation="linear"):
    return {"ticks": int(ticks_s * TICKS), "value_milli": value_milli,
            "interpolation": interpolation}


class InterpolationTest(unittest.TestCase):
    def test_linear_hold_bezier_extremites(self):
        linear = [(0.0, 1.0, "linear"), (2.0, 2.0, "linear")]
        self.assertEqual(sample_keyframes(linear, -1.0), 1.0)
        self.assertEqual(sample_keyframes(linear, 1.0), 1.5)
        self.assertEqual(sample_keyframes(linear, 5.0), 2.0)
        hold = [(0.0, 0.25, "hold"), (2.0, 1.0, "linear")]
        self.assertEqual(sample_keyframes(hold, 1.99), 0.25)
        self.assertEqual(sample_keyframes(hold, 2.0), 1.0)
        bezier = [(0.0, 0.0, "bezier"), (2.0, 1.0, "linear")]
        # smoothstep : lent au départ, 0.5 au milieu, lent à l'arrivée.
        self.assertAlmostEqual(sample_keyframes(bezier, 0.5), 0.15625)
        self.assertAlmostEqual(sample_keyframes(bezier, 1.0), 0.5)
        self.assertAlmostEqual(sample_keyframes(bezier, 1.5), 0.84375)
        # L'interpolation du point de départ gouverne le segment.
        depart = [(0.0, 0.0, "linear"), (2.0, 1.0, "bezier")]
        self.assertEqual(sample_keyframes(depart, 0.5), 0.25)

    def test_ease_in_out_asymetriques(self):
        # L10 : ease_in départ lent, ease_out arrivée lente (pose
        # « pop »), ease_in_out = alias strict du bezier legacy.
        # Formules quadratiques alignées sur effect_render._speed_at.
        ease_in = [(0.0, 0.0, "ease_in"), (2.0, 1.0, "linear")]
        self.assertAlmostEqual(sample_keyframes(ease_in, 0.5), 0.0625)
        self.assertAlmostEqual(sample_keyframes(ease_in, 1.0), 0.25)
        self.assertAlmostEqual(sample_keyframes(ease_in, 1.5), 0.5625)
        ease_out = [(0.0, 0.0, "ease_out"), (2.0, 1.0, "linear")]
        self.assertAlmostEqual(sample_keyframes(ease_out, 0.5), 0.4375)
        self.assertAlmostEqual(sample_keyframes(ease_out, 1.0), 0.75)
        self.assertAlmostEqual(sample_keyframes(ease_out, 1.5), 0.9375)
        ease_in_out = [(0.0, 0.0, "ease_in_out"), (2.0, 1.0, "linear")]
        bezier = [(0.0, 0.0, "bezier"), (2.0, 1.0, "linear")]
        for t in (0.5, 1.0, 1.5):  # alias legacy strict
            self.assertEqual(sample_keyframes(ease_in_out, t),
                             sample_keyframes(bezier, t))
        # Expression FFmpeg : même courbe que l'échantillonnage.
        self.assertIn("(1-(1-((t-0.000000)/2.000000))",
                      keyframe_expr(ease_out))
        self.assertIn("(((t-0.000000)/2.000000)*"
                      "((t-0.000000)/2.000000))",
                      keyframe_expr(ease_in))
        self.assertEqual(keyframe_expr(ease_in_out),
                         keyframe_expr(bezier))

    def test_expr_piecewise_et_extremite(self):
        expr = keyframe_expr([(1.0, 0.5, "linear"),
                              (2.0, 1.0, "hold"),
                              (3.0, 0.0, "linear")])
        self.assertIn("if(lt(t,1.000000),0.500000,", expr)
        self.assertIn("if(lt(t,2.000000),", expr)
        self.assertEqual(keyframe_expr([(0.0, 1.5, "linear")]),
                         "1.500000")

    def test_filtres_chaine(self):
        chain = keyframe_filters(
            {"scale": [(0.0, 0.5, "linear"), (2.0, 2.0, "linear")],
             "rotation": [(0.0, 0.0, "linear"), (2.0, 90.0, "linear")],
             "opacity": [(0.0, 1.0, "linear"), (2.0, 0.0, "linear")]},
            160, 160, 2.0, Fraction(10), "kf0")
        joined = ",".join(chain)
        self.assertIn("scale=w='trunc(160*(", joined)
        self.assertIn("eval=frame", joined)
        self.assertIn("pad=w=320:h=320", joined)
        self.assertIn("crop=160:160", joined)
        self.assertIn("rotate=a='(", joined)
        self.assertIn("colorchannelmixer@kf0", joined)
        self.assertIn("sendcmd=c='0.0000 colorchannelmixer@kf0 rr 1.0000",
                      joined)
        # Ordre zoom -> rotation -> opacité.
        self.assertLess(joined.index("scale="), joined.index("rotate="))
        self.assertLess(joined.index("rotate="),
                        joined.index("sendcmd="))


class ParseTest(unittest.TestCase):
    def parse(self, params, duration_s=2):
        return parse_effect_keyframes(params, "fx_1",
                                      int(duration_s * TICKS))

    def test_parse_trie_et_convertit(self):
        parsed = self.parse({"scale": {"keyframes": [
            kf(2, 2000), kf(0, 500, "bezier")]}})
        self.assertEqual(parsed["scale"],
                         [(0.0, 0.5, "bezier"), (2.0, 2.0, "linear")])

    def test_refus_explicites(self):
        cases = [
            ({"intensity": {"keyframes": [kf(0, 500)]}},
             "render_not_supported"),  # x/y rendus depuis P0-5
            ({"gain_db": {"keyframes": [kf(0, 0)]}},
             "render_not_supported"),
            ({"scale": {"keyframes": [kf(0, 5000)]}},
             "render_not_supported"),          # > 4 au rendu local
            ({"opacity": {"keyframes": [kf(0, 1001)]}}, "invalid_bundle"),
            ({"opacity": {"keyframes": [kf(0, 500), kf(0, 600)]}},
             "invalid_bundle"),                # doublon
            ({"opacity": {"keyframes": [kf(3, 500)]}}, "invalid_bundle"),
            ({"opacity": {"keyframes": [kf(0, 500, "spring")]}},
             "invalid_bundle"),
            ({"opacity": {"keyframes": []}}, "invalid_bundle"),
        ]
        for params, code in cases:
            with self.assertRaises(KeyframeRenderError) as ctx:
                self.parse(params)
            self.assertEqual(ctx.exception.code, code, params)


class _Ctx:
    job_id = "job_keyframes_test"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class RenderFramesTest(unittest.TestCase):
    """Frames extraites de vrais rendus, pixels mesurés."""

    def render(self, source_filter, effects, effect_ids):
        return self.render_clips([(source_filter, effects, effect_ids)])

    def render_clips(self, segments):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        assets, clips, effects = [], [], []
        for index, (source_filter, seg_effects, effect_ids) in enumerate(
                segments, start=1):
            src = bundle / "media" / f"clip{index}.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                 source_filter,
                 "-f", "lavfi", "-i",
                 "sine=frequency=440:sample_rate=48000:duration=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                 "-shortest", str(src)], check=True, capture_output=True)
            assets.append({"id": f"asset_{index}", "kind": "video",
                           "sha256": hashlib.sha256(
                               src.read_bytes()).hexdigest(),
                           "paths": [f"media/clip{index}.mp4"]})
            clips.append({"id": f"clip_{index}", "track": "V1",
                          "asset": f"asset_{index}",
                          "start_ticks": (index - 1) * 2 * TICKS,
                          "source_in_ticks": 0,
                          "duration_ticks": 2 * TICKS, "speed": 1,
                          "effects": effect_ids, "gain_db": 0})
            effects.extend(seg_effects)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Keyframes", "revision": 1,
            "settings": {"width": 160, "height": 160,
                         "fps": {"num": 10, "den": 1}},
            "documents": [], "assets": assets,
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": clips}],
            "effects": effects, "captions": [],
            "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo", "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        rendered = bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")
        self.assertTrue(rendered.is_file(), result)
        return rendered

    @staticmethod
    def frames(path):
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path),
             "-vf", "format=rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True)
        size = 160 * 160 * 3
        count = len(proc.stdout) // size
        return [proc.stdout[i * size:(i + 1) * size]
                for i in range(count)]

    @staticmethod
    def white_area(frame):
        return sum(1 for i in range(0, len(frame), 3)
                   if frame[i] > 128 and frame[i + 1] > 128
                   and frame[i + 2] > 128)

    @staticmethod
    def pixel(frame, x, y):
        off = (y * 160 + x) * 3
        return tuple(frame[off:off + 3])

    def test_zoom_keyframe_frames(self):
        # Marqueur blanc 32x32 centré ; scale 0.5 -> 2.0 sur 2 s.
        # L'intensité statique 0.5 (zoom 1.25) doit être remplacée.
        rendered = self.render(
            "color=c=black:s=160x160:r=10:d=2,"
            "drawbox=x=64:y=64:w=32:h=32:color=white:t=fill",
            [{"id": "fx_1", "engine": "yourcut", "effect": "zoom",
              "effect_kind": "zoom", "clip": "clip_1", "intensity": 0.5,
              "params": {"intensity": 0.5, "scale": {"keyframes": [
                  kf(0, 500), kf(2, 2000)]}}}],
            ["fx_1"])
        frames = self.frames(rendered)
        self.assertGreaterEqual(len(frames), 19)
        start = self.white_area(frames[0])    # 16x16 attendu
        middle = self.white_area(frames[10])  # scale 1.25 -> 40x40
        end = self.white_area(frames[-1])     # scale ~1.93 -> ~62x62
        self.assertTrue(180 <= start <= 340, start)
        self.assertTrue(1200 <= middle <= 2000, middle)
        self.assertGreater(end, middle * 1.8, (middle, end))

    def test_easing_modes_frames(self):
        # L10, 1 rendu pixel par mode : même zoom 0.5 -> 2.0, à
        # t=0,5 s (u=1/4) l'aire du marqueur suit la courbe :
        # ease_in scale 0,594 < ease_in_out 0,734 < ease_out 1,156.
        areas = {}
        for mode in ("ease_in", "ease_in_out", "ease_out"):
            rendered = self.render(
                "color=c=black:s=160x160:r=10:d=2,"
                "drawbox=x=64:y=64:w=32:h=32:color=white:t=fill",
                [{"id": "fx_1", "engine": "yourcut", "effect": "zoom",
                  "effect_kind": "zoom", "clip": "clip_1",
                  "intensity": 0.5,
                  "params": {"intensity": 0.5, "scale": {"keyframes": [
                      kf(0, 500, mode), kf(2, 2000)]}}}],
                ["fx_1"])
            frames = self.frames(rendered)
            self.assertGreaterEqual(len(frames), 19)
            areas[mode] = self.white_area(frames[5])
        self.assertLess(areas["ease_in"], areas["ease_in_out"], areas)
        self.assertLess(areas["ease_in_out"], areas["ease_out"], areas)
        self.assertGreater(areas["ease_out"], areas["ease_in"] * 2,
                           areas)

    def test_rotation_keyframe_frames(self):
        # Marqueur blanc en haut-centre ; rotation 0 -> 90 degrés :
        # il doit finir à droite-centre (sens horaire).
        rendered = self.render(
            "color=c=black:s=160x160:r=10:d=2,"
            "drawbox=x=70:y=10:w=20:h=20:color=white:t=fill",
            [{"id": "fx_1", "engine": "yourcut", "effect": "rotation",
              "effect_kind": "rotation", "clip": "clip_1",
              "intensity": 0.5,
              "params": {"rotation": {"keyframes": [
                  kf(0, 0), kf(2, 90000)]}}}],
            ["fx_1"])
        frames = self.frames(rendered)
        self.assertGreater(self.pixel(frames[0], 80, 20)[0], 128)
        self.assertLess(self.pixel(frames[0], 140, 80)[0], 64)
        self.assertGreater(self.pixel(frames[-1], 140, 80)[0], 128)
        self.assertLess(self.pixel(frames[-1], 80, 20)[0], 64)

    def test_opacity_keyframe_frames(self):
        # Plein cadre orange ; opacité 1 -> 0 sur fond noir.
        rendered = self.render(
            "color=c=0xFF8000:s=160x160:r=10:d=2",
            [{"id": "fx_1", "engine": "yourcut", "effect": "zoom",
              "effect_kind": "zoom", "clip": "clip_1", "intensity": 0,
              "params": {"opacity": {"keyframes": [
                  kf(0, 1000), kf(2, 0)]}}}],
            ["fx_1"])
        frames = self.frames(rendered)
        start = self.pixel(frames[0], 80, 80)
        middle = self.pixel(frames[10], 80, 80)   # opacité 0.5
        end = self.pixel(frames[-1], 80, 80)      # opacité ~0.05
        self.assertGreater(start[0], 220, start)
        self.assertTrue(95 <= middle[0] <= 160, middle)
        self.assertTrue(45 <= middle[1] <= 85, middle)
        self.assertLess(end[0], 45, end)

    def test_combine_et_instances_opacite_isolees(self):
        # Clip 1 : zoom + rotation + opacité combinés.
        # Clip 2 : opacité inverse — les sendcmd de chaque clip
        # ciblent leur instance nommée, sans interférence.
        rendered = self.render_clips([
            ("color=c=black:s=160x160:r=10:d=2,"
             "drawbox=x=64:y=64:w=32:h=32:color=white:t=fill",
             [{"id": "fx_1", "engine": "yourcut", "effect": "zoom",
               "effect_kind": "zoom", "clip": "clip_1", "intensity": 0,
               "params": {
                   "scale": {"keyframes": [kf(0, 500), kf(2, 1000)]},
                   "rotation": {"keyframes": [kf(0, 0), kf(2, 90000)]},
                   "opacity": {"keyframes": [kf(0, 1000), kf(2, 500)]}}}],
             ["fx_1"]),
            ("color=c=0xFF8000:s=160x160:r=10:d=2",
             [{"id": "fx_2", "engine": "yourcut", "effect": "zoom",
               "effect_kind": "zoom", "clip": "clip_2", "intensity": 0,
               "params": {"opacity": {"keyframes": [
                   kf(0, 0), kf(2, 1000)]}}}],
             ["fx_2"]),
        ])
        frames = self.frames(rendered)
        self.assertGreaterEqual(len(frames), 39)
        # Clip 1 début : petit marqueur plein blanc ; fin : marqueur
        # plus grand mais à ~50 % d'opacité (centre gris ~128).
        self.assertGreater(self.pixel(frames[0], 80, 80)[0], 220)
        end_centre = self.pixel(frames[19], 80, 80)
        self.assertTrue(95 <= end_centre[0] <= 165, end_centre)
        # Clip 2 : opacité 0.25 à t=0.5 local, ~0.95 à la fin.
        early = self.pixel(frames[25], 80, 80)
        late = self.pixel(frames[-1], 80, 80)
        self.assertTrue(35 <= early[0] <= 95, early)
        self.assertGreater(late[0], 210, late)

    def test_keyframe_hors_zone_refuse_au_rendu(self):
        with self.assertRaises(JobError) as ctx:
            self.render(
                "color=c=black:s=160x160:r=10:d=2",
                [{"id": "fx_1", "engine": "yourcut", "effect": "zoom",
                  "effect_kind": "zoom", "clip": "clip_1",
                  "intensity": 0,
                  "params": {"gain_db": {"keyframes": [kf(0, 0), kf(2, -3000)]}}}],  # x/y rendus (P0-5), gain_db refusé
                ["fx_1"])
        self.assertEqual(ctx.exception.code, "render_not_supported")


if __name__ == "__main__":
    unittest.main()
