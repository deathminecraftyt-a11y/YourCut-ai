import contextlib
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from captions_job import (TICKS_PER_SECOND, align_script, chunk, export,
                          main, quantize_frame, retime_words, script_tokens,
                          srt_time, words_from_windows)

FONT = str(Path(__file__).resolve().parents[2] /
           "craft/filmcraft/assets/fonts/Inter-Bold.ttf")


def words(spec):
    return [{"id": f"w{i+1:04d}", "word": w, "start": s, "end": e,
             "probability": 0.9} for i, (w, s, e) in enumerate(spec)]


class CaptionsJobTests(unittest.TestCase):
    def test_french_spaced_punctuation_merges(self):
        self.assertEqual(script_tokens("Quantum : oui ?"),
                         ["Quantum:", "oui?"])

    def test_chunk_safe_zone_and_no_glue_ending(self):
        data = words_from_windows([{
            "text": "pensé d'abord pour les intelligences artificielles.",
            "start": 0.0, "end": 3.0}])
        captions, qa = chunk(data["words"], 1080, 1920,
                             str(Path(__file__).resolve().parents[2] /
                                 "craft/filmcraft/assets/fonts/Inter-Bold.ttf"))
        self.assertEqual(qa["warnings"], [])
        self.assertEqual(qa["glue_endings"], [])
        self.assertEqual(qa["overlaps"], 0)
        self.assertTrue(all(c["safe_zone"] for c in captions))
        self.assertTrue(all(c["ink_bottom_pct"] <= 75.0 for c in captions))

    def test_align_restores_proper_nouns_split_by_whisper(self):
        heard = {"words": words([("Film", 0.0, 0.4), ("Craft,", 0.4, 0.9),
                                 ("oui.", 0.9, 1.2)])}
        out = align_script(heard, "FilmCraft, oui.")
        self.assertEqual([w["word"] for w in out["words"]],
                         ["FilmCraft,", "oui."])
        self.assertAlmostEqual(out["words"][0]["start"], 0.0)
        self.assertAlmostEqual(out["words"][0]["end"], 0.9, places=2)

    def test_align_refuses_unrelated_script(self):
        heard = {"words": words([("bonjour", 0.0, 0.5)])}
        with self.assertRaises(SystemExit):
            align_script(heard, "xyzzy plugh frobnicate")

    def test_exports_srt_vtt_json(self):
        data = words_from_windows([{"text": "Bonjour le monde.",
                                    "start": 0.0, "end": 1.5}])
        captions, qa = chunk(data["words"], 1080, 1920,
                             str(Path(__file__).resolve().parents[2] /
                                 "craft/filmcraft/assets/fonts/Inter-Bold.ttf"))
        with tempfile.TemporaryDirectory() as tmp:
            export(captions, qa, data, Path(tmp), 1080, 1920, 30)
            doc = json.loads((Path(tmp) / "captions.json").read_text())
            self.assertEqual(doc["schema"], "yourcut.captions/1")
            self.assertIn("-->", (Path(tmp) / "captions.srt").read_text())
            self.assertTrue((Path(tmp) / "captions.vtt")
                            .read_text().startswith("WEBVTT"))

    def test_srt_time(self):
        self.assertEqual(srt_time(3661.234), "01:01:01,234")


class RetimeTests(unittest.TestCase):
    def test_offset_and_scale(self):
        src = words([("bonjour", 0.0, 1.0), ("monde.", 1.0, 2.0)])
        out, info = retime_words(src, offset_s=0.5, scale=2.0)
        self.assertEqual([(w["start"], w["end"]) for w in out],
                         [(0.5, 2.5), (2.5, 4.5)])
        self.assertEqual(info, {"offset_s": 0.5, "scale": 2.0,
                                "source_duration_s": 2.0,
                                "target_duration_s": 4.0,
                                "clamped_words": 0})
        self.assertEqual(src[0]["start"], 0.0)  # input untouched

    def test_target_duration_derives_scale_from_last_word(self):
        src = words([("bonjour", 0.0, 1.0), ("monde.", 1.0, 2.0)])
        out, info = retime_words(src, offset_s=1.0, target_duration_s=5.0)
        self.assertEqual(info["scale"], 2.5)
        self.assertEqual(out[-1]["end"], 6.0)  # offset + target span

    def test_target_duration_with_explicit_source_duration(self):
        # Voice 22.29 s (incl. trailing silence) stretched to a 30 s span.
        src = words([("bonjour", 0.0, 11.0), ("monde.", 11.0, 22.0)])
        out, info = retime_words(src, target_duration_s=30.0,
                                 source_duration_s=22.29)
        self.assertAlmostEqual(info["scale"], 30.0 / 22.29, places=6)
        self.assertAlmostEqual(out[-1]["end"], 22.0 * 30.0 / 22.29,
                               places=6)

    def test_negative_offset_clamps_to_zero_and_reports(self):
        src = words([("bonjour", 0.2, 0.8), ("monde.", 0.8, 1.4)])
        out, info = retime_words(src, offset_s=-0.5)
        self.assertEqual((out[0]["start"], out[0]["end"]), (0.0, 0.3))
        self.assertEqual(info["clamped_words"], 1)

    def test_invalid_retime_rejected(self):
        src = words([("bonjour", 0.0, 1.0)])
        for kwargs in ({"scale": 0.0}, {"scale": -1.0},
                       {"target_duration_s": 0.0},
                       {"source_duration_s": -2.0},
                       {"offset_s": math.nan}, {"scale": math.inf},
                       {"scale": 2.0, "target_duration_s": 3.0}):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                retime_words(src, **kwargs)
        with self.assertRaises(ValueError):
            retime_words([], target_duration_s=30.0)


