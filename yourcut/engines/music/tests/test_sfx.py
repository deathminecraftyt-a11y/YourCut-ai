"""SFX large bande : synthétiques + non-pollution grille/cuts.

Le pattern musical répété (kick, kick+cowbell+hi-hat) ne doit
produire aucun SFX ; un événement large bande outlier (impact,
boom, pop, whoosh, riser) doit être détecté, typé, avec force et
confiance, sans changer beats/accents/cuts recommandés.
"""

import json
import math
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from yourcut.engines.music import (MusicAnalyzeError, analyze_music,
                                   analyze_samples)
from yourcut.engines.music.analyze import SR


def kick_track(seconds=16.0):
    x = np.zeros(int(seconds * SR))
    tt = np.arange(int(0.35 * SR)) / SR
    kick_f = 120 * np.exp(-tt / 0.03) + 50
    kick = np.sin(2 * math.pi * np.cumsum(kick_f) / SR) \
        * np.exp(-tt / 0.09)
    t = 0.25
    while t < seconds - 0.4:
        start = int(t * SR)
        x[start:start + len(kick)] += 0.9 * kick
        t += 0.5
    return x


def bandpass_noise(rng, dur, lo, hi):
    tt = np.arange(int(dur * SR)) / SR
    noise = rng.standard_normal(len(tt))
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(len(tt), 1 / SR)
    resp = 1 / np.sqrt(1 + (lo / np.maximum(freqs, 1)) ** 4) \
        / np.sqrt(1 + (freqs / hi) ** 4)
    return np.fft.irfft(spec * resp, len(tt))


def add_impact(x, t, amp=1.0, seed=7):
    rng = np.random.default_rng(seed)
    tt = np.arange(int(0.6 * SR)) / SR
    noise = rng.standard_normal(len(tt)) * np.exp(-tt / 0.045)
    boom = np.sin(2 * math.pi * 55 * tt) * np.exp(-tt / 0.18)
    start = int(t * SR)
    x[start:start + len(tt)] += amp * (0.8 * noise + 0.9 * boom)
    return x


def drum_pattern():
    """Kick + cowbell + hi-hat répétés : pattern, pas des SFX."""
    rng = np.random.default_rng(3)
    x = kick_track()
    tt = np.arange(int(0.2 * SR)) / SR
    cow = (np.sign(np.sin(2 * math.pi * 587 * tt))
           + 0.6 * np.sign(np.sin(2 * math.pi * 845 * tt))) \
        * np.exp(-tt / 0.08) * 0.3
    hat = rng.standard_normal(len(tt)) * np.exp(-tt / 0.03)
    hat = np.diff(np.concatenate([[0], hat])) * 2
    t = 0.5
    while t < 15.5:
        start = int(t * SR)
        x[start:start + len(cow)] += cow
        hat_start = start + int(0.25 * SR)
        x[hat_start:hat_start + len(hat)] += 0.4 * hat
        t += 0.5
    return x


