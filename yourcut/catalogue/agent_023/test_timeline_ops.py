import unittest
from yourcut.catalogue.agent_023.timeline_ops import *
class T(unittest.TestCase):
 def test_curve_const(self): self.assertEqual(speed_curve_source_ms([(0,2.0)],1000),2000)
 def test_curve_ramp(self): self.assertEqual(speed_curve_source_ms([(0,0.0+1.0),(1000,3.0)],1000),2000)
 def test_curve_bad(self):
  with self.assertRaises(ValueError): speed_curve_source_ms([(10,1)],100)
 def test_freeze_reverse(self):
  self.assertEqual(freeze_plan("c1",500,2000)["duration_ms"],2000)
  self.assertEqual(reverse_plan("c1",0,1000)["first_source_ms"],999)
 def test_loop_repeat(self):
  self.assertEqual(loop_plan("c1",0,1000,3)["total_ms"],3000)
  self.assertEqual(repeat_plan("c1",0,1000,3,100)["starts_ms"],[0,1100,2200])
 def test_transition_offset(self):
  self.assertEqual(transition_plan("a","b","dissolve",500)["kind"],"dissolve")
  self.assertEqual(offset_plan("c1",-10,20,1920,1080)["dy_px"],20.0)
  with self.assertRaises(ValueError): transition_plan("a","b","rm -rf",1)
  with self.assertRaises(ValueError): offset_plan("../x",0,0,1920,1080)
if __name__=="__main__": unittest.main()
