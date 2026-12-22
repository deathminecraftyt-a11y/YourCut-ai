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

    def test_datation_accents_grille_p0_1(self):
        # Piste dense type Gojo : cowbell médium en double-croches
        # avant le drop, kicks graves sur les beats après, grille
        # connue 96 BPM phase 0,078 s, drop au beat 20 (12,578 s).
        period, phase = 60 / 96, 0.078
        x = np.zeros(int(24 * SR))
        tt = np.arange(int(0.35 * SR)) / SR
        cowbell = (np.sign(np.sin(2 * math.pi * 587 * tt))
                   + 0.6 * np.sign(np.sin(2 * math.pi * 845 * tt))) \
            * np.exp(-tt / 0.1) * 0.35
        kick_f = 120 * np.exp(-tt / 0.03) + 50
        kick = np.sin(2 * math.pi * np.cumsum(kick_f) / SR) \
            * np.exp(-tt / 0.09)
        # Pattern type Gojo : cowbell beat/demi-beat/anticipation 16e,
        # pulse grave faible sur les beats, kicks forts dès le drop.
        for beat in range(38):
            for sub, amp in ((0, 0.6), (2, 0.5), (3, 0.4)):
                start = int((phase + (beat * 4 + sub) * period / 4) * SR)
                if start + len(cowbell) <= len(x):
                    x[start:start + len(cowbell)] += amp * cowbell
            start = int((phase + beat * period) * SR)
            x[start:start + len(kick)] += (0.35 if beat < 20 else 1.4) \
                * kick
        result = analyze_samples(x)
        self.assertAlmostEqual(result["bpm"], 96, delta=2)
        self.assertAlmostEqual(result["phase_s"], phase, delta=0.03)
        self.assertIsNotNone(result["drop"])
        self.assertEqual(result["drop"]["beat"], 20)
        self.assertAlmostEqual(result["drop"]["t"],
                               phase + 20 * period, delta=0.02)
        self.assertGreater(result["grid"]["fit"], 0.6)
        self.assertGreater(result["grid"]["snapped"], 0)
        for accent in result["accents"]:
            # [t, force, type, t_brut, t_grille, ecart_ms, conf]
            self.assertEqual(len(accent), 7)
            t, _s, _kind, t_raw, t_grid, delta_ms, conf = accent
            if t_grid is not None:
                self.assertEqual(t, t_grid)
                self.assertAlmostEqual(
                    (t_raw - t_grid) * 1000, delta_ms, delta=1.5)
            # Temps final à <= 0,5 frame (16,7 ms) de la grille 16e.
            step = period / 4
            nearest = phase + round((t - phase) / step) * step
            self.assertLessEqual(abs(t - nearest), 0.0167 + 0.005)
            self.assertGreaterEqual(conf, 0.0)
            self.assertLessEqual(conf, 1.0)
        kicks = [a for a in result["accents"]
                 if a[2] == "kick" and a[0] >= phase + 20 * period - 0.1]
        self.assertTrue(kicks)
        for accent in kicks:
            nearest_beat = phase + round(
                (accent[0] - phase) / period) * period
            self.assertLessEqual(abs(accent[0] - nearest_beat), 0.02)
        json.dumps(result, allow_nan=False)

    def test_puissance_beats_et_shakes_plus_forts(self):
        # Amplitudes variées : les shakes doivent suivre la
        # puissance mesurée, pas les premiers accents chronologiques
        # (ancien bug : 40 shakes plafonnés, fin de musique omise).
        x = np.zeros(int(16 * SR))
        amps = [0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55,
                0.6, 0.7, 0.8, 0.9, 1.0, 0.85, 0.75, 0.65,
                0.55, 0.5, 0.45, 0.4, 0.35, 0.3, 0.25, 0.2,
                0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2]
        for i, amp in enumerate(amps):
            start = int((0.25 + i * 0.5) * SR)
            tt = np.arange(int(0.12 * SR)) / SR
            burst = amp * np.sin(2 * math.pi * 55 * tt) \
                * np.exp(-tt / 0.04)
            x[start:start + len(burst)] += burst
        result = analyze_samples(x)
        self.assertEqual(len(result["beat_power"]),
                         len(result["beats"]))
        self.assertTrue(all(0.0 <= p <= 1.0
                            for p in result["beat_power"]))
        top = result["accent_power_top"]
        self.assertTrue(top)
        self.assertEqual([a[1] for a in top],
                         sorted((a[1] for a in top), reverse=True))
        shakes = result["rec"]["shakes"]
        self.assertLessEqual(len(shakes), 10)
        self.assertTrue(shakes)
        # Le shake le plus puissant est près du burst maximal
        # (0,25 + 12*0,5 = 6,25 s), pas au début de la piste.
        strongest = max(shakes, key=lambda s: s["power"])
        self.assertAlmostEqual(strongest["t_exact"], 6.25, delta=0.15)
        self.assertEqual(strongest["rank"], 1)
        times = [s["t_exact"] for s in shakes]
        for a, b in zip(times, times[1:]):
            self.assertGreaterEqual(b - a, 0.39)
        for shake in shakes:
            self.assertGreaterEqual(shake["amp_px"], 16)
            self.assertLessEqual(shake["amp_px"], 36)
            self.assertLessEqual(shake["rot_deg"], 0.65)
            self.assertEqual(shake["attack_s"], 0.0)
            self.assertLessEqual(shake["decay_s"], 0.24)
        # max_shakes explicite et validation typée.
        self.assertLessEqual(
            len(analyze_samples(x, max_shakes=3)["rec"]["shakes"]), 3)
        self.assertEqual(
            analyze_samples(x, max_shakes=0)["rec"]["shakes"], [])
        for bad in (-1, 101, True, "10"):
            with self.assertRaises(MusicAnalyzeError):
                analyze_samples(x, max_shakes=bad)

    def test_silence_accents_non_recales(self):
        result = analyze_samples(np.zeros(4 * SR))
        for accent in result["accents"]:
            self.assertEqual(len(accent), 7)
            self.assertIsNone(accent[4])       # t_grille
            self.assertEqual(accent[6], 0.0)   # conf
        self.assertEqual(result["grid"]["snapped"], 0)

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