class SfxTests(unittest.TestCase):
    def assertSfx(self, result, t, kind, delta=0.05):
        hits = [s for s in result["sfx"] if abs(s[0] - t) <= delta]
        self.assertTrue(hits, f"aucun SFX à {t} : {result['sfx']}")
        hit = hits[0]
        self.assertEqual(hit[2], kind)
        self.assertTrue(0 < hit[1] <= 1)      # force
        self.assertTrue(0 < hit[3] <= 1)      # conf
        self.assertGreater(hit[4], 0)         # dur_s
        return hit

    def test_pattern_musical_sans_sfx(self):
        self.assertEqual(analyze_samples(kick_track())["sfx"], [])
        self.assertEqual(analyze_samples(drum_pattern())["sfx"], [])
        self.assertEqual(
            analyze_samples(np.zeros(4 * SR))["sfx"], [])

    def test_impact_dans_musique_et_seul(self):
        result = analyze_samples(add_impact(kick_track(), 5.37))
        self.assertEqual(len(result["sfx"]), 1)
        self.assertSfx(result, 5.37, "impact")
        # Superposé à un pattern batterie complet : profil nouveau.
        result = analyze_samples(
            add_impact(drum_pattern(), 7.13, amp=0.9))
        self.assertSfx(result, 7.13, "impact")
        # SFX seul, morceau épars.
        result = analyze_samples(add_impact(np.zeros(6 * SR), 2.0))
        self.assertEqual(len(result["sfx"]), 1)
        self.assertSfx(result, 2.0, "impact")

    def test_pop_et_boom(self):
        rng = np.random.default_rng(11)
        x = kick_track()
        tt = np.arange(int(0.08 * SR)) / SR
        pop = rng.standard_normal(len(tt)) * np.exp(-tt / 0.012)
        start = int(6.37 * SR)
        x[start:start + len(tt)] += 0.9 * pop
        self.assertSfx(analyze_samples(x), 6.37, "pop")

        rng = np.random.default_rng(11)
        x = kick_track()
        tt = np.arange(int(1.2 * SR)) / SR
        boom = np.sin(2 * math.pi * 48 * tt) * np.exp(-tt / 0.35) \
            + 0.5 * bandpass_noise(rng, 1.2, 20, 300) \
            * np.exp(-tt / 0.25) \
            + 0.35 * rng.standard_normal(len(tt)) * np.exp(-tt / 0.03)
        boom = boom / np.max(np.abs(boom)) * 1.1
        start = int(6.37 * SR)
        x[start:start + len(tt)] += boom
        hit = self.assertSfx(analyze_samples(x), 6.37, "boom")
        self.assertGreater(hit[4], 0.4)  # decay sub long

    def test_whoosh_et_riser(self):
        rng = np.random.default_rng(5)
        x = kick_track()
        whoosh = bandpass_noise(rng, 0.9, 400, 6000)
        tt = np.arange(len(whoosh)) / SR
        whoosh = whoosh / np.max(np.abs(whoosh)) * 0.7 \
            * np.sin(math.pi * tt / 0.9) ** 2
        start = int(6.2 * SR)
        x[start:start + len(whoosh)] += whoosh
        # t = pic de la rampe (6,2 + 0,45), point de sync usuel.
        self.assertSfx(analyze_samples(x), 6.65, "whoosh",
                       delta=0.12)

        x = kick_track()
        riser = bandpass_noise(rng, 1.5, 800, 9000)
        tt = np.arange(len(riser)) / SR
        riser = riser / np.max(np.abs(riser)) * 0.6 * (tt / 1.5) ** 1.5
        start = int(5.0 * SR)
        x[start:start + len(riser)] += riser
        self.assertSfx(analyze_samples(x), 6.5, "riser", delta=0.2)

    def test_non_pollution_grille_accents_cuts(self):
        x = add_impact(kick_track(), 5.37)
        with_sfx = analyze_samples(x.copy(), sfx=True)
        without = analyze_samples(x.copy(), sfx=False)
        self.assertTrue(with_sfx["sfx"])
        self.assertEqual(without["sfx"], [])
        for key in ("beats", "downbeats", "accents", "bpm",
                    "phase_s", "drop", "sections"):
            self.assertEqual(with_sfx[key], without[key], key)
        self.assertEqual(with_sfx["rec"], without["rec"])
        json.dumps(with_sfx, allow_nan=False)

    def test_option_sortie_et_parametres(self):
        x = add_impact(kick_track(), 5.37)
        self.assertLessEqual(
            len(analyze_samples(x, max_sfx=1)["sfx"]), 1)
        for kwargs in ({"sfx": "oui"}, {"sfx": 1},
                       {"max_sfx": "24"}, {"max_sfx": True}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(MusicAnalyzeError):
                    analyze_samples(x, **kwargs)
        with self.assertRaises(MusicAnalyzeError):
            analyze_music("absent.wav", sfx="oui")

    def test_mcp_option_sfx(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "music.wav"
            raw = (add_impact(kick_track(), 5.37)
                   * 16000).astype("<i2").tobytes()
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "s16le", "-ar",
                 str(SR), "-ac", "1", "-i", "-", str(wav)],
                input=raw, check=True)
            from yourcut.mcp.registry_tools import CanonicalTools
            via_mcp = CanonicalTools(root).call(
                "yourcut.music_analyze", {"file": "music.wav"})
            self.assertTrue(any(abs(s[0] - 5.37) <= 0.05
                                and s[2] == "impact"
                                for s in via_mcp["sfx"]),
                            via_mcp["sfx"])
            off = CanonicalTools(root).call(
                "yourcut.music_analyze",
                {"file": "music.wav", "sfx": False})
            self.assertEqual(off["sfx"], [])
            self.assertEqual(off["beats"], via_mcp["beats"])
            self.assertEqual(off["rec"]["cuts_s"],
                             via_mcp["rec"]["cuts_s"])


if __name__ == "__main__":
    unittest.main()
