"""Preuves pose + rendu des 22 effets du catalogue (vague 2, lot B).

Une commande par effet, ex. :
  python3 -m unittest \
    yourcut.mcp.tests.test_effets_22_preuves.Effets22Test.test_16_chroma_key

Chaque test pose l'effet par l'opération core ``effect.add``
(même validation que le plan MCP approuvé), rend un vrai bundle
160x160/2 s par le moteur local FFmpeg, puis mesure les pixels ou
l'audio du fichier rendu. Aucun effet n'est seulement « dans la
chaîne » : l'assertion porte sur la sortie.

Contexte : le catalogue annonçait 22 effets, 13 posables ; les 9
autres (brightness_contrast, saturation, crop, scale_position,
opacity, chroma_key, audio_gain, audio_fade, loudness_normalize)
étaient refusés à la pose, flash/whip ignoraient intensity,
blur annonçait radius sans l'accepter et subject_track n'avait
pas de seed posable. Tableau consigné dans
docs/catalogue/vague2/agent-03-effets-22.md.
"""
import hashlib
import json
import re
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
BOX = ("color=c=black:s=160x160:r=10:d=2,"
       "drawbox=x=60:y=60:w=40:h=40:color=white:t=fill")
GRAY = "color=c=0x808080:s=160x160:r=10:d=2"


