import unittest,math
from .animation import *
class T(unittest.TestCase):
 def test_expr(self): self.assertAlmostEqual(eval_expression("sin(time)*2+clamp(x,0,1)",{"time":0,"x":5}),1)
 def test_expr_forbidden(self):
  with self.assertRaises(Exception): eval_expression("__import__('os')",{})
 def test_procedural(self): self.assertAlmostEqual(procedural_value("sine",0.25),1); self.assertEqual(procedural_value("noise",1.3,seed=7),procedural_value("noise",1.3,seed=7))
 def test_script(self): self.assertEqual(run_animation_script([{"property":"x","expression":"time*2"}],[0,1])[1]["x"],2)
 def test_particles(self): f=simulate_particles(10,seed=1,steps=5); self.assertEqual(len(f[0]["positions"]),10)
 def test_gravity_physics_collision(self):
  f=simulate_physics(pos=(0,1),vel=(0,0),steps=60,bounds=(-1,0,1,2)); self.assertTrue(all(fr["position"][1]>=0.09 for fr in f))
 def test_spring_converges(self):
  x,v=0,0
  for _ in range(600): x,v=spring_step(x,v,1)
  self.assertAlmostEqual(x,1,places=2)
 def test_deform(self):
  p=deform_character([(1,0)],[{"pivot":(0,0),"angle_deg":90}]); self.assertAlmostEqual(p[0][0],0,places=6); self.assertAlmostEqual(p[0][1],1,places=6)
if __name__=="__main__": unittest.main()
