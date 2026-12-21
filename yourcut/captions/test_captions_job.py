import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from captions_job import (align_script, chunk, export, script_tokens,
                          srt_time, words_from_windows)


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


if __name__ == "__main__":
    unittest.main()