class _Ctx:
    job_id = "job_effets_22_preuves"
    cancelled = False

    def progress(self, _fraction, _message):
        pass


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg requis")
class Effets22Test(unittest.TestCase):
    def render(self, source_filter, kind, intensity=0.5, fine=None,
               audio_volume_db=0):
        """Pose (Operation) + rendu bundle réel -> chemin du mp4."""
        fine = fine or {}
        op = Operation("effect.add", {
            "effect_id": "fx_1", "clip_id": "clip_1",
            "effect_kind": kind, "intensity": intensity, **fine})
        self.assertEqual(op.params["effect_kind"], kind)
        params = {"intensity": intensity,
                  **validate_effect_params(kind, fine)}
        from yourcut.mcp.jobs_render import RenderEngine
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        bundle = root / "demo.yourcut"
        (bundle / "media").mkdir(parents=True)
        src = bundle / "media" / "clip1.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             source_filter,
             "-f", "lavfi", "-i",
             "sine=frequency=440:sample_rate=48000:duration=2",
             "-af", f"volume={audio_volume_db}dB",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", str(src)], check=True, capture_output=True)
        doc = {
            "format": "yourcut.project", "schema_version": 1,
            "project_id": "yc_demo", "name": "Effets22", "revision": 1,
            "settings": {"width": 160, "height": 160,
                         "fps": {"num": 10, "den": 1}},
            "documents": [],
            "assets": [{"id": "asset_1", "kind": "video",
                        "sha256": hashlib.sha256(
                            src.read_bytes()).hexdigest(),
                        "paths": ["media/clip1.mp4"]}],
            "timelines": [{"id": "tl_1", "name": "Principale",
                           "sequence_id": "seq1", "clips": [{
                               "id": "clip_1", "track": "V1",
                               "asset": "asset_1", "start_ticks": 0,
                               "source_in_ticks": 0,
                               "duration_ticks": 2 * TICKS,
                               "speed": 1, "effects": ["fx_1"],
                               "gain_db": 0}]}],
            "effects": [{"id": "fx_1", "clip": "clip_1",
                         "effect_kind": kind,
                         "intensity": intensity, "params": params}],
            "captions": [], "history": {"head": None, "operations": []},
            "renders": [], "previews": [],
        }
        (bundle / "yourcut.json").write_text(json.dumps(doc),
                                             encoding="utf-8")
        result = RenderEngine(root).render(_Ctx(), {
            "project_id": "yc_demo",
            "preset_id": "yourcut-apercu-rapide",
            "width": 160, "height": 160, "fps_num": 10, "fps_den": 1,
            "include_before_after": False, "expected_revision": 1})
        return bundle / "exports" / (
            result["artifact"]["render_id"] + ".mp4")

    @staticmethod
    def frames(path):
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path),
             "-vf", "format=rgb24", "-f", "rawvideo", "-"],
            check=True, capture_output=True)
        size = 160 * 160 * 3
        return [proc.stdout[i * size:(i + 1) * size]
                for i in range(len(proc.stdout) // size)]

    @staticmethod
    def pixel(frame, x, y):
        i = (y * 160 + x) * 3
        return frame[i], frame[i + 1], frame[i + 2]

    @staticmethod
    def mean(frame):
        return sum(frame) / len(frame)

    @staticmethod
    def white(frame):
        xs = ys = count = 0
        for y in range(160):
            for x in range(160):
                i = (y * 160 + x) * 3
                if frame[i] > 200 and frame[i + 1] > 200:
                    xs += x
                    ys += y
                    count += 1
        return (xs / count, ys / count, count) if count else (0, 0, 0)

    @staticmethod
    def mean_volume_db(path, start=0.0, duration=2.0):
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-ss", str(start), "-t",
             str(duration), "-i", str(path), "-vn", "-af",
             "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True)
        match = re.search(r"mean_volume:\s*(-?[\d.]+) dB", proc.stderr)
        assert match, proc.stderr[-500:]
        return float(match.group(1))

    # -- catalogue ---------------------------------------------------
    def test_00_catalogue_22_egal_kinds_posables(self):
        ids = [entry["id"] for entry in DEFAULT_EFFECT_CATALOG]
        self.assertEqual(len(ids), 40)  # 27 + 6 wave09 + stabilize_advanced wave44 + 5 wave2 x04 + depth_blur wave2 z12
        self.assertEqual(set(ids), EFFECT_KINDS)
        for entry in DEFAULT_EFFECT_CATALOG:
            self.assertTrue(entry["posable"], entry["id"])

    # -- les 13 historiques ------------------------------------------
    def test_01_fade_in(self):
        frames = self.frames(self.render(GRAY, "fade_in", 1.0))
        self.assertLess(self.mean(frames[0]), 25)
        self.assertGreater(self.mean(frames[15]), 100)

    def test_02_fade_out(self):
        frames = self.frames(self.render(GRAY, "fade_out", 1.0))
        self.assertGreater(self.mean(frames[2]), 100)
        self.assertLess(self.mean(frames[-1]), 45)

    def test_03_blur(self):
        frame = self.frames(self.render(
            BOX, "blur", 0.5, {"radius": 20}))[5]
        self.assertGreater(self.pixel(frame, 52, 80)[0], 20)
        self.assertLess(self.pixel(frame, 80, 80)[0], 200)

    def test_04_zoom(self):
        frame = self.frames(self.render(BOX, "zoom", 1.0))[5]
        self.assertGreater(self.white(frame)[2], 2600)

    def test_05_color(self):
        frame = self.frames(self.render(
            "color=c=0x804040:s=160x160:r=10:d=2", "color", 1.0))[5]
        r, g, _b = self.pixel(frame, 80, 80)
        self.assertGreater(r - g, 80)

    def test_06_shake(self):
        frames = self.frames(self.render(
            "testsrc2=size=160x160:rate=10:duration=2", "shake", 0.5,
            {"preset": "nlox_shake_medium", "amplitude_px": 20,
             "decay": 0, "seed": 5}))
        diff = sum(abs(a - b) for a, b in zip(frames[0], frames[3]))
        self.assertGreater(diff, 100000)

    def test_07_punch_zoom(self):
        frames = self.frames(self.render(
            BOX, "punch_zoom", 0.5, {"peak_pct": 60, "decay": 3}))
        self.assertGreater(self.white(frames[0])[2],
                           self.white(frames[-1])[2] * 1.5)

    def test_08_rotation(self):
        frame = self.frames(self.render(
            BOX, "rotation", 0.5, {"angle_deg": 15, "decay": 0}))[5]
        diff = 0
        for y in range(160):
            for x in range(160):
                inside = 60 <= x < 100 and 60 <= y < 100
                if (self.pixel(frame, x, y)[0] > 200) != inside:
                    diff += 1
        self.assertGreater(diff, 250)  # le carré a vraiment tourné

    def test_09_velocity_curve(self):
        frames = self.frames(self.render(
            "testsrc2=size=160x160:rate=10:duration=4",
            "velocity_curve", 0.5, {"preset": "nlox_velocity_u"}))
        self.assertTrue(18 <= len(frames) <= 22)

        def diff(i, j):
            return sum(abs(a - b)
                       for a, b in zip(frames[i], frames[j]))
        self.assertLess(diff(9, 11), diff(0, 2))

    def test_10_flash(self):
        fort = self.frames(self.render(GRAY, "flash", 1.0))[0]
        faible = self.frames(self.render(GRAY, "flash", 0.1))[0]
        self.assertGreater(self.mean(fort), self.mean(faible) + 25)

    def test_11_whip(self):
        fort = self.frames(self.render(BOX, "whip", 1.0))[0]
        faible = self.frames(self.render(BOX, "whip", 0.1))[0]
        self.assertLess(self.white(fort)[0],
                        self.white(faible)[0] - 8)

    def test_12_reframe_fill(self):
        frame = self.frames(self.render(
            "color=c=red:s=160x80:r=10:d=2,"
            "drawbox=x=80:y=0:w=80:h=80:color=blue:t=fill",
            "reframe_fill", 0.5,
            {"preset": "nlox_reframe_blur"}))[5]
        corner = self.pixel(frame, 5, 5)
        self.assertGreater(corner[0] + corner[2], 80)
        self.assertGreater(self.pixel(frame, 40, 80)[0], 150)

    def test_13_subject_track(self):
        frames = self.frames(self.render(
            "color=c=black:s=160x160:r=10:d=2[bg];"
            "color=c=white:s=40x40:r=10:d=2,"
            "drawbox=x=0:y=0:w=20:h=20:color=black:t=fill,"
            "drawbox=x=20:y=20:w=20:h=20:color=black:t=fill[fg];"
            "[bg][fg]overlay=x='20+40*t':y=60",
            "subject_track", 0.5,
            {"seed_x": 0.125, "seed_y": 0.375,
             "seed_w": 0.25, "seed_h": 0.25}))
        # Source : centre du carré ~116 px en fin de clip.
        # Recentrage mesuré ~107 px : réel mais borné à ce petit
        # canvas par la deadzone 55 px (non posable) et la marge
        # d'overscan ; la preuve forte 360x640 est dans
        # test_tracking_word_text.test_rendu_principal_*.
        cx = self.white(frames[-1])[0]
        self.assertTrue(50 < cx < 111, cx)

    # -- les 9 autrefois annoncés mais refusés ------------------------
    def test_14_brightness_contrast(self):
        frame = self.frames(self.render(
            GRAY, "brightness_contrast", 0.5,
            {"brightness": 0.3, "contrast": 0}))[5]
        self.assertGreater(self.mean(frame), 180)

    def test_15_saturation(self):
        frame = self.frames(self.render(
            "color=c=red:s=160x160:r=10:d=2", "saturation", 0.5,
            {"saturation_amount": 0}))[5]
        r, g, b = self.pixel(frame, 80, 80)
        self.assertLess(max(r, g, b) - min(r, g, b), 14)

    def test_16_crop(self):
        frame = self.frames(self.render(
            "color=c=red:s=160x160:r=10:d=2,"
            "drawbox=x=80:y=0:w=80:h=160:color=blue:t=fill",
            "crop", 0.5,
            {"crop_left": 0.5, "crop_top": 0, "crop_right": 0,
             "crop_bottom": 0}))[5]
        reds = sum(1 for y in range(160) for x in range(160)
                   if self.pixel(frame, x, y)[0] > 150)
        self.assertLess(reds, 500)
        self.assertGreater(self.pixel(frame, 80, 80)[2], 150)

    def test_17_scale_position(self):
        frame = self.frames(self.render(
            BOX, "scale_position", 0.5,
            {"scale_factor": 0.5, "pos_x": 0.25, "pos_y": 0}))[5]
        cx, _cy, area = self.white(frame)
        self.assertLess(area, 900)
        self.assertGreater(cx, 100)

    def test_18_opacity(self):
        frame = self.frames(self.render(
            "color=c=white:s=160x160:r=10:d=2", "opacity", 0.5,
            {"opacity_amount": 0.25}))[5]
        self.assertTrue(40 < self.mean(frame) < 90,
                        self.mean(frame))

    def test_19_chroma_key(self):
        frame = self.frames(self.render(
            "color=c=0x00FF00:s=160x160:r=10:d=2,"
            "drawbox=x=60:y=60:w=40:h=40:color=red:t=fill",
            "chroma_key", 0.5,
            {"similarity": 0.3, "blend": 0.1,
             "chroma_color": "green"}))[5]
        self.assertLess(sum(self.pixel(frame, 5, 5)), 60)
        self.assertGreater(self.pixel(frame, 80, 80)[0], 150)

    def test_20_audio_gain(self):
        base = self.mean_volume_db(self.render(BOX, "audio_gain", 0.5,
                                               {"gain_db": 0}))
        baisse = self.mean_volume_db(self.render(
            BOX, "audio_gain", 0.5, {"gain_db": -20}))
        self.assertLess(baisse, base - 15)

    def test_21_audio_fade(self):
        path = self.render(BOX, "audio_fade", 0.5,
                           {"fade_in_ms": 1800, "fade_out_ms": 0})
        debut = self.mean_volume_db(path, 0.0, 0.4)
        fin = self.mean_volume_db(path, 1.6, 0.4)
        self.assertLess(debut, fin - 10)

    def test_22_loudness_normalize(self):
        path = self.render(BOX, "loudness_normalize", 0.5,
                           {"target_lufs": -14},
                           audio_volume_db=-25)
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(path), "-vn",
             "-af", "loudnorm=print_format=json", "-f", "null", "-"],
            capture_output=True, text=True)
        match = re.search(r'"input_i"\s*:\s*"(-?[\d.]+)"', proc.stderr)
        self.assertIsNotNone(match, proc.stderr[-500:])
        self.assertTrue(-17.5 < float(match.group(1)) < -10.5,
                        match.group(1))


if __name__ == "__main__":
    unittest.main()
