import unittest
from . import transform_plan as t
class T(unittest.TestCase):
 def test_flip(self): self.assertEqual(t.flip_plan()["effect_id"],"vertical_flip")
 def test_flip_bad(self): self.assertRaises(ValueError,t.flip_plan,"diag")
 def test_warp(self): self.assertEqual(t.warp_plan("twirl",30)["params"]["amount"],30.0)
 def test_homography_identity(self):
  h=t.homography([(0,0),(1,0),(1,1),(0,1)],[(0,0),(1,0),(1,1),(0,1)])
  self.assertAlmostEqual(h[0][0],1); self.assertAlmostEqual(h[1][1],1)
 def test_perspective_degenerate(self):
  self.assertRaises(ValueError,t.perspective_plan,[(0,0),(0,0),(1,1),(0,1)])
 def test_correction(self):
  p=t.perspective_correction_plan([(0.1,0.1),(0.9,0.05),(0.95,0.9),(0.05,0.95)])
  self.assertTrue(p["needs_corner_detection"]); self.assertEqual(len(p["homography"]),3)
 def test_2d(self): self.assertAlmostEqual(t.transform2d_plan(scale_pct=50)["affine"][0][0],0.5)
 def test_3d_bad(self): self.assertRaises(ValueError,t.transform3d_plan,perspective=101)
 def test_opacity(self): self.assertRaises(ValueError,t.opacity_plan,120)
 def test_blend27(self): self.assertEqual(len(t.BLEND_MODES),27); t.blend_plan("overlay")
 def test_pip(self):
  r=t.pip_plan(1920,1080,25,"bottom_right",0)["rect_px"]
  self.assertEqual((r["x"],r["y"],r["w"],r["h"]),(1440,810,480,270))
if __name__=="__main__": unittest.main()
