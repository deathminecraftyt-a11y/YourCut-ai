import unittest
from .audio_levels import plan_lufs_normalization, analyze_peaks, plan_stem_separation
class T(unittest.TestCase):
    def test_gain(self):
        p=plan_lufs_normalization("a1",-20.0,-10.0); self.assertEqual(p["gain_db"],6.0); self.assertFalse(p["limited_by_peak"])
    def test_peak_limited(self):
        p=plan_lufs_normalization("a1",-20.0,-2.0); self.assertEqual(p["gain_db"],1.0); self.assertTrue(p["limited_by_peak"])
    def test_clipping(self):
        r=analyze_peaks([0.1,1.0,1.0,-1.0,0.2]); self.assertTrue(r["clipping"]); self.assertEqual(r["clipped_samples"],3); self.assertEqual(r["clip_runs"],1)
    def test_no_clip(self):
        self.assertFalse(analyze_peaks([0.5,-0.5])["clipping"])
    def test_stems(self):
        self.assertEqual(plan_stem_separation("mix1",["vocals","music"])["outputs"],["mix1__vocals","mix1__music"])
    def test_reject(self):
        for f in [lambda:plan_lufs_normalization("../x",-20,-6),lambda:analyze_peaks([]),lambda:plan_stem_separation("a",["voice"]),lambda:plan_stem_separation("a",["vocals","vocals"])]:
            self.assertRaises(ValueError,f)
if __name__=="__main__": unittest.main()
