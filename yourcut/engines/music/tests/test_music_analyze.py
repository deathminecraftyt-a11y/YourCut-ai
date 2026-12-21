import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from yourcut.engines.music import MusicAnalyzeError, analyze_music, analyze_samples
from yourcut.engines.music.analyze import SR


def click_track(bpm=120.0, seconds=16.0, offset=0.25, drop_at=8.0):
    x = np.zeros(int(seconds * SR))
    period = 60 / bpm
    t = offset
    while t < seconds:
        amp = 0.25 if t < drop_at else 0.9
        start = int(t * SR)
        burst = amp * np.sin(2 * math.pi * 60 *
                             np.arange(int(0.09 * SR)) / SR)
        burst *= np.exp(-np.arange(len(burst)) / (0.03 * SR))
        x[start:start + len(burst)] += burst
        t += period
    return x


class MusicAnalyzeTests(unittest.TestCase):
    def test_bpm_beats_drop_recommendations(self):
        result = analyze_samples(click_track())
        self.assertAlmostEqual(result["bpm"], 120, delta=3)
        self.assertTrue(result["beats"])
        self.assertIsNotNone(result["drop"])
        self.assertAlmostEqual(result["drop"]["t"], 8.25, delta=0.8)
        self.assertTrue(result["rec"]["cuts_s"])
        self.assertTrue(any(t["place"] == "centre"
                            and t["style"] == "translucide"
                            for t in result["rec"]["text"]))
        json.dumps(result, allow_nan=False)

    def test_compact_is_token_economical(self):
        result = analyze_samples(click_track(seconds=23))
        size = len(json.dumps(result, separators=(",", ":")))
        self.assertLess(size, 9000)

    def test_too_short_refused(self):
        with self.assertRaises(MusicAnalyzeError):
            analyze_samples(np.zeros(SR // 2))

    def test_parametres_invalides_erreur_typee(self):
        x = click_track(seconds=4)
        for kwargs in ({"fps": 0}, {"fps": float("nan")}, {"fps": True},
                       {"detail": "bogus"}, {"max_accents": "80"},
                       {"max_accents": True}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(MusicAnalyzeError):
                    analyze_samples(x, **kwargs)
        for bad in (np.full(4 * SR, np.nan), np.full(4 * SR, np.inf),
                    np.zeros((4 * SR, 2))):
            with self.assertRaises(MusicAnalyzeError):
                analyze_samples(bad)
        with self.assertRaises(MusicAnalyzeError):
            analyze_music("absent.wav", start_s=float("nan"))
        with self.assertRaises(MusicAnalyzeError):
            analyze_music("absent.wav", max_accents="80")
        # max_accents entier hors bornes : borné, pas d'accent en trop.
        self.assertLessEqual(
            len(analyze_samples(click_track(seconds=8),
                                max_accents=0)["accents"]), 1)

    def test_silence_sans_drop_ni_recommandation(self):
        result = analyze_samples(np.zeros(4 * SR))
        self.assertIsNone(result["drop"])
        self.assertEqual(result["sections"], [[0.0, 4.0, "break", 0.0]])
        self.assertEqual(result["energy"], 0.0)
        self.assertEqual(result["rec"]["cuts_s"], [])
        self.assertEqual(result["rec"]["text"], [])
        self.assertTrue(any("silence" in w for w in result["warn"]))
        json.dumps(result, allow_nan=False)

    def test_boucle_au_bpm_mesure(self):
        # 16 s à 120 BPM : un beat = 0,5 s -> boucle à 15,5 s
        # (pas 15,467 s du 112 BPM codé en dur avant correction).
        result = analyze_samples(click_track(bpm=120.0))
        self.assertAlmostEqual(result["rec"]["loop"]["from_s"], 15.5,
                               delta=0.05)
        result60 = analyze_samples(click_track(bpm=60.0))
        self.assertAlmostEqual(result60["rec"]["loop"]["from_s"], 15.0,
                               delta=0.1)

    def test_file_and_mcp_confined(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "music.wav"
            raw = (click_track() * 32767).astype("<i2").tobytes()
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(SR),
                 "-ac", "1", "-i", "-", str(wav)],
                input=raw, check=True)
            direct = analyze_music(wav)
            self.assertAlmostEqual(direct["bpm"], 120, delta=3)
            self.assertIsNotNone(direct["loud"]["lufs"])
            from yourcut.mcp.registry_tools import CanonicalTools
            via_mcp = CanonicalTools(root).call(
                "yourcut.music_analyze", {"file": "music.wav"})
            self.assertEqual(via_mcp["schema"],
                             "yourcut.music_analyze/1")
            with self.assertRaises(Exception):
                CanonicalTools(root).call(
                    "yourcut.music_analyze", {"file": "../music.wav"})


if __name__ == "__main__":
    unittest.main()
