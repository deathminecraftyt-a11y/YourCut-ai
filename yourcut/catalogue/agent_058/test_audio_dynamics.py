import math, unittest
from .audio_dynamics import *

class T(unittest.TestCase):
    def test_keyframes(self):
        pts=[(0,-12),(1,0),(2,-6)]
        self.assertEqual(keyframe_gain_db(pts,0.5),-6)
        self.assertEqual(keyframe_gain_db(pts,5),-6)
        self.assertEqual(keyframe_gain_db(pts,0.5,"hold"),-12)
        with self.assertRaises(ValueError): keyframe_gain_db([(0,0),(0,1)],0)
    def test_fades_crossfade(self):
        out=apply_fade([1]*10,5,5,"linear"); self.assertAlmostEqual(out[0],0.2); self.assertAlmostEqual(out[-1],0.2)
        cf=crossfade([1]*4,[1]*4,"equal_power")
        self.assertTrue(all(0.9 <= v <= 1.42 for v in cf))  # cos+sin, equal-power
        self.assertAlmostEqual(crossfade([0]*2,[1]*2,"linear")[-1],1.0)
    def test_eq_boosts_center(self):
        sr=8000; s=[math.sin(2*math.pi*1000*i/sr)*0.5 for i in range(4000)]
        out=apply_eq(s,sr,[EqBand(1000,12,1)])
        self.assertGreater(max(abs(v) for v in out[2000:]),0.9)
        flat=apply_eq(s,sr,[EqBand(1000,0,1)])
        self.assertAlmostEqual(max(abs(v) for v in flat[2000:]),0.5,places=2)
    def test_dynamics(self):
        p=DynamicsParams(threshold_db=-18,ratio=4)
        self.assertAlmostEqual(static_gain_db(-6,"compressor",p),-9)
        self.assertEqual(static_gain_db(-30,"compressor",p),0)
        lim=apply_dynamics([1,-1]*100,48000,"limiter",DynamicsParams(ceiling_db=-6,attack_ms=0,release_ms=0))
        self.assertLessEqual(max(abs(v) for v in lim),10**(-6/20)+1e-9)
        gate=apply_dynamics([0.001]*1000,48000,"gate",DynamicsParams(threshold_db=-30,attack_ms=0,release_ms=0))
        self.assertLess(max(abs(v) for v in gate),0.0001)
        exp=static_gain_db(-40,"expander",DynamicsParams(threshold_db=-30,ratio=2))
        self.assertEqual(exp,-10)
        loud=apply_dynamics([0.9]*2000,48000,"compressor",DynamicsParams(attack_ms=0,release_ms=0))
        self.assertLess(abs(loud[-1]),0.9)
if __name__=="__main__": unittest.main()
