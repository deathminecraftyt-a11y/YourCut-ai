import unittest, sys, pathlib
from .reframe import Box, plan_reframe, smooth_track, validate_filter
class T(unittest.TestCase):
 def test_vertical_crop_from_horizontal(self):
  p=plan_reframe(1920,1080,"vertical"); self.assertEqual(p["output"],[1080,1920])
  self.assertAlmostEqual(p["crop"]["w"]/p["crop"]["h"],9/16,delta=0.01)
 def test_square_and_horizontal(self):
  self.assertEqual(plan_reframe(1920,1080,"square")["output"],[1080,1080])
  self.assertEqual(plan_reframe(1080,1920,"horizontal")["output"],[1920,1080])
 def test_subject_recenter_and_pad(self):
  p=plan_reframe(1920,1080,"vertical",subject=Box(0.05,0.3,0.2,0.4))
  self.assertEqual(p["crop"]["x"],0); self.assertTrue(p["subject_visible"])
  q=plan_reframe(1920,1080,"vertical",mode="pad"); self.assertTrue(q["subject_visible"]); self.assertGreater(q["pad_y"],0)
 def test_smooth_bounded(self):
  out=smooth_track([Box(0.1,0.1,0.2,0.2),Box(0.7,0.1,0.2,0.2)],alpha=1.0,max_step=0.08)
  self.assertAlmostEqual(out[1].x,0.18,places=5)
 def test_filters_and_errors(self):
  self.assertEqual(validate_filter("photo","vibrance",0.5)["name"],"vibrance")
  with self.assertRaises(ValueError): validate_filter("video","rm_rf",0.5)
  with self.assertRaises(ValueError): plan_reframe(0,10,"vertical")
  with self.assertRaises(ValueError): Box(0.9,0,0.2,0.2)
if __name__=="__main__": unittest.main()
