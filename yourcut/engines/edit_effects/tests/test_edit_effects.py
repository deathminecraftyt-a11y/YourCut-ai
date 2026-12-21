"""Effets d'edit Shorts : validation, maths exactes, rendus FFmpeg réels
sur signaux synthétiques (lavfi, aucun fixture). Les rendus prouvent que
les expressions générées sont acceptées par FFmpeg et que les durées /
dimensions de sortie sont celles annoncées."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.edit_effects import (  # noqa: E402
    AnimatedZoom, CaptionCue, CenterCaptionStyle, Flash, PunchZoom,
    Reframe, Rotation, Shake, Transition, VelocityCurve,
    build_center_ass, build_video_chain)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
W, H = 270, 480


def _run(args, cwd=None):
    subprocess.run(args, check=True, capture_output=True, cwd=cwd)


def _probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-show_entries",
         "format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    data = json.loads(out.stdout)
    stream = data["streams"][0]
    return stream["width"], stream["height"], float(data["format"]["duration"])


class ValidationTests(unittest.TestCase):
    def test_bornes_et_types_refuses(self):
        bad = [
            lambda: Shake(amplitude_px=0), lambda: Shake(axis="diag"),
            lambda: Shake(frequency_hz=True),
            lambda: PunchZoom(peak=1.0), lambda: PunchZoom(peak=3),
            lambda: AnimatedZoom(1.2, 1.2), lambda: AnimatedZoom(easing="x"),
            lambda: Rotation(angle_deg=0), lambda: Rotation(angle_deg=90),
            lambda: Flash(strength=2),
            lambda: VelocityCurve(speed_from=0.01),
            lambda: VelocityCurve(speed_to=float("nan")),
            lambda: Reframe(mode="stretch"), lambda: Reframe(focal_x=1.5),
            lambda: Transition(kind="zoom"), lambda: Transition(kind="whip",
                                                               duration_s=1),
            lambda: Transition(direction="diag"),
            lambda: CaptionCue(100, 100, "x"), lambda: CaptionCue(0, 1, " "),
            lambda: CenterCaptionStyle(box_opacity=1.0),
            lambda: CenterCaptionStyle(font_name="A;rm"),
            lambda: CenterCaptionStyle(text_colour="red"),
        ]
        for make in bad:
            with self.assertRaises(ValueError):
                make()

    def test_canvas_pair_exige(self):
        with self.assertRaises(ValueError):
            Shake().filters(271, 480)

    def test_shake_amplitude_trop_grande_pour_canvas(self):
        with self.assertRaises(ValueError):
            Shake(amplitude_px=120).filters(W, H)

    def test_doublons_et_inconnus_refuses(self):
        with self.assertRaises(ValueError):
            build_video_chain([Shake(), Shake()], W, H)
        with self.assertRaises(ValueError):
            build_video_chain([object()], W, H)
        with self.assertRaises(ValueError):   # blur_fill = graphe séparé
            build_video_chain([Reframe(mode="blur_fill")], W, H)

    def test_ordre_composition_deterministe(self):
        chain = build_video_chain(
            [Flash(), Shake(), Reframe(), VelocityCurve()], W, H)
        self.assertTrue(chain[0].startswith("setpts="))
        self.assertTrue(any(c.startswith("eq=brightness") for c in chain))
        self.assertLess(
            next(i for i, c in enumerate(chain) if "force_original" in c),
            next(i for i, c in enumerate(chain) if "sin(2*PI" in c))


class VelocityMathTests(unittest.TestCase):
    def test_inverse_exacte(self):
        for curve in (VelocityCurve(1.5, 0.5, 3.0),
                      VelocityCurve(0.5, 2.0, 2.4),
                      VelocityCurve(1.0, 1.0, 5.0)):
            self.assertAlmostEqual(
                curve.source_duration_s,
                curve.duration_s * (curve.speed_from + curve.speed_to) / 2)
            for t in (0.0, curve.duration_s / 3, curve.duration_s):
                self.assertAlmostEqual(
                    curve.output_time_at(curve.source_time_at(t)), t,
                    places=9)

    def test_setpts_unites_timebase(self):
        expr = VelocityCurve(2.0, 0.5, 3.2).filters()[0]
        self.assertIn("(PTS-STARTPTS)*TB", expr)
        self.assertTrue(expr.endswith("/TB'"))


class TransitionTests(unittest.TestCase):
    def test_mapping_xfade(self):
        self.assertEqual(Transition("slide", direction="right").xfade_name,
                         "slideright")
        self.assertEqual(Transition("whip", 0.25, direction="up").xfade_name,
                         "slideup")
        self.assertEqual(Transition("flash").xfade_name, "fadewhite")

    def test_validate_against(self):
        tr = Transition("slide", duration_s=0.5, offset_s=1.5)
        self.assertAlmostEqual(tr.validate_against(2.0, 2.0), 3.5)
        with self.assertRaises(ValueError):
            Transition("slide", 0.5, offset_s=1.8).validate_against(2, 2)
        with self.assertRaises(ValueError):
            Transition("slide", 0.5).validate_against(2, 0.4)


class CaptionsCenterTests(unittest.TestCase):
    def test_ass_centre_translucide(self):
        ass = build_center_ass(
            [CaptionCue(0, 1200, "Salut {test} \\ monde"),
             CaptionCue(1200, 2400, "Deuxième ligne")],
            1080, 1920, CenterCaptionStyle(box_opacity=0.45,
                                           text_opacity=0.95))
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn(r"\pos(540,960)", ass)          # centre exact
        self.assertIn(",3,", ass)                     # BorderStyle cartouche
        self.assertIn(",5,", ass)                     # Alignment centre
        # box 45 % opaque -> alpha ASS ~8C ; texte 95 % -> alpha 0D
        self.assertIn("&H8C000000", ass)
        self.assertIn("&H0DFFFFFF", ass)
        self.assertIn("Salut (test)  monde", ass)     # overrides neutralisés
        self.assertIn("0:00:01.20", ass)

    def test_chevauchement_refuse(self):
        with self.assertRaises(ValueError):
            build_center_ass([CaptionCue(0, 1000, "a"),
                              CaptionCue(500, 1500, "b")], W, H)

    def test_retour_chariot_seul_neutralise(self):
        ass = build_center_ass(
            [CaptionCue(0, 1000, "ligne1\rligne2\x07fin")], W, H)
        dialogue = [ln for ln in ass.splitlines()
                    if ln.startswith("Dialogue:")]
        self.assertEqual(len(dialogue), 1)
        self.assertIn(r"ligne1\Nligne2fin", dialogue[0])
        self.assertNotIn("\r", ass)
        with self.assertRaises(ValueError):   # style falsy != défaut
            build_center_ass([CaptionCue(0, 1000, "a")], W, H, style=0)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg/ffprobe absents")
class RenderTests(unittest.TestCase):
    def test_chaine_complete_shorts(self):
        chain = build_video_chain(
            [Reframe(mode="fill", focal_x=0.7), PunchZoom(peak=1.3),
             Shake(amplitude_px=10), Rotation(angle_deg=5), Flash()],
            W, H)
        chain += ["fps=30", "setsar=1", "format=yuv420p"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.mp4"
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-f", "lavfi", "-i",
                  "testsrc2=size=640x360:rate=30:duration=2",
                  "-vf", ",".join(chain), "-c:v", "libx264",
                  "-preset", "veryfast", str(out)])
            w, h, dur = _probe(out)
            self.assertEqual((w, h), (W, H))
            self.assertAlmostEqual(dur, 2.0, delta=0.15)

    def test_zoom_anime_et_reframe_fit(self):
        chain = build_video_chain(
            [Reframe(mode="fit"), AnimatedZoom(1.0, 1.4, 1.5,
                                               easing="ease_out")], W, H)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.mp4"
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-f", "lavfi", "-i",
                  "testsrc2=size=640x360:rate=30:duration=1.5",
                  "-vf", ",".join(chain + ["format=yuv420p"]),
                  "-c:v", "libx264", "-preset", "veryfast", str(out)])
            self.assertEqual(_probe(out)[:2], (W, H))

    def test_blur_fill_graphe(self):
        graph = Reframe(mode="blur_fill").filter_complex("0:v", "vout", W, H)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.mp4"
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-f", "lavfi", "-i",
                  "testsrc2=size=640x360:rate=30:duration=1",
                  "-filter_complex", graph, "-map", "[vout]",
                  "-c:v", "libx264", "-preset", "veryfast", str(out)])
            self.assertEqual(_probe(out)[:2], (W, H))

    def test_velocity_video_et_audio_duree(self):
        # Source 4 s ; courbe 2.0 -> 0.5 sur D=3.2 s consomme 4.0 s source.
        curve = VelocityCurve(2.0, 0.5, 3.2)
        self.assertAlmostEqual(curve.source_duration_s, 4.0)
        graph = ("[0:v]" + ",".join(curve.filters()
                                    + ["fps=30", "format=yuv420p"]) + "[v];"
                 + curve.audio_filter_complex("1:a", "a", segments=8))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.mp4"
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-f", "lavfi", "-i",
                  f"testsrc2=size={W}x{H}:rate=30:duration=4",
                  "-f", "lavfi", "-i",
                  "sine=frequency=440:sample_rate=48000:duration=4",
                  "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                  "-c:v", "libx264", "-preset", "veryfast",
                  "-c:a", "aac", str(out)])
            _, _, dur = _probe(out)
            self.assertAlmostEqual(dur, 3.2, delta=0.2)

    def test_transitions_whip_slide_flash(self):
        for kind in ("whip", "slide", "flash"):
            tr = Transition(kind, duration_s=0.3, offset_s=1.7)
            total = tr.validate_against(2.0, 2.0)
            graph = ("[0:v]fps=30,format=yuv420p[v1];"
                     "[1:v]fps=30,format=yuv420p[v2];"
                     + tr.filter_complex("v1", "v2", "vout",
                                         "2:a", "3:a", "aout"))
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "out.mp4"
                _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v",
                      "error",
                      "-f", "lavfi", "-i",
                      f"color=c=red:size={W}x{H}:rate=30:duration=2",
                      "-f", "lavfi", "-i",
                      f"color=c=blue:size={W}x{H}:rate=30:duration=2",
                      "-f", "lavfi", "-i",
                      "sine=frequency=330:sample_rate=48000:duration=2",
                      "-f", "lavfi", "-i",
                      "sine=frequency=550:sample_rate=48000:duration=2",
                      "-filter_complex", graph,
                      "-map", "[vout]", "-map", "[aout]",
                      "-c:v", "libx264", "-preset", "veryfast",
                      "-c:a", "aac", str(out)])
                w, h, dur = _probe(out)
                self.assertEqual((w, h), (W, H), kind)
                self.assertAlmostEqual(dur, total, delta=0.2, msg=kind)

    def test_shake_et_punch_bougent_vraiment(self):
        # Image fixe : sans effet toutes les frames sont identiques ;
        # shake soutenu / punch doivent produire des frames différentes.
        for chain in (Shake(amplitude_px=12, decay=0).filters(W, H),
                      PunchZoom(peak=1.4, decay=3).filters(W, H)):
            out = subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error",
                 "-f", "lavfi", "-i",
                 f"color=c=gray:size={W}x{H}:rate=30:duration=0.5,"
                 "drawgrid=w=30:h=30:t=2:c=white",
                 "-vf", ",".join(chain + ["format=yuv420p"]),
                 "-f", "framemd5", "-"],
                check=True, capture_output=True, text=True)
            hashes = {line.rsplit(",", 1)[-1].strip()
                      for line in out.stdout.splitlines()
                      if line and not line.startswith("#")}
            self.assertGreater(len(hashes), 3)

    def test_captions_centre_burnin(self):
        ass = build_center_ass([CaptionCue(0, 1500, "CENTRE TRANSLUCIDE")],
                               W, H)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "caps.ass").write_text(ass, encoding="utf-8")
            out = Path(tmp) / "out.mp4"
            _run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error",
                  "-f", "lavfi", "-i",
                  f"color=c=darkblue:size={W}x{H}:rate=30:duration=1.5",
                  "-vf", "subtitles=caps.ass,format=yuv420p",
                  "-c:v", "libx264", "-preset", "veryfast", str(out)],
                 cwd=tmp)
            self.assertEqual(_probe(out)[:2], (W, H))
            self.assertGreater(out.stat().st_size, 2000)


if __name__ == "__main__":
    unittest.main()