class FrameQuantizationTests(unittest.TestCase):
    def test_quantize_frame_30fps_half_up(self):
        self.assertEqual(quantize_frame(0.0), 0)
        self.assertEqual(quantize_frame(1.0), 30)
        self.assertEqual(quantize_frame(1 / 60), 1)   # half frame -> up
        self.assertEqual(quantize_frame(0.049), 1)
        self.assertEqual(quantize_frame(0.051), 2)
        with self.assertRaises(ValueError):
            quantize_frame(1.0, fps=0)

    def test_chunk_times_land_on_30fps_grid(self):
        src = words([("bonjour", 0.011, 0.444), ("le", 0.451, 0.612),
                     ("monde.", 0.619, 1.017),
                     ("encore", 1.733, 2.101), ("ici.", 2.118, 2.502)])
        captions, qa = chunk(src, 1080, 1920, FONT)  # fps=30 default
        self.assertTrue(qa["frame_quantized"])
        self.assertEqual(qa["fps"], 30)
        self.assertEqual(qa["overlaps"], 0)
        for c in captions:
            self.assertAlmostEqual(c["start_s"] * 30, c["start_frame"],
                                   places=4)
            self.assertAlmostEqual(c["end_s"] * 30, c["end_frame"],
                                   places=4)
            self.assertGreater(c["end_frame"], c["start_frame"])
            self.assertEqual(c["start_tick"],
                             c["start_frame"] * TICKS_PER_SECOND // 30)
            self.assertEqual(c["end_tick"],
                             c["end_frame"] * TICKS_PER_SECOND // 30)
            for w in c["words"]:
                self.assertAlmostEqual(w["start_s"] * 30, w["start_frame"],
                                       places=4)
                self.assertGreater(w["end_frame"], w["start_frame"])
        for a, b in zip(captions, captions[1:]):
            self.assertLessEqual(a["end_frame"], b["start_frame"])

    def test_chunk_tiny_caption_spans_at_least_one_frame(self):
        captions, _ = chunk(words([("oui.", 0.501, 0.509)]),
                            1080, 1920, FONT, hold_s=0.0)
        self.assertEqual(captions[0]["end_frame"]
                         - captions[0]["start_frame"], 1)


class RetimeCliTests(unittest.TestCase):
    def run_cli(self, argv):
        with contextlib.redirect_stdout(io.StringIO()):
            return main(argv)

    def test_chunk_cli_offset_target_duration_and_export(self):
        data = {"schema": "yourcut.words/1", "source": "test",
                "language": "fr", "duration_s": 2.0,
                "words": words([("bonjour", 0.0, 1.0),
                                ("monde.", 1.0, 2.0)])}
        with tempfile.TemporaryDirectory() as tmp:
            words_path = Path(tmp) / "words.json"
            words_path.write_text(json.dumps(data), encoding="utf-8")
            out = Path(tmp) / "out"
            rc = self.run_cli(["chunk", str(words_path), "--out-dir",
                               str(out), "--offset-s", "0.5",
                               "--target-duration-s", "4.0"])
            self.assertEqual(rc, 0)
            doc = json.loads((out / "captions.json").read_text())
            self.assertEqual(doc["retime"]["offset_s"], 0.5)
            self.assertEqual(doc["retime"]["scale"], 2.0)
            self.assertEqual(doc["retime"]["target_duration_s"], 4.0)
            self.assertTrue(doc["retime"]["frame_quantized"])
            first = doc["captions"][0]
            self.assertEqual(first["start_frame"], 15)  # 0.5 s at 30 fps
            self.assertAlmostEqual(first["start_s"], 0.5)
            self.assertIn("00:00:00,500 -->",
                          (out / "captions.srt").read_text())
            # source words.json untouched by the recalage
            self.assertEqual(json.loads(words_path.read_text())
                             ["words"][0]["start"], 0.0)

    def test_from_windows_cli_scale(self):
        with tempfile.TemporaryDirectory() as tmp:
            windows = Path(tmp) / "windows.json"
            windows.write_text(json.dumps(
                [{"text": "Bonjour le monde.", "start": 0.0, "end": 1.5}]),
                encoding="utf-8")
            out = Path(tmp) / "out"
            rc = self.run_cli(["from-windows", str(windows), "--out-dir",
                               str(out), "--offset-s", "1.0",
                               "--scale", "2.0"])
            self.assertEqual(rc, 0)
            doc = json.loads((out / "captions.json").read_text())
            self.assertEqual(doc["captions"][0]["start_frame"], 30)
            self.assertEqual(doc["retime"]["scale"], 2.0)
            # words.json keeps source (unretimed) timings
            src = json.loads((out / "words.json").read_text())
            self.assertEqual(src["words"][0]["start"], 0.0)

    def test_cli_scale_and_target_are_exclusive(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["chunk", "words.json", "--out-dir", "out",
                      "--scale", "2", "--target-duration-s", "30"])
        self.assertEqual(ctx.exception.code, 2)

    def test_cli_invalid_scale_returns_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            words_path = Path(tmp) / "words.json"
            words_path.write_text(json.dumps(
                {"words": words([("bonjour", 0.0, 1.0)])}),
                encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                rc = main(["chunk", str(words_path), "--out-dir",
                           str(Path(tmp) / "out"), "--scale", "0"])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
