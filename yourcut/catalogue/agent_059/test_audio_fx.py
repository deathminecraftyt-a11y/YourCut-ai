import unittest
from .audio_fx import *
class T(unittest.TestCase):
    def test_reverb(self): self.assertEqual(plan_reverb("a1")["plugin"],"room_reverb")
    def test_delay_samples(self): self.assertEqual(plan_delay("a1",250)["delay_samples"],12000)
    def test_echo_taps_decay(self):
        t=plan_echo("a1",100,50,repeats=3)["taps"]; self.assertEqual([x["gain"] for x in t],[1.0,0.5,0.25])
    def test_modulation_kinds(self):
        for k in ("chorus","flanger","phaser"): self.assertEqual(plan_modulation("a1",k)["plugin"],k)
        with self.assertRaises(ValueError): plan_modulation("a1","tremolo")
    def test_distortion_bounds(self):
        self.assertEqual(plan_distortion("a1")["plugin"],"saturator")
        with self.assertRaises(ValueError): plan_distortion("a1",drive_db=99)
    def test_pitch(self):
        self.assertAlmostEqual(pitch_ratio(12),2.0); self.assertAlmostEqual(pitch_ratio(-12),0.5)
    def test_correction_to_a4(self):
        p=plan_pitch_correction("a1",445.0,strength_percent=100)
        self.assertEqual(p["nearest_midi"],69); self.assertLess(p["correction_cents"],0)
    def test_asset_id_no_path(self):
        for bad in ("../x","/etc/passwd","a b","",None):
            with self.assertRaises(ValueError): validate_asset_id(bad)
if __name__=="__main__": unittest.main()
