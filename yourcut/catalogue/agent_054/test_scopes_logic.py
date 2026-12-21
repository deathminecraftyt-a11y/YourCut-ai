import unittest
from .scopes_logic import (histogram, waveform, parade_rgb, vectorscope, gamut_check,
                          selective_correction, chroma_denoise, hdr_monitoring_plan, calibration_plan)

PX = [(255,0,0),(0,255,0),(0,0,255),(255,255,255)]

class TestScopes(unittest.TestCase):
    def test_histogram(self):
        h = histogram(PX); self.assertEqual(h["r"][255], 2); self.assertEqual(sum(h["y"]), 4)
    def test_waveform_parade(self):
        self.assertEqual(len(waveform(PX, 2)), 2)
        p = parade_rgb(PX, 2); self.assertEqual(p["r"][0]["max"], 1.0)
    def test_vectorscope(self):
        v = vectorscope(PX, bins=8); self.assertEqual(sum(sum(r) for r in v["grid"]), 4)
        self.assertGreater(v["max_chroma"], 0.5)
    def test_gamut(self):
        # D65 (0.3127,0.329) dans bt709 ; point bt2020 vert hors bt709
        r = gamut_check([(0.3127,0.329),(0.170,0.797)], "bt709")
        self.assertEqual(r["out_of_gamut"], 1)
        self.assertEqual(gamut_check([(0.170,0.797)], "bt2020")["out_of_gamut"], 0)
    def test_selective(self):
        r = selective_correction(PX, 0, 60, -1.0)  # désature les rouges
        self.assertEqual(r["touched"], 1); self.assertEqual(r["pixels"][1], (0,255,0))
    def test_chroma_denoise_keeps_grey(self):
        grey = [(128,128,128)]*9
        self.assertEqual(chroma_denoise(grey, 3, 1.0), grey)
        noisy = [(128,128,128)]*4 + [(128,128,255)] + [(128,128,128)]*4
        out = chroma_denoise(noisy, 3, 1.0)
        self.assertLess(out[4][2], 255)
    def test_plans_blocked_without_hardware(self):
        self.assertFalse(hdr_monitoring_plan(1000)["ready"])
        self.assertTrue(hdr_monitoring_plan(1000, display_hdr_capable=True)["ready"])
        self.assertFalse(calibration_plan()["ready"])
    def test_invalid(self):
        with self.assertRaises(ValueError): histogram([])
        with self.assertRaises(ValueError): gamut_check([(0,0)], "nope")
        with self.assertRaises(ValueError): chroma_denoise(PX, 3)

if __name__ == "__main__":
    unittest.main()
