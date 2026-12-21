import math
import unittest
from .audio_mix_plan import *

class T(unittest.TestCase):
    def test_spectrogram_peak_bin(self):  # 493: sine at bin 4 of 64 @ 6400 Hz = 400 Hz
        sr, n, k = 6400, 64, 4
        samples = [math.sin(2 * math.pi * k * i / n) for i in range(128)]
        spec = spectrogram(samples, sr, window=n)
        self.assertEqual(spec["freqs_hz"][k], 400.0)
        mags = spec["frames"][0]["magnitudes_db"]
        self.assertEqual(max(range(len(mags)), key=lambda i: mags[i]), k)
        self.assertEqual(spectrogram([], sr, window=n)["frames"], [])
        with self.assertRaises(ValueError):
            spectrogram([float("nan")], sr, window=n)

    def test_volume_and_gain(self):  # 494/495
        self.assertEqual(volume_plan("A1", db=-6.0)["engine_cmd"], "mix.volume")
        self.assertAlmostEqual(volume_plan("A1", delta_db=-6.0, current_db=0.0)["linear"], 0.501, places=3)
        self.assertTrue(volume_plan("A1", db=99.0)["clamped"])
        self.assertEqual(volume_plan("A1", db=99.0)["db"], 12.0)
        with self.assertRaises(ValueError):
            volume_plan("A1")  # neither db nor delta_db
        self.assertAlmostEqual(clip_gain_plan("c1", 6.0)["linear"], 1.995, places=3)
        with self.assertRaises(ValueError):
            clip_gain_plan("c1", 24.0)  # read_tools allows 24, core rejects >12
        self.assertEqual(linear_to_db(0.0), -144.0)
        self.assertAlmostEqual(db_to_linear(linear_to_db(0.5)), 0.5)

    def test_pan_and_balance_differ(self):  # 496/497
        self.assertEqual(pan_gains(-1.0), (1.0, 0.0))
        left, right = pan_gains(0.0)
        self.assertAlmostEqual(left * left + right * right, 1.0)  # constant power
        self.assertAlmostEqual(left, math.sqrt(0.5))
        with self.assertRaises(ValueError):
            pan_plan("A1", 0.5, channels=2)  # stereo index required
        self.assertEqual(pan_plan("A1", 0.5, channels=2, index=1)["index"], 1)
        self.assertEqual(balance_gains(0.0), (1.0, 1.0))   # balance center: no -3 dB
        self.assertEqual(balance_gains(1.0), (0.0, 1.0))   # attenuation only
        self.assertEqual(balance_gains(-0.5), (1.0, 0.5))

    def test_surround_and_multichannel(self):  # 498/499
        plan = surround_plan("A1", x=2.0, y=1.0, z=0.5, lfe_db=-6.0)
        self.assertEqual(plan["x"], 1.0)  # clamped
        self.assertEqual(plan["weights"]["front_right"], 1.0)
        self.assertEqual(plan["weights"]["back_left"], 0.0)
        self.assertEqual(len(layout_channels("5.1")), 6)
        self.assertEqual(len(layout_channels("9.1.6")), 16)
        with self.assertRaises(ValueError):
            layout_channels("22.2")
        left, right = fold_down_51_to_stereo({"C": 1.0, "LFE": 5.0})
        self.assertAlmostEqual(left, math.sqrt(0.5))  # LFE dropped
        self.assertAlmostEqual(left, right)
        self.assertTrue(multichannel_mix_plan("5.1", ["A1", "A2"])["fold_down_stereo"])
        with self.assertRaises(ValueError):
            multichannel_mix_plan("stereo", ["A1", "A1"])

    def test_automation_volume_pan_ducking(self):  # 500/501
        lane = automation_lane("volume", [Breakpoint(2.0, -12.0), Breakpoint(0.0, 0.0),
                                          Breakpoint(2.0, -6.0)])  # last wins at t=2
        self.assertEqual([p["at_s"] for p in lane["points"]], [0.0, 2.0])
        self.assertAlmostEqual(automation_value_at(lane, 1.0), -3.0)
        self.assertEqual(automation_value_at(lane, 99.0), -6.0)  # hold last
        pan_lane = automation_lane("pan", [Breakpoint(0.0, -2.0), Breakpoint(4.0, 1.0)])
        self.assertEqual(pan_lane["points"][0]["value"], -1.0)  # clamped to pan range
        self.assertAlmostEqual(automation_value_at(pan_lane, 2.0), 0.0)
        duck = ducking_volume_lane([(2.0, 4.0)])  # default -10 dB (skill rule)
        self.assertAlmostEqual(automation_value_at(duck, 3.0), -10.0)
        self.assertAlmostEqual(automation_value_at(duck, 0.0), 0.0)
        with self.assertRaises(ValueError):
            automation_lane("mute", [Breakpoint(0.0, 1.0)])

if __name__ == "__main__":
    unittest.main()
