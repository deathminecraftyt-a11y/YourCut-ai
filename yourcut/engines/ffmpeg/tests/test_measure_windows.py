"""Fenêtres de mesure ducking/dialogue sur durée réelle (agent-04).

Régression du défaut « 1re seconde codée en dur » : une voix qui
commence à 2,5 s doit être mesurée à 2,5 s, pas à 0-1 s, et la
fenêtre calme doit être hors voix. Calcul pur + décodage réel
synthétique (ffmpeg lavfi, aucun fixture).
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from yourcut.engines.ffmpeg.measure_windows import (
    detect_measure_windows, plan_measure_windows)

HAS_FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")


class PlanWindowsTests(unittest.TestCase):
    def test_voix_apres_1s_mesuree_la_ou_elle_est(self):
        # 6 s : silence 0-2,5, voix 2,5-4,5, silence 4,5-6.
        rms = [None] * 25 + [-18.0] * 20 + [None] * 15
        plan = plan_measure_windows(rms)
        self.assertEqual(plan["voice_window"], (2.5, 2.0))
        self.assertIsNotNone(plan["quiet_window"])
        q_start, q_dur = plan["quiet_window"]
        self.assertTrue(q_start + q_dur <= 2.5 or q_start >= 4.5,
                        plan)
        self.assertEqual(plan["warnings"], [])

    def test_voix_continue_duree_reelle_pas_1s(self):
        plan = plan_measure_windows([-18.0] * 60)  # 6 s pleines
        self.assertEqual(plan["voice_window"], (0.0, 6.0))
        self.assertIsNone(plan["quiet_window"])
        self.assertTrue(plan["warnings"])  # calme indisponible, dit

    def test_silence_aucune_fenetre_inventee(self):
        plan = plan_measure_windows([None] * 60)
        self.assertIsNone(plan["voice_window"])
        self.assertIsNone(plan["quiet_window"])
        self.assertTrue(plan["warnings"])

    def test_pauses_courtes_fusionnees_segment_unique(self):
        # Voix 1-2 s, pause 0,5 s, voix 2,5-3,5 : un segment 1-3,5.
        rms = [None] * 10 + [-18.0] * 10 + [None] * 5 \
            + [-18.0] * 10 + [None] * 25
        plan = plan_measure_windows(rms)
        self.assertEqual(plan["voice_segments"], 1)
        self.assertEqual(plan["voice_window"], (1.0, 2.5))

    def test_serie_invalide_refusee(self):
        for bad in ([], [5.0], ["x"], [True]):
            with self.assertRaises(ValueError):
                plan_measure_windows(bad)


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg absent")
class DetectWindowsRealTests(unittest.TestCase):
    def test_detection_sur_fichier_reel_voix_a_2_5s(self):
        with tempfile.TemporaryDirectory() as tmp:
            voice = Path(tmp) / "voice.wav"
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-nostdin", "-y",
                 "-v", "error", "-f", "lavfi",
                 "-i", "sine=frequency=1000:sample_rate=48000:"
                       "duration=6",
                 "-af", "volume='if(between(t,2.5,4.5),1.4,0)':"
                        "eval=frame",
                 "-c:a", "pcm_s16le", str(voice)],
                check=True, capture_output=True)
            plan = detect_measure_windows(voice, duration_s=6.0)
            print(f"\n[real] fenêtres détectées : {plan}")
            start, dur = plan["voice_window"]
            self.assertAlmostEqual(start, 2.5, delta=0.2)
            self.assertAlmostEqual(dur, 2.0, delta=0.3)
            self.assertIsNotNone(plan["quiet_window"])
            q_start, q_dur = plan["quiet_window"]
            self.assertTrue(q_start + q_dur <= start + 0.1
                            or q_start >= start + dur - 0.1, plan)


if __name__ == "__main__":
    unittest.main()
