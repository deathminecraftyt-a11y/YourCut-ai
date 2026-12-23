"""Bandes exposées + kick/snare/hat (agent-04 P1), synthétique.

Kick = sinus grave décroissant, snare = bruit + corps 190 Hz,
hat = bruit passe-haut décroissance courte, accent = sinus
médium. Les parts d'énergie 6 bandes doivent sommer à ~1 et le
type doit suivre le profil, pas un scalaire opaque.
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.music.bands import SR, band_profiles, classify_shares


def _track():
    rng = np.random.default_rng(7)
    x = np.zeros(6 * SR)
    t = np.arange(int(0.4 * SR)) / SR
    signals = {
        0.5: 0.9 * np.sin(2 * np.pi * 55 * t) * np.exp(-t * 18),
        1.5: (0.5 * rng.standard_normal(len(t)) * np.exp(-t * 25)
              + 0.6 * np.sin(2 * np.pi * 190 * t)
              * np.exp(-t * 30)),
        2.5: np.diff(rng.standard_normal(len(t) + 1)) * 0.5 \
            * np.exp(-t * 60),
        3.5: 0.7 * np.sin(2 * np.pi * 880 * t) * np.exp(-t * 10),
    }
    for at, sig in signals.items():
        i = int(at * SR)
        x[i:i + len(sig)] += sig
    return x, sorted(signals)


class BandProfilesTests(unittest.TestCase):
    def test_kick_snare_hat_accent_distincts(self):
        x, times = _track()
        rows = band_profiles(x, times)
        print(f"\n[real] band_power_top synthétique : {rows}")
        kinds = [row[2] for row in rows]
        self.assertEqual(kinds, ["kick", "snare", "hat", "accent"])
        for _t, shares, _kind, conf in rows:
            self.assertEqual(len(shares), 6)
            self.assertAlmostEqual(sum(shares), 1.0, delta=0.02)
            self.assertGreaterEqual(conf, 0.5)
            self.assertLessEqual(conf, 1.0)
        # Le kick porte son énergie dans le grave, le hat en haut.
        self.assertGreater(rows[0][1][0] + rows[0][1][1], 0.8)
        self.assertGreater(rows[2][1][5], 0.5)

    def test_classify_shares_bornes(self):
        self.assertEqual(classify_shares([0.9, 0.1, 0, 0, 0, 0])[0],
                         "kick")
        self.assertEqual(classify_shares([0, 0, 0, 0, 0.1, 0.9])[0],
                         "hat")
        with self.assertRaises(ValueError):
            classify_shares([0.5, 0.5])


if __name__ == "__main__":
    unittest.main()
