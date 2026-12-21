import unittest, sys, pathlib
from .effects import plan, validate, vignette_factor, chromatic_offsets, particle_positions
class T(unittest.TestCase):
    def test_plan(self):
        p=plan("asset_1","glow",{"intensity":1.0}); self.assertEqual(p["engine"],"ec.stylize.glow"); self.assertTrue(p["approval_required"])
    def test_bloom_a_creer(self): self.assertEqual(plan("a1","bloom")["render"],"a_creer")
    def test_reject_path_and_range(self):
        with self.assertRaises(ValueError): plan("/tmp/x","glow")
        with self.assertRaises(ValueError): validate("vignette",{"amount":2})
        with self.assertRaises(ValueError): validate("glow",{"nope":1})
    def test_vignette(self):
        self.assertEqual(vignette_factor(0.5,0.5),1.0); self.assertLess(vignette_factor(0,0),1.0)
    def test_chromatic(self):
        o=chromatic_offsets(4,0); self.assertEqual(o["r"],(4.0,0.0)); self.assertEqual(o["b"],(-4.0,0.0))
    def test_particles_deterministic(self):
        self.assertEqual(particle_positions(3,seed=7),particle_positions(3,seed=7)); self.assertEqual(len(particle_positions(3)),3)
if __name__=="__main__": unittest.main()
